"""Track record of the Palm Oil Connections score: data/connections_backtest.json.

Rebuilds the page's rule-based score for every Friday since 2021 using only data that had been published by then
(MPOB about the 10th of the next month, GAPKI about 50 days, SEA imports about 15 days, World Bank, OER and ONI
a few days into the next month, UN Comtrade about 4 months), with the page's own rules and judgement weights,
for the drivers that have enough history. Then checks how often the score's direction matched FCPO's move over
the next 1 and 4 weeks, overall and driver by driver.
Run: python scripts/backtest_connections.py
"""
import bisect
import csv
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "connections_backtest.json"
J = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8"))
C = lambda p: list(csv.DictReader(open(ROOT / p, encoding="utf-8")))

# judgement weights and names straight from the page, so the test always matches what the page shows
page = (ROOT / "palm-connections" / "index.html").read_text(encoding="utf-8")
if "{ id: '" not in page:   # the page is password-locked: read its script from the encrypted copy
    import base64, os
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    pw = os.environ.get("METHOD_SEARCH_PASSWORD", "")
    if not pw:
        raise SystemExit("palm-connections is locked and METHOD_SEARCH_PASSWORD is not set: backtest left unchanged")
    enc = J("data/palm_connections.enc.json"); d = base64.b64decode
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=d(enc["salt"]), iterations=enc["iter"]).derive(pw.encode("utf-8"))
    page = json.loads(AESGCM(key).decrypt(d(enc["iv"]), d(enc["ct"]), None))["script"]
W = {m[0]: (m[2], int(m[3])) for m in re.findall(r"\{ id: '(\w+)', g: '(\w+)', n: '([^']*)', w: (\d+)", page) for _ in [0]}
W = {k: (v[0], v[1]) for k, v in W.items()}


class Series:
    """Daily (or dated) values, read 'as of' a date."""
    def __init__(self, pairs):
        pairs = sorted((d, v) for d, v in pairs if v is not None)
        self.d = [p[0] for p in pairs]
        self.v = [p[1] for p in pairs]

    def at(self, day, max_age=10):
        i = bisect.bisect_right(self.d, day) - 1
        if i < 0 or (date.fromisoformat(day) - date.fromisoformat(self.d[i])).days > max_age:
            return None
        return self.v[i]

    def window(self, day, days):
        lo = (date.fromisoformat(day) - timedelta(days=days)).isoformat()
        i0, i1 = bisect.bisect_left(self.d, lo), bisect.bisect_right(self.d, day)
        return self.v[i0:i1]


def chg(s, day, days=28):
    a, b = s.at(day), s.at((date.fromisoformat(day) - timedelta(days=days)).isoformat())
    return a / b - 1 if a and b else None


def published(month, lag_days):
    """First day a monthly figure for `month` (YYYY-MM) is public."""
    y, m = int(month[:4]), int(month[5:7])
    end = date(y + (m == 12), m % 12 + 1, 1)
    return (end + timedelta(days=lag_days - 1)).isoformat()


def latest(monthly, day, lag):
    """Latest month in a {month: value} dict that was public on `day`, and the dict."""
    ks = [k for k in sorted(monthly) if published(k, lag) <= day]
    return ks[-1] if ks else None


