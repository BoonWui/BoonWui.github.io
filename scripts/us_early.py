"""Early warning: can leading signs flag a 20% S&P 500 fall BEFORE prices start dropping?

Only leading inputs, none taken from stock prices or volatility:
  yield curve (10-year minus 3-month), deepest inversion of the last 18 months, re-steepening after an inversion,
  building permits (1-year change), Fed hiking (rate now minus its 2-year low), company credit spread (6-month change),
  jobless claims (1-year change), consumer sentiment (1-year change).
Targets: (1) a US recession (NBER) at some point in the next 12 months, the main early warning;
(2) the S&P 500 closing 20% or more below this month-end within 12 months, shown to test whether crashes can be timed.
Walk-forward: each month's odds come from a logistic regression fitted only on months whose outcome was already
known (12+ months earlier), so the record since 1975 is out of sample. Writes data/us_early.json.
"""
import csv, io, json, math, time, datetime as dt
from pathlib import Path
import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "us_early.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
FALL = -0.20
TEST_FROM = "1975-01"


def get(url):
    for i in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            r.raise_for_status()
            return r
        except Exception as e:
            print("retry", url[:70], e.__class__.__name__)
            time.sleep(3 + 5 * i)
    raise RuntimeError("failed " + url)


def fred(sid):
    rows = csv.reader(io.StringIO(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}").text))
    next(rows)
    out = {}
    for d, v in rows:
        try:
            fv = float(v)
        except ValueError:
            continue
        out.setdefault(d[:7], []).append(fv)
    return {k: sum(v) / len(v) for k, v in out.items()}


def shift(ym, n):
    y, m = map(int, ym.split("-"))
    m += n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return f"{y}-{m:02d}"


def ffill(d, months):
    out, last = {}, None
    for m in months:
        if m in d:
            last = d[m]
        out[m] = last
    return out


def fit(X, y, lam=30.0, it=25):   # strong shrinkage: with few crises, cautious odds beat confident ones
    w = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-(X @ w)))
        g = X.T @ (p - y) + lam * np.r_[0, w[1:]]
        Hm = (X * (p * (1 - p))[:, None]).T @ X + lam * np.diag(np.r_[0, np.ones(len(w) - 1)])
        w -= np.linalg.solve(Hm, g)
    return w


