"""India's monthly vegetable oil imports from the Solvent Extractors' Association of India (SEA) circulars.

SEA publishes "Import of Veg. Oils" each month around the 13th-16th as a PDF circular. This script:
  1. finds the newest circular through SEA's public WordPress media list,
  2. reads the "Import of Palm Oil & Soft Oil (Ratio)" table (palm, soybean, sunflower, rape, soft total, total),
  3. appends any month not yet in data/sea_india_imports.csv (and corrects revised months of the same oil year),
  4. saves the port + pipeline stock figures to data/sea_india_stocks.json,
  5. refreshes the source line and the stocks sentence on india-imports/index.html.
Does nothing if the newest circular is already in the file, and never writes rows that fail the sum checks.
"""
import csv
import io
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "sea_india_imports.csv"
STOCKS = ROOT / "data" / "sea_india_stocks.json"
PAGE = ROOT / "india-imports" / "index.html"
UA = {"User-Agent": "Mozilla/5.0 (compatible; palm-oil-monitor; +https://github.com/BoonWui/BoonWui.github.io)"}
MEDIA = "https://seaofindia.com/wp-json/wp/v2/media?search=Import%20of%20Veg&per_page=10&orderby=date&order=desc"
MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def n(s):
    return 0 if s.startswith("-") else int(s.replace(",", ""))


def ab(ym):
    """Month abbreviation as SEA writes it: Sept for September, else three letters."""
    m = int(ym[5:])
    return "Sept" if m == 9 else FULL[m - 1][:3]


def latest_circular():
    items = requests.get(MEDIA, headers=UA, timeout=60).json()
    pdfs = [i for i in items if i.get("source_url", "").lower().endswith(".pdf") and re.search(r"import-of-veg", i["source_url"], re.I)]
    if not pdfs:
        raise SystemExit("no import circular found on SEA")
    pdfs.sort(key=lambda i: i["date"], reverse=True)
    return pdfs[0]["source_url"]


def parse(text):
    t = re.sub(r"[ \t]+", " ", text.replace("’", "'"))
    t = re.sub(r"(\d),\s+(\d)", r"\1,\2", t)        # pypdf splits numbers: "2, 311,000"
    t = re.sub(r"\b1\s+st\b", "1st", t)               # and ordinals: "1 st"
    i = t.find("Palm Oil & Soft Oil (Ratio)")
    if i < 0:
        raise ValueError("ratio table not found")
    block = t[i:i + 6000]
    lab = re.compile(r"(Nov|Dec|Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct)[.,']*\s*,?\s*(20\d\d)")
    marks = list(lab.finditer(block))
    rows = {}
    for k, m in enumerate(marks):
        seg = block[m.end(): marks[k + 1].start() if k + 1 < len(marks) else m.end() + 400]
        seg = seg.split("Nov'")[0]   # stop before the year totals
        toks = [x for x in re.findall(r"\d[\d,]*%?|-{2,}", seg) if not x.endswith("%")]
        if len(toks) < 7:
            continue
        palm, soy, sun, rape, oth, soft, tot = [n(x) for x in toks[:7]]
        if palm + soft != tot or soy + sun + rape + oth != soft:
            continue
        ym = f"{m.group(2)}-{MON[m.group(1)[:3].lower()]:02d}"
        rows[ym] = {"palm_t": palm, "soybean_t": soy, "sunflower_t": sun, "rapeseed_other_t": rape + oth, "soft_total_t": soft, "edible_total_t": tot}
    st = {}
    t = re.sub(r"\s+", " ", t)
    m = re.search(r"stock as on 1st (\w+)[.,\s]*(20\d\d) reported at ([\d,]+) tons compared to ([\d,]+) tons", t.replace("\n", " "))
    if m:
        st = {"month": f"{m.group(2)}-{MON[m.group(1)[:3].lower()]:02d}", "total_t": n(m.group(3)), "prev_total_t": n(m.group(4))}
        mp = re.search(r"at various ports is provisionally estimated at ([\d,]+) tons", t.replace("\n", " "))
        mq = re.search(r"are estimated at ([\d,]+) tonnes", t.replace("\n", " "))
        if mp: st["ports_t"] = n(mp.group(1))
        if mq: st["pipeline_t"] = n(mq.group(1))
    return rows, st