def ym_shift(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    while mo < 1:
        mo += 12; y -= 1
    while mo > 12:
        mo -= 12; y += 1
    return f"{y}-{mo:02d}"


def main():
    B = J("data/bmd_fcpo.json")
    bars = B["bars"]
    fc = Series((b[0], b[4]) for b in bars)
    M = J("data/model_inputs.json")
    soy, brent, myr = Series(M["soy"]), Series(M["brent"]), Series(M["myr"])
    cny = Series(B["extra"]["usdcny"])
    S = J("data/market_signals.json")
    idr = Series((r[0], r[2]) for r in S["fx"]["rows"])
    crush = Series((r[0], r[1]) for r in S["crush"]["rows"])
    boho = Series((r[0], r[2]) for r in S["crush"]["rows"])
    EN = J("energy-monitor/data.json")
    palm_usd = {d: c / myr.at(d) for d, c in zip(fc.d, fc.v) if myr.at(d)}
    disc = Series((d, soy.at(d, 4) * 22.0462 - p) for d, p in palm_usd.items() if soy.at(d, 4))
    pogo = Series((d, palm_usd[d] - x * 312.5) for d, x in zip(EN["dates"], EN["diesel"]) if x is not None and d in palm_usd)
    PM = J("palm-oil-monitor/data.json")
    mp = {r["month"]: r for r in PM["mpob"]}
    oni = {f"{o['year']}-{o['i'] + 1:02d}": o["anom"] for o in PM["oni"]}
    wb = {r["month"]: r for r in PM["prices"]}
    GK = {r["month"]: r for r in C("data/gapki_indonesia.csv")}
    SI = {r["month"]: r for r in C("data/sea_india_imports.csv")}
    CIF = {r["month"]: r for r in C("data/sea_india_cif_prices.csv")}
    PS = J("data/palm_supply.json")
    fert = {r["m"]: r for r in PS["fert"]["rows"]}
    oer = {k: v["oer"]["my"] for k, v in PS["oer"].items() if v.get("oer") and v["oer"].get("my")}
    trade = {r["m"]: r for r in S["trade"]["rows"] if r.get("my") and r.get("id")}
    WX = J("weather-monitor/data.json")
    IT = J("data/india_import_terms.json")
    OI = Series((r[0], r[1]) for r in J("data/open_interest.json")["products"]["P"]["rows"])
    CF = [x for x in J("data/cftc_managed_money.json")["markets"] if x["id"] == "soyoil"][0]["hist"]
    cft = Series((r[0], r[1] - r[2]) for r in CF)
    cft_oi = Series((r[0], r[3] or (r[1] + r[2])) for r in CF)

    def avg(s, day, days):
        v = s.window(day, days)
        return sum(v) / len(v) if len(v) > 20 else None

    def drivers(day):
        R = {}
        put = lambda k, d: R.__setitem__(k, d)
        c = chg(soy, day);   c is not None and put("soy", 1 if c > .03 else -1 if c < -.03 else 0)
        c = chg(brent, day); c is not None and put("brent", 1 if c > .05 else -1 if c < -.05 else 0)
        c = chg(myr, day);   c is not None and put("myr", 1 if c > .01 else -1 if c < -.01 else 0)
        c = chg(cny, day);   c is not None and put("cny", -1 if c > .01 else 1 if c < -.01 else 0)
        c = chg(idr, day);   c is not None and put("idr", -1 if c > .02 else 1 if c < -.02 else 0)
        a, b = boho.at(day), boho.at((date.fromisoformat(day) - timedelta(days=28)).isoformat())
        if a is not None and b is not None:
            put("boho", 1 if a - b <= -10 else -1 if a - b >= 10 else 0)
        a, m = crush.at(day), avg(crush, day, 365)
        if a is not None and m:
            put("crush", -1 if a / m - 1 >= .2 else 1 if a / m - 1 <= -.2 else 0)
        a, m = disc.at(day), avg(disc, day, 365)
        if a is not None and m is not None:
            put("spr", 1 if a - m >= 50 else -1 if a - m <= -50 else 0)
        a, m = pogo.at(day, 14), avg(pogo, day, 365)
        if a is not None and m is not None:
            put("pogo", 1 if a - m <= -50 else -1 if a - m >= 50 else 0)
        # FCPO's own trend and technicals
        i = bisect.bisect_right(fc.d, day) - 1
        if i >= 210:
            cl = fc.v[:i + 1]
            a20, a50, a200, last = sum(cl[-20:]) / 20, sum(cl[-50:]) / 50, sum(cl[-200:]) / 200, cl[-1]
            put("mom", 1 if last > a20 and last > a50 else -1 if last < a20 and last < a50 else 0)
            g = sum(max(0, cl[k] - cl[k - 1]) for k in range(len(cl) - 14, len(cl))); l = sum(max(0, cl[k - 1] - cl[k]) for k in range(len(cl) - 14, len(cl)))
            rsi = 100 - 100 / (1 + g / l) if l else 100
            def ema(v, n):
                a, e, o = 2 / (n + 1), v[0], []
                for x in v:
                    e = a * x + (1 - a) * e; o.append(e)
                return o
            tail = cl[-300:]
            macd = [x - y for x, y in zip(ema(tail, 12), ema(tail, 26))]; sig = ema(macd, 9)
            sc = (1 if rsi >= 55 else -1 if rsi <= 45 else 0) + (1 if macd[-1] > sig[-1] else -1) + (1 if a50 > a200 else -1)
            put("tech", 1 if sc >= 2 else -1 if sc <= -2 else 0)
        # positioning
        a = OI.at(day, 4); b = OI.at((date.fromisoformat(day) - timedelta(days=7)).isoformat(), 4)
        if a and b:
            c = a / b - 1; pc = chg(fc, day, 7) or 0
            put("oi", (1 if pc >= 0 else -1) if c > .03 else 0)
        a, b, oi = cft.at(day, 10), cft.at((date.fromisoformat(day) - timedelta(days=7)).isoformat(), 10), cft_oi.at(day, 10)
        if a is not None and b is not None and oi:
            put("cft", 1 if (a - b) / oi > .02 else -1 if (a - b) / oi < -.02 else 0)
        # MPOB (about the 10th of the next month)
        m = latest(mp, day, 10)
        if m:
            r, p, y = mp[m], mp.get(ym_shift(m, -1)), mp.get(ym_shift(m, -12))
            if p: put("stk", -1 if r["stock"] / p["stock"] - 1 > .05 else 1 if r["stock"] / p["stock"] - 1 < -.05 else 0)
            if y:
                put("prd", -1 if r["prod"] / y["prod"] - 1 > .05 else 1 if r["prod"] / y["prod"] - 1 < -.05 else 0)
                put("exp", 1 if r["exp"] / y["exp"] - 1 > .05 else -1 if r["exp"] / y["exp"] - 1 < -.05 else 0)
            p3 = [mp.get(ym_shift(m, -12 * k)) for k in (1, 2, 3)]
            if all(p3):
                c = r["stock"] / (sum(x["stock"] for x in p3) / 3) - 1; put("stkz", -1 if c > .1 else 1 if c < -.1 else 0)
            ch3 = []
            for k in range(1, 11):
                a0, a3 = mp.get(ym_shift(m, -12 * k)), mp.get(ym_shift(m, -12 * k + 3))
                if a0 and a3: ch3.append(a3["prod"] / a0["prod"] - 1)
            if len(ch3) >= 5:
                c = sum(ch3) / len(ch3); put("seas", 1 if c < -.05 else -1 if c > .05 else 0)
            # valuation: price on stock-to-usage and trend, fitted only on months public by then
            xs, ys = [], []
            for k in sorted(mp):
                if k < "2014-01" or k > m or k not in wb: continue
                u = mp[k]["exp"] + mp[k]["dom"]
                if u: xs.append((1, mp[k]["stock"] / u, len(xs))); ys.append(wb[k]["palm"])
            if len(xs) > 36 and m in wb:
                import numpy as np
                b = np.linalg.lstsq(np.array(xs, float), np.array(ys, float), rcond=None)[0]
                fit = b[0] + b[1] * xs[-1][1] + b[2] * xs[-1][2]; c = ys[-1] / fit - 1
                put("val", -1 if c > .1 else 1 if c < -.1 else 0)
        o = latest({k: v for k, v in oni.items()}, day, 40)
        if o: put("oni", 1 if oni[o] >= .5 else -1 if oni[o] <= -.5 else 0)
        m = latest(GK, day, 50)
        if m:
            r, p, y = GK[m], GK.get(ym_shift(m, -1)), GK.get(ym_shift(m, -12))
            f = lambda x, k: float(x[k]) if x and x.get(k) else None
            if f(p, "end_stocks_kt") and f(r, "end_stocks_kt"): c = f(r, "end_stocks_kt") / f(p, "end_stocks_kt") - 1; put("idn", -1 if c > .05 else 1 if c < -.05 else 0)
            if f(y, "production_cpo_pko_kt") and f(r, "production_cpo_pko_kt"): c = f(r, "production_cpo_pko_kt") / f(y, "production_cpo_pko_kt") - 1; put("idp", -1 if c > .05 else 1 if c < -.05 else 0)
            if f(y, "domestic_kt") and f(r, "domestic_kt"): c = f(r, "domestic_kt") / f(y, "domestic_kt") - 1; put("idd", 1 if c > .05 else -1 if c < -.05 else 0)
        m = latest(SI, day, 15)
        if m and SI.get(ym_shift(m, -12)) and float(SI[ym_shift(m, -12)]["palm_t"] or 0):
            c = float(SI[m]["palm_t"]) / float(SI[ym_shift(m, -12)]["palm_t"]) - 1; put("ind", 1 if c > .1 else -1 if c < -.1 else 0)
        m = latest(CIF, day, 45)
        if m:
            ks = [k for k in sorted(CIF) if k <= m][-13:]
            if len(ks) == 13:
                dv = [float(CIF[k]["crude_soybean_usd_t"]) - float(CIF[k]["cpo_usd_t"]) for k in ks]
                c = dv[-1] - sum(dv[:-1]) / 12; put("incif", 1 if c >= 30 else -1 if c <= -30 else 0)
        m = latest(wb, day, 5)
        if m and wb.get(ym_shift(m, -1)):
            a, b = wb[m], wb[ym_shift(m, -1)]; c = ((a["sun"] / b["sun"] - 1) + (a["rape"] / b["rape"] - 1)) / 2
            put("sunr", 1 if c > .03 else -1 if c < -.03 else 0)
        m = latest(fert, day, 5)
        if m and fert.get(ym_shift(m, -12)):
            a, b = fert[m], fert[ym_shift(m, -12)]; c = ((a["urea"] / b["urea"] - 1) + (a["potash"] / b["potash"] - 1)) / 2
            put("fert", 1 if c > .2 else -1 if c < -.2 else 0)
        m = latest(oer, day, 12)
        if m and ym_shift(m, -12) in oer:
            c = oer[m] - oer[ym_shift(m, -12)]; put("oer", -1 if c >= .3 else 1 if c <= -.3 else 0)
        m = latest(trade, day, 120)
        if m and ym_shift(m, -12) in trade:
            ci = lambda r: r["my"].get("china", 0) + r["my"].get("india", 0) + r["id"].get("china", 0) + r["id"].get("india", 0)
            c = ci(trade[m]) / ci(trade[ym_shift(m, -12)]) - 1; put("trd", 1 if c > .05 else -1 if c < -.05 else 0)
        dh = [x for x in IT["duty_history"] if x[0] <= day]
        if len(dh) > 1:
            age = (date.fromisoformat(day) - date.fromisoformat(dh[-1][0])).days
            put("indd", (1 if dh[-1][1] < dh[-2][1] else -1 if dh[-1][1] > dh[-2][1] else 0) if age <= 90 else 0)
        # rainfall: last full month against normal in each belt
        m = ym_shift(day[:7], -1)
        dry = sum(1 for r in WX["regions"] if r["monthly"].get(m) is not None and r["normal"][int(m[5:7]) - 1] and r["monthly"][m] / r["normal"][int(m[5:7]) - 1] < .7)
        if any(r["monthly"].get(m) is not None for r in WX["regions"]):
            put("rain", 1 if dry >= 3 else 0)
        return R

    # Fridays from 2021, each with the FCPO close and the moves 1 and 4 weeks later
    fridays, d = [], date(2021, 1, 8)
    last_day = fc.d[-1]
    while d.isoformat() <= last_day:
        fridays.append(d.isoformat()); d += timedelta(days=7)
    rows, per, weekR = [], {k: {"n": 0, "hit": 0, "n1": 0, "hit1": 0} for k in W}, []
    for day in fridays:
        p0 = fc.at(day, 5)
        if not p0:
            continue
        p1, p4 = fc.at((date.fromisoformat(day) + timedelta(days=7)).isoformat(), 5), fc.at((date.fromisoformat(day) + timedelta(days=28)).isoformat(), 5)
        R = drivers(day)
        tw = sum(W[k][1] for k in R if k in W)
        if not tw:
            continue
        score = sum(W[k][1] * v for k, v in R.items() if k in W) / tw * 100
        r1 = p1 / p0 - 1 if p1 else None
        r4 = p4 / p0 - 1 if p4 and (date.fromisoformat(day) + timedelta(days=28)).isoformat() <= last_day else None
        rows.append([day, round(score, 1), len(R), round(p0), None if r1 is None else round(r1, 4), None if r4 is None else round(r4, 4)])
        weekR.append((day, R, r4))
        for k, v in R.items():
            if k not in per or not v:
                continue
            if r4 is not None and r4 != 0:
                per[k]["n"] += 1; per[k]["hit"] += (v > 0) == (r4 > 0)
            if r1 is not None and r1 != 0:
                per[k]["n1"] += 1; per[k]["hit1"] += (v > 0) == (r1 > 0)

    def stats(col, th):
        sel = [r for r in rows if r[col] is not None and r[col] != 0 and abs(r[1]) >= th]
        hits = sum((r[1] > 0) == (r[col] > 0) for r in sel)
        bull = [r for r in sel if r[1] > 0]; bear = [r for r in sel if r[1] < 0]
        allr = [r for r in rows if r[col] is not None and r[col] != 0]
        up = sum(r[col] > 0 for r in allr) / len(allr) if allr else None
        xs, ys = [r[1] for r in allr], [r[col] for r in allr]
        n = len(xs); mx, my = sum(xs) / n, sum(ys) / n
        cv = sum((a - mx) * (b - my) for a, b in zip(xs, ys)); vx = sum((a - mx) ** 2 for a in xs); vy = sum((b - my) ** 2 for b in ys)
        return {"calls": len(sel), "hit": round(hits / len(sel), 3) if sel else None, "bull": len(bull), "bullHit": round(sum(r[col] > 0 for r in bull) / len(bull), 3) if bull else None,
                "bear": len(bear), "bearHit": round(sum(r[col] < 0 for r in bear) / len(bear), 3) if bear else None, "baseUp": round(up, 3) if up is not None else None,
                "base": round(max(up, 1 - up), 3) if up is not None else None, "corr": round(cv / math.sqrt(vx * vy), 3) if vx and vy else None,
                "avgBull": round(sum(r[col] for r in bull) / len(bull), 4) if bull else None, "avgBear": round(sum(r[col] for r in bear) / len(bear), 4) if bear else None}

    # pruning: drop a rule only if it failed on data that was already known. A rule fails when it made 30 or more
    # calls and was right less than 45% of the time over the next 4 weeks. Each year is scored with the rules that
    # had not failed before that year began (walk-forward), so the result is not fitted to the year it is tested on.
    def failing(before):
        tally = {}
        for day, R, r4 in weekR:
            if day >= before or r4 is None or r4 == 0 or (date.fromisoformat(day) + timedelta(days=28)).isoformat() >= before:
                continue
            for k, v in R.items():
                if v and k in W:
                    t = tally.setdefault(k, [0, 0]); t[0] += 1; t[1] += (v > 0) == (r4 > 0)
        return sorted(k for k, t in tally.items() if t[0] >= 30 and t[1] / t[0] < 0.45)
    pr_rows, drops_by_year = [], {}
    for day, R, r4 in weekR:
        y = day[:4]
        if y not in drops_by_year:
            drops_by_year[y] = failing(f"{y}-01-01")
        keep = {k: v for k, v in R.items() if k in W and k not in drops_by_year[y]}
        tw = sum(W[k][1] for k in keep)
        if tw:
            pr_rows.append([day, sum(W[k][1] * v for k, v in keep.items()) / tw * 100, r4])
    def hitrate(rs):
        sel = [r for r in rs if r[2] is not None and r[2] != 0 and abs(r[1]) >= 15]
        return (round(sum((r[1] > 0) == (r[2] > 0) for r in sel) / len(sel), 3) if sel else None), len(sel)
    test_from = "2022"   # first year with a full prior year to judge rules on
    wf_base = hitrate([[r[0], r[1], r[5]] for r in rows if r[0][:4] >= test_from])
    wf_pruned = hitrate([r for r in pr_rows if r[0][:4] >= test_from])
    by_year_pr = {}
    for y in sorted({r[0][:4] for r in pr_rows}):
        by_year_pr[y] = {"pruned": hitrate([r for r in pr_rows if r[0][:4] == y])[0], "all": hitrate([[r[0], r[1], r[5]] for r in rows if r[0][:4] == y])[0], "dropped": drops_by_year.get(y, [])}
    drops_now = failing("9999-12-31")
    res = {"built": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "from": rows[0][0], "to": rows[-1][0], "weeks": len(rows),
           "drivers_tested": sorted(k for k in per if per[k]["n"] or per[k]["n1"]),
           "prune": {"rule": "dropped when 30+ calls and under 45% right over the next 4 weeks, judged only on earlier data", "dropNow": drops_now,
                     "testFrom": test_from, "allHit": wf_base[0], "allCalls": wf_base[1], "prunedHit": wf_pruned[0], "prunedCalls": wf_pruned[1], "byYear": by_year_pr},
           "w4": stats(5, 15), "w1": stats(4, 15), "w4all": stats(5, 0.01), "w1all": stats(4, 0.01),
           "per": {k: {"name": W[k][0], "w": W[k][1], "n": v["n"], "hit": round(v["hit"] / v["n"], 3) if v["n"] else None, "n1": v["n1"], "hit1": round(v["hit1"] / v["n1"], 3) if v["n1"] else None}
                   for k, v in per.items() if v["n"] or v["n1"]},
           "rows": rows}
    try:
        m = J("data/fcpo_model.json")
        res["model"] = {k: m["stats"].get(k) for k in m["stats"]} if isinstance(m.get("stats"), dict) else None
    except Exception:
        pass
    OUT.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print("prune:", res["prune"])
    print(f"{len(rows)} weeks {rows[0][0]} to {rows[-1][0]}; 4-week: {res['w4']}; 1-week: {res['w1']}")
    for k, v in sorted(res["per"].items(), key=lambda kv: -(kv[1]["n"] or 0)):
        print(f"  {k:6} n={v['n']:4} hit4={v['hit']} n1={v['n1']} hit1={v['hit1']}")


if __name__ == "__main__":
    main()
