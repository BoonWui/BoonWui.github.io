"""Record data/stock_odds.json for the US Stock Odds Desk (paper only).

Polymarket lists daily "<stock> Up or Down on <date>?" markets: Up wins if the regular-session close beats the
previous close. During the US session this job (every ~20 minutes) takes a snapshot of each market:
  - live price: Hyperliquid's xyz stock contract oracle (free, follows the stock during US hours)
  - reference: the previous official close (Yahoo, same as Pyth's close in 99.7% of the 585 markets checked)
  - model: Student-t (3 df, volatility x 0.75, both fitted on Oct 2026 markets) chance the close ends above the reference, using EWMA daily volatility and the
    share of the day's variance still to come (U-shaped through the session)
  - market: best bid/ask for Up and Down on Polymarket's order book
and places one 10-share PAPER bet per market per day when the model beats the ask by 10 cents after the taker fee.
After the close it settles bets from Polymarket's own resolution.
"""
import json
import math
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "stock_odds.json"
ET = ZoneInfo("America/New_York")
# Polymarket slug prefix: (Yahoo symbol for the close, Hyperliquid xyz contract, name)
MARKETS = {
    "spx": ("^GSPC", "SP500", "S&P 500"), "spy": ("^GSPC", "SP500", "SPY (follows the S&P 500's move)"),
    "nvda": ("NVDA", "NVDA", "NVIDIA"), "aapl": ("AAPL", "AAPL", "Apple"), "msft": ("MSFT", "MSFT", "Microsoft"),
    "googl": ("GOOGL", "GOOGL", "Alphabet"), "amzn": ("AMZN", "AMZN", "Amazon"), "meta": ("META", "META", "Meta"),
    "tsla": ("TSLA", "TSLA", "Tesla"), "nflx": ("NFLX", "NFLX", "Netflix"), "pltr": ("PLTR", "PLTR", "Palantir"),
    "mu": ("MU", "MU", "Micron"), "coin": ("COIN", "COIN", "Coinbase"), "hood": ("HOOD", "HOOD", "Robinhood"),
    "rklb": ("RKLB", "RKLB", "Rocket Lab"), "spcx": ("SPCX", "SPCX", "SpaceX"), "ewy": ("EWY", "EWY", "South Korea ETF"),
}
NU = 3              # Student-t degrees of freedom, fitted on Oct 2026 markets (585-market study)
VOL_SCALE = 0.75    # daily EWMA vol overstates the rest-of-day move; fitted on Oct, checked on Nov 2026
EDGE = 0.10        # paper bet when model - ask - fee >= 10 cents
SHARES = 10
FEE_RATE = 0.05    # Polymarket taker fee = rate * p * (1 - p) per share on these markets
PROFILE = [0.17, 0.10, 0.08, 0.07, 0.06, 0.06, 0.06, 0.06, 0.06, 0.06, 0.07, 0.07, 0.08]  # share of daily variance per half hour
KEEP_DAYS = 45
S = requests.Session()
S.headers.update({"Accept-Encoding": "gzip", "User-Agent": "boonwui-stock-odds"})


# ---------- model ----------
def _betacf(a, b, x):
    qab, qap, qam, c, d = a + b, a + 1, a - 1, 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > 1e-30 else 1e-30); h = d
    for m in range(1, 200):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d; c = 1 + aa / c
        d = 1 / (d if abs(d) > 1e-30 else 1e-30); c = c if abs(c) > 1e-30 else 1e-30; h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d; c = 1 + aa / c
        d = 1 / (d if abs(d) > 1e-30 else 1e-30); c = c if abs(c) > 1e-30 else 1e-30
        de = d * c; h *= de
        if abs(de - 1) < 1e-12:
            break
    return h


def _ibeta(a, b, x):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    return bt * _betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - bt * _betacf(b, a, 1 - x) / b


def t_unit_cdf(z, nu=NU):
    """CDF of a Student-t scaled to unit variance."""
    x = z * math.sqrt(nu / (nu - 2))
    p = 0.5 * _ibeta(nu / 2, 0.5, nu / (nu + x * x))
    return 1 - p if x > 0 else p


def var_left(now):
    """Share of the day's variance still to come at ET time `now` (1 before the open, 0 after the close)."""
    m = (now.hour * 60 + now.minute) - 570
    if m <= 0: return 1.0
    b = m / 30; i = int(b)
    if i >= len(PROFILE): return 0.0
    return PROFILE[i] * (1 - (b - i)) + sum(PROFILE[i + 1:])


def p_up(px, ref, sigma, left):
    if left <= 1e-6: return 1.0 if px > ref else 0.0 if px < ref else 0.5
    return t_unit_cdf(math.log(px / ref) / (sigma * VOL_SCALE * math.sqrt(left)))


