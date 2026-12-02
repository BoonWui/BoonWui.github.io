"""Build data/us_connections.json for the US Market Connections page.

The 100 largest US-listed stocks in the S&P 500 or the Nasdaq-100 (members from Wikipedia and Nasdaq.com, market
values from Sina Finance's quote feed), with one year of daily prices (Yahoo Finance) to measure how each stock,
sector and macro factor (10-year yield, dollar, oil, gold, VIX, credit) moves with the S&P 500 and Nasdaq-100.
Run: python scripts/update_us_connections.py   (needs requests, pandas, yfinance, lxml)
"""
import io
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "us_connections.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}
SH = {"Referer": "https://finance.sina.com.cn/", "User-Agent": "Mozilla/5.0"}
FACTORS = {"^TNX": "10-year yield", "DX-Y.NYB": "US dollar", "CL=F": "Oil (WTI)", "GC=F": "Gold", "^VIX": "VIX", "HYG": "Credit (HYG)"}
# sectors for Nasdaq-100 members that are not in the S&P 500 (mostly foreign listings)
EXTRA_SECTOR = {"SPCX": "Industrials", "ASML": "Information Technology", "AZN": "Health Care", "PDD": "Consumer Discretionary", "ARM": "Information Technology", "SHOP": "Information Technology",
                "MELI": "Consumer Discretionary", "TEAM": "Information Technology", "CCEP": "Consumer Staples", "GFS": "Information Technology", "MRVL": "Information Technology",
                "MSTR": "Information Technology", "APP": "Information Technology", "TRI": "Industrials", "ZS": "Information Technology", "CDW": "Information Technology",
                "DDOG": "Information Technology", "BIIB": "Health Care", "ON": "Information Technology", "ROP": "Information Technology", "LULU": "Consumer Discretionary",
                "WDAY": "Information Technology", "FER": "Industrials", "PLTR": "Information Technology", "AXON": "Industrials", "TTD": "Communication Services"}


def members():
    h = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=60).text
    sp = pd.read_html(io.StringIO(h))[0]
    out = {}
    for _, r in sp.iterrows():
        out[str(r["Symbol"]).strip()] = {"name": str(r["Security"]).strip(), "sector": str(r["GICS Sector"]).strip(), "sp": True, "ndx": False}
    rows = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100", headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=60).json()["data"]["data"]["rows"]
    for r in rows:
        s = r["symbol"].strip().replace("/", ".")
        if s in out:
            out[s]["ndx"] = True
        else:
            nm = r["companyName"]
            for junk in (" Common Stock", " Class A", " Ordinary Shares", " American Depositary Shares", " New York Registry Shares", " Subordinate Voting Shares", " Corp.", " Inc.", " N.V.", " plc", " Holdings"):
                nm = nm.replace(junk, "")
            nm = nm.strip(" ,")
            out[s] = {"name": nm, "sector": EXTRA_SECTOR.get(s, "Other"), "sp": False, "ndx": True}
    if len(out) < 480:
        raise RuntimeError("member lists look incomplete")
    return out


def sina_code(sym):
    return "gb_" + sym.lower().replace(".", "$").replace("-", "$")


def sina_quotes(syms):
    res = {}
    for i in range(0, len(syms), 120):
        chunk = syms[i:i + 120]
        r = requests.get("https://hq.sinajs.cn/list=" + ",".join(sina_code(s) for s in chunk), headers=SH, timeout=60)
        r.encoding = "gbk"
        by = {}
        for line in r.text.splitlines():
            if '="' in line:
                by[line.split("=")[0].replace("var hq_str_", "").strip()] = line.split('"')[1].split(",")
        for s in chunk:
            f = by.get(sina_code(s))
            try:
                res[s] = {"last": float(f[1]), "cap": float(f[12])}
            except Exception:
                pass
        time.sleep(1)
    return res


NQ = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
DEFENSIVE = {"Consumer Staples", "Health Care", "Utilities", "Real Estate"}


