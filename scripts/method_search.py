"""Method search with an untouched holdout.
Every method x setting is scored on the development period only (to 2023-12-31); the setting and the
winner are fixed there, then everything is re-scored on the holdout (2024-01-01 onward) that the search
never saw. ML models are walk-forward (expanding window, retrained every 126 days, 5-day purge).
Usage: python run.py <site_repo> <out_json>"""
import json, math, sys, time, warnings
import numpy as np, pandas as pd
from scipy.stats import norm
from sklearn.linear_model import Ridge, Lasso, LogisticRegression
from sklearn.experimental import enable_hist_gradient_boosting  # noqa: F401
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.neighbors import KNeighborsClassifier
from sklearn.naive_bayes import GaussianNB
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
REPO, OUT = sys.argv[1], sys.argv[2]
DEV_END = pd.Timestamp("2023-12-31")
H = 5            # ML forecast horizon, days
BURN = 500       # ML training-only days
RETRAIN = 126

# ---------------- data ----------------
yfc = pd.read_csv("yf_close.csv", index_col=0, parse_dates=True)
ASSETS = [  # id, name, series, cost (bps per unit turnover)
    ("spx", "S&P 500 index", None, 2), ("qqq", "Nasdaq-100 (QQQ)", "QQQ", 2), ("iwm", "US small caps (IWM)", "IWM", 3),
    ("efa", "Developed ex-US (EFA)", "EFA", 3), ("eem", "Emerging markets (EEM)", "EEM", 4), ("tlt", "US Treasuries 20y+ (TLT)", "TLT", 2),
    ("ief", "US Treasuries 7-10y (IEF)", "IEF", 2), ("gld", "Gold (GLD)", "GLD", 3), ("cl", "WTI crude futures", "CL=F", 4),
    ("zl", "CBOT soybean oil futures", "ZL=F", 5), ("zs", "CBOT soybeans futures", "ZS=F", 4), ("hg", "Copper futures", "HG=F", 4),
    ("eur", "EUR/USD", "EURUSD=X", 1), ("jpy", "USD/JPY", "JPY=X", 1), ("n225", "Nikkei 225", "^N225", 3), ("hsi", "Hang Seng", "^HSI", 3),
    ("btc", "Bitcoin", "BTC-USD", 10), ("fcpo", "FCPO (Bursa palm oil)", None, 6),
]


def series(aid, col):
    if aid == "spx":
        d = json.load(open(f"{REPO}/data/putwrite.json", encoding="utf-8"))["hist"]
        return pd.Series(d["spx"], index=pd.to_datetime(d["d"])).astype(float)
    if aid == "fcpo":
        b = json.load(open(f"{REPO}/data/bmd_fcpo.json", encoding="utf-8"))["bars"]
        s = pd.Series([x[4] for x in b], index=pd.to_datetime([x[0] for x in b])).astype(float)
        r = s.pct_change().fillna(0)
        r[r.abs() > 0.10] = 0.0          # contract switches / data gaps beyond Bursa's 10% limit
        return s.iloc[0] * (1 + r).cumprod()
    s = yfc[col].dropna()
    s = s[s > 0]
    r = s.pct_change()
    s = s[~(r.abs() > 0.5)]               # drop obvious bad prints (e.g. negative-oil day artefacts)
    return s


# ---------------- helpers ----------------
def stats(ret, pos=None):
    ret = ret.dropna()
    if len(ret) < 60 or ret.std() == 0:
        return dict(sharpe=0.0, cagr=0.0, mdd=0.0, vol=0.0, n=len(ret), turn=0.0, expo=0.0)
    eq = (1 + ret).cumprod()
    yrs = len(ret) / 252
    out = dict(sharpe=float(ret.mean() / ret.std() * math.sqrt(252)), cagr=float(eq.iloc[-1] ** (1 / yrs) - 1),
               mdd=float((eq / eq.cummax() - 1).min()), vol=float(ret.std() * math.sqrt(252)), n=len(ret),
               skew=float(ret.skew()), kurt=float(ret.kurt() + 3))
    if pos is not None:
        p = pos.reindex(ret.index).fillna(0)
        out["turn"] = float(p.diff().abs().sum() / yrs)
        out["expo"] = float(p.abs().mean())
    return out


