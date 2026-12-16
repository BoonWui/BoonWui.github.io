"""Diversified trend-following across 18 markets, for the locked Method Search page.

Rule (the Method Search portfolio winner, with the per-market cap that tested best on unseen data):
  hold a market while its close is above the close 126 trading days (about 6 months) earlier, else hold none;
  weight = 15% / the market's 63-day volatility / sqrt(number of markets), no cap (the rule as tested;
  a 25%-capped version is kept as a comparison line).
Weights are a share of capital; the total can exceed 100%, which means leverage (futures or margin).

Also records, after costs, the rule as tested (no cap), the capped rule and holding all markets equally,
for 2005-2023 (when the rule was chosen) and 2024 onward (unseen).
Written only encrypted (AES-256-GCM, PBKDF2-SHA256 key from METHOD_SEARCH_PASSWORD) to data/method_trend18.enc.json.
"""
import base64, json, math, os, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "method_trend18.enc.json"
KDF_ITER = 310000
L, VOLN, TGT, CAP = 126, 63, 0.15, 0.25   # CAP only for the comparison line; the page uses no cap (user choice)

MARKETS = [  # id, name, Yahoo ticker, asset class, cost (bps per unit traded), how to hold it
    ("spx", "S&P 500", "^GSPC", "US stocks", 2, "SPY or VOO (ETF)"),
    ("qqq", "Nasdaq-100", "QQQ", "US stocks", 2, "QQQ (ETF)"),
    ("iwm", "US small caps", "IWM", "US stocks", 3, "IWM (ETF)"),
    ("efa", "Developed ex-US stocks", "EFA", "World stocks", 3, "EFA (ETF)"),
    ("eem", "Emerging-market stocks", "EEM", "World stocks", 4, "EEM (ETF)"),
    ("n225", "Nikkei 225", "^N225", "World stocks", 3, "EWJ (ETF) or Nikkei futures"),
    ("hsi", "Hang Seng", "^HSI", "World stocks", 3, "2800.HK or EWH (ETF)"),
    ("tlt", "US Treasuries 20y+", "TLT", "Bonds", 2, "TLT (ETF)"),
    ("ief", "US Treasuries 7-10y", "IEF", "Bonds", 2, "IEF (ETF)"),
    ("gld", "Gold", "GLD", "Commodities", 3, "GLD or IAU (ETF)"),
    ("cl", "WTI crude oil", "CL=F", "Commodities", 4, "CL futures or USO (ETF)"),
    ("zl", "Soybean oil", "ZL=F", "Commodities", 5, "ZL futures (CBOT)"),
    ("zs", "Soybeans", "ZS=F", "Commodities", 4, "ZS futures or SOYB (ETF)"),
    ("hg", "Copper", "HG=F", "Commodities", 4, "HG futures or CPER (ETF)"),
    ("fcpo", "FCPO palm oil", None, "Commodities", 6, "FCPO futures (Bursa)"),
    ("eur", "EUR/USD", "EURUSD=X", "Currencies", 1, "6E futures or FXE (ETF)"),
    ("jpy", "USD/JPY", "JPY=X", "Currencies", 1, "short 6J futures or short FXY"),
    ("btc", "Bitcoin", "BTC-USD", "Crypto", 10, "IBIT (ETF) or spot"),
]


def encrypt(plain: bytes, password: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=KDF_ITER).derive(password.encode("utf-8"))
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": KDF_ITER, "salt": b(salt), "iv": b(iv), "ct": b(AESGCM(key).encrypt(iv, plain, None))}


def fcpo():
    b = json.load(open(ROOT / "data" / "bmd_fcpo.json", encoding="utf-8"))["bars"]
    s = pd.Series([x[4] for x in b], index=pd.to_datetime([x[0] for x in b])).astype(float)
    r = s.pct_change().fillna(0)
    r[r.abs() > 0.10] = 0.0                      # contract switches beyond Bursa's 10% daily limit
    return s.iloc[0] * (1 + r).cumprod(), s


def stats(r):
    r = r.dropna()
    if len(r) < 100: return None
    eq = (1 + r).cumprod(); yrs = len(r) / 261
    return dict(ann=round(float(eq.iloc[-1] ** (1 / yrs) - 1), 4), sharpe=round(float(r.mean() / r.std() * math.sqrt(261)), 2),
                mdd=round(float((eq / eq.cummax() - 1).min()), 4), vol=round(float(r.std() * math.sqrt(261)), 4))


