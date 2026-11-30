"""Build data/stock_bot.json for the Stock Paper Bot page.

Runs three simple rules on the 50 largest US stocks (S&P 500 / Nasdaq-100 members, ranked by market cap on
30 Nov 2026) as PAPER trades, starting from the close of 27 Nov 2026, and compares them with simply holding
all 50 in equal weights. Nothing is fitted after the start date: each run replays the same rules on the prices
that came in since, so the record can't be edited after the fact.

Fills: a signal at today's close trades at the next day's open. Cost: 0.05% per side.
Source: Yahoo Finance via yfinance (prices adjusted for dividends and splits).
"""
import json
import time
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

OUT = Path(__file__).resolve().parent.parent / "data" / "stock_bot.json"
START = "2026-11-27"   # first decision close; first paper fills at the 30 Nov 2026 open
COST = 0.0005          # per side
CAPITAL = 100_000.0
STOCKS = {
    "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "GOOGL": "Alphabet", "AMZN": "Amazon",
    "META": "Meta Platforms", "TSLA": "Tesla", "AVGO": "Broadcom", "LLY": "Eli Lilly", "BRK-B": "Berkshire Hathaway",
    "WMT": "Walmart", "JPM": "JPMorgan Chase", "V": "Visa", "MU": "Micron", "AMD": "AMD",
    "JNJ": "Johnson & Johnson", "XOM": "Exxon Mobil", "MA": "Mastercard", "ABBV": "AbbVie", "ASML": "ASML",
    "COST": "Costco", "KO": "Coca-Cola", "PLTR": "Palantir", "CVX": "Chevron", "PG": "Procter & Gamble",
    "CSCO": "Cisco", "HD": "Home Depot", "MRK": "Merck", "BAC": "Bank of America", "GE": "GE Aerospace",
    "ORCL": "Oracle", "UNH": "UnitedHealth", "INTC": "Intel", "PANW": "Palo Alto Networks", "PM": "Philip Morris",
    "RTX": "RTX", "MS": "Morgan Stanley", "TXN": "Texas Instruments", "CAT": "Caterpillar", "AMGN": "Amgen",
    "AMAT": "Applied Materials", "TMO": "Thermo Fisher", "NFLX": "Netflix", "WFC": "Wells Fargo", "LIN": "Linde",
    "LRCX": "Lam Research", "IBM": "IBM", "GS": "Goldman Sachs", "CRWD": "CrowdStrike", "ANET": "Arista Networks",
}
RULES = {
    "dip": "Dip buyer: buy a stock above its 200-day average when its 2-day RSI drops below 5; sell when it closes above its 5-day average or after 10 days. Up to 10 stocks, 10% each.",
    "mom": "Momentum: at each month-end hold the 10 stocks with the best 12-month return (skipping the last month), 10% each; all cash when SPY is below its 200-day average.",
    "rev": "Weekly bounce: each Friday buy the 5 stocks (above their 200-day average) that fell most over the week, 20% each; hold one week.",
}


def download(tickers):
    frames = {}
    for t in tickers:
        for _ in range(4):
            x = yf.download(t, period="2y", auto_adjust=True, progress=False)
            if len(x):
                break
            time.sleep(3)
        if not len(x):
            raise SystemExit(f"no data for {t}")
        if isinstance(x.columns, pd.MultiIndex):
            x.columns = x.columns.get_level_values(0)
        frames[t] = x[["Open", "Close"]]
    o = pd.DataFrame({t: f["Open"] for t, f in frames.items()})
    c = pd.DataFrame({t: f["Close"] for t, f in frames.items()})
    keep = c["SPY"].notna()
    return o[keep].sort_index(), c[keep].sort_index()


def rsi2(c):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def weights(rule, C, spy, s0):
    """Target weights decided at each close from index s0 on (fresh start with all cash)."""
    T = list(C.columns)
    s200, s5, r2 = C.rolling(200).mean(), C.rolling(5).mean(), rsi2(C)
    W = np.zeros(C.shape)
    idx = C.index
    # last trading day of a month: the next business day falls in another month
    month_end = np.array([(d + pd.offsets.BDay(1)).month != d.month for d in idx])
    held, w_hold = {}, np.zeros(len(T))
    for i in range(s0, len(idx)):
        if rule == "dip":
            for j in list(held):
                held[j] += 1
                if C.iat[i, j] > s5.iat[i, j] or held[j] >= 10:
                    del held[j]
            cand = sorted((r2.iat[i, j], j) for j in range(len(T)) if j not in held and C.iat[i, j] > s200.iat[i, j] and r2.iat[i, j] < 5)
            for _, j in cand[: 10 - len(held)]:
                held[j] = 0
            for j in held:
                W[i, j] = 0.1
        elif rule == "mom":
            if month_end[i]:
                w_hold = np.zeros(len(T))
                if spy.iat[i] > spy.iloc[: i + 1].tail(200).mean():
                    m = (C.iloc[i - 21] / C.iloc[i - 252] - 1).dropna()
                    for t in m.nlargest(10).index:
                        w_hold[T.index(t)] = 0.1
            W[i] = w_hold
        elif rule == "rev":
            if idx[i].weekday() == 4:
                w_hold = np.zeros(len(T))
                r5 = (C.iloc[i] / C.iloc[i - 5] - 1)[C.iloc[i] > s200.iloc[i]].dropna()
                if len(r5) >= 5:
                    for t in r5.nsmallest(5).index:
                        w_hold[T.index(t)] = 0.2
            W[i] = w_hold
        elif rule == "ew":
            if i == s0 or month_end[i]:
                w_hold = np.where(C.iloc[i].notna().values, 1.0, 0.0)
                w_hold = w_hold / w_hold.sum()
            W[i] = w_hold
    return W


