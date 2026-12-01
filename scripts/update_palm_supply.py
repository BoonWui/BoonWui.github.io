"""Build data/palm_supply.json for the Palm Supply & Policy page.

Sources (all public, no logins, no bot checks):
  annual   MPOB "Overview of the Malaysian Oil Palm Industry" PDFs (bepi.mpob.gov.my): planted area, CPO production,
           OER and FFB yield by region, stocks, exports and yearly average prices. One PDF per year; parsed once, cached.
  oer      MPOB Prestasi Sawit monthly OER page data (prestasisawit.mpob.gov.my/api/oer, the JSON its own page loads):
           OER, FFB processed and CPO produced by state -> Peninsular / Sabah / Sarawak, monthly since 2024.
  fert     World Bank Pink Sheet monthly: urea, potassium chloride (potash), DAP and palm oil, US$/t.
  india    SEA of India import circular: India's vegetable oil imports by origin for the oil year to date.
  indo     GAPKI's latest release: changes in Indonesia's exports by destination (country, +/- kt, %).
  duty     Malaysia's monthly CPO reference price and export duty (MPOB circular, as reported in the news), kept as a log.
Each part is refreshed on its own; a failure keeps that part's last good data.

Run: python scripts/update_palm_supply.py
"""
import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "palm_supply.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; palm-oil-monitor; +https://github.com/BoonWui/BoonWui.github.io)"}
NOW = datetime.now(timezone.utc)
SABAH, SARAWAK = "13", "14"     # MPOB state codes (checked against the monthly report's regional totals)
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def num(s):
    s = s.strip()
    neg = s.startswith("(") and s.endswith(")")
    v = float(re.sub(r"[(),\s]", "", s))
    return -v if neg else v


# ---------------- MPOB annual Overview ----------------
def overview_urls(y):
    return [f"https://bepi.mpob.gov.my/images/overview/Overview{y}.pdf", f"https://bepi.mpob.gov.my/images/overview/Overview_of_Industry_{y}.pdf"]


def parse_overview(text):
    """{year: {...}} for the two years in an Overview summary table (current and previous)."""
    t = re.sub(r"[ \t]+", " ", text)
    m = re.search(r"(20\d\d) (20\d\d)\s*\n?\s*DIFFERENCE", t)
    if not m:
        return {}
    y1, y0 = m.group(1), m.group(2)
    N = r"\(?[\d,]+(?:\.\d+)?\)?"

    def section(head, stop):
        i = t.find(head)
        if i < 0:
            return ""
        j = min([k for k in (t.find(s, i + len(head)) for s in stop) if k > 0] or [i + 1500])
        return t[i:j]

    def rows(sec, labels):
        out = {}
        for key, lab in labels.items():
            mm = re.search(r"(?m)^\s*" + lab + r"\s+(" + N + r")\s+(" + N + r")", sec)
            if mm:
                out[key] = (num(mm.group(1)), num(mm.group(2)))
        return out
    REG = {"my": "MALAYSIA", "pm": "PENINSULAR MALAYSIA", "sabah": "SABAH", "sarawak": "SARAWAK"}
    parts = {
        "area": rows(section("PLANTED AREA", ["CPO PRODUCTION"]), REG),
        "cpo": rows(section("CPO PRODUCTION", ["CLOSING STOCKS"]), REG),
        "oer": rows(section("OER (%)", ["FFB YIELD"]), REG),
        "yield": rows(section("FFB YIELD", ["Note", "Source"]), REG),
        "stock": rows(section("CLOSING STOCKS", ["EXPORT"]), {"total": "TOTAL PALM OIL"}),
        "export": rows(section("EXPORT", ["EXPORT REVENUE"]), {"palm": "PALM OIL", "total": "TOTAL EXPORTS \\(TONNES\\)"}),
        "price": rows(section("PRICE (RM/TONNE)", ["OER (%)"]), {"ffb": r"FFB \(MILL GATE\)", "cpo": r"CPO \(LOCAL DELIVERED\)",
                                                                 "olein": r"RBD PALM OLEIN \(FOB\)", "pfad": r"PFAD \(FOB\)", "pk": r"PALM KERNEL \(EX-MILL\)"}),
    }
    res = {y1: {}, y0: {}}
    for part, d in parts.items():
        for k, (a, b) in d.items():
            res[y1].setdefault(part, {})[k] = a
            res[y0].setdefault(part, {})[k] = b
    return res