def earnings(stocks, df, ysym):
    """Upcoming reports (next 14 days, Nasdaq calendar) and the 2-day price move around the last 4 reports."""
    from datetime import date, timedelta
    top = {x["s"]: x for x in stocks}
    cal = []
    d = date.today()
    for k in range(15):
        day = d + timedelta(days=k)
        if day.weekday() >= 5:
            continue
        try:
            rows = (requests.get("https://api.nasdaq.com/api/calendar/earnings", params={"date": day.isoformat()}, headers=NQ, timeout=40).json().get("data") or {}).get("rows") or []
        except Exception:
            rows = []
        for r in rows:
            sym = r.get("symbol", "").replace("/", ".")
            if sym in top:
                cal.append({"s": sym, "date": day.isoformat(), "time": {"time-pre-market": "before open", "time-after-hours": "after close"}.get(r.get("time"), "time not set"),
                            "eps": r.get("epsForecast") or "", "lastEps": r.get("lastYearEPS") or ""})
        time.sleep(0.4)
    hist = {}
    idx = list(df.index)
    for x in stocks:
        col = ysym[x["s"]]
        try:
            rows = requests.get(f"https://api.nasdaq.com/api/company/{x['s'].replace('.', '-')}/earnings-surprise", headers=NQ, timeout=40).json()["data"]["earningsSurpriseTable"]["rows"]
        except Exception:
            rows = []
        out = []
        for r in rows[:4]:
            try:
                m, dd, y = r["dateReported"].split("/")
                rd = f"{y}-{int(m):02d}-{int(dd):02d}"
                i = next(j for j, t in enumerate(idx) if t >= rd)
                if i < 1 or i + 1 >= len(idx):
                    continue
                before, after = df[col].iloc[i - 1], df[col].iloc[i + 1]   # close before the report day to close of the day after
                out.append([rd, round(float(after / before - 1), 4), r.get("percentageSurprise")])
            except Exception:
                continue
        if out:
            hist[x["s"]] = {"moves": out, "avgAbs": round(sum(abs(m[1]) for m in out) / len(out), 4)}
        time.sleep(0.3)
    cal.sort(key=lambda r: (r["date"], -top[r["s"]]["w"]))
    return {"upcoming": cal, "history": hist}