def build():
    import yfinance as yf
    tick = [m[2] for m in MARKETS if m[2]]
    raw = None
    for attempt in range(3):
        try:
            raw = yf.download(tick, start="1993-01-01", auto_adjust=True, progress=False, threads=True)["Close"]
            if raw is not None and raw.shape[1] >= len(tick) - 2: break
        except Exception as e:
            print("download failed:", e)
        time.sleep(20)
    PX, LAST = {}, {}
    for mid, name, t, cls, cost, how in MARKETS:
        if mid == "fcpo":
            s, rawp = fcpo(); PX[mid] = s; LAST[mid] = (float(rawp.iloc[-1]), str(rawp.index[-1].date())); continue
        s = raw[t].dropna(); s = s[s > 0]; s = s[~(s.pct_change().abs() > 0.5)]
        PX[mid] = s; LAST[mid] = (float(s.iloc[-1]), str(s.index[-1].date()))
    days = pd.bdate_range(min(p.index[0] for p in PX.values()), max(p.index[-1] for p in PX.values()))
    P = pd.DataFrame({k: v[~v.index.duplicated()].reindex(days).ffill() for k, v in PX.items()})
    for k, v in PX.items(): P.loc[P.index < v.index[0], k] = np.nan
    R = P.pct_change()
    live = P.notna() & P.shift(252).notna()
    vol = R.rolling(VOLN).std() * math.sqrt(252)
    n = live.sum(axis=1).replace(0, np.nan)
    sig = (P / P.shift(L) - 1 > 0).astype(float)
    costs = pd.Series({m[0]: m[4] for m in MARKETS})

    def run(W):
        W = W.where(live, 0).fillna(0)
        return (W.shift(1) * R.fillna(0)).sum(axis=1) - (W.diff().abs().shift(1) * costs / 1e4).sum(axis=1), W
    base = (sig * TGT / vol).div(np.sqrt(n), axis=0)
    r_test, Wt = run(base.clip(0, 1))
    r_cap, Wc = run(base.clip(0, CAP))
    r_core, _ = run(live.astype(float).div(n, axis=0))
    rec = {}
    for lab, rr in (("tested", r_test), ("capped", r_cap), ("core", r_core)):
        rec[lab] = dict(dev=stats(rr["2005":"2023"]), hold=stats(rr["2024":]))
    gross = float(Wt["2024":].sum(axis=1).mean())
    # today's view
    rows = []
    t_ = P.index[-1]
    for mid, name, t, cls, cost, how in MARKETS:
        p = PX[mid]
        r6 = float(p.iloc[-1] / p.iloc[-1 - L] - 1); r3 = float(p.iloc[-1] / p.iloc[-1 - 63] - 1); r12 = float(p.iloc[-1] / p.iloc[-1 - 252] - 1)
        v = float(np.log(p).diff().iloc[-VOLN:].std() * math.sqrt(252))
        z = math.log(1 + r6) / (v * math.sqrt(L / 252))
        sgn = np.sign(p / p.shift(L) - 1).dropna(); cur = sgn.iloc[-1]; days_ = 0
        for x in sgn.iloc[::-1]:
            if x != cur: break
            days_ += 1
        rows.append(dict(id=mid, n=name, cls=cls, how=how, px=round(LAST[mid][0], 4), d=LAST[mid][1], r3=round(r3, 4), r6=round(r6, 4), r12=round(r12, 4),
                         vol=round(v, 4), z=round(z, 2), sig="Hold" if r6 > 0 else "Out", days=days_,
                         w_raw=round(TGT / v / math.sqrt(len(MARKETS)), 4)))
    return dict(updated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), asof=str(t_.date()), target=TGT, cap=1.0, n=len(MARKETS),
                rows=rows, record=rec, gross=round(gross, 2), cap_used=1.0)


if __name__ == "__main__":
    data = build()
    h = [r["n"] for r in data["rows"] if r["sig"] == "Hold"]
    print(f"as of {data['asof']}: hold {len(h)} -> {h}; avg gross since 2024 {data['gross']:.0%}")
    for k, v in data["record"].items(): print(" ", k, v)
    pw = os.environ.get("METHOD_SEARCH_PASSWORD", "")
    if not pw:
        print("METHOD_SEARCH_PASSWORD not set: encrypted file not written (nothing unencrypted is published)")
        sys.exit(0)
    OUT.write_text(json.dumps(encrypt(json.dumps(data, separators=(",", ":")).encode(), pw), separators=(",", ":")))
    print("wrote", OUT.relative_to(ROOT))
