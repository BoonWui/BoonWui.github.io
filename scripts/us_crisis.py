"""Crisis check: are the warning signs that crash-callers point to actually on, and what did they mean in the past?

Seven warning lights, each tested month by month since 1990 against what the S&P 500 did over the next 12 months
(a fall of 20% or more from that month-end, i.e. a bear market) and whether a US recession followed (NBER dates).
Data: FRED (St. Louis Fed) public CSVs, S&P 500 daily closes from Yahoo. Writes data/us_crisis.json.
Run: python scripts/us_crisis.py
"""
import csv, io, json, math, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "us_crisis.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}   # FRED stalls on unusual agent strings
START = "1990-01"


def get(url, **kw):
    for i in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=60, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            print("retry", url[:80], e.__class__.__name__)
            time.sleep(3 + 5 * i)
    raise RuntimeError("failed " + url)


def fred(sid):
    rows = csv.reader(io.StringIO(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}").text))
    next(rows)
    out = []
    for d, v in rows:
        try:
            out.append((d, float(v)))
        except ValueError:
            pass
    return out


def spx():
    p2 = int(time.time()) + 86400
    j = get(f"https://query2.finance.yahoo.com/v8/finance/chart/%5EGSPC?period1=473385600&period2={p2}&interval=1d").json()["chart"]["result"][0]
    ts, cl = j["timestamp"], j["indicators"]["quote"][0]["close"]
    return [(dt.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d"), c) for t, c in zip(ts, cl) if c]


def monthly(series, how="last"):
    """Collapse dated values to calendar months: last value or average."""
    m = {}
    for d, v in series:
        m.setdefault(d[:7], []).append(v)
    return {k: (v[-1] if how == "last" else sum(v) / len(v)) for k, v in m.items()}


def months(a, b):
    y, mo = map(int, a.split("-"))
    out = []
    while f"{y}-{mo:02d}" <= b:
        out.append(f"{y}-{mo:02d}")
        mo += 1
        if mo > 12:
            y, mo = y + 1, 1
    return out


def shift(ym, n):
    y, m = map(int, ym.split("-"))
    m += n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return f"{y}-{m:02d}"


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def main():
    S = {k: fred(k) for k in ["T10Y3M", "SAHMREALTIME", "BAA10Y", "NFCI", "USREC", "ICSA", "VIXCLS"]}
    px = spx()
    print("fetched", {k: len(v) for k, v in S.items()}, "spx", len(px), px[-1])

    curve = monthly(S["T10Y3M"], "avg")
    sahm = monthly(S["SAHMREALTIME"])
    baa = monthly(S["BAA10Y"], "avg")
    nfci = monthly(S["NFCI"], "avg")
    rec = monthly(S["USREC"])
    vix = monthly(S["VIXCLS"], "avg")
    # claims: 4-week average at each month end
    cl = S["ICSA"]
    claims4 = {}
    for i in range(3, len(cl)):
        claims4[cl[i][0][:7]] = sum(v for _, v in cl[i - 3:i + 1]) / 4
    spm = monthly(px)
    days = [d for d, _ in px]
    close = [c for _, c in px]
    last_month = px[-1][0][:7]
    M = [m for m in months(START, last_month) if m in spm]

    rows = []
    for m in M:
        prior = lambda d, n: [d[x] for x in (shift(m, -k) for k in range(n)) if x in d]
        c_hist = prior(curve, 18)
        late = lambda d, back=2: next((d[shift(m, -q)] for q in range(back + 1) if shift(m, -q) in d), None)   # latest value up to 2 months old
        sahm_v = next((sahm[shift(m, -q)] for q in (1, 2) if shift(m, -q) in sahm), None)   # published early the next month
        baa_v, baa_lo = baa.get(m), min(prior(baa, 12) or [None]) if prior(baa, 12) else None
        cl_v, cl_lo = late(claims4, 1), min(prior(claims4, 12)) if prior(claims4, 12) else None
        ma10 = prior(spm, 10)
        L = {
            "curve": None if not c_hist else (min(c_hist) < 0),
            "sahm": None if sahm_v is None else sahm_v >= 0.5,
            "credit": None if baa_v is None else (baa_v - baa_lo >= 0.75 or baa_v >= 3.0),
            "nfci": None if late(nfci, 1) is None else late(nfci, 1) > 0,
            "vix": None if m not in vix else vix[m] > 25,
            "trend": None if len(ma10) < 10 else spm[m] < sum(ma10) / 10,
            "claims": None if cl_v is None or not cl_lo else cl_v >= cl_lo * 1.2,
        }
        # outcome: worst close over the next 12 months vs this month-end, and recession in the next 12 months
        end_day = max(i for i, d in enumerate(days) if d[:7] == m)
        horizon = shift(m, 12)
        fut = [close[i] for i in range(end_day + 1, len(days)) if days[i][:7] <= horizon]
        done = horizon <= last_month and shift(m, 12) < last_month
        worst = min(fut) / close[end_day] - 1 if fut else None
        rnext = [rec[shift(m, k)] for k in range(1, 13) if shift(m, k) in rec]
        rec_done = len(rnext) == 12
        prob = phi(-0.5333 - 0.6330 * curve[shift(m, -12)]) if shift(m, -12) in curve else None   # NY Fed probit: curve 12 months earlier
        prob_ahead = phi(-0.5333 - 0.6330 * curve[m]) if m in curve else None                    # recession 12 months from now
        rows.append({"m": m, "spx": round(spm[m], 2), "L": L, "n": sum(1 for v in L.values() if v),
                     "worst": None if not done or worst is None else round(worst, 4),
                     "rec12": (1 if any(rnext) else 0) if rec_done else None, "recNow": rec.get(m),
                     "nyfed": None if prob_ahead is None else round(prob_ahead, 4),
                     "vals": {"curve": curve.get(m), "sahm": sahm_v, "baa": baa_v, "nfci": late(nfci, 1), "vix": vix.get(m),
                              "spx_ma10": round(sum(ma10) / 10, 2) if len(ma10) == 10 else None, "claims4": cl_v, "claims_lo": cl_lo, "baa_lo": baa_lo}})

    scored = [r for r in rows if r["worst"] is not None]
    rscored = [r for r in rows if r["rec12"] is not None]
    base20 = sum(r["worst"] <= -0.2 for r in scored) / len(scored)
    base10 = sum(r["worst"] <= -0.1 for r in scored) / len(scored)
    baseR = sum(r["rec12"] for r in rscored) / len(rscored)

    def stat(sel):
        a = [r for r in scored if sel(r)]
        b = [r for r in rscored if sel(r)]
        return {"months": len(a), "fall20": round(sum(r["worst"] <= -0.2 for r in a) / len(a), 3) if a else None,
                "fall10": round(sum(r["worst"] <= -0.1 for r in a) / len(a), 3) if a else None,
                "rec12": round(sum(r["rec12"] for r in b) / len(b), 3) if b else None,
                "avgWorst": round(sum(r["worst"] for r in a) / len(a), 4) if a else None}

    NAMES = {
        "curve": ("Yield curve inverted", "10-year Treasury yield below the 3-month bill at any point in the last 18 months. It has come before every US recession since the 1960s, with a long and variable lag."),
        "sahm": ("Sahm rule (jobs)", "Unemployment's 3-month average is 0.5 points or more above its low of the past year. It tends to switch on once a recession has started."),
        "credit": ("Credit stress", "Extra yield on Baa company bonds over Treasuries up 0.75 points from its 12-month low, or above 3 points. Lenders get nervous before stocks do."),
        "nfci": ("Tight financial conditions", "Chicago Fed's National Financial Conditions Index above zero: money is harder to get than average."),
        "vix": ("Fear gauge high", "VIX averaged above 25 for the month."),
        "trend": ("S&P below its trend", "S&P 500 month-end close below its 10-month average."),
        "claims": ("Layoffs rising", "4-week average of new jobless claims 20% or more above its low of the past year."),
    }
    lights = []
    cur = rows[-1]
    for k, (name, how) in NAMES.items():
        on = stat(lambda r, k=k: r["L"][k])
        off = stat(lambda r, k=k: r["L"][k] is False)
        lights.append({"id": k, "name": name, "how": how, "on": cur["L"][k], "when_on": on, "when_off": off})

    buckets = []
    for lo, hi, lab in [(0, 1, "0–1 lights"), (2, 3, "2–3 lights"), (4, 7, "4 or more")]:
        s = stat(lambda r, lo=lo, hi=hi: lo <= r["n"] <= hi)
        s["label"], s["lo"], s["hi"] = lab, lo, hi
        buckets.append(s)

    # alarm episodes: runs of months with 4+ lights; did a bear market or recession follow?
    eps, run = [], None
    for r in rows:
        if r["n"] >= 4:
            if run is None:
                run = {"from": r["m"], "to": r["m"], "worst": r["worst"], "rec12": r["rec12"], "peak": r["n"]}
            else:
                run["to"] = r["m"]; run["peak"] = max(run["peak"], r["n"])
                if r["worst"] is not None:
                    run["worst"] = min(run["worst"] if run["worst"] is not None else 0, r["worst"])
                if r["rec12"]:
                    run["rec12"] = 1
        elif run:
            eps.append(run); run = None
    if run:
        run["ongoing"] = True
        eps.append(run)

    # every bear market since 1990 (a 20%+ fall from a high): how many lights were on at the high, and the most in the 6 months before
    bears, hi_i, i = [], None, 0
    first = next(k for k, d in enumerate(days) if d[:7] >= START)
    hi_i = first
    lit = {r["m"]: r["n"] for r in rows}
    k = first
    while k < len(close):
        if close[k] > close[hi_i]:
            hi_i = k
        elif close[k] / close[hi_i] - 1 <= -0.2:
            lo_i = k
            j = k
            while j < len(close) and close[j] < close[hi_i]:
                if close[j] < close[lo_i]:
                    lo_i = j
                j += 1
            pm = days[hi_i][:7]
            before = [lit.get(shift(pm, -q)) for q in range(0, 7) if lit.get(shift(pm, -q)) is not None]
            bears.append({"peak": days[hi_i], "trough": days[lo_i], "depth": round(close[lo_i] / close[hi_i] - 1, 4),
                          "litAtPeak": lit.get(pm), "maxLit6mBefore": max(before) if before else None,
                          "curveBefore": any(r["L"]["curve"] for r in rows if shift(pm, -6) <= r["m"] <= pm),
                          "litFirst4": next((r["m"] for r in rows if r["m"] >= pm and r["n"] >= 4), None)})
            hi_i = lo_i = j if j < len(close) else len(close) - 1
            k = hi_i
        k += 1
    for b in bears:
        print("bear", b)
    stats_l = {L["id"]: L for L in lights}
    for L in lights:
        print(L["id"], L["on"], "on:", L["when_on"], "off:", L["when_off"])

    res = {"bears": bears, "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "asof": cur["m"], "start": START,
           "base": {"fall20": round(base20, 3), "fall10": round(base10, 3), "rec12": round(baseR, 3), "months": len(scored), "recMonths": len(rscored)},
           "now": {"n": cur["n"], "L": cur["L"], "vals": cur["vals"], "nyfed": cur["nyfed"], "curveLastInv": max((d for d, v in S["T10Y3M"] if v < 0), default=None), "spx": cur["spx"], "spxDay": px[-1][0]},
           "lights": lights, "buckets": buckets, "episodes": eps,
           "hist": [[r["m"], r["spx"], r["n"], r["recNow"], r["nyfed"]] for r in rows],
           "source": "FRED (T10Y3M, SAHMREALTIME, BAA10Y, NFCI, VIXCLS, ICSA, USREC); S&P 500 from Yahoo Finance"}
    OUT.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print("lights on now:", cur["n"], [k for k, v in cur["L"].items() if v], "base fall20", base20, "rec", baseR)
    for b in buckets:
        print(b)
    for e in eps:
        print(e)


if __name__ == "__main__":
    main()
