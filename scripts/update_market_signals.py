"""Build data/market_signals.json for the Palm Market Signals page: eight free data sets in one file.

  curve   FCPO forward curve: every listed Bursa month (Sina Finance), today and about a month ago, with volume
  trade   Malaysia's and Indonesia's monthly palm oil exports (HS 1511) to China, India, Pakistan and the world
          (UN Comtrade public preview API; China itself does not report monthly to Comtrade, so its imports are
          read from the two suppliers' side, which covers almost all of them)
  crush   CBOT soybean board crush (US$/bushel) and the soybean oil minus heating oil spread ("BOHO", US cents/gallon),
          the usual free gauge of US biodiesel economics (Yahoo Finance futures)
  fires   satellite fire hotspots in the palm belts, by day (NASA FIRMS MODIS near-real-time, South-East Asia, 7-day file)
  soil    top-layer soil moisture in the eight palm belts against the 2016-2025 average for the same days (Open-Meteo ERA5)
  fx      ringgit and rupiah per US dollar (Yahoo Finance)
  lauric  palm oil, palm kernel oil and coconut oil, monthly (World Bank Pink Sheet)
Each section keeps its last good data if its source fails. Run: python scripts/update_market_signals.py
"""
import csv
import io
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "market_signals.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; palm-oil-monitor; +https://github.com/BoonWui/BoonWui.github.io)"}
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def get(url, params=None, tries=3, **kw):
    for k in range(tries):
        try:
            r = requests.get(url, params=params, headers=kw.pop("headers", UA), timeout=90)
            r.raise_for_status()
            return r
        except Exception as e:
            print("retry", url, e)
            time.sleep(8 * (k + 1))
    raise RuntimeError("failed: " + url)