def main():
    url = latest_circular()
    have = list(csv.DictReader(open(CSV, encoding="utf-8")))
    if any(url in r["source"] for r in have):
        print("already have", url)
        return
    pdf = requests.get(url, headers=UA, timeout=120).content
    text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf)).pages)
    rows, st = parse(text)
    if not rows:
        raise SystemExit("could not read the monthly table; SEA may have changed the layout")
    ec = re.search(r"EC-?\s?(\d+)[- ]dt\.?-?([\d.]+)", url)
    dt = ec.group(2).strip(".") if ec else ""
    span = f"{ab(min(rows))} {min(rows)[2:4]}-{ab(max(rows))} {max(rows)[2:4]}"
    src = f"SEA EC-{ec.group(1) if ec else '?'} dt. {dt} ({span}), {url}"
    by = {r["month"]: r for r in have}
    added, changed = [], []
    for ym, v in sorted(rows.items()):
        new = {"month": ym, **{k: str(x) for k, x in v.items()}, "source": src}
        if ym not in by:
            by[ym] = new; added.append(ym)
        elif any(by[ym][k] != new[k] for k in v):
            by[ym] = new; changed.append(ym)
    fields = list(have[0].keys())
    with open(CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for ym in sorted(by):
            w.writerow({k: by[ym][k] for k in fields})
    if st:
        st.update({"source": url, "checked": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
        STOCKS.write_text(json.dumps(st, indent=1), encoding="utf-8")
    # page text: newest circular link and the stocks sentence
    s = PAGE.read_text(encoding="utf-8")
    last = max(rows)
    lo, hi = min(rows), max(rows)
    period = f"{ab(lo)} {lo[:4]}–{ab(hi)} {hi[:4]}"
    links = list(re.finditer(r'<a href="https://seaofindia\.com/wp-content/uploads/[^"]+">EC-\d+, [^<]+</a> \(Nov \d{4}–[A-Za-z]+ \d{4}\)', s))
    d = datetime.strptime(dt, "%d.%m.%Y") if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", dt) else None
    if links and lo[:4] in links[-1].group(0):
        L = links[-1]
        s = s[:L.start()] + f'<a href="{url}">EC-{ec.group(1)}, {d.day if d else ""} {d.strftime("%b %Y") if d else ""}</a> ({period})' + s[L.end():]
        s = re.sub(r"(non-edible imports \(mainly PFAD and stearin\) were about [\d.]+ million tonnes over )Nov \d{4}–[A-Za-z]+ \d{4}", r"\g<1>" + period, s)
    if st.get("total_t"):
        m = int(st["month"][5:]) - 1
        chg = st["total_t"] - st["prev_total_t"]
        extra = f" (ports {st['ports_t'] / 1e6:.2f} million, pipeline {st['pipeline_t'] / 1e6:.2f} million)" if "ports_t" in st and "pipeline_t" in st else ""
        sent = (f'SEA also reported edible oil stocks at ports and in the pipeline of {st["total_t"] / 1e6:.2f} million tonnes on 1 {FULL[m]} {st["month"][:4]}, '
                f'{"up" if chg >= 0 else "down"} {abs(chg):,} tonnes from a month earlier{extra}.')
        s = re.sub(r"SEA also reported edible oil stocks at ports and in the pipeline of [^<]*\.", sent, s, count=1)
    PAGE.write_text(s, encoding="utf-8")
    print("circular", url, "added", added, "revised", changed, "stocks", st.get("month"))


if __name__ == "__main__":
    sys.exit(main())
