"""Daily health check. Exits with an error when a feed is stale, a job keeps failing or a link is broken,
so GitHub emails the repository owner (only them). Run: python scripts/check_health.py
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime.now(timezone.utc)


def load(p):
    return json.loads((ROOT / p).read_text(encoding="utf-8"))


def age_days(stamp):
    s = stamp.replace(" UTC", "+00:00").replace(" ", "T")
    if len(s) == 10:
        s += "T00:00:00+00:00"
    return (NOW - datetime.fromisoformat(s)).total_seconds() / 86400


def last_value_date(d, key):
    return max(day for day, v in zip(d["dates"], d[key]) if v is not None)


def months_back(n):
    y, m = NOW.year, NOW.month - n
    while m <= 0:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}"


def main():
    rows, problems = [], []

    def check(name, ok, detail):
        rows.append(("OK" if ok else "PROBLEM", name, detail))
        if not ok:
            problems.append(f"{name}: {detail}")

    p = load("palm-oil-monitor/data.json")
    check("Palm Oil Monitor rebuild", age_days(p["built"]) <= 25, f"built {p['built']}")
    mp = p["mpob"][-1]["month"]
    need = months_back(1) if NOW.day >= 15 else months_back(2)
    check("MPOB data (auto-fetched)", mp >= need, f"data to {mp}; expected {need} — the MPOB fetch job may have failed; check Actions or ask Claude")
    for d, name in (("bursa-monitor", "Bursa"), ("sp500-monitor", "S&P 500")):
        x = load(f"{d}/data.json")
        check(f"{name} daily history", age_days(x["built"]) <= 4, f"built {x['built']}, close of {x['dates'][-1]}")
    # data updated by hand: remind when a new release is probably out (GitHub emails the owner)
    import csv as _csv
    def csv_last(path, col="month"):
        with open(ROOT / path, encoding="utf-8") as f:
            return max(r[col] for r in _csv.DictReader(f))
    g = csv_last("data/gapki_indonesia.csv")
    check("GAPKI Indonesia (auto)", g >= months_back(3), f"data to {g}; GAPKI publishes about 2 months after the month and the daily palm job reads it - if stale, the release wording may have changed (see the job log) or GAPKI is late")
    sm = csv_last("data/sea_india_imports.csv")
    check("SEA India imports (auto)", sm >= months_back(2 if NOW.day >= 20 else 3), f"data to {sm}; SEA publishes mid-month and the SEA job reads it - if stale, the circular layout may have changed: ask Claude")
    sd = csv_last("data/sea_daily_prices.csv", "date")
    check("SEA India daily rates", age_days(sd) <= 6, f"rates of {sd}")
    it = load("data/india_import_terms.json")
    check("India duty & tariff value (SEA PDFs)", age_days(it.get("checked", "2000-01-01")) <= 10 and bool(it.get("tariff_history")),
          f"duty {it['duty']['cpo'] * 100:g}% from {it.get('duty_effective')}, tariff value ${it['tariff_value_usd']['cpo']} from {it.get('tariff_effective')}, last read {it.get('checked')}; if stale, SEA may have changed its PDF layout - ask Claude")
    im = load("data/import_margins.json")
    im_last = im["india"][-1][0] if im.get("india") else "2000-01-01"
    cn_last = im["china"][-1][0] if im.get("china") else "2000-01-01"
    check("Palm import margins (India, China)", age_days(im_last) <= 6 and age_days(cn_last) <= 6, f"India to {im_last}, China to {cn_last}")
    BIODIESEL_CHECKED = "2026-11-10"   # update when the biodiesel page's policy facts are re-checked
    oi = load("data/open_interest.json")
    oi_last = min((v["rows"][-1][0] for v in oi["products"].values() if v.get("rows")), default="2000-01-01")
    check("Open interest (Dalian, Zhengzhou)", age_days(oi_last) <= 5 and len(oi["products"]) == 3, f"daily totals to {oi_last} for {', '.join(sorted(oi['products']))}")
    check("Biodiesel policy facts (by hand)", age_days(BIODIESEL_CHECKED) <= 120, f"last checked {BIODIESEL_CHECKED} - ask Claude to re-check mandates")
    u = load("data/usda_palm_psd.json")
    check("USDA palm oil balance", u["as_of"] >= months_back(2), f"USDA report of {u['as_of']}")
    w = load("weather-monitor/data.json")
    check("Plantation weather", age_days(w["built"]) <= 3, f"built {w['built']}")
    e = load("energy-monitor/data.json")
    check("Energy and ringgit job", age_days(e["built"]) <= 3, f"built {e['built']}")
    check("Brent and diesel (EIA)", age_days(last_value_date(e, "brent")) <= 10, f"prices to {last_value_date(e, 'brent')}")
    check("USD/MYR (Bank Negara)", age_days(last_value_date(e, "usdmyr")) <= 6, f"rate for {last_value_date(e, 'usdmyr')}")

    # DCE palm oil broker rankings (daily job, Sina): newest ranking day across the contracts
    dce = load("data/dce_palm_positions.json")
    dce_last = max((d for c in dce["contracts"].values() for d, v in c["days"].items() if v), default="2000-01-01")
    check("DCE palm broker positions", age_days(dce_last) <= 5,
          f"rankings to {dce_last} (updated {dce['updated']}); China holidays such as Golden Week can pause it")
    op = load("data/dce_options.json")
    op_last = max(op["products"]["p"]["days"])
    check("DCE options (call/put)", age_days(op_last) <= 5, f"data to {op_last}")
    fc = load("data/bmd_fcpo.json")
    check("BMD FCPO prices", age_days(fc["bars"][-1][0]) <= 4, f"prices to {fc['bars'][-1][0]} (updated {fc['updated']})")
    # CFTC / ICE managed money (weekly job): Tuesday data, out Friday; allow for US holiday delays
    cf = load("data/cftc_managed_money.json")
    check("CFTC fund positions", age_days(cf["latest"]) <= 13, f"report of {cf['latest']} (checked {cf['updated']})")
    ice_last = min((m["hist"][-1][0] if m["hist"] else "2000-01-01") for m in cf["markets"] if m["source"] != "CFTC")
    check("ICE Brent / Gasoil positions", age_days(ice_last) <= 35, f"ICE file to {ice_last}; ICE updates its free history file only every few weeks (last 6 Nov 2026)")

    # Trading plans used for live orders: SPY option chain (weekday job) and the ETF month-end plan (weekday job)
    pw = load("data/putwrite.json")
    check("Put-Write SPY options", age_days(pw["updated"]) <= 4, f"chain updated {pw['updated']}; the page warns when quotes are over 8 weekday hours old")
    # The pages list US jobs / Fed / CPI dates by hand; warn a week before the list runs out
    import re
    ev = re.findall(r"\['(\d{4}-\d{2}-\d{2})', '[^']+'\]", (ROOT / "put-write/index.html").read_text(encoding="utf-8").split("var EVENTS", 1)[-1].split(";", 1)[0])
    ev_last = max(ev) if ev else "2000-01-01"
    check("US event dates (Put-Write, Trading Desk)", -age_days(ev_last) >= 7, f"last listed release {ev_last}; add the next month's jobs report, Fed decision and CPI dates (bls.gov/schedule, federalreserve.gov) to put-write and trading-desk")
    et = load("data/etf_trend.json")
    check("ETF Trend prices", age_days(et["updated"]) <= 4, f"prices updated {et['updated']}")
    so = load("data/stock_odds.json")
    check("US Stock Odds Desk record", age_days(so["updated"][:10]) <= 4, f"record updated {so['updated']}; references for {so.get('refsDay')}")
    sb = load("data/stock_bot.json")
    check("Stock Paper Bot closes", age_days(sb["last"]) <= 5, f"closes to {sb['last']} (updated {sb['updated']}); the bot's paper record stops while this is stale")

    # Every page on the site answers (each folder with an index.html, linked from the home page or not)
    try:
        dirs = sorted(p.parent.relative_to(ROOT).as_posix() for p in ROOT.glob("*/index.html")
                      if not p.parent.name.startswith((".", "_")) and p.parent.name not in ("tests", "scripts", "data", "assets"))
        def status(d):
            for _ in range(2):
                try:
                    r = requests.get(f"https://boonwui.github.io/{d}/", timeout=30, headers={"User-Agent": "boonwui-health-check"})
                    if r.status_code == 200 and len(r.text) > 500:
                        return None
                    err = f"HTTP {r.status_code}"
                except requests.RequestException as e:
                    err = e.__class__.__name__
            return f"{d}/ ({err})"
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            down = [x for x in ex.map(status, dirs) if x]
        check("Every page loads", not down, f"{len(dirs) - len(down)} of {len(dirs)} pages OK" + ("; DOWN: " + ", ".join(down) if down else ""))
    except Exception as e:
        check("Every page loads", False, f"page check could not run: {e}")

    # Broken links on the live site (see check_links.py: own pages strictly, other sites only when clearly gone)
    try:
        from check_links import find_broken, short
        pages, n, bad = find_broken()
        check("Links on the live site", not bad,
              f"{pages} pages, {n} links checked" + "".join(f"; BROKEN {c}: {short(u)} (on {short(on[0])})" for u, c, on in bad[:10]))
    except Exception as e:  # the crawl itself failed (network); report but don't hide the other checks
        check("Links on the live site", False, f"link check could not run: {e}")

    # Jobs whose last two runs both failed (one failure usually fixes itself on the next run)
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if repo and token:
        r = requests.get(f"https://api.github.com/repos/{repo}/actions/runs", params={"per_page": 100},
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, timeout=60)
        runs = {}
        for run in r.json().get("workflow_runs", []):
            if run["status"] == "completed" and run["name"] != "Data health check":
                runs.setdefault(run["name"], []).append(run["conclusion"])
        for name, res in sorted(runs.items()):
            done = [c for c in res if c != "cancelled"]
            check(f"Job: {name}", not (len(done) >= 2 and done[0] == "failure" and done[1] == "failure"), "last results: " + ", ".join(done[:3]))

    lines = ["| Status | Feed | Detail |", "| --- | --- | --- |"] + [f"| {s} | {n} | {d} |" for s, n, d in rows]
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Data health\n\n" + "\n".join(lines) + "\n")
    print("\n".join(lines))
    if problems:
        print("\nPROBLEMS:\n- " + "\n- ".join(problems))
        sys.exit(1)
    print("\nAll feeds on time and all links working.")


if __name__ == "__main__":
    main()