def strat_ret(px, pos, cost_bps):
    r = px.pct_change().fillna(0)
    p = pos.shift(1).fillna(0)           # signal at close t, held over t+1
    tc = pos.diff().abs().fillna(0).shift(1).fillna(0) * cost_bps / 1e4
    return p * r - tc


def rsi(px, n):
    d = px.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def ls_lf(sig, mode):
    return sig if mode == "LS" else sig.clip(lower=0)


def voltarget(px, base, target=0.15):
    v = px.pct_change().rolling(63).std() * math.sqrt(252)
    return (base * (target / v)).clip(-2, 2).fillna(0)


# ---------------- rule methods ----------------
def rule_methods(px):
    out = []   # (family, name, params, position series)
    one = pd.Series(1.0, index=px.index)
    out.append(("Benchmark", "Buy and hold", "", one))
    out.append(("Risk", "Buy and hold, volatility-targeted", "15% target", voltarget(px, one)))
    for n in (20, 50, 100, 200):
        s = np.sign(px - px.rolling(n).mean()).fillna(0)
        for m in ("LS", "LF"):
            out.append(("Trend", "Price vs moving average", f"{n}-day, {m}", ls_lf(s, m)))
    for f, sl in ((10, 50), (20, 100), (50, 200)):
        s = np.sign(px.rolling(f).mean() - px.rolling(sl).mean()).fillna(0)
        for m in ("LS", "LF"):
            out.append(("Trend", "Moving-average crossover", f"{f}/{sl}, {m}", ls_lf(s, m)))
    for L in (21, 63, 126, 252):
        s = np.sign(px.pct_change(L)).fillna(0)
        for m in ("LS", "LF"):
            out.append(("Trend", "Time-series momentum", f"{L}-day, {m}", ls_lf(s, m)))
        out.append(("Trend", "Time-series momentum, vol-targeted", f"{L}-day, 15% target", voltarget(px, s)))
    for n in (20, 55, 100):
        hi, lo = px.rolling(n).max(), px.rolling(n).min()
        pos, st = [], 0.0
        for p_, h_, l_ in zip(px.values, hi.shift(1).values, lo.shift(1).values):
            if not np.isnan(h_):
                if p_ > h_: st = 1.0
                elif p_ < l_: st = -1.0
            pos.append(st)
        s = pd.Series(pos, index=px.index)
        for m in ("LS", "LF"):
            out.append(("Trend", "Donchian breakout", f"{n}-day, {m}", ls_lf(s, m)))
    macd = px.ewm(span=12).mean() - px.ewm(span=26).mean()
    s = np.sign(macd - macd.ewm(span=9).mean()).fillna(0)
    for m in ("LS", "LF"):
        out.append(("Trend", "MACD", f"12/26/9, {m}", ls_lf(s, m)))
    for n, lo_, hi_ in ((2, 10, 90), (14, 30, 70)):
        r = rsi(px, n)
        s = pd.Series(np.where(r < lo_, 1.0, np.where(r > hi_, -1.0, np.nan)), index=px.index).ffill().fillna(0)
        for m in ("LS", "LF"):
            out.append(("Mean reversion", "RSI reversal", f"RSI{n} {lo_}/{hi_}, {m}", ls_lf(s, m)))
    for n in (20, 50):
        z = (px - px.rolling(n).mean()) / px.rolling(n).std()
        s = pd.Series(np.where(z < -2, 1.0, np.where(z > 2, -1.0, np.where(z.abs() < 0.25, 0.0, np.nan))), index=px.index).ffill().fillna(0)
        for m in ("LS", "LF"):
            out.append(("Mean reversion", "Bollinger reversal", f"{n}-day 2σ, {m}", ls_lf(s, m)))
    for L in (1, 5):
        s = -np.sign(px.pct_change(L)).fillna(0)
        for m in ("LS", "LF"):
            out.append(("Mean reversion", "Short-term reversal", f"{L}-day, {m}", ls_lf(s, m)))
    # seasonality: month-of-year mean return, learned from data before each year (no look-ahead)
    mret = px.resample("M").last().pct_change()
    sig = pd.Series(0.0, index=px.index)
    for y in sorted(set(px.index.year)):
        hist = mret[mret.index.year < y].dropna()
        if len(hist) < 36: continue
        avg = hist.groupby(hist.index.month).mean()
        idx = px.index.year == y
        sig[idx] = np.sign(avg.reindex(px.index[idx].month).values)
    for m in ("LS", "LF"):
        out.append(("Seasonal", "Month-of-year seasonality", m, ls_lf(sig.fillna(0), m)))
    # day-of-week
    dret = px.pct_change()
    sig = pd.Series(0.0, index=px.index)
    for y in sorted(set(px.index.year)):
        hist = dret[dret.index.year < y].dropna()
        if len(hist) < 500: continue
        avg = hist.groupby(hist.index.dayofweek).mean()
        nxt = px.index[px.index.year == y]
        sig[nxt] = np.sign(avg.reindex(((nxt.dayofweek + 1) % 5)).values)
    for m in ("LS", "LF"):
        out.append(("Seasonal", "Day-of-week effect", m, ls_lf(sig.fillna(0), m)))
    return out