def paper(W, O, C, s0):
    """Daily returns from the first fill: overnight on yesterday's book, open-to-close on today's."""
    o, c = O.values, C.values
    eq, rets = [], []
    v = CAPITAL
    for i in range(s0 + 1, len(C)):
        w_old, w_new = W[i - 2] if i - 2 >= s0 else np.zeros(W.shape[1]), W[i - 1]
        r = np.nansum(w_old * (o[i] / c[i - 1] - 1)) + np.nansum(w_new * (c[i] / o[i] - 1)) - np.abs(w_new - w_old).sum() * COST
        v *= 1 + r
        rets.append(r)
        eq.append([C.index[i].strftime("%Y-%m-%d"), round(v, 2)])
    return eq, np.array(rets)


def trades(W, O, C, s0):
    T, out, open_ = list(C.columns), [], {}
    for i in range(s0, len(C)):
        prev = W[i - 1] if i > s0 else np.zeros(len(T))
        for j in range(len(T)):
            if prev[j] == 0 and W[i, j] > 0:
                open_[j] = i
            elif prev[j] > 0 and W[i, j] == 0 and j in open_:
                if i + 1 >= len(C):
                    continue  # sell decided at the last close: still held until the next open
                a = open_.pop(j)
                if a + 1 < len(C):
                    pin, pout = O.iat[a + 1, j], O.iat[i + 1, j]
                    out.append({"sym": T[j], "in": C.index[a + 1].strftime("%Y-%m-%d"), "pin": round(pin, 2),
                                "out": C.index[i + 1].strftime("%Y-%m-%d"), "pout": round(pout, 2),
                                "ret": round(pout / pin - 1 - 2 * COST, 4)})
    pos = []
    for j, a in open_.items():
        filled = a + 1 < len(C)
        pin = O.iat[a + 1, j] if filled else None
        pos.append({"sym": T[j], "w": round(float(W[-1, j] or W[-2, j]), 3), "selling": bool(W[-1, j] == 0), "in": C.index[a + 1].strftime("%Y-%m-%d") if filled else None,
                    "pin": round(pin, 2) if filled else None, "last": round(C.iat[-1, j], 2),
                    "ret": round(C.iat[-1, j] / pin - 1, 4) if filled else None})
    return out[::-1], sorted(pos, key=lambda p: p["sym"])


def main():
    O, C = download(list(STOCKS) + ["SPY"])
    spy = C.pop("SPY")
    O = O[C.columns]
    s0 = int(np.searchsorted(C.index, pd.Timestamp(START)))
    if s0 < 260 or C.index[s0] != pd.Timestamp(START):
        raise SystemExit(f"start date {START} not found with a year of history before it")
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    last = C.index[-1].strftime("%Y-%m-%d")
    if old.get("last") and last < old["last"]:
        raise SystemExit(f"latest close {last} is older than the saved {old['last']}; file left unchanged")
    if C.iloc[-1].isna().sum() > 5:
        raise SystemExit("more than 5 stocks missing today's close; file left unchanged")

    Wb = weights("ew", C, spy, s0)
    eq_b, rb = paper(Wb, O, C, s0)
    rules = {}
    for k, desc in RULES.items():
        W = weights(k, C, spy, s0)
        eq, r = paper(W, O, C, s0)
        tr, pos = trades(W, O, C, s0)
        n = len(r)
        stats = {"days": n}
        if n >= 5:
            beta = float(np.cov(r, rb)[0, 1] / np.var(rb, ddof=1)) if np.var(rb) > 0 else 0.0
            e = r - beta * rb
            stats.update(beta=round(beta, 2), alpha=round(float(e.mean() * 252), 4),
                         t=round(float(e.mean() / e.std(ddof=1) * np.sqrt(n)), 2) if e.std() > 0 else 0.0)
        chg = W[-1] - W[-2]
        orders = [{"side": "BUY" if d > 0 else "SELL", "sym": C.columns[j], "w": round(abs(float(d)), 3)}
                  for j, d in enumerate(chg) if abs(d) > 1e-9]
        rules[k] = {"desc": desc, "equity": eq, "trades": tr, "positions": pos, "orders": orders, "stats": stats,
                    "cash": round(1 - float(W[-1].sum()), 3)}

    s200 = C.rolling(200).mean().iloc[-1]
    table = []
    for j, t in enumerate(C.columns):
        table.append({"sym": t, "name": STOCKS[t], "close": round(C[t].iat[-1], 2),
                      "d1": round(C[t].iat[-1] / C[t].iat[-2] - 1, 4),
                      "up200": bool(C[t].iat[-1] > s200[t]),
                      "rsi2": round(float(rsi2(C[[t]]).iat[-1, 0]), 1),
                      "mom": round(C[t].iat[-22] / C[t].iat[-253] - 1, 4),
                      "r5": round(C[t].iat[-1] / C[t].iat[-6] - 1, 4)})
    data = {
        "updated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "source": "Yahoo Finance via yfinance, adjusted for dividends and splits",
        "start": START, "last": last, "cost": COST, "capital": CAPITAL,
        "spy": {"close": round(spy.iat[-1], 2), "sma200": round(spy.tail(200).mean(), 2)},
        "bench": {"equity": eq_b},
        "rules": rules, "stocks": table,
    }
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print("wrote", OUT, last, {k: (len(v["equity"]), len(v["positions"]), len(v["orders"])) for k, v in rules.items()})


if __name__ == "__main__":
    main()
