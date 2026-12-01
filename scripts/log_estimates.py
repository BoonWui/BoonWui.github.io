"""Save the Palm Oil Market Monitor's estimates before the official figures arrive, so the page can show a track record.

data/estimate_log.json keeps
  indonesia: one entry per (month estimated, data it was based on): the monthly estimate the page shows for months
             GAPKI has not published (production held at the last month; exports and domestic use = 3-month averages;
             stocks = the balance). Same rule as palm-oil-monitor/index.html.
  year:      the full-year production projection for Malaysia (MPOB) and Indonesia (GAPKI, CPO + PKO), one entry each
             time new monthly data changes it. Same rule as the page's "year so far" section.
Malaysia's monthly nowcast has its own log (data/mpob_nowcast_log.json).
Entries are only ever added, never changed, so the record cannot be edited after the fact.

Run: python scripts/log_estimates.py
"""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "estimate_log.json"
GAPKI_YEAR = {"2024": 52762, "2025": 56553}   # GAPKI annual production, CPO + PKO (Nov-Dec 2025 monthly were never published)


def add(ym, k):
    y, m = map(int, ym.split("-"))
    m += k
    while m < 1:
        m += 12; y -= 1
    while m > 12:
        m -= 12; y += 1
    return f"{y}-{m:02d}"


def main():
    now = datetime.now(timezone.utc)
    today, this_m = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {}
    log.setdefault("indonesia", [])
    log.setdefault("year", [])
    num = lambda x: int(x) if x not in (None, "") else None
    G = {r["month"]: {"prod": num(r["production_cpo_pko_kt"]), "exp": num(r["exports_kt"]), "dom": num(r["domestic_kt"]), "stock": num(r["end_stocks_kt"])}
         for r in csv.DictReader(open(ROOT / "data" / "gapki_indonesia.csv", encoding="utf-8"))}
    full = [m for m in sorted(G) if all(G[m][k] is not None for k in ("prod", "exp", "dom", "stock"))]
    L = full[-1]
    avg3 = lambda k: (lambda w: sum(w) / 3 if all(v is not None for v in w) else None)([G.get(add(L, -i), {}).get(k) for i in range(3)])
    have = {(e["month"], e["basedOn"]) for e in log["indonesia"]}
    for h in (1, 2):
        m = add(L, h)
        if m >= this_m or (m, L) in have:
            continue
        p, e, d = G[L]["prod"], avg3("exp"), avg3("dom")
        if e is None or d is None:
            continue
        log["indonesia"].append({"month": m, "basedOn": L, "made": today, "prod": p, "exp": round(e), "dom": round(d),
                                 "stock": round(G[L]["stock"] + h * (p - e - d))})
        print("logged Indonesia estimate", m, "from data to", L)

    # full-year production projection (thousand tonnes)
    mon = json.loads((ROOT / "palm-oil-monitor" / "data.json").read_text(encoding="utf-8"))
    M = {r["month"]: r for r in mon["mpob"]}
    mL = max(M)
    Y = mL[:4]
    y0 = str(int(Y) - 1)
    try:
        nc = [x for x in json.loads((ROOT / "data" / "mpob_nowcast_log.json").read_text(encoding="utf-8")) if x["month"] == add(mL, 1)]
    except Exception:
        nc = []

    def project(get, last, fc, ly_total):
        lm = int(last[5:])
        ytd = sum(get(f"{Y}-{i:02d}") or 0 for i in range(1, lm + 1))
        ytdp = sum(get(f"{y0}-{i:02d}") or 0 for i in range(1, lm + 1))
        known = [get(f"{y0}-{i:02d}") for i in range(1, 13)]
        miss = [i for i, v in enumerate(known) if v is None]
        fill = (ly_total - sum(v for v in known if v)) / len(miss) if miss and ly_total else 0
        ratio = ytd / ytdp if ytdp else 1
        tot = ytd
        for i in range(lm + 1, 13):
            k = f"{Y}-{i:02d}"
            tot += fc[k] if k in fc else (known[i - 1] if known[i - 1] is not None else fill) * ratio
        return round(tot)

    my = project(lambda m: M[m]["prod"] / 1e3 if m in M else None, mL, {x["month"]: x["est"]["prod"] / 1e3 for x in nc}, None)
    idL = max(m for m in G if m.startswith(Y) and G[m]["prod"] is not None)
    idp = project(lambda m: G[m]["prod"] if m in G and G[m]["prod"] is not None else None, idL, {}, GAPKI_YEAR.get(y0))
    last = [e for e in log["year"] if e["year"] == Y]
    if not last or (last[-1]["myTo"], last[-1]["idTo"], last[-1].get("myNowcast")) != (mL, idL, bool(nc)):
        log["year"].append({"year": Y, "made": today, "myTo": mL, "idTo": idL, "myNowcast": bool(nc), "my": my, "id": idp, "both": my + idp})
        print("logged full-year projection", Y, my, idp)
    log["updated"] = now.strftime("%Y-%m-%d %H:%M UTC")
    LOG.write_text(json.dumps(log, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
