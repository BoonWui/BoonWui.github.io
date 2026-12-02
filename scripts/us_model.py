"""US market model for the US Market Connections page: data/us_model.json.

Chance that the S&P 500 is higher in 4 weeks, from weekly market data since 2005 (Yahoo Finance): the index's own
trend, VIX, the 10-year yield and the yield curve, the dollar, credit (high-yield bonds), oil and breadth
(equal-weight against cap-weight S&P 500). An L2-regularised logistic regression, re-fitted every 4 weeks on data
that was complete at the time and tested walk-forward from 2012, so the track record is out of sample.
Run: python scripts/us_model.py   (needs yfinance, pandas, numpy)
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "us_model.json"
SYMS = ["^GSPC", "^VIX", "^TNX", "^IRX", "DX-Y.NYB", "HYG", "CL=F", "RSP", "SPY"]
LAM, H, START_TEST = 3.0, 4, "2012-01-01"
LABELS = {"spx4": "S&P 500, last 4 weeks", "spx12": "S&P 500, last 12 weeks", "trend": "S&P 500 vs its 40-week average", "vix": "VIX level (vs its year)",
          "vix4": "VIX, 4-week change", "tnx4": "10-year yield, 4-week change", "curve": "Yield curve (10y minus 3m)", "dxy4": "US dollar, last 4 weeks",
          "hyg4": "Credit (high-yield bonds), last 4 weeks", "oil4": "Oil, last 4 weeks", "breadth": "Breadth: equal-weight vs S&P 500, 12 weeks"}


def features(w):
    f = pd.DataFrame(index=w.index)
    s = w["^GSPC"]
    f["spx4"] = s.pct_change(4)
    f["spx12"] = s.pct_change(12)
    f["trend"] = s / s.rolling(40).mean() - 1
    v = w["^VIX"]
    f["vix"] = (v - v.rolling(52).mean()) / v.rolling(52).std()
    f["vix4"] = v.diff(4)
    f["tnx4"] = w["^TNX"].diff(4)
    f["curve"] = w["^TNX"] - w["^IRX"]
    f["dxy4"] = w["DX-Y.NYB"].pct_change(4)
    f["hyg4"] = w["HYG"].pct_change(4)
    f["oil4"] = w["CL=F"].pct_change(4)
    f["breadth"] = (w["RSP"] / w["SPY"]).pct_change(12)
    return f


def fit(X, y, lam=LAM, iters=400):
    """L2 logistic regression by Newton steps. X already standardised; returns (b0, b)."""
    n, k = X.shape
    Z = np.hstack([np.ones((n, 1)), X])
    b = np.zeros(k + 1)
    R = np.eye(k + 1) * lam
    R[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Z @ b))
        g = Z.T @ (p - y) + R @ b
        Hm = Z.T @ (Z * (p * (1 - p))[:, None]) + R
        step = np.linalg.solve(Hm, g)
        b -= step
        if np.abs(step).max() < 1e-7:
            break
    return b[0], b[1:]


def main():
    raw = yf.download(SYMS, period="max", interval="1d", auto_adjust=True, progress=False, threads=False)["Close"]
    raw = raw[raw["^GSPC"].notna()].ffill()
    w = raw.resample("W-FRI").last()
    w = w[w.index >= "2004-01-01"]
    F = features(w)
    fwd = w["^GSPC"].shift(-H) / w["^GSPC"] - 1
    cols = list(LABELS)
    data = F.join(fwd.rename("fwd")).dropna(subset=cols)
    hist = data.dropna(subset=["fwd"])
    preds = []
    dates = hist.index[hist.index >= START_TEST]
    model = None
    for i, t in enumerate(dates):
        if model is None or i % 4 == 0:
            train = hist[hist.index <= t - pd.Timedelta(weeks=H)]        # only outcomes already known at t
            mu, sd = train[cols].mean(), train[cols].std()
            b0, b = fit(((train[cols] - mu) / sd).values, (train["fwd"] > 0).astype(float).values)
            model = (mu, sd, b0, b)
        mu, sd, b0, b = model
        x = ((hist.loc[t, cols] - mu) / sd).values
        p = 1 / (1 + np.exp(-(b0 + x @ b)))
        preds.append([t.strftime("%Y-%m-%d"), round(float(p), 4), round(float(hist.loc[t, "fwd"]), 4)])
    P = np.array([p for _, p, _ in preds]); R = np.array([r for _, _, r in preds]); up = (R > 0).astype(float)
    base = up.mean()
    hit = float(((P > 0.5) == (R > 0)).mean())
    conf = (P >= 0.6) | (P <= 0.4)
    last_year = np.array([d >= (dates[-1] - pd.Timedelta(weeks=52)).strftime("%Y-%m-%d") for d, _, _ in preds])
    stats = {"n": len(P), "hit": round(hit, 3), "always_up": round(float(base), 3), "brier": round(float(((P - up) ** 2).mean()), 4),
             "brier_base": round(float(((base - up) ** 2).mean()), 4), "confident_n": int(conf.sum()),
             "confident_hit": round(float(((P[conf] > 0.5) == (R[conf] > 0)).mean()), 3) if conf.any() else None,
             "low_n": int((P <= 0.4).sum()), "low_avg": round(float(R[P <= 0.4].mean()), 4) if (P <= 0.4).any() else None,
             "high_n": int((P >= 0.6).sum()), "high_avg": round(float(R[P >= 0.6].mean()), 4) if (P >= 0.6).any() else None,
             "avg_all": round(float(R.mean()), 4),
             "last_year_hit": round(float(((P[last_year] > 0.5) == (R[last_year] > 0)).mean()), 3) if last_year.any() else None}
    # today: fit on everything known now, read the latest week
    mu, sd = hist[cols].mean(), hist[cols].std()
    b0, b = fit(((hist[cols] - mu) / sd).values, (hist["fwd"] > 0).astype(float).values)
    last = data.iloc[-1]
    z = ((last[cols] - mu) / sd).values
    p_now = float(1 / (1 + np.exp(-(b0 + z @ b))))
    feats = [{"id": c, "label": LABELS[c], "raw": round(float(last[c]), 5), "z": round(float(z[j]), 3), "coef": round(float(b[j]), 4), "contrib": round(float(z[j] * b[j]), 4)} for j, c in enumerate(cols)]
    res = {"built": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "asof": data.index[-1].strftime("%Y-%m-%d"), "p4": round(p_now, 4),
           "horizon_weeks": H, "lambda": LAM, "features": feats, "stats": stats, "preds": preds[-260:]}
    OUT.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print(f"p4 now {p_now:.3f}; walk-forward {stats}")


if __name__ == "__main__":
    main()
