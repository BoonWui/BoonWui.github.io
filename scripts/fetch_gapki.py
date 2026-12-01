"""Indonesia's monthly palm oil balance from GAPKI's press releases (gapki.id), added to data/gapki_indonesia.csv.

GAPKI publishes about two months after the month. This script reads its news feed, opens recent release posts,
and takes the month's figures (thousand tonnes, CPO + PKO as GAPKI headlines them):
  1. from the release's table when there is one (columns such as "2026SEP"; also fixes the prior month if revised),
  2. otherwise from the standard sentences ("Produksi CPO bulan September 2026 mencapai 5.467 ribu ton", ...).
A month is written only when production, exports, domestic use and stocks are all found and they balance with the
previous month's stock (within 80 kt, imports are a few kt). Anything else is printed and skipped, so the daily
health check flags Indonesia as stale instead of the site showing a wrong number.

Run: python scripts/fetch_gapki.py        (DRY=1 prints without writing)
"""
import csv
import html
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data" / "gapki_indonesia.csv"
UA = {"User-Agent": "Mozilla/5.0 (compatible; palm-oil-monitor; +https://github.com/BoonWui/BoonWui.github.io)"}
BUL = {"januari": 1, "februari": 2, "maret": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7, "agustus": 8, "september": 9,
       "oktober": 10, "november": 11, "nopember": 11, "desember": 12}
ENG = {m: i + 1 for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
ENG.update({"MEI": 5, "AGU": 8, "AGS": 8, "OKT": 10, "DES": 12})
MRE = "(" + "|".join(BUL) + ")"
NUM = r"(\d{1,2}[.,]\d{3}|\d{3,4})"


def n(s):
    return int(re.sub(r"[.,]", "", s))


def page(url):
    s = requests.get(url, headers=UA, timeout=60).text
    s = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)
    return s


def plain(s):
    t = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", t).replace("JuIi", "Juli")


