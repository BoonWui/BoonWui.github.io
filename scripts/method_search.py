"""Method search with an untouched holdout.
Every method x setting is scored on the development period only (to 2023-12-31); the setting and the
winner are fixed there, then everything is re-scored on the holdout (2024-01-01 onward) that the search
never saw. ML models are walk-forward (expanding window, retrained every 126 days, 5-day purge).
Usage: python run.py <site_repo> <out_json>"""
import json, math, os, sys, time, warnings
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


# ---------------- ML methods (two input sets) ----------------
from sklearn.ensemble import ExtraTreesClassifier

yfh = pd.read_csv("yf_high.csv", index_col=0, parse_dates=True)
yfl = pd.read_csv("yf_low.csv", index_col=0, parse_dates=True)
MAC = pd.read_csv("yf_macro.csv", index_col=0, parse_dates=True)
MAC["CL"] = yfc["CL=F"]; MAC["GC"] = yfc["GC=F"]; MAC["ZL"] = yfc["ZL=F"]


def prior_on(dates, s):
    """value of series s at the last date strictly before each date (no same-day look-ahead across time zones)"""
    s = s.dropna()
    s = s[~s.index.duplicated()].sort_index()
    left = pd.DataFrame({"d": dates})
    right = pd.DataFrame({"d": s.index, "v": s.values})
    m = pd.merge_asof(left, right, on="d", allow_exact_matches=False)
    return pd.Series(m["v"].values, index=dates)


def hilo(aid, col, px):
    if aid == "fcpo":
        b = json.load(open(f"{REPO}/data/bmd_fcpo.json", encoding="utf-8"))["bars"]
        raw = pd.Series([x[4] for x in b], index=pd.to_datetime([x[0] for x in b])).astype(float)
        sc = (px / raw).reindex(px.index)
        hi = pd.Series([x[2] for x in b], index=raw.index).astype(float) * sc
        lo = pd.Series([x[3] for x in b], index=raw.index).astype(float) * sc
        return hi.reindex(px.index), lo.reindex(px.index)
    if col and (col.endswith('=X') or col == 'BTC-USD'):
        return px, px          # Yahoo's FX and crypto highs/lows cover a later window than the close: would leak the future
    if col and col in yfh:
        hi, lo = yfh[col].reindex(px.index), yfl[col].reindex(px.index)
        bad = hi.isna() | lo.isna() | (hi < px * 0.8) | (lo > px * 1.2) | (hi < lo)
        return hi.mask(bad, px), lo.mask(bad, px)
    return px, px


def features_basic(px):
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


