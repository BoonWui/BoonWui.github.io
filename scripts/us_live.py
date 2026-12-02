"""Live prices for the US Market Connections page: data/us_live.json.

During the US session (9:30 to 16:00 New York time, weekdays) this saves, every 10 minutes, the last price and
day change of the 100 stocks on the page, the S&P 500, Nasdaq-100 and Dow, the dollar index, oil and gold, from
Sina Finance's public quote feed (the browser cannot read it directly, so this job copies it to the site).
One GitHub job runs the whole session and starts its own successor near the 6-hour limit.
Run: python scripts/us_live.py   (ONCE=1 for a single snapshot)
"""
import datetime as dt
import json
import os
import subprocess
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "us_live.json"
ET = ZoneInfo("America/New_York")
LIMIT = dt.timedelta(hours=5, minutes=40)
EVERY = 600
H = {"Referer": "https://finance.sina.com.cn/", "User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}
IDX = {"spx": "gb_$inx", "ndx": "gb_$ndx", "dji": "gb_$dji"}
FAC = {"dxy": "DINIW", "oil": "hf_CL", "gold": "hf_GC"}


def code(sym):
    return "gb_" + sym.lower().replace(".", "$").replace("-", "$")


def fetch(codes):
    out = {}
    for i in range(0, len(codes), 120):
        r = requests.get("https://hq.sinajs.cn/list=" + ",".join(codes[i:i + 120]), headers=H, timeout=40)
        r.encoding = "gbk"
        for line in r.text.splitlines():
            if '="' in line:
                out[line.split("=")[0].replace("var hq_str_", "").strip()] = line.split('"')[1].split(",")
    return out


def snapshot():
    U = json.loads((ROOT / "data" / "us_connections.json").read_text(encoding="utf-8"))
    syms = [x["s"] for x in U["stocks"]]
    raw = fetch([code(s) for s in syms] + list(IDX.values()) + list(FAC.values()))
    st = {}
    for s in syms:
        f = raw.get(code(s))
        try:
            last, prev = float(f[1]), float(f[26])
            if last > 0 and prev > 0:
                st[s] = {"last": last, "pct": round((last / prev - 1) * 100, 3), "t": f[3]}
        except Exception:
            pass
    idx = {}
    for k, c in IDX.items():
        f = raw.get(c)
        try:
            last, prev = float(f[1]), float(f[26])
            idx[k] = {"last": last, "prev": prev, "chg": round(last - prev, 2), "pct": round((last / prev - 1) * 100, 3), "t": f[3]}
        except Exception:
            pass
    fac = {}
    f = raw.get(FAC["dxy"])
    try:
        fac["dxy"] = {"last": float(f[8] or f[1]), "prev": float(f[3]), "t": f[0]}
    except Exception:
        pass
    for k in ("oil", "gold"):
        f = raw.get(FAC[k])
        try:
            fac[k] = {"last": float(f[0]), "prev": float(f[7]), "t": f[6]}
        except Exception:
            pass
    for v in fac.values():
        v["pct"] = round((v["last"] / v["prev"] - 1) * 100, 3) if v.get("prev") else None
    return st, idx, fac


def save(msg):
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    sh = lambda *c: subprocess.run(c, cwd=ROOT, capture_output=True, text=True)
    sh("git", "add", "data/us_live.json")
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    sh("git", "commit", "-m", msg)
    for _ in range(5):
        if sh("git", "pull", "--rebase", "-q").returncode == 0 and sh("git", "push", "-q").returncode == 0:
            return
        time.sleep(10)


def chain():
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if repo and token:
        r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/update-us-live.yml/dispatches",
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, json={"ref": "main"}, timeout=60)
        print("started the next job" if r.status_code == 204 else f"chain failed: HTTP {r.status_code}")


def round_once():
    now = dt.datetime.now(ET)
    try:
        st, idx, fac = snapshot()
    except Exception as e:
        print("snapshot failed:", e)
        return
    if "spx" not in idx:
        print("no index quote")
        return
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    day = now.strftime("%Y-%m-%d")
    ticks = old.get("ticks", []) if old.get("day") == day else []
    t = now.strftime("%H:%M")
    if not ticks or ticks[-1][0] != t:
        ticks.append([t, idx["spx"]["last"], idx.get("ndx", {}).get("last")])
    res = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "et": now.strftime("%Y-%m-%d %H:%M"), "day": day,
           "idx": idx, "fac": fac, "stocks": st, "ticks": ticks[-60:]}
    OUT.write_text(json.dumps(res, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{t} ET S&P 500 {idx['spx']['last']:.2f} ({idx['spx']['pct']:+.2f}%), {len(st)} stocks")
    save(f"US live {t} ET")


def main():
    t0 = dt.datetime.now(dt.timezone.utc)
    if os.environ.get("ONCE"):
        round_once()
        return
    while True:
        now = dt.datetime.now(ET)
        mins = now.hour * 60 + now.minute
        if now.weekday() >= 5 or mins > 16 * 60 + 5:
            round_once()
            return
        if mins >= 9 * 60 + 30:
            round_once()
        if dt.datetime.now(dt.timezone.utc) - t0 > LIMIT:
            chain()
            return
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