def fee(p):
    return FEE_RATE * p * (1 - p)


# ---------- data ----------
def refs(day):
    """Previous official close and EWMA daily volatility for each market, using closes before `day`."""
    import yfinance as yf
    out = {}
    for k, (ysym, _, _) in MARKETS.items():
        raw = yf.Ticker(ysym).history(period="1y", auto_adjust=False)
        raw = raw[[d.date() < day for d in raw.index]]
        h, a = raw["Close"].dropna(), raw["Adj Close"].dropna() if "Adj Close" in raw else raw["Close"].dropna()
        if len(h) < 60:
            continue
        r = [math.log(a.iloc[i] / a.iloc[i - 1]) for i in range(1, len(a))]  # split/dividend-adjusted returns
        w = [0.94 ** (len(r) - 1 - i) for i in range(len(r))]
        sig = math.sqrt(sum(wi * ri * ri for wi, ri in zip(w, r)) / sum(w))
        out[k] = {"ref": round(float(h.iloc[-1]), 4), "refDate": h.index[-1].strftime("%Y-%m-%d"), "sigma": round(sig, 5)}
    return out


def paths(day, sessions=20):
    """Model chance of Up every 15 minutes through each of the last `sessions` US sessions before `day`, per market,
    with whether the day closed above the previous close. Feeds the page's rotating sphere."""
    import yfinance as yf
    out, seen = [], set()
    for k, (ysym, _, _) in MARKETS.items():
        if ysym in seen:      # spy reuses the S&P 500 series
            continue
        seen.add(ysym)
        try:
            dl = yf.Ticker(ysym).history(period="1y", auto_adjust=False)
            ib = yf.Ticker(ysym).history(period="60d", interval="15m")
        except Exception as e:
            print("paths failed", k, e)
            continue
        if len(dl) < 80 or ib.empty:
            continue
        ib = ib.tz_convert("America/New_York")
        idays = ib.index.date
        close = dl["Close"].dropna()
        adj = (dl["Adj Close"] if "Adj Close" in dl else dl["Close"]).dropna()
        dates = [d.date() for d in close.index]
        r = [math.log(adj.iloc[i] / adj.iloc[i - 1]) for i in range(1, len(adj))]
        for j in range(len(dates) - 1, 60, -1):
            d = dates[j]
            if d >= day:
                continue
            bars = ib[idays == d]
            if len(bars) < 20:
                continue
            rr = r[:j - 1 + 1]   # returns up to the previous day
            w = [0.94 ** (len(rr) - 1 - i) for i in range(len(rr))]
            sig = math.sqrt(sum(wi * ri * ri for wi, ri in zip(w, rr)) / sum(w))
            ref = float(close.iloc[j - 1])
            ps = [0.5]
            for t, row in bars.iterrows():
                end = (t + dt.timedelta(minutes=15)).time()  # bar close time
                if end > dt.time(16, 0):
                    break
                ps.append(round(p_up(float(row["Close"]), ref, sig, var_left(end)), 3))
            out.append({"k": k, "d": d.isoformat(), "p": ps, "up": 1 if float(close.iloc[j]) > ref else 0})
            if sum(1 for o in out if o["k"] == k) >= sessions:
                break
    return out


def slug(k, day):
    return f"{k}-up-or-down-on-{day.strftime('%B').lower()}-{day.day}-{day.year}"


def market(k, day):
    ev = S.get("https://gamma-api.polymarket.com/events", params={"slug": slug(k, day)}, timeout=20).json()
    if not ev:
        return None
    m = ev[0]["markets"][0]
    toks = json.loads(m["clobTokenIds"])
    res = None
    if m.get("closed"):
        op = json.loads(m.get("outcomePrices") or "[]")
        if op and max(float(op[0]), float(op[1])) > 0.9:
            res = 1 if float(op[0]) > 0.5 else 0
    return {"up": toks[0], "down": toks[1], "res": res, "closed": bool(m.get("closed"))}


def best(token):
    b = S.get("https://clob.polymarket.com/book", params={"token_id": token}, timeout=20).json()
    bids = [(float(o["price"]), float(o["size"])) for o in b.get("bids", [])]
    asks = [(float(o["price"]), float(o["size"])) for o in b.get("asks", [])]
    bb = max(bids) if bids else (0.0, 0.0)
    ba = min(asks) if asks else (1.0, 0.0)
    return bb, ba