def annual(old):
    from pypdf import PdfReader
    have = dict(old or {})
    for y in range(2016, NOW.year):
        if str(y) in have and have[str(y)].get("_from") == str(y):
            continue
        for url in overview_urls(y):
            try:
                r = requests.get(url, headers=UA, timeout=120)
                if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                    continue
                text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
                for yy, rec in parse_overview(text).items():
                    # a year's own report wins; the previous year's column only fills a year with no report of its own
                    if yy == str(y):
                        have[yy] = {**rec, "_from": yy}
                    elif yy not in have:
                        have[yy] = {**rec, "_from": "next"}
                print("overview", y, "ok")
                break
            except Exception as e:
                print("overview", y, "failed:", e)
        time.sleep(1)
    return dict(sorted(have.items()))


# ---------------- MPOB monthly OER by state ----------------
def oer(old):
    have = dict(old or {})
    H = {**UA, "X-Requested-With": "XMLHttpRequest"}          # the header MPOB's own page sends with this request
    months = []
    y, m = NOW.year, NOW.month
    for _ in range(36 if not have or not any("st" in v for v in have.values()) else 4):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    for y, m in sorted(months):
        if y < 2024:
            continue
        try:
            d = requests.get("https://prestasisawit.mpob.gov.my/api/oer", params={"year": y, "month": f"{m:02d}", "locale": "en"}, headers=H, timeout=60).json()
        except Exception as e:
            print("oer", y, m, "failed:", e)
            continue
        st, p = d.get("state_data") or [], (d.get("performance_data") or [None])[0]
        if not st or not p:
            continue
        reg = {"pm": [s for s in st if s["negeri"] not in (SABAH, SARAWAK)], "sabah": [s for s in st if s["negeri"] == SABAH], "sarawak": [s for s in st if s["negeri"] == SARAWAK]}
        rec = {"oer": {"my": p["oer_malaysia"], "pm": p["oer_peninsular"], "sabah": p["oer_sabah"], "sarawak": p["oer_sarawak"]}, "mills": p.get("mill_count"),
               "cpo": {k: round(sum(s["cpo_proc"] or 0 for s in v)) for k, v in reg.items()},
               "ffb": {k: round(sum(s["ffb_proc"] or 0 for s in v)) for k, v in reg.items()},
               "st": {s["negeri"]: [s["oer_cpo"], round(s["cpo_proc"] or 0)] for s in st}}   # by state: OER %, CPO tonnes
        have[f"{y}-{m:02d}"] = rec
        time.sleep(1.2)
    return dict(sorted(have.items()))


# ---------------- World Bank fertiliser ----------------
def fert(old):
    import pandas as pd
    page = requests.get("https://www.worldbank.org/en/research/commodity-markets", headers=UA, timeout=60).text
    link = re.search(r'https?://[^"\'\s]+CMO-Historical-Data-Monthly\.xlsx', page).group(0)
    df = pd.read_excel(io.BytesIO(requests.get(link, headers=UA, timeout=120).content), sheet_name="Monthly Prices", header=None)
    hdr = [str(x).replace("*", "").strip() for x in df.iloc[4].tolist()]
    cols = {"urea": "Urea", "potash": "Potassium chloride", "dap": "DAP", "palm": "Palm oil"}
    idx = {k: hdr.index(v) for k, v in cols.items()}
    out = []
    for _, r in df.iloc[6:].iterrows():
        mm = re.fullmatch(r"(\d{4})M(\d{2})", str(r.iloc[0]).strip())
        if not mm or int(mm.group(1)) < 2012:
            continue
        rec = {"m": f"{mm.group(1)}-{mm.group(2)}"}
        for k, j in idx.items():
            v = pd.to_numeric(r.iloc[j], errors="coerce")
            rec[k] = None if pd.isna(v) else round(float(v), 1)
        if rec["palm"] is not None:
            out.append(rec)
    return {"updated": str(df.iloc[3, 0]).replace("Updated on", "").strip(), "rows": out}


# ---------------- SEA: India's imports by origin ----------------
def india_origin(old):
    from pypdf import PdfReader
    src = json.loads((ROOT / "data" / "sea_india_stocks.json").read_text(encoding="utf-8"))["source"]
    if old and old.get("source") == src:
        return old
    t = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(requests.get(src, headers=UA, timeout=120).content)).pages)
    rows = {}
    for c in ("Indonesia", "Malaysia", "Thailand", "Argentina", "Brazil", "China", "Russia", "Ukraine", "UAE", "Nepal", "Others"):
        m = re.search(r"(?m)^\s*" + c + r"\s+((?:(?:[\d,]+|-+)\s+){8}[\d,]+)", t)
        if not m:
            continue
        v = [0 if x.startswith("-") else int(x.replace(",", "")) for x in m.group(1).split()]
        rows[c] = {"olein": v[0], "cpo": v[1], "cpko": v[2], "palm": v[0] + v[1] + v[2], "total": v[8]}
    per = re.search(r"\(?(Nov[\w.']*\s*\d{2}\s*[-–]\s*\w+[.']*\s*\d{2})", src.replace("-", " - ")) or re.search(r"(Nov\.\d\d-\w+\.\d\d)", src)
    return {"source": src, "period": per.group(1) if per else "", "rows": rows}