# ---------------- ML methods ----------------
def features(px):
    lr = np.log(px)
    f = pd.DataFrame(index=px.index)
    for L in (1, 5, 21, 63, 126, 252):
        f[f"r{L}"] = lr.diff(L)
    for n in (20, 50, 200):
        f[f"ma{n}"] = lr - np.log(px.rolling(n).mean())
    d1 = lr.diff()
    f["vol21"] = d1.rolling(21).std()
    f["volr"] = f["vol21"] / d1.rolling(126).std()
    f["rsi14"] = rsi(px, 14) / 100 - 0.5
    hi, lo = px.rolling(55).max(), px.rolling(55).min()
    f["don55"] = (px - lo) / (hi - lo) - 0.5
    mo = (px.index.month - 1 + (px.index.day - 1) / 31) / 12 * 2 * np.pi
    f["msin"], f["mcos"] = np.sin(mo), np.cos(mo)
    return f


ML = {
    "Ridge regression": lambda: ("reg", Ridge(alpha=100.0)),
    "Lasso regression": lambda: ("reg", Lasso(alpha=1e-4, max_iter=5000)),
    "Logistic regression": lambda: ("clf", LogisticRegression(C=0.1, max_iter=2000)),
    "Random forest": lambda: ("clf", RandomForestClassifier(n_estimators=150, max_depth=4, min_samples_leaf=50, n_jobs=-1, random_state=0)),
    "Gradient boosting": lambda: ("clf", HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=50, random_state=0)),
    "k-nearest neighbours": lambda: ("clf", KNeighborsClassifier(n_neighbors=100)),
    "Naive Bayes": lambda: ("clf", GaussianNB()),
    "Neural network (MLP)": lambda: ("clf", MLPClassifier(hidden_layer_sizes=(16,), alpha=1e-2, max_iter=400, early_stopping=True, random_state=0)),
}