def hl_prices():
    r = S.post("https://api.hyperliquid.xyz/info", json={"type": "metaAndAssetCtxs", "dex": "xyz"}, timeout=20).json()
    return {u["name"].split(":")[1]: float(c["oraclePx"]) for u, c in zip(r[0]["universe"], r[1]) if c.get("oraclePx")}


def main():
    now = dt.datetime.now(ET)
    day = now.date()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"snaps": [], "bets": [], "results": {}, "refs": {}}
    in_session = now.weekday() < 5 and dt.time(9, 35) <= now.time() <= dt.time(16, 0)

    # settle anything past
    for b in data["bets"]:
        key = b["d"] + "|" + b["k"]
        due = b["d"] < day.isoformat() or (b["d"] == day.isoformat() and now.time() > dt.time(16, 20))
        if b.get("res") is None and due:
            if key not in data["results"]:
                try:
                    m = market(b["k"], dt.date.fromisoformat(b["d"]))
                    if m and m["res"] is not None:
                        data["results"][key] = m["res"]
                except Exception as e:
                    print("settle failed", key, e)
            if key in data["results"]:
                won = (data["results"][key] == 1) == (b["side"] == "Up")
                b["res"] = 1 if won else 0
                b["pl"] = round(b["sh"] * ((1 if won else 0) - b["px"] - b["fee"]), 4)
    # results for snapshot scoring
    pend = {(s["d"], s["k"]) for s in data["snaps"] if s["d"] < day.isoformat() and s["d"] + "|" + s["k"] not in data["results"]}
    for d, k in sorted(pend):
        try:
            m = market(k, dt.date.fromisoformat(d))
            if m and m["res"] is not None:
                data["results"][d + "|" + k] = m["res"]
        except Exception as e:
            print("result failed", d, k, e)

    # previous closes and volatility for the next session (today until the close, then the next weekday)
    target = day if now.weekday() < 5 and now.time() < dt.time(16, 10) else day + dt.timedelta(days=1)
    while target.weekday() >= 5:
        target += dt.timedelta(days=1)
    if data.get("refsDay") != target.isoformat() or (in_session and not data.get("refs")):
        try:
            data["refs"] = refs(target)
            data["refsDay"] = target.isoformat()
            data["paths"] = paths(target)
        except Exception as e:
            print("refs failed", e)

    if in_session and data.get("refsDay") == day.isoformat():
        hl = hl_prices()
        left = var_left(now.time())
        t = now.strftime("%H:%M")
        done = {(b["d"], b["k"]) for b in data["bets"]}
        for k, (_, hsym, _) in MARKETS.items():
            R = data["refs"].get(k)
            if not R or hsym not in hl:
                continue
            try:
                m = market(k, day)
                if not m or m["closed"]:
                    continue
                (ub, ubs), (ua, uas) = best(m["up"])
                (db, dbs), (da, das) = best(m["down"])
            except Exception as e:
                print("market failed", k, e)
                continue
            px = hl[hsym]
            if abs(px / R["ref"] - 1) > 0.25:   # wrong scale or a bad print: skip
                print("price check failed", k, px, R["ref"])
                continue
            p = p_up(px, R["ref"], R["sigma"], left)
            data["snaps"].append({"d": day.isoformat(), "k": k, "t": t, "px": round(px, 4), "p": round(p, 4),
                                  "ub": ub, "ua": ua, "db": db, "da": da})
            if (day.isoformat(), k) in done:
                continue
            eu = p - ua - fee(ua) if 0.03 < ua < 0.97 and uas >= SHARES else -1
            ed = (1 - p) - da - fee(da) if 0.03 < da < 0.97 and das >= SHARES else -1
            side, ask, e = ("Up", ua, eu) if eu >= ed else ("Down", da, ed)
            if e >= EDGE:
                data["bets"].append({"d": day.isoformat(), "k": k, "t": t, "side": side, "px": ask, "fee": round(fee(ask), 4),
                                     "sh": SHARES, "p": round(p if side == "Up" else 1 - p, 4), "edge": round(e, 4), "res": None})
                done.add((day.isoformat(), k))

    cut = (day - dt.timedelta(days=KEEP_DAYS)).isoformat()
    data["snaps"] = [s for s in data["snaps"] if s["d"] >= cut]
    data["updated"] = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    data["markets"] = {k: {"name": v[2], "hl": v[1], "yahoo": v[0]} for k, v in MARKETS.items()}
    data["rules"] = {"nu": NU, "volScale": VOL_SCALE, "edge": EDGE, "shares": SHARES, "feeRate": FEE_RATE, "profile": PROFILE}
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print("wrote", OUT, "in session" if in_session else "settle only", len(data["snaps"]), "snaps", len(data["bets"]), "bets")


if __name__ == "__main__":
    main()