# ---------------- FCPO forward curve (Sina) ----------------
SINA = "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20x=/GlobalFuturesService.getGlobalFuturesDailyKLine"
SH = {"Referer": "https://finance.sina.com.cn/", "User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}


def sina(sym):
    for k in range(3):
        try:
            t = requests.get(SINA, params={"symbol": sym}, headers=SH, timeout=40).text
            m = re.search(r"\((\[.*\]|null)\)", t, re.S)
            return (json.loads(m.group(1)) or []) if m else []
        except Exception:
            time.sleep(5 * (k + 1))
    return []


def curve(old):
    now = datetime.now(timezone(timedelta(hours=8)))
    y, m, rows = now.year, now.month, []
    bench = sina("FCPO")
    for i in range(25):
        sym = f"FCPO{y % 100:02d}{m:02d}"
        b = [x for x in sina(sym) if float(x.get("close") or 0) > 0]
        time.sleep(1.2)
        rows.append([f"{y}-{m:02d}", b])
        m += 1
        if m > 12:
            y, m = y + 1, 1
    if bench:   # Sina leaves the benchmark third month's own code empty and serves it as "FCPO"
        for i, (ym, b) in enumerate(rows[:5]):
            if not b and i >= 1:
                rows[i][1] = [x for x in bench if float(x.get("close") or 0) > 0]
                break
    rows = [(ym, b) for ym, b in rows if b]
    last = max(b[-1]["date"] for _, b in rows)
    rows = [(ym, b) for ym, b in rows if b[-1]["date"] == last]
    target = (datetime.fromisoformat(last) - timedelta(days=30)).strftime("%Y-%m-%d")
    days = sorted({x["date"] for _, b in rows for x in b if x["date"] <= target})
    ago = days[-1] if days else None
    out = []
    for ym, b in rows:
        a = {x["date"]: x for x in b}
        out.append({"m": ym, "c": round(float(b[-1]["close"])), "v": int(float(b[-1].get("volume") or 0)),
                    "ago": round(float(a[ago]["close"])) if ago in a else None})
    if len(out) < 4:
        raise RuntimeError("too few contract months")
    return {"date": last, "ago": ago, "rows": out}


# ---------------- trade: MY + ID palm oil exports by destination (UN Comtrade) ----------------
COMTRADE = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"
REPORTERS = {"458": "my", "360": "id"}
PARTNERS = {"156": "china", "699": "india", "586": "pakistan", "0": "world"}


def trade(old):
    have = {r["m"]: r for r in (old or {}).get("rows", [])}
    today = date.today()
    months = []
    y, m = today.year, today.month
    for _ in range(30):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        months.append(f"{y}-{m:02d}")
    months.reverse()
    fresh = set(months[-8:])      # recent months: fetch again (late reporting and revisions)
    for ym in months:
        r0 = have.get(ym)
        if r0 and ym not in fresh and all(r0.get(k) for k in ("my", "id")):
            continue
        rec = {"m": ym}
        for rc, key in REPORTERS.items():
            try:
                d = get(COMTRADE, {"reporterCode": rc, "period": ym.replace("-", ""), "cmdCode": "1511", "flowCode": "X"}).json()
            except Exception as e:
                print("comtrade", rc, ym, e)
                d = {}
            time.sleep(1.5)
            vals = {}
            for x in d.get("data") or []:
                p = str(x.get("partnerCode"))
                if p in PARTNERS and (x.get("partner2Code") in (0, None)) and (x.get("motCode") in (0, None)) and (x.get("customsCode") in ("C00", None)):
                    w = x.get("netWgt") or x.get("qty")
                    if w:
                        vals[PARTNERS[p]] = max(vals.get(PARTNERS[p], 0), round(w / 1000))   # kg -> tonnes
            if vals.get("world"):
                rec[key] = vals
        if rec.get("my") or rec.get("id"):
            have[ym] = rec
        elif r0:
            have[ym] = r0
    rows = [have[k] for k in sorted(have) if k >= months[0]]
    if not rows:
        raise RuntimeError("no Comtrade data")
    return {"rows": rows, "note": "tonnes of HS 1511 (palm oil and its fractions) as reported by Malaysia and Indonesia"}


# ---------------- Yahoo helpers ----------------
def yahoo(sym, rng="2y"):
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", {"range": rng, "interval": "1d"},
            headers={"User-Agent": "Mozilla/5.0"}).json()["chart"]["result"][0]
    ts, cl = r["timestamp"], r["indicators"]["quote"][0]["close"]
    return {datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"): c for t, c in zip(ts, cl) if c is not None}


def crush(old):
    zs, zl, zm, ho = yahoo("ZS=F"), yahoo("ZL=F"), yahoo("ZM=F"), yahoo("HO=F")
    rows = []
    for d in sorted(set(zs) & set(zl) & set(zm)):
        c = zm[d] * 0.022 + zl[d] * 0.11 - zs[d] / 100       # meal $/short ton, oil cents/lb, beans cents/bu -> $/bu
        boho = zl[d] * 7.5 - ho[d] * 100 if d in ho else None   # cents/gallon: 7.5 lb of soybean oil per gallon
        rows.append([d, round(c, 3), round(boho, 1) if boho is not None else None, round(zl[d], 2), round(zs[d], 2), round(zm[d], 1)])
    return {"rows": rows[-500:]}


def fx(old):
    my, idr = yahoo("MYR=X"), yahoo("IDR=X")
    rows = [[d, round(my[d], 4) if d in my else None, round(idr[d]) if d in idr else None] for d in sorted(set(my) | set(idr))]
    return {"rows": rows[-500:]}


# ---------------- fire hotspots (NASA FIRMS) ----------------
FIRMS = "https://firms.modaps.eosdis.nasa.gov/data/active_fire/modis-c6.1/csv/MODIS_C6_1_SouthEast_Asia_7d.csv"
BOXES = {   # rough boxes around the main oil palm areas: lat_min, lat_max, lon_min, lon_max
    "pm": (1.2, 6.8, 99.6, 104.6), "sabah": (4.0, 7.4, 115.3, 119.4), "sarawak": (0.8, 5.0, 109.5, 115.6),
    "sumatra": (-6.0, 6.0, 95.0, 106.2), "kalimantan": (-4.3, 4.4, 108.5, 119.0),
}


def fires(old):
    t = get(FIRMS).text
    days = {}
    for r in csv.DictReader(io.StringIO(t)):
        try:
            conf = int(r["confidence"])
        except ValueError:
            continue
        if conf < 50:
            continue
        lat, lon = float(r["latitude"]), float(r["longitude"])
        k = None
        for key in ("pm", "sabah", "sarawak", "sumatra", "kalimantan"):
            a, b, c, d = BOXES[key]
            if a <= lat <= b and c <= lon <= d:
                k = key
                break
        if not k:
            continue
        dd = days.setdefault(r["acq_date"], {x: 0 for x in BOXES})
        dd[k] += 1
    if not days:
        raise RuntimeError("no hotspot rows")
    hist = {r[0]: r[1] for r in (old or {}).get("rows", [])}
    for d, v in days.items():
        hist[d] = v          # the 7-day file is complete for each past day; later reads replace earlier ones
    last = max(days)
    for d in list(hist):
        if d not in days and d > (datetime.fromisoformat(last) - timedelta(days=7)).strftime("%Y-%m-%d"):
            hist[d] = {x: 0 for x in BOXES}   # a day inside the file's window with no hotspots
    keys = sorted(hist)[-400:]
    return {"rows": [[k, hist[k]] for k in keys], "first": keys[0]}


# ---------------- soil moisture (Open-Meteo ERA5) ----------------
BELTS = [("sabah", "Sabah", 5.03, 118.33), ("sarawak", "Sarawak", 3.17, 113.04), ("johor", "Johor", 2.03, 103.32),
         ("pahang", "Pahang", 3.81, 103.10), ("perak", "Perak", 4.02, 101.02), ("riau", "Riau", 0.51, 101.45),
         ("nsumatra", "North Sumatra", 2.90, 99.10), ("ckalimantan", "Central Kalimantan", -2.54, 112.95)]


def soil(old):
    end = date.today() - timedelta(days=6)        # ERA5 runs about five days behind
    out = []
    for key, name, lat, lon in BELTS:
        d = get("https://archive-api.open-meteo.com/v1/archive", {"latitude": lat, "longitude": lon, "start_date": "2016-01-01",
                "end_date": end.isoformat(), "daily": "soil_moisture_0_to_7cm_mean", "timezone": "Asia/Kuala_Lumpur"}).json()["daily"]
        S = {t: v for t, v in zip(d["time"], d["soil_moisture_0_to_7cm_mean"]) if v is not None}
        time.sleep(2)
        recent = sorted(t for t in S if t > (end - timedelta(days=90)).isoformat())
        series = []
        for t in recent:
            md = t[5:]
            clim = [S.get(f"{y}-{md}") for y in range(2016, 2026)]
            clim = [x for x in clim if x is not None]
            series.append([t, round(S[t], 3), round(sum(clim) / len(clim), 3) if clim else None])
        last30 = [x for x in series[-30:] if x[2]]
        anom = round((sum(x[1] for x in last30) / sum(x[2] for x in last30) - 1) * 100, 1) if last30 else None
        out.append({"key": key, "name": name, "anom30": anom, "rows": series})
    return {"end": end.isoformat(), "belts": out}


# ---------------- lauric oils (World Bank) ----------------
def lauric(old):
    import pandas as pd
    page = get("https://www.worldbank.org/en/research/commodity-markets").text
    link = re.search(r'https?://[^"\'\s]+CMO-Historical-Data-Monthly\.xlsx', page).group(0)
    df = pd.read_excel(io.BytesIO(get(link).content), sheet_name="Monthly Prices", header=None)
    hdr = [str(x).replace("*", "").strip() for x in df.iloc[4].tolist()]
    cols = {"palm": "Palm oil", "pko": "Palm kernel oil", "coco": "Coconut oil", "soy": "Soybean oil"}
    idx = {k: hdr.index(v) for k, v in cols.items() if v in hdr}
    rows = []
    for _, r in df.iloc[6:].iterrows():
        mm = re.fullmatch(r"(\d{4})M(\d{2})", str(r.iloc[0]).strip())
        if not mm or int(mm.group(1)) < 2015:
            continue
        rec = {"m": f"{mm.group(1)}-{mm.group(2)}"}
        for k, j in idx.items():
            v = pd.to_numeric(r.iloc[j], errors="coerce")
            rec[k] = None if pd.isna(v) else round(float(v), 1)
        if rec.get("coco") is not None and rec.get("pko") is not None:
            rows.append(rec)
    return {"updated": str(df.iloc[3, 0]).replace("Updated on", "").strip(), "rows": rows}


def main():
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    res = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    for name, fn in [("curve", curve), ("trade", trade), ("crush", crush), ("fx", fx), ("fires", fires), ("soil", soil), ("lauric", lauric)]:
        try:
            res[name] = fn(old.get(name))
            res[name]["ok"] = res["updated"]
            print("ok", name)
        except Exception as e:
            print("FAILED", name, e)
            if old.get(name):
                res[name] = old[name]
    OUT.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