def main():
    M = members()
    q = sina_quotes(sorted(M))
    ranked = sorted((s for s in q if q[s]["cap"] > 0), key=lambda s: -q[s]["cap"])[:100]
    if len(ranked) < 90:
        raise RuntimeError("too few market values")
    import yfinance as yf
    ysym = {s: s.replace(".", "-") for s in ranked}
    tick = list(ysym.values()) + ["^GSPC", "^NDX"] + list(FACTORS)
    df = yf.download(tick, period="13mo", auto_adjust=True, progress=False, threads=False)["Close"].sort_index()
    df = df[df["^GSPC"].notna()]          # only days the US market traded (futures trade on other days)
    df.index = [d.strftime("%Y-%m-%d") for d in df.index]
    ret = df.pct_change()
    for k in ("^TNX", "^VIX"):          # yields and VIX: use changes in points, not percentage changes
        if k in df:
            ret[k] = df[k].diff()
    last1y = ret.iloc[-252:]
    spx, ndx = last1y["^GSPC"], last1y["^NDX"]
    tot = sum(q[s]["cap"] for s in ranked)

    def ch(col, n):
        s = df[col].dropna()
        return float(s.iloc[-1] / s.iloc[-1 - n] - 1) if len(s) > n else None

    def ytd(col):
        s = df[col].dropna()
        y0 = s[s.index < s.index[-1][:4] + "-01-01"]
        return float(s.iloc[-1] / y0.iloc[-1] - 1) if len(y0) else None

    def beta(a, b):
        x = pd.concat([a, b], axis=1).dropna()
        if len(x) < 60:
            return None, None
        c = x.corr().iloc[0, 1]
        return float(c), float(x.iloc[:, 0].cov(x.iloc[:, 1]) / x.iloc[:, 1].var())

    stocks = []
    for rnk, s in enumerate(ranked, 1):
        col = ysym[s]
        if col not in df or df[col].dropna().empty:
            continue
        cs, bs = beta(last1y[col], spx)
        cn, bn = beta(last1y[col], ndx)
        fx = {k: (lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) else round(v, 3))(beta(last1y[col], last1y[k])[0]) for k in FACTORS if k in last1y}
        stocks.append({"s": s, "n": M[s]["name"], "sec": M[s]["sector"], "sp": M[s]["sp"], "ndx": M[s]["ndx"], "rank": rnk,
                       "cap": round(q[s]["cap"] / 1e9, 1), "w": round(q[s]["cap"] / tot * 100, 3), "last": round(float(df[col].dropna().iloc[-1]), 2),
                       "d1": ch(col, 1), "m1": ch(col, 21), "ytd": ytd(col), "corrSpx": cs and round(cs, 3), "betaSpx": bs and round(bs, 3),
                       "corrNdx": cn and round(cn, 3), "betaNdx": bn and round(bn, 3), "fx": fx})
    for x in stocks:
        for k in ("d1", "m1", "ytd"):
            x[k] = None if x[k] is None else round(x[k], 4)
    # sectors: market-value-weighted daily returns of their members
    secs = sorted({x["sec"] for x in stocks})
    sret = {}
    for sec in secs:
        mem = [x for x in stocks if x["sec"] == sec]
        w = pd.Series({ysym[x["s"]]: x["w"] for x in mem})
        sret[sec] = (last1y[list(w.index)].fillna(0) * w).sum(axis=1) / w.sum()
    SR = pd.DataFrame(sret)
    sectors = []
    for sec in secs:
        mem = [x for x in stocks if x["sec"] == sec]
        c, b = beta(SR[sec], spx)
        sectors.append({"sec": sec, "n": len(mem), "w": round(sum(x["w"] for x in mem), 2), "corrSpx": round(c, 3), "betaSpx": round(b, 3),
                        "fx": {k: round(beta(SR[sec], last1y[k])[0], 3) for k in FACTORS if k in last1y},
                        "d1": round(sum(x["w"] * (x["d1"] or 0) for x in mem) / sum(x["w"] for x in mem), 4)})
    scorr = SR.corr().round(3)
    # sector rotation: value-weighted returns over 1 and 3 months, defensive against cyclical
    for sx in sectors:
        mem = [x for x in stocks if x["sec"] == sx["sec"]]
        for key, n in (("m1", 21), ("m3", 63)):
            vals = [(x["w"], ch(ysym[x["s"]], n)) for x in mem]
            vals = [v for v in vals if v[1] is not None]
            sx[key] = round(sum(w * r for w, r in vals) / sum(w for w, r in vals), 4) if vals else None
    rot = {}
    for key in ("m1", "m3"):
        de = [s2 for s2 in sectors if s2["sec"] in DEFENSIVE and s2[key] is not None]
        cy = [s2 for s2 in sectors if s2["sec"] not in DEFENSIVE and s2["sec"] != "Other" and s2[key] is not None]
        dv = sum(s2["w"] * s2[key] for s2 in de) / sum(s2["w"] for s2 in de)
        cv = sum(s2["w"] * s2[key] for s2 in cy) / sum(s2["w"] for s2 in cy)
        rot[key] = {"def": round(dv, 4), "cyc": round(cv, 4)}
    idx = {k: {"last": round(float(df[c].dropna().iloc[-1]), 2), "d1": round(ch(c, 1), 4), "m1": round(ch(c, 21), 4), "ytd": round(ytd(c), 4)} for k, c in (("spx", "^GSPC"), ("ndx", "^NDX"))}
    fac = {}
    for k, nm in FACTORS.items():
        if k not in df:
            continue
        s = df[k].dropna()
        lvl = float(s.iloc[-1])
        fac[k] = {"n": nm, "last": round(lvl, 3), "d1": round(float(s.iloc[-1] - s.iloc[-2]) if k in ("^TNX", "^VIX") else float(s.iloc[-1] / s.iloc[-2] - 1), 4),
                  "m1": round(float(s.iloc[-1] - s.iloc[-22]) if k in ("^TNX", "^VIX") else float(s.iloc[-1] / s.iloc[-22] - 1), 4),
                  "pts": k in ("^TNX", "^VIX"), "corrSpx": round(beta(last1y[k], spx)[0], 3), "corrNdx": round(beta(last1y[k], ndx)[0], 3)}
    # concentration and how closely the big stocks move together
    top10 = sum(x["w"] for x in stocks[:10])
    cm = last1y[[ysym[x["s"]] for x in stocks[:30]]].corr().values
    avgc = float((cm.sum() - len(cm)) / (len(cm) * (len(cm) - 1)))
    spark = {k: [[d, round(float(v), 2)] for d, v in df[c].dropna().iloc[-252:].items()] for k, c in (("spx", "^GSPC"), ("ndx", "^NDX"))}
    res = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "asof": df.index[-1], "count": len(stocks), "totalCap": round(tot / 1e12, 2),
           "top10": round(top10, 1), "avgCorrTop30": round(avgc, 3), "factors": fac, "index": idx, "sectors": sectors,
           "sectorCorr": {"names": list(scorr.columns), "m": scorr.values.tolist()}, "stocks": stocks, "spark": spark, "rotation": rot}
    try:
        res["earnings"] = earnings(stocks, df, ysym)
    except Exception as e:
        print("earnings failed:", e)
        old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
        if old.get("earnings"):
            res["earnings"] = old["earnings"]
    OUT.write_text(json.dumps(res, separators=(",", ":"), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(f"wrote {len(stocks)} stocks, total ${res['totalCap']}T, top-10 {top10:.1f}%, as of {res['asof']}")


if __name__ == "__main__":
    main()
