"""Build data/putwrite.json for the Put-Write Desk page.

- Daily S&P 500 index, VIX and 13-week T-bill yield since 1990 (for the page's back-test).
- SPY's latest price and 200-day average.
- SPY put chains for every expiry 14 to 70 days out, strikes 70% to 102% of the price
  (bid, ask, last, implied volatility, open interest, volume).
- Monthly CBOE S&P 500 PutWrite index (PUT), to check the modelled test against real option prices.
All from Yahoo Finance via yfinance.
"""
import json
import math
import time
import datetime as dt
from pathlib import Path

import yfinance as yf

OUT = Path(__file__).resolve().parent.parent / "data" / "putwrite.json"


def retry(fn, tries=4):
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # network hiccups
            if i == tries - 1:
                raise
            print("retry:", e)
            time.sleep(5 * (i + 1))


def num(x, d=2):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else round(x, d)


def patch_last(series, ticker):
    """Yahoo sometimes leaves the latest daily close blank (e.g. US half-days). Fill it from the quote."""
    import requests
    import pandas as pd
    try:
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=5d&interval=1d",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()["chart"]["result"][0]
        meta = r["meta"]
        px = float(meta["regularMarketPrice"])
        day = pd.Timestamp(dt.datetime.utcfromtimestamp(meta["regularMarketTime"]).date())
    except Exception as e:  # keep the series as it is
        print("quote check failed for", ticker, e)
        return series
    idx = series.index
    if getattr(idx, "tz", None) is not None:
        day = day.tz_localize(idx.tz)
    if len(series) and day.normalize() > idx[-1].normalize():
        series = series.copy()
        series.loc[day] = px
        print(f"{ticker}: added {day.date()} close {px} from the quote")
    return series


def main():
    def get_hist():
        h = yf.download(["^GSPC", "^VIX", "^IRX"], start="1990-01-01", interval="1d",
                        auto_adjust=False, progress=False)["Close"].dropna()
        if len(h) < 5000:
            raise RuntimeError(f"history too short ({len(h)} rows)")
        return h
    hist = retry(get_hist)
    spy_t = yf.Ticker("SPY")
    spy = patch_last(retry(lambda: spy_t.history(period="2y", auto_adjust=False))["Close"].dropna(), "SPY")
    price = float(spy.iloc[-1])
    sma200 = float(spy.iloc[-200:].mean())
    today = dt.date.today()
    chains = []
    for e in retry(lambda: spy_t.options):
        dte = (dt.date.fromisoformat(e) - today).days
        if dte < 14 or dte > 70:
            continue
        puts = retry(lambda: spy_t.option_chain(e).puts)
        rows = []
        for _, r in puts.iterrows():
            k = float(r["strike"])
            if k < price * 0.70 or k > price * 1.02:
                continue
            rows.append([k, num(r["bid"]), num(r["ask"]), num(r["lastPrice"]), num(r["impliedVolatility"], 4),
                         int(r["openInterest"]) if num(r["openInterest"], 0) is not None else 0,
                         int(r["volume"]) if num(r["volume"], 0) is not None else 0])
        if rows:
            chains.append({"exp": e, "dte": dte, "puts": rows})
        time.sleep(0.5)
    # CBOE S&P 500 PutWrite index (real option prices): monthly closes, used to check the page's modelled test
    put_idx = []
    try:
        pi = retry(lambda: yf.download("^PUT", start="1996-01-01", interval="1mo", auto_adjust=False, progress=False)["Close"])
        pi = pi.squeeze().dropna() if hasattr(pi, "squeeze") else pi.dropna()
        put_idx = [[d.strftime("%Y-%m"), round(float(v), 2)] for d, v in pi.items()]
    except Exception as e:
        print("PUT index unavailable:", e)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if not chains:
        # no usable option quotes: keep the last file (the page shows its age and warns when it is stale)
        raise SystemExit("no SPY put chains fetched; file left unchanged")
    if not put_idx:
        put_idx = old.get("put_index", [])
    data = {
        "updated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "source": "Yahoo Finance via yfinance (S&P 500 index, VIX, 13-week T-bill, SPY options)",
        "spy": {"price": round(price, 2), "date": spy.index[-1].strftime("%Y-%m-%d"), "sma200": round(sma200, 2),
                "closes": [round(float(x), 2) for x in spy.iloc[-260:]]},
        "vix": {"last": round(float(hist["^VIX"].iloc[-1]), 2), "date": hist.index[-1].strftime("%Y-%m-%d")},
        "chain_cols": ["strike", "bid", "ask", "last", "iv", "oi", "vol"],
        "chains": chains,
        "put_index": put_idx,
        "hist": {
            "d": [x.strftime("%Y-%m-%d") for x in hist.index],
            "spx": [round(float(x), 2) for x in hist["^GSPC"]],
            "vix": [round(float(x), 2) for x in hist["^VIX"]],
            "irx": [round(float(x), 3) for x in hist["^IRX"]],
        },
    }
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print("wrote", OUT, len(data["hist"]["d"]), "days,", len(chains), "expiries")


if __name__ == "__main__":
    main()