def features_rich(px, aid, col):
    f = features_basic(px)
    hi, lo = hilo(aid, col, px)
    lr = np.log(px); d1 = lr.diff()
    macd = px.ewm(span=12).mean() - px.ewm(span=26).mean()
    f["macd_h"] = (macd - macd.ewm(span=9).mean()) / px
    f["macd"] = macd / px
    m20, s20 = px.rolling(20).mean(), px.rolling(20).std()
    f["bb_pb"] = (px - (m20 - 2 * s20)) / (4 * s20) - 0.5
    f["bb_w"] = 4 * s20 / m20
    pc = px.shift(1)
    tr = pd.concat([hi - lo, (hi - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    f["atr"] = atr / px
    up, dn = hi.diff(), -lo.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=px.index).ewm(alpha=1 / 14, adjust=False).mean()
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=px.index).ewm(alpha=1 / 14, adjust=False).mean()
    pdi, mdi = pdm / atr, mdm / atr
    dx = (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    f["adx"] = dx.ewm(alpha=1 / 14, adjust=False).mean()
    f["di"] = (pdi - mdi)
    hh, ll = hi.rolling(14).max(), lo.rolling(14).min()
    k = (px - ll) / (hh - ll).replace(0, np.nan) - 0.5
    f["stoch_k"], f["stoch_d"] = k, k.rolling(3).mean()
    tp = (hi + lo + px) / 3
    f["cci"] = (tp - tp.rolling(20).mean()) / (0.015 * tp.rolling(20).std()) / 100
    f["hi252"] = lr - np.log(px.rolling(252).max())
    f["lo252"] = lr - np.log(px.rolling(252).min())
    t = np.arange(63) - 31.0
    def r2s(w):
        y = w - w.mean(); b = (t * y).sum() / (t * t).sum(); ss = (y * y).sum()
        return np.sign(b) * ((b * b * (t * t).sum()) / ss if ss > 0 else 0)
    f["trend63"] = lr.rolling(63).apply(r2s, raw=True)
    f["skew63"] = d1.rolling(63).skew()
    f["ac63"] = d1.rolling(63).corr(d1.shift(1))
    f["volr10"] = d1.rolling(10).std() / d1.rolling(63).std()
    f["z21"] = lr.diff(21) / (d1.rolling(63).std() * math.sqrt(21))
    # cross-market inputs, previous day's value
    ix = px.index
    vix = prior_on(ix, MAC["^VIX"]); f["vix"] = np.log(vix); f["vix5"] = np.log(vix / prior_on(ix, MAC["^VIX"].shift(5)))
    f["tnx21"] = prior_on(ix, MAC["^TNX"].diff(21))
    f["dxy21"] = prior_on(ix, np.log(MAC["DX-Y.NYB"]).diff(21))
    f["oil21"] = prior_on(ix, np.log(MAC["CL"].where(MAC["CL"] > 0)).diff(21))
    f["gold21"] = prior_on(ix, np.log(MAC["GC"]).diff(21))
    f["spx5"] = prior_on(ix, np.log(MAC["^GSPC"]).diff(5))
    f["spx21"] = prior_on(ix, np.log(MAC["^GSPC"]).diff(21))
    if aid in ("fcpo", "zl", "zs"):
        f["zl21"] = prior_on(ix, np.log(MAC["ZL"]).diff(21))
        f["myr21"] = prior_on(ix, np.log(MAC["MYR=X"]).diff(21))
    return f.replace([np.inf, -np.inf], np.nan)


ML = {
    "Ridge regression": lambda: ("reg", Ridge(alpha=100.0)),
    "Lasso regression": lambda: ("reg", Lasso(alpha=1e-4, max_iter=5000)),
    "Logistic regression": lambda: ("clf", LogisticRegression(C=0.1, max_iter=2000)),
    "Random forest": lambda: ("clf", RandomForestClassifier(n_estimators=150, max_depth=4, min_samples_leaf=50, n_jobs=-1, random_state=0)),
    "Extra trees": lambda: ("clf", ExtraTreesClassifier(n_estimators=200, max_depth=5, min_samples_leaf=50, n_jobs=-1, random_state=0)),
    "Gradient boosting": lambda: ("clf", HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=50, random_state=0)),
    "k-nearest neighbours": lambda: ("clf", KNeighborsClassifier(n_neighbors=100)),
    "Naive Bayes": lambda: ("clf", GaussianNB()),
    "Neural network (small)": lambda: ("clf", MLPClassifier(hidden_layer_sizes=(16,), alpha=1e-2, max_iter=400, early_stopping=True, random_state=0)),
    "Neural network (deep)": lambda: ("clf", MLPClassifier(hidden_layer_sizes=(64, 32), alpha=1e-2, max_iter=400, early_stopping=True, random_state=0)),
}
SETS = (("basic", "15 inputs"), ("rich", "rich inputs"))


def ml_methods(px, aid, col):
    FS = {"basic": features_basic(px), "rich": features_rich(px, aid, col)}
    y = np.log(px).shift(-H) - np.log(px)
    ok = FS["basic"].notna().all(axis=1) & FS["rich"].notna().all(axis=1)
    idx = np.where(ok.values)[0]
    pre = int((px.index[idx] <= DEV_END).sum())
    burn = min(BURN, int(0.4 * pre))      # short histories (FCPO) keep at least 60% of pre-2024 days for scoring
    if pre < 400:
        return [], None, 0
    start = idx[burn]
    yall = y.values
    preds = {(s, k): pd.Series(np.nan, index=px.index) for s, _ in SETS for k in ML}
    for s0 in range(start, len(px), RETRAIN):
        tr = idx[(idx + H <= s0)]
        tr = tr[~np.isnan(yall[tr])]
        te = idx[(idx >= s0) & (idx < s0 + RETRAIN)]
        if len(te) == 0: continue
        for sname, _ in SETS:
            Xall = FS[sname].values
            sc = StandardScaler().fit(Xall[tr])
            Xt, Xe = sc.transform(Xall[tr]), sc.transform(Xall[te])
            for k, mk in ML.items():
                kind, m = mk()
                if kind == "reg":
                    m.fit(Xt, yall[tr]); p = m.predict(Xe)
                else:
                    m.fit(Xt, (yall[tr] > 0).astype(int)); p = m.predict_proba(Xe)[:, 1] - 0.5
                preds[(sname, k)].iloc[te] = p
    out = []
    for sname, slabel in SETS:
        fam = "Machine learning, " + slabel
        sigs, z = [], []
        for k in ML:
            p = preds[(sname, k)]
            s = np.sign(p).fillna(0); sigs.append(s)
            z.append(p / p.abs().rolling(252, min_periods=20).mean())   # scale-free score for soft voting
            for m in ("LS", "LF"):
                out.append((fam, f"{k} · {slabel}", m, ls_lf(s, m)))
        vote = np.sign(sum(sigs)).fillna(0)
        soft = np.sign(sum(z)).fillna(0)
        for m in ("LS", "LF"):
            out.append((fam, f"ML majority vote · {slabel}", m, ls_lf(vote, m)))
            out.append((fam, f"ML average score · {slabel}", m, ls_lf(soft, m)))
    return out, px.index[start], FS["rich"].shape[1]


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


PXS, COSTS = {}, {}
res = {"built": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "dev_end": "2023-12-31", "horizon": H, "assets": []}
ONLY = [x for x in os.environ.get('ONLY', '').split(',') if x]
for aid, name, col, cost in ASSETS:
    if ONLY and aid not in ONLY: continue
    t0 = time.time()
    px = series(aid, col)
    px = px[px.index >= "1993-01-01"]
    mlm, ml_start, nrich = ml_methods(px, aid, col)
    PXS[aid] = px; COSTS[aid] = cost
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
    asset = dict(id=aid, name=name, cost_bps=cost, n_rich=nrich, start=str(begin.date()), end=str(px.index[-1].date()),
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

# ---------------- portfolio methods across all markets ----------------
def port_run():
    days = pd.bdate_range(min(p.index[0] for p in PXS.values()), max(p.index[-1] for p in PXS.values()))
    P = pd.DataFrame({a: PXS[a][~PXS[a].index.duplicated()].reindex(days).ffill() for a in PXS})
    for a in PXS:   # no values before a market's first price
        P.loc[P.index < PXS[a].index[0], a] = np.nan
    R = P.pct_change()
    live = P.notna() & P.shift(252).notna()          # a market joins once it has a year of history
    vol = R.rolling(63).std() * math.sqrt(252)
    cost = pd.Series(COSTS)
    out = []

    def add(fam, name, prm, W):
        W = W.where(live, 0).fillna(0)
        r = (W.shift(1) * R.fillna(0)).sum(axis=1) - (W.diff().abs().shift(1) * cost / 1e4).sum(axis=1)
        out.append((fam, name, prm, r, W))

    n_live = live.sum(axis=1).replace(0, np.nan)
    ew = live.astype(float).div(n_live, axis=0)
    add("Benchmark", "Equal weight, all markets", "daily rebalance", ew)
    iv = (1 / vol).where(live)
    add("Risk", "Risk parity (inverse volatility)", "63-day vol", iv.div(iv.sum(axis=1), axis=0))
    for L in (63, 126, 252):
        sig = np.sign(P.pct_change(L))
        for tgt in (0.10, 0.15):
            W = (sig * tgt / vol).div(np.sqrt(n_live), axis=0).clip(-1, 1)
            add("Trend", "Diversified trend-following", f"{L}-day, {int(tgt*100)}% target", W)
            add("Trend", "Diversified trend-following, long only", f"{L}-day, {int(tgt*100)}% target", W.clip(lower=0))
    blend = sum(np.sign(P.pct_change(L)) for L in (63, 126, 252)) / 3
    W = (blend * 0.10 / vol).div(np.sqrt(n_live), axis=0).clip(-1, 1)
    add("Trend", "Diversified trend-following, blended", "1/3/12-month mix, 10% target", W)
    month_end = pd.Series(P.index, index=P.index).groupby([P.index.year, P.index.month]).transform("max") == P.index
    for L in (126, 252):
        mom = P.shift(21).pct_change(L - 21).where(live)
        rk = mom.rank(axis=1, ascending=False)
        for top in (3, 5):
            lw = (rk <= top).astype(float)
            sw = (rk > n_live.values[:, None] - top).astype(float) if False else None
            Wl = lw.mul(iv).div(lw.mul(iv).sum(axis=1), axis=0)
            Wl = Wl.where(month_end).ffill()
            add("Cross-sectional", "Cross-sectional momentum", f"{L}-day, top {top}", Wl)
            dual = Wl.where(mom > 0, 0)
            add("Cross-sectional", "Dual momentum (top N, only if rising)", f"{L}-day, top {top}", dual)
            rkb = mom.rank(axis=1, ascending=True)
            bw = (rkb <= top).astype(float)
            Ws = (lw - bw).mul(iv)
            Ws = Ws.div(Ws.abs().sum(axis=1), axis=0).where(month_end).ffill()
            add("Cross-sectional", "Cross-sectional momentum, long-short", f"{L}-day, top/bottom {top}", Ws)
    return out, P.index


if ONLY:
    json.dump(res, open(OUT, 'w', encoding='utf-8'), separators=(',', ':')); sys.exit(0)
PXS_START = max(pd.Timestamp("2005-01-01"), min(p.index[0] for p in PXS.values()))
pm, pidx = port_run()
dev_mask = (pidx >= PXS_START) & (pidx <= DEV_END)
hold_mask = pidx > DEV_END
rows = []
for fam_, mname, prm, r, W in pm:
    pos = W.abs().sum(axis=1)
    rows.append(dict(family=fam_, method=mname, params=prm, dev=stats(r[dev_mask], None), hold=stats(r[hold_mask], None), _r=r,
                     turn=float(W.diff().abs().sum(axis=1)[hold_mask].sum() / (hold_mask.sum() / 252))))
best = {}
for row in rows:
    k = row["method"]
    if k not in best or row["dev"]["sharpe"] > best[k]["dev"]["sharpe"]:
        best[k] = row
cand = [b for b in best.values() if b["family"] != "Benchmark"]
winner = max(cand, key=lambda b: b["dev"]["sharpe"])
ewb = best["Equal weight, all markets"]
dsr = deflated_sharpe(winner["dev"]["sharpe"], [r_["dev"]["sharpe"] for r_ in rows], winner["dev"]["n"], winner["dev"].get("skew", 0), winner["dev"].get("kurt", 3))
hold_rank = sorted(best.values(), key=lambda b: -b["hold"]["sharpe"])
full = pidx >= PXS_START
spx_bh = PXS["spx"].pct_change().reindex(pidx).fillna(0)
res["portfolio"] = dict(start=str(PXS_START.date()), end=str(pidx[-1].date()), n_trials=len(rows), n_methods=len(best), dsr=dsr,
    winner=winner["method"], winner_params=winner["params"],
    spx=dict(dev={k: round(v, 4) for k, v in stats(spx_bh[dev_mask])} if False else {k: round(v, 4) for k, v in stats(spx_bh[dev_mask]).items() if k in ("sharpe", "cagr", "mdd")},
             hold={k: round(v, 4) for k, v in stats(spx_bh[hold_mask]).items() if k in ("sharpe", "cagr", "mdd")}),
    methods=[dict(family=b["family"], method=b["method"], params=b["params"],
                  dev={k: round(v, 4) for k, v in b["dev"].items() if k in ("sharpe", "cagr", "mdd")},
                  hold={k: round(v, 4) for k, v in b["hold"].items() if k in ("sharpe", "cagr", "mdd")},
                  hold_rank=1 + hold_rank.index(b)) for b in sorted(best.values(), key=lambda b: -b["dev"]["sharpe"])],
    curve=dict(winner=weekly((1 + winner["_r"][full]).cumprod()), bh=weekly((1 + ewb["_r"][full]).cumprod()),
               spx=weekly((1 + spx_bh[full]).cumprod())))
print(f"\nPORTFOLIO winner={winner['method']} [{winner['params']}] dev {winner['dev']['sharpe']:.2f} hold {winner['hold']['sharpe']:.2f} | "
      f"EW dev {ewb['dev']['sharpe']:.2f} hold {ewb['hold']['sharpe']:.2f} | DSR {dsr:.2f}")
for b in sorted(best.values(), key=lambda b: -b["hold"]["sharpe"]):
    print(f"   {b['method']:45s} {b['params']:32s} dev {b['dev']['sharpe']:+.2f} hold {b['hold']['sharpe']:+.2f} cagr {b['hold']['cagr']:+.1%}")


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