def ml_methods(px):
    F = features(px)
    y = np.log(px).shift(-H) - np.log(px)
    ok = F.notna().all(axis=1)
    idx = np.where(ok.values)[0]
    preds = {k: pd.Series(np.nan, index=px.index) for k in ML}
    pre = int((px.index[idx] <= DEV_END).sum())
    burn = min(BURN, int(0.4 * pre))      # short histories (FCPO) keep at least 60% of pre-2024 days for scoring
    if pre < 400:
        return [], None
    start = idx[burn]
    Xall, yall = F.values, y.values
    for s0 in range(start, len(px), RETRAIN):
        tr = idx[(idx + H <= s0)]
        tr = tr[~np.isnan(yall[tr])]
        sc = StandardScaler().fit(Xall[tr])
        Xt = sc.transform(Xall[tr])
        te = idx[(idx >= s0) & (idx < s0 + RETRAIN)]
        if len(te) == 0: continue
        Xe = sc.transform(Xall[te])
        for k, mk in ML.items():
            kind, m = mk()
            if kind == "reg":
                m.fit(Xt, yall[tr]); p = m.predict(Xe)
            else:
                m.fit(Xt, (yall[tr] > 0).astype(int)); p = m.predict_proba(Xe)[:, 1] - 0.5
            preds[k].iloc[te] = p
    out = []
    sig_all = []
    for k, p in preds.items():
        s = np.sign(p).fillna(0)
        sig_all.append(s)
        for m in ("LS", "LF"):
            out.append(("Machine learning", k, m, ls_lf(s, m)))
    vote = np.sign(sum(sig_all)).fillna(0)
    for m in ("LS", "LF"):
        out.append(("Machine learning", "ML ensemble (majority vote)", m, ls_lf(vote, m)))
    return out, px.index[start]


# ---------------- deflated Sharpe ----------------
def deflated_sharpe(sr_best_ann, trial_srs_ann, n_obs, skew, kurt):
    sr = sr_best_ann / math.sqrt(252)
    tr = np.array(trial_srs_ann) / math.sqrt(252)
    N = len(tr)
    v = tr.var(ddof=1) if N > 1 else 0
    emc = 0.5772156649
    sr0 = math.sqrt(v) * ((1 - emc) * norm.ppf(1 - 1 / N) + emc * norm.ppf(1 - 1 / (N * math.e))) if N > 1 else 0
    den = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr * sr))
    return float(norm.cdf((sr - sr0) * math.sqrt(n_obs - 1) / den))


# ---------------- run ----------------
def weekly(eq):
    w = eq.resample("W-FRI").last().dropna()
    return [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in w.items()]


res = {"built": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "dev_end": "2023-12-31", "horizon": H, "assets": []}
for aid, name, col, cost in ASSETS:
    t0 = time.time()
    px = series(aid, col)
    px = px[px.index >= "1993-01-01"]
    mlm, ml_start = ml_methods(px)
    meths = rule_methods(px) + mlm
    # common scoring window: after the slowest look-back (252d) and the ML burn-in
    begin = ml_start if ml_start is not None else px.index[min(len(px) - 1, 300)]
    dev_mask = (px.index >= begin) & (px.index <= DEV_END)
    hold_mask = px.index > DEV_END
    if dev_mask.sum() < 250 or hold_mask.sum() < 250:
        print("skip", aid); continue
    rows = []
    for fam, mname, prm, pos in meths:
        r = strat_ret(px, pos.reindex(px.index).fillna(0), cost)
        rows.append(dict(family=fam, method=mname, params=prm, dev=stats(r[dev_mask], pos), hold=stats(r[hold_mask], pos), _r=r))
    # best setting per method, chosen on dev only
    best = {}
    for row in rows:
        k = row["method"]
        if k not in best or row["dev"]["sharpe"] > best[k]["dev"]["sharpe"]:
            best[k] = row
    trial_srs = [r_["dev"]["sharpe"] for r_ in rows]
    cand = [b for b in best.values() if b["method"] != "Buy and hold"]
    winner = max(cand, key=lambda b: b["dev"]["sharpe"])
    bh = best["Buy and hold"]
    dsr = deflated_sharpe(winner["dev"]["sharpe"], trial_srs, winner["dev"]["n"], winner["dev"].get("skew", 0), winner["dev"].get("kurt", 3))
    full = (px.index >= begin)
    eqw = (1 + winner["_r"][full]).cumprod(); eqb = (1 + bh["_r"][full]).cumprod()
    hold_rank = sorted(best.values(), key=lambda b: -b["hold"]["sharpe"])
    asset = dict(id=aid, name=name, cost_bps=cost, start=str(begin.date()), end=str(px.index[-1].date()),
                 n_trials=len(rows), n_methods=len(best), dsr=dsr,
                 winner=winner["method"], winner_params=winner["params"],
                 methods=[dict(family=b["family"], method=b["method"], params=b["params"],
                               dev={k: round(v, 4) for k, v in b["dev"].items() if k in ("sharpe", "cagr", "mdd", "turn", "expo")},
                               hold={k: round(v, 4) for k, v in b["hold"].items() if k in ("sharpe", "cagr", "mdd", "turn", "expo")},
                               hold_rank=1 + hold_rank.index(b))
                          for b in sorted(best.values(), key=lambda b: -b["dev"]["sharpe"])],
                 curve=dict(winner=weekly(eqw), bh=weekly(eqb)))
    res["assets"].append(asset)
    print(f"{aid:5s} {time.time()-t0:5.1f}s trials={len(rows)} winner={winner['method']} [{winner['params']}] "
          f"dev {winner['dev']['sharpe']:.2f} hold {winner['hold']['sharpe']:.2f} | B&H dev {bh['dev']['sharpe']:.2f} hold {bh['hold']['sharpe']:.2f} | DSR {dsr:.2f}", flush=True)

