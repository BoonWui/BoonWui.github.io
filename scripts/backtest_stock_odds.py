"""Long history test for the Stock Odds Desk model.

Checks how often the model's chance of Up came true, using prices only (no Polymarket prices exist before Oct 2026):
  * daily test, 2016 onward: chance of Up at the 09:30 open (from the overnight gap) vs close above the previous close
  * hourly test, last ~2 years: chance of Up at 10:30, 11:30 ... 15:30
Scores the live setting and the old one with the Brier score (lower is better) against a coin flip (0.25).
Writes data/stock_odds_long.json for the page. Run by hand or by the weekly job.
"""
import datetime as dt
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_stock_odds as u  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "stock_odds_long.json"
SETTINGS = {"live": (u.NU, u.VOL_SCALE), "old": (4, 1.0), "t3x100": (3, 1.0), "t3x125": (3, 1.25), "t3x150": (3, 1.5)}
START = 2016


def tcdf(z, nu):
    x = z * math.sqrt(nu / (nu - 2))
    p = 0.5 * u._ibeta(nu / 2, 0.5, nu / (nu + x * x))
    return 1 - p if x > 0 else p


def prob(px, ref, sig, left, nu, vs):
    if left <= 1e-6:
        return 1.0 if px > ref else 0.0 if px < ref else 0.5
    return tcdf(math.log(px / ref) / (sig * vs * math.sqrt(left)), nu)


def ewma_sigmas(adj):
    """sigma known before each day i (uses returns up to day i-1)."""
    out, v = [None] * len(adj), None
    for i in range(1, len(adj)):
        if v is not None:
            out[i] = math.sqrt(v)
        r = math.log(adj[i] / adj[i - 1])
        v = r * r if v is None else 0.94 * v + 0.06 * r * r
    return out


def new_acc():
    return {"n": 0, "up": 0, "b": {s: 0.0 for s in SETTINGS}, "rel": [[0, 0.0, 0] for _ in range(10)]}


def add(acc, ps, y):
    acc["n"] += 1
    acc["up"] += y
    for s, p in ps.items():
        acc["b"][s] += (p - y) ** 2
    b = min(9, int(ps["live"] * 10))
    acc["rel"][b][0] += 1
    acc["rel"][b][1] += ps["live"]
    acc["rel"][b][2] += y


def done(acc):
    n = max(acc["n"], 1)
    return {"n": acc["n"], "upRate": round(acc["up"] / n, 4), **{"brier_" + s: round(v / n, 4) for s, v in acc["b"].items()},
            "rel": [[r[0], round(r[1] / r[0], 4) if r[0] else None, round(r[2] / r[0], 4) if r[0] else None] for r in acc["rel"]]}


def main():
    import yfinance as yf
    seen, years, hours, per_mkt = set(), {}, {}, {}
    for k, (ysym, _, _) in u.MARKETS.items():
        if ysym in seen:
            continue
        seen.add(ysym)
        dl = yf.Ticker(ysym).history(start=f"{START - 1}-06-01", auto_adjust=False)
        if len(dl) < 120:
            print("skip", k, len(dl))
            continue
        dates = [d.date() for d in dl.index]
        o, c = dl["Open"].tolist(), dl["Close"].tolist()
        adj = (dl["Adj Close"] if "Adj Close" in dl else dl["Close"]).tolist()
        sig = ewma_sigmas(adj)
        m_acc = new_acc()
        flat = 0
        for i in range(61, len(dates)):
            if dates[i].year < START or sig[i] is None or not (o[i] > 0 and c[i] > 0 and c[i - 1] > 0):
                continue
            ref = c[i - 1]
            if o[i] == ref:   # some index history repeats the previous close as the open: no information, skip
                flat += 1
                continue
            y = 1 if c[i] > ref else 0
            ps = {s: prob(o[i], ref, sig[i], 1.0, nu, vs) for s, (nu, vs) in SETTINGS.items()}
            add(years.setdefault(dates[i].year, new_acc()), ps, y)
            add(m_acc, ps, y)
        # hourly: chance of Up after each hour of the session
        try:
            hb = yf.Ticker(ysym).history(period="730d", interval="1h").tz_convert("America/New_York")
        except Exception as e:
            print("hourly failed", k, e)
            hb = None
        if hb is not None and not hb.empty:
            di = {d: i for i, d in enumerate(dates)}
            hdays = hb.index.date
            for d in sorted(set(hdays)):
                i = di.get(d)
                if i is None or i < 61 or sig[i] is None:
                    continue
                ref, y = c[i - 1], 1 if c[i] > c[i - 1] else 0
                bars = hb[hdays == d]
                for t, row in bars.iterrows():
                    end = (t + dt.timedelta(hours=1)).time()
                    if end >= dt.time(16, 0) or t.time() < dt.time(9, 30):
                        continue
                    left = u.var_left(end)
                    ps = {s: prob(float(row["Close"]), ref, sig[i], left, nu, vs) for s, (nu, vs) in SETTINGS.items()}
                    add(hours.setdefault(end.strftime("%H:%M"), new_acc()), ps, y)
        per_mkt[k] = done(m_acc)
        print(k, m_acc["n"], "days", flat, "flat opens skipped")
    out = {"updated": dt.datetime.utcnow().strftime("%Y-%m-%d"), "settings": {s: {"nu": a, "volScale": b} for s, (a, b) in SETTINGS.items()},
           "years": {str(y): done(a) for y, a in sorted(years.items())},
           "hours": {h: done(a) for h, a in sorted(hours.items())},
           "markets": per_mkt}
    tot = new_acc()
    for a in years.values():
        tot["n"] += a["n"]; tot["up"] += a["up"]
        for s in SETTINGS:
            tot["b"][s] += a["b"][s]
        for j in range(10):
            for q in range(3):
                tot["rel"][j][q] += a["rel"][j][q]
    out["all"] = done(tot)
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