# ---------------- GAPKI: changes in Indonesia's exports by destination ----------------
def indo_dest(old):
    csvp = ROOT / "data" / "gapki_indonesia.csv"
    import csv as _c
    last = max(_c.DictReader(open(csvp, encoding="utf-8")), key=lambda r: r["month"])
    if old and old.get("source") == last["source"]:
        return old
    s = requests.get(last["source"], headers=UA, timeout=60).text
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)))
    out = []
    for sign, block in re.findall(r"(peningkatan|penurunan) ekspor[^.]*?(?:tujuan|untuk tujuan)(.*?)(?:\.\s|$)", t, re.I):
        for c, kt, pct in re.findall(r"([A-Z][A-Za-z0-9 ]{1,20}?) sebesar (\d[\d.,]*) ribu ton \(([+-−]?\d+(?:[.,]\d+)?)%\)", block):
            ch = float(kt.replace(".", "").replace(",", ".")) * (1 if sign.lower() == "peningkatan" else -1)
            p = abs(float(pct.replace(",", ".").replace("−", "-"))) / 100 * (1 if ch > 0 else -1)
            prev = ch / p if p else None
            out.append({"c": c.strip().replace("dan ", ""), "chg": round(ch), "pct": round(p * 100), "now": round(prev + ch) if prev else None})
    return {"source": last["source"], "month": last["month"], "rows": out}


# ---------------- Malaysia: CPO reference price and export duty ----------------
DUTY_SEED = {   # MPOB circulars as reported by The Star / The Edge (RM per tonne, duty %)
    "2026-01": (3946.17, 9.5), "2026-02": (3846.84, 9.0), "2026-03": (3896.09, 9.0), "2026-06": (4372.64, 10.0),
    "2026-07": (4346.79, 10.0), "2026-08": (4412.19, 10.0), "2026-11": (4323.78, 10.0), "2026-12": (4259.70, 10.0),
}


def duty_band(p):
    """Malaysia's export duty on CPO for a reference price (RM/t): 0% below 2,250, 3% to 2,400, then +0.5% per RM150, 10% above 4,050."""
    if p < 2250:
        return 0.0
    if p <= 2400:
        return 3.0
    if p > 4050:
        return 10.0
    return 4.5 + 0.5 * int((p - 2400.01) // 150)


def my_duty(old):
    log = dict((old or {}).get("log") or {})
    for k, (p, d) in DUTY_SEED.items():
        log.setdefault(k, {"ref": p, "duty": d, "src": "news"})
    try:   # MPOB's palm news page reposts the monthly announcement
        h = requests.get("https://prestasisawit.mpob.gov.my/en/palmnews", headers=UA, timeout=60).text
        for href, title in re.findall(r'href="(https://prestasisawit\.mpob\.gov\.my/en/palmnews/news/\d+)"[^>]*>\s*([^<]*reference price[^<]*)<', h, re.I):
            mm = re.search(r"(" + "|".join(MONTHS) + r")\s+crude palm oil reference price", title, re.I)
            if not mm:
                continue
            mon = MONTHS.index(mm.group(1).lower()) + 1
            yr = NOW.year + (1 if mon < NOW.month - 6 else 0)
            key = f"{yr}-{mon:02d}"
            if key in log:
                continue
            art = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", requests.get(href, headers=UA, timeout=60).text))
            pm = re.search(r"reference price of RM\s?([\d,]+(?:\.\d+)?)", art)
            if pm:
                p = float(pm.group(1).replace(",", ""))
                log[key] = {"ref": p, "duty": duty_band(p), "src": href}
                print("new Malaysia duty month", key, p)
    except Exception as e:
        print("duty news failed:", e)
    return {"log": dict(sorted(log.items())), "bands": "0% below RM2,250; 3% RM2,250-2,400; then +0.5% per RM150 band; 9.5% RM3,901-4,050; 10% above RM4,050"}


def main():
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    out = dict(old)
    for key, fn in (("annual", annual), ("oer", oer), ("fert", fert), ("india", india_origin), ("indo", indo_dest), ("duty", my_duty)):
        try:
            out[key] = fn(old.get(key))
        except Exception as e:
            print(key, "failed, keeping last data:", e)
    out["updated"] = NOW.strftime("%Y-%m-%d %H:%M UTC")
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print("wrote", OUT, {k: (len(v) if isinstance(v, dict) else "") for k, v in out.items() if k != "updated"})


if __name__ == "__main__":
    main()