# ---------------- across assets ----------------
fam = {}
for a in res["assets"]:
    bhh = next(m for m in a["methods"] if m["method"] == "Buy and hold")["hold"]["sharpe"]
    bhd = next(m for m in a["methods"] if m["method"] == "Buy and hold")["dev"]["sharpe"]
    for m in a["methods"]:
        e = fam.setdefault(m["method"], dict(family=m["family"], dev_ex=[], hold_ex=[], hold_sr=[], beats_dev=0, beats_hold=0, both=0, n=0, ranks=[]))
        e["dev_ex"].append(m["dev"]["sharpe"] - bhd); e["hold_ex"].append(m["hold"]["sharpe"] - bhh); e["hold_sr"].append(m["hold"]["sharpe"])
        e["n"] += 1; e["ranks"].append(m["hold_rank"] / a["n_methods"])
        bd, bhold = m["dev"]["sharpe"] > bhd, m["hold"]["sharpe"] > bhh
        e["beats_dev"] += bd; e["beats_hold"] += bhold; e["both"] += bd and bhold
summ = []
for k, e in fam.items():
    summ.append(dict(method=k, family=e["family"], n=e["n"], dev_ex=float(np.median(e["dev_ex"])), hold_ex=float(np.median(e["hold_ex"])),
                     hold_sr=float(np.median(e["hold_sr"])), beats_dev=e["beats_dev"], beats_hold=e["beats_hold"], both=e["both"],
                     rank=float(np.mean(e["ranks"]))))
summ.sort(key=lambda s: s["rank"])
res["summary"] = summ
w = [a for a in res["assets"]]
res["winners_beat_bh_hold"] = sum(1 for a in w if next(m for m in a["methods"] if m["method"] == a["winner"])["hold"]["sharpe"] > next(m for m in a["methods"] if m["method"] == "Buy and hold")["hold"]["sharpe"])
res["n_assets"] = len(w)
json.dump(res, open(OUT, "w", encoding="utf-8"), separators=(",", ":"))
print("\nACROSS ASSETS (sorted by mean holdout rank):")
for s in summ:
    print(f"  {s['method']:38s} rank {s['rank']:.2f}  med hold SR {s['hold_sr']:+.2f}  med ex-B&H dev {s['dev_ex']:+.2f} hold {s['hold_ex']:+.2f}  beat B&H dev {s['beats_dev']}/{s['n']} hold {s['beats_hold']}/{s['n']} both {s['both']}")
print("dev winners beating B&H in holdout:", res["winners_beat_bh_hold"], "/", res["n_assets"])