def from_table(s):
    """{ 'YYYY-MM': {...} } for every single-month column in the release table."""
    i = s.find("<table")
    if i < 0:
        return {}
    t = s[i:s.find("</table>", i)]
    rows = [[plain(c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr.*?</tr>", t, re.S)]
    if not rows:
        return {}
    head = rows[0]
    cols = {}
    for j, h in enumerate(head):
        m = re.fullmatch(r"(20\d\d)\s*([A-Za-z]{3})", h.replace(" ", ""))
        if m and m.group(2).upper() in ENG:
            cols[j] = f"{m.group(1)}-{ENG[m.group(2).upper()]:02d}"
    want = {"prod": r"^TOTAL PRODUKSI", "cpo": r"^PRODUKSI CPO", "imp": r"^IMPOR", "dom": r"^TOTAL KONSUMSI", "exp": r"^TOTAL EKSPOR", "stock": r"^STOK AKHIR", "open": r"^STOK AWAL"}
    out = {ym: {} for ym in cols.values()}
    for r in rows[1:]:
        if not r:
            continue
        for k, pat in want.items():
            if re.search(pat, r[0], re.I):
                for j, ym in cols.items():
                    if j < len(r) and re.fullmatch(r"[\d.,]+", r[j]):
                        out[ym][k] = n(r[j])
    return out


def from_text(t):
    """The month's figures from GAPKI's standard sentences."""
    low = t.lower()
    m = re.search(r"produksi cpo (?:pada )?(?:bulan )?" + MRE + r"\s+(20\d\d)\s+mencapai\s+" + NUM, low)
    if not m:
        return None, {}
    ym = f"{m.group(2)}-{BUL[m.group(1)]:02d}"
    mon, yr = m.group(1), m.group(2)
    r = {"cpo": n(m.group(3))}
    pats = {
        "prod": r"total produksi cpo\s*(?:\+|dan)\s*pko (?:pada )?(?:bulan )?" + mon + r"\s+" + yr + r"\s+mencapai\s+" + NUM,
        "dom": r"total konsumsi dalam negeri (?:pada )?(?:bulan )?" + mon + r"\s+" + yr + r"\s+mencapai\s+" + NUM,
        "exp": r"total ekspor produk sawit (?:pada )?(?:bulan )?" + mon + r"\s+" + yr + r"\s+mencapai\s+" + NUM,
        "stock": r"stok akhir[^.]{0,80}?(?:sebesar|menjadi|mencapai|tercatat sebesar|tercatat)\s+" + NUM,
    }
    for k, p in pats.items():
        mm = re.search(p, low)
        if mm:
            r[k] = n(mm.group(1))
    return ym, r


def candidates():
    """Release posts from the last ~80 days of GAPKI's feed."""
    out, cutoff = [], datetime.now(timezone.utc) - timedelta(days=80)
    for p in (1, 2, 3):
        try:
            root = ET.fromstring(requests.get(f"https://gapki.id/feed/?paged={p}", headers=UA, timeout=60).content)
        except Exception as e:
            print("feed page", p, "failed:", e)
            continue
        for it in root.iter("item"):
            link, title = it.findtext("link") or "", (it.findtext("title") or "").lower()
            try:
                when = datetime.strptime(it.findtext("pubDate") or "", "%a, %d %b %Y %H:%M:%S %z")
            except ValueError:
                continue
            if when < cutoff or "posisi-harga" in link:
                continue
            if re.search(r"ekspor|stok|produksi|kinerja|konsumsi", title + " " + link):
                out.append(link)
    return list(dict.fromkeys(out))


def main():
    dry = os.environ.get("DRY")
    rows = list(csv.DictReader(open(CSV, encoding="utf-8")))
    fields = list(rows[0].keys())
    by = {r["month"]: r for r in rows}
    stock = lambda ym: int(by[ym]["end_stocks_kt"]) if ym in by and by[ym]["end_stocks_kt"] else None
    prev_m = lambda ym: f"{int(ym[:4]) - 1}-12" if ym.endswith("-01") else f"{ym[:4]}-{int(ym[5:]) - 1:02d}"
    changed = []
    for url in candidates():
        try:
            s = page(url)
        except Exception as e:
            print("could not open", url, e)
            continue
        tab = from_table(s)
        ym, txt = from_text(plain(s))
        found = dict(tab)
        if ym:
            found[ym] = {**txt, **found.get(ym, {})}   # the table wins where both give a number
        for m, v in sorted(found.items()):
            need = ("prod", "exp", "dom", "stock")
            if not all(k in v for k in need):
                if m not in by:
                    print(f"{m}: incomplete in {url}: {v}")
                continue
            ps = v.get("open") or stock(prev_m(m))
            if ps is not None:
                gap = ps + v["prod"] + v.get("imp", 0) - v["exp"] - v["dom"] - v["stock"]
                if abs(gap) > 80:
                    print(f"{m}: figures do not balance (off by {gap} kt) in {url}; skipped")
                    continue
            new = {"month": m, "production_cpo_pko_kt": str(v["prod"]), "cpo_kt": str(v.get("cpo", "")), "exports_kt": str(v["exp"]),
                   "domestic_kt": str(v["dom"]), "end_stocks_kt": str(v["stock"]), "source": url,
                   "note": "" if m not in by or not by[m].get("note") else by[m]["note"]}
            old = by.get(m)
            if old and all(old[k] == new[k] for k in ("production_cpo_pko_kt", "exports_kt", "domestic_kt", "end_stocks_kt")):
                continue
            if old and old["source"] != url and m != max(found):
                new["note"] = (old.get("note") + "; " if old.get("note") else "") + f"revised in {url.rstrip('/').split('/')[-1][:40]}"
                new["source"] = old["source"]
            print(("revised " if old else "added ") + m, new)
            by[m] = new
            changed.append(m)
    if changed and not dry:
        with open(CSV, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            for m in sorted(by):
                w.writerow({k: by[m].get(k, "") for k in fields})
    print("GAPKI: latest month", max(by), "; changed", changed or "nothing")


if __name__ == "__main__":
    sys.exit(main())
