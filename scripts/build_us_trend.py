"""Trend signals for the top-100 US stocks, for the locked Method Search page.

The same rule as the diversified trend-following portfolio: compare today's close with the close
126 trading days (about 6 months) ago. Up -> Hold (long), down -> Short. A move smaller than a quarter
of the stock's own 6-month volatility counts as Weak (no clear trend). Each stock also gets a risk-based
size (30% / its 3-month volatility, so a calm stock gets a bigger position than a wild one), the 3- and
12-month trends for agreement, and how long the current signal has lasted.
It also scores the rule on these same 100 stocks over the last two years (survivorship-biased: today's
top 100 are past winners).

Written only encrypted (AES-256-GCM, PBKDF2-SHA256 key from METHOD_SEARCH_PASSWORD) to
data/method_trend.enc.json. Without the password nothing is written.
"""
import base64, json, math, os, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "method_trend.enc.json"
KDF_ITER = 310000
L, VOLN, WEAK = 126, 63, 0.25


def encrypt(plain: bytes, password: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=KDF_ITER).derive(password.encode("utf-8"))
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": KDF_ITER, "salt": b(salt), "iv": b(iv), "ct": b(AESGCM(key).encrypt(iv, plain, None))}


def stats(r):
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    return dict(ann=round(float(eq.iloc[-1] ** (1 / yrs) - 1), 4), sharpe=round(float(r.mean() / r.std() * math.sqrt(252)), 2),
                mdd=round(float((eq / eq.cummax() - 1).min()), 4))


def build():
    import yfinance as yf
    U = json.load(open(ROOT / "data" / "us_connections.json", encoding="utf-8"))["stocks"]
    yt = {s["s"]: s["s"].replace(".", "-") for s in U}
    px = None
    for attempt in range(3):
        try:
            px = yf.download(list(yt.values()), period="3y", auto_adjust=True, progress=False, threads=False)  # threads hit a yfinance cache lock and dropped tickers["Close"]
            if px is not None and px.shape[1] >= 80: break
        except Exception as e:
            print("download failed:", e)
        time.sleep(20)
    if px is None or px.empty:
        raise SystemExit("no prices")
    px = px.dropna(how="all")
    rows = []
    for s in sorted(U, key=lambda x: x["rank"]):
        p = px.get(yt[s["s"]])
        if p is None: continue
        p = p.dropna()
        if len(p) < L + VOLN + 5: continue
        lr = np.log(p)
        r = lambda n: float(p.iloc[-1] / p.iloc[-1 - n] - 1)
        vol = float(lr.diff().iloc[-VOLN:].std() * math.sqrt(252))
        r126 = r(L)
        z = math.log(1 + r126) / (vol * math.sqrt(L / 252))
        sig = "Weak" if abs(z) < WEAK else ("Hold" if r126 > 0 else "Short")
        # how long the 6-month sign has stayed the same
        sgn = np.sign(p / p.shift(L) - 1).dropna()
        cur = sgn.iloc[-1]; days = 0
        for v in sgn.iloc[::-1]:
            if v != cur: break
            days += 1
        trs = [np.sign(r(63)), np.sign(r126), np.sign(r(252)) if len(p) > 253 else 0]
        rows.append(dict(s=s["s"], n=s["n"], sec=s.get("sec", ""), rank=s["rank"], px=round(float(p.iloc[-1]), 2), d=str(p.index[-1].date()),
                         r3=round(r(63), 4), r6=round(r126, 4), r12=round(r(252), 4) if len(p) > 253 else None,
                         vol=round(vol, 3), z=round(z, 2), sig=sig, size=round(min(2.0, max(0.25, 0.30 / vol)), 2),
                         agree=int(sum(1 for t in trs if t == np.sign(r126))), days=days))
    # record of the rule on these stocks, last ~2 years (signals need 126 + 63 days of history first).
    # Every version is fully invested with no leverage, so the three are directly comparable:
    #   long-only: the Hold stocks, weighted by 1/volatility, summing to 100% (cash if there are none)
    #   long-short: 100% long the Holds and 100% short the Shorts, each side weighted by 1/volatility
    #   hold all: all stocks, equal weight
    R = px.pct_change()
    vol = R.rolling(VOLN).std() * math.sqrt(252)
    zz = np.log(px / px.shift(L)) / (vol * math.sqrt(L / 252))
    iv = 1 / vol
    hold, short = (zz >= WEAK).astype(float) * iv, (zz <= -WEAK).astype(float) * iv
    wl = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    ws = short.div(short.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    cost = 2 / 1e4
    def run(W):
        return (W.shift(1) * R.fillna(0)).sum(axis=1) - (W.diff().abs().shift(1) * cost).sum(axis=1)
    start = px.index[L + VOLN + 5]
    lo, ls = run(wl)[start:], run(wl - ws)[start:]
    ew = R.mean(axis=1)[start:]
    rec = dict(start=str(start.date()), end=str(px.index[-1].date()), ls=stats(ls), lo=stats(lo), ew=stats(ew))
    n = {k: sum(1 for x in rows if x["sig"] == k) for k in ("Hold", "Short", "Weak")}
    return dict(updated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), asof=max(x["d"] for x in rows), counts=n, rows=rows, record=rec)


if __name__ == "__main__":
    data = build()
    print(f"{len(data['rows'])} stocks, as of {data['asof']}: {data['counts']}")
    r = data["record"]; print("record", r["start"], "->", r["end"], "L/S", r["ls"], "long-only", r["lo"], "hold all", r["ew"])
    if "--print" in sys.argv:
        for x in data["rows"][:15]: print(f"  {x['s']:6s} {x['sig']:5s} 6m {x['r6']:+.1%} z {x['z']:+.2f} size {x['size']} agree {x['agree']}/3 for {x['days']}d")
    pw = os.environ.get("METHOD_SEARCH_PASSWORD", "")
    if not pw:
        print("METHOD_SEARCH_PASSWORD not set: encrypted trend file not written (nothing unencrypted is published)")
        sys.exit(0)
    OUT.write_text(json.dumps(encrypt(json.dumps(data, separators=(",", ":")).encode(), pw), separators=(",", ":")))
    print("wrote", OUT.relative_to(ROOT))
