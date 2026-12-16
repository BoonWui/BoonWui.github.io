"""The original diversified trend rule applied to the top-100 US stocks, for the locked Method Search page.

Rule (identical to the 18-market diversified trend, only the holdings change):
  Hold a stock while its close is above the close 126 trading days (about 6 months) earlier, else hold none (Out).
  Weight = 15% / the stock's 63-day volatility / sqrt(number of stocks with a year of prices), no cap.
As tested this adds up to several times capital (leverage). The page also offers the same weights scaled to the
risk of simply holding all the stocks, and a no-leverage version.

Each stock also shows its 3- and 12-month moves, trend strength, agreement and how long the trend has lasted.
The record (2005-2023 and 2024 onward, after costs) compares: the rule as tested, the rule scaled to the risk of
holding all, the rule without leverage, and holding all equally. Survivorship-biased: today's top 100 are past winners.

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
L, VOLN, TGT, COST = 126, 63, 0.15, 2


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
    if len(r) < 100: return None
    eq = (1 + r).cumprod(); yrs = len(r) / 252
    return dict(ann=round(float(eq.iloc[-1] ** (1 / yrs) - 1), 4), sharpe=round(float(r.mean() / r.std() * math.sqrt(252)), 2),
                mdd=round(float((eq / eq.cummax() - 1).min()), 4))


def build():
    import yfinance as yf
    U = json.load(open(ROOT / "data" / "us_connections.json", encoding="utf-8"))["stocks"]
    yt = {s["s"]: s["s"].replace(".", "-") for s in U}
    px = None
    for attempt in range(3):
        try:   # threads hit a yfinance cache lock and dropped tickers
            px = yf.download(list(yt.values()), start="2003-01-01", auto_adjust=True, progress=False, threads=False)["Close"]
            if px is not None and px.shape[1] >= 80: break
        except Exception as e:
            print("download failed:", e)
        time.sleep(20)
    if px is None or px.empty:
        raise SystemExit("no prices")
    px = px.dropna(how="all")
    R = px.pct_change()
    live = px.notna() & px.shift(252).notna()
    n = live.sum(axis=1).replace(0, np.nan)
    vol = R.rolling(VOLN).std() * math.sqrt(252)
    sig = (px / px.shift(L) - 1 > 0).astype(float)

    def run(W):
        W = W.where(live, 0).fillna(0)
        return (W.shift(1) * R.fillna(0)).sum(axis=1) - (W.diff().abs().shift(1) * COST / 1e4).sum(axis=1), W
    r_test, Wt = run((sig * TGT / vol).div(np.sqrt(n), axis=0).clip(0, 1))
    r_hold, _ = run(live.astype(float).div(n, axis=0))
    g = Wt.sum(axis=1)
    r_nolev, _ = run(Wt.div(g.where(g > 1, 1), axis=0))
    # scale that brings the rule to the risk of holding all, measured on 2005-2023 only (no look at the unseen years)
    k = float(r_hold["2005":"2023"].std() / r_test["2005":"2023"].std())
    r_same = r_test * k
    rec = {lab: dict(dev=stats(rr["2005":"2023"]), hold=stats(rr["2024":]))
           for lab, rr in (("tested", r_test), ("same", r_same), ("nolev", r_nolev), ("holdall", r_hold))}
    nlive = int(live.iloc[-1].sum())
    rows = []
    for s in sorted(U, key=lambda x: x["rank"]):
        p = px.get(yt[s["s"]])
        if p is None: continue
        p = p.dropna()
        if len(p) < L + VOLN + 5: continue
        r = lambda m: float(p.iloc[-1] / p.iloc[-1 - m] - 1)
        v = float(np.log(p).diff().iloc[-VOLN:].std() * math.sqrt(252))
        r126 = r(L)
        z = math.log(1 + r126) / (v * math.sqrt(L / 252))
        sg = np.sign(p / p.shift(L) - 1).dropna(); cur = sg.iloc[-1]; days = 0
        for x in sg.iloc[::-1]:
            if x != cur: break
            days += 1
        trs = [np.sign(r(63)), np.sign(r126), np.sign(r(252)) if len(p) > 253 else 0]
        rows.append(dict(s=s["s"], n=s["n"], sec=s.get("sec", ""), rank=s["rank"], px=round(float(p.iloc[-1]), 2), d=str(p.index[-1].date()),
                         r3=round(r(63), 4), r6=round(r126, 4), r12=round(r(252), 4) if len(p) > 253 else None,
                         vol=round(v, 3), z=round(z, 2), sig="Hold" if r126 > 0 else "Out",
                         w=round(TGT / v / math.sqrt(nlive), 4), agree=int(sum(1 for t in trs if t == np.sign(r126))), days=days))
    cnt = {k2: sum(1 for x in rows if x["sig"] == k2) for k2 in ("Hold", "Out")}
    return dict(updated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), asof=max(x["d"] for x in rows), counts=cnt, rows=rows,
                record=rec, k_same=round(k, 4), nlive=nlive, gross=round(float(g["2024":].mean()), 2), target=TGT)


if __name__ == "__main__":
    data = build()
    print(f"{len(data['rows'])} stocks, as of {data['asof']}: {data['counts']}; same-risk scale {data['k_same']}; avg positions since 2024 {data['gross']:.0%}")
    for k, v in data["record"].items(): print(" ", k, v)
    pw = os.environ.get("METHOD_SEARCH_PASSWORD", "")
    if not pw:
        print("METHOD_SEARCH_PASSWORD not set: encrypted trend file not written (nothing unencrypted is published)")
        sys.exit(0)
    OUT.write_text(json.dumps(encrypt(json.dumps(data, separators=(",", ":")).encode(), pw), separators=(",", ":")))
    print("wrote", OUT.relative_to(ROOT))