def auc(p, y):
    pos, neg = p[y == 1], p[y == 0]
    if not len(pos) or not len(neg):
        return None
    r = np.argsort(np.argsort(np.r_[pos, neg])) + 1
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def main():
    F = {k: fred(k) for k in ["GS10", "TB3MS", "PERMIT", "FEDFUNDS", "BAA", "UMCSENT", "ICSA", "USREC"]}
    j = get(f"https://query2.finance.yahoo.com/v8/finance/chart/%5EGSPC?period1=-1325635200&period2={int(time.time()) + 86400}&interval=1d").json()["chart"]["result"][0]
    px = [(dt.datetime(1970, 1, 1) + dt.timedelta(seconds=t)).strftime("%Y-%m-%d") for t in j["timestamp"]]
    cl = j["indicators"]["quote"][0]["close"]
    px = [(d, c) for d, c in zip(px, cl) if c]
    days, close = [d for d, _ in px], np.array([c for _, c in px])
    last_m = days[-1][:7]
    M = []
    m = "1960-01"
    while m <= last_m:
        M.append(m); m = shift(m, 1)
    sent = ffill(F["UMCSENT"], M)          # quarterly before 1978: carry the last reading
    month_end = {}
    for i, d in enumerate(days):
        month_end[d[:7]] = i

    NAMES = {"spread": "Yield curve (10y − 3m)", "inv18": "Deepest inversion, last 18 months", "resteep": "Re-steepening after an inversion",
             "permits": "Building permits, 1-year change", "hikes": "Fed hikes (rate minus 2-year low)", "credit": "Credit spread, 6-month change",
             "claims": "Jobless claims, 1-year change", "sent": "Consumer sentiment, 1-year change"}
    rows = []
    for m in M:
        sp = lambda k: (F["GS10"].get(shift(m, -k)), F["TB3MS"].get(shift(m, -k)))
        s_hist = [a - b for a, b in (sp(k) for k in range(18)) if a is not None and b is not None]
        if len(s_hist) < 18:
            continue
        spread, inv = s_hist[0], min(s_hist)
        p1, p13 = F["PERMIT"].get(shift(m, -1)), F["PERMIT"].get(shift(m, -13))
        ff = [F["FEDFUNDS"].get(shift(m, -k)) for k in range(25)]
        cr = lambda k: (F["BAA"].get(shift(m, -k)) or 0) - (F["GS10"].get(shift(m, -k)) or 0) if F["BAA"].get(shift(m, -k)) else None
        c0, c12 = F["ICSA"].get(m), F["ICSA"].get(shift(m, -12))
        s1, s13 = sent.get(shift(m, -1)), sent.get(shift(m, -13))
        x = {"spread": spread, "inv18": min(inv, 0), "resteep": (spread - inv) if inv < 0 else 0.0,
             "permits": math.log(p1 / p13) if p1 and p13 else None,
             "hikes": ff[0] - min(f for f in ff if f is not None) if ff[0] is not None else None,
             "credit": cr(0) - cr(6) if cr(0) is not None and cr(6) is not None else None,
             "claims": math.log(c0 / c12) if c0 and c12 else None,
             "sent": s1 - s13 if s1 is not None and s13 is not None else None}
        if any(v is None for v in x.values()) or m not in month_end:
            continue
        i0 = month_end[m]
        horizon = shift(m, 12)
        fut = [k for k in range(i0 + 1, len(days)) if days[k][:7] <= horizon]
        known = horizon < last_m
        yc = (1 if close[fut].min() / close[i0] - 1 <= FALL else 0) if known and fut else None
        rnext = [F["USREC"].get(shift(m, q)) for q in range(1, 13)]
        yr = (1 if any(rnext) else 0) if all(v is not None for v in rnext) else None
        rows.append({"m": m, "x": x, "y": {"crash": yc, "rec": yr}, "spx": float(close[i0]), "rec": F["USREC"].get(m)})

    K = list(NAMES)
    Xall = np.array([[r["x"][k] for k in K] for r in rows])
    idx = {r["m"]: i for i, r in enumerate(rows)}

    def walk(tg):
        """Walk-forward odds for target tg; each month fitted only on months whose outcome was known 12 months earlier."""
        preds, base, last = {}, {}, None
        for i, r in enumerate(rows):
            if r["m"] < TEST_FROM:
                continue
            cut = shift(r["m"], -12)
            tr = [j for j, q in enumerate(rows) if q["m"] <= cut and q["y"][tg] is not None]
            if len(tr) < 60:
                continue
            Xt, yt = Xall[tr], np.array([rows[j]["y"][tg] for j in tr], float)
            mu, sd = Xt.mean(0), Xt.std(0) + 1e-9
            w = fit(np.c_[np.ones(len(tr)), (Xt - mu) / sd], yt)
            z = np.r_[1, (Xall[i] - mu) / sd]
            preds[r["m"]] = float(1 / (1 + math.exp(-(z @ w))))
            base[r["m"]] = float(yt.mean())
            last = (w, z)
        T = [r for r in rows if r["m"] in preds and r["y"][tg] is not None]
        p = np.array([preds[r["m"]] for r in T]); y = np.array([r["y"][tg] for r in T], float); b = np.array([base[r["m"]] for r in T])
        cal = []
        for lo, hi in [(0, .1), (.1, .25), (.25, .5), (.5, 1.01)]:
            sel = (p >= lo) & (p < hi)
            cal.append({"lo": lo, "hi": min(hi, 1), "months": int(sel.sum()), "hit": round(float(y[sel].mean()), 3) if sel.any() else None})
        score = {"auc": round(auc(p, y), 3), "brier": round(float(((p - y) ** 2).mean()), 4), "brierBase": round(float(((b - y) ** 2).mean()), 4),
                 "months": len(T), "events": int(y.sum()), "cal": cal}
        w, z = last
        contrib = sorted([{"id": k, "name": NAMES[k], "value": round(rows[-1]["x"][k], 4), "push": round(float(w[1 + i] * z[1 + i]), 3)} for i, k in enumerate(K)], key=lambda c: -abs(c["push"]))
        return preds, base, score, contrib

    PR, BR, SR, CR = walk("rec")
    PC, BC, SC, CC = walk("crash")
    for k2, v in (("rec", SR), ("crash", SC)):
        print(k2, v["auc"], v["brier"], v["brierBase"])

    # bear markets since 1970 and the odds both models gave beforehand
    bears, hi_i = [], next(i for i, d in enumerate(days) if d >= "1970-01-01")
    k = hi_i
    while k < len(close):
        if close[k] > close[hi_i]:
            hi_i = k
        elif close[k] / close[hi_i] - 1 <= FALL:
            lo_i, jx = k, k
            while jx < len(close) and close[jx] < close[hi_i]:
                if close[jx] < close[lo_i]:
                    lo_i = jx
                jx += 1
            pm = days[hi_i][:7]
            pre = [PR[shift(pm, -n)] for n in range(0, 13) if shift(pm, -n) in PR]
            rec_near = any(F["USREC"].get(shift(pm, q)) for q in range(-3, 19))
            bears.append({"peak": days[hi_i], "trough": days[lo_i], "depth": round(float(close[lo_i] / close[hi_i] - 1), 4), "recession": bool(rec_near),
                          "rec12": PR.get(shift(pm, -12)), "rec6": PR.get(shift(pm, -6)), "rec0": PR.get(pm), "recMax": max(pre) if pre else None,
                          "crash12": PC.get(shift(pm, -12)), "crash6": PC.get(shift(pm, -6)), "base": BC.get(pm)})
            hi_i = jx if jx < len(close) else len(close) - 1
            k = hi_i
        k += 1
    # recessions since 1975: odds 12, 6 and 3 months before each start
    recs, prev = [], 0
    for r in rows:
        v = r["rec"] or 0
        if v and not prev and r["m"] >= "1976-01":
            s0 = r["m"]
            recs.append({"start": s0, "p12": PR.get(shift(s0, -12)), "p6": PR.get(shift(s0, -6)), "p3": PR.get(shift(s0, -3)),
                         "first30": next((q for q in sorted(PR) if shift(s0, -24) <= q <= s0 and PR[q] >= 0.3), None)})
        prev = v
    # false alarms: runs of 30%+ recession odds with no recession starting within 18 months
    alarms, run = [], None
    for m in sorted(PR):
        if PR[m] >= 0.3:
            run = run or {"from": m, "to": m, "peak": 0}
            run["to"] = m; run["peak"] = max(run["peak"], PR[m])
        elif run:
            alarms.append(run); run = None
    if run:
        alarms.append(dict(run, ongoing=True))
    starts = [x["start"] for x in recs]
    for a in alarms:
        recm = {r["m"]: r["rec"] for r in rows}
        mm, inrec = a["from"], False
        while mm <= shift(a["to"], 18):       # a recession under way during the alarm or starting within 18 months of it
            inrec = inrec or recm.get(mm) == 1
            mm = shift(mm, 1)
        a["hit"] = inrec
        a["peak"] = round(a["peak"], 3)

    cur = rows[-1]
    res = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "asof": cur["m"], "fall": FALL, "testFrom": TEST_FROM,
           "now": {"rec": round(PR[cur["m"]], 4), "recBase": round(BR[cur["m"]], 4), "crash": round(PC[cur["m"]], 4), "crashBase": round(BC[cur["m"]], 4),
                   "contrib": CR, "x": cur["x"]},
           "score": {"rec": SR, "crash": SC}, "bears": bears, "recessions": recs, "alarms": alarms,
           "hist": [[r["m"], round(PR[r["m"]], 4), round(PC[r["m"]], 4), r["rec"], round(r["spx"], 2)] for r in rows if r["m"] in PR],
           "source": "FRED (GS10, TB3MS, PERMIT, FEDFUNDS, BAA, UMCSENT, ICSA, USREC); S&P 500 daily closes from Yahoo Finance"}
    OUT.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print("now", res["now"]["rec"], res["now"]["recBase"], res["now"]["crash"], res["now"]["crashBase"])
    for bb in bears:
        print(bb)
    for x in recs:
        print(x)
    for a in alarms:
        print(a)
    for c in CR:
        print(c)


if __name__ == "__main__":
    main()
