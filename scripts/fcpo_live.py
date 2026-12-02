"""Live FCPO and its daily movers for the Palm Oil Connections page: data/fcpo_live.json.

During Bursa Malaysia's session (about 10:30 to 18:00 Malaysia time, weekdays) this saves, every 10 minutes:
FCPO third month, Dalian palm olein and soybean oil, Zhengzhou rapeseed oil, CBOT soybean oil, Brent, and the
ringgit, yuan and rupiah, each with its last price, the previous close or settlement and the change. Prices come
from Sina Finance's public quote feed (the browser cannot read it directly, so this job copies it to the site).
One GitHub job runs the whole session and starts its own successor near the 6-hour limit.
Run: python scripts/fcpo_live.py   (ONCE=1 for a single snapshot)
"""
import datetime as dt
import json
import os
import subprocess
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "fcpo_live.json"
MYT = dt.timezone(dt.timedelta(hours=8))
LIMIT = dt.timedelta(hours=5, minutes=40)
EVERY = 600      # seconds between snapshots
H = {"Referer": "https://finance.sina.com.cn/", "User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}
# key: (sina code, name, unit, kind) - kind decides which fields hold last and previous close
ITEMS = {
    "fcpo": ("hf_FCPO", "FCPO (Bursa, 3rd month)", "RM/t", "hf"),
    "p": ("nf_P0", "Dalian palm olein", "¥/t", "nf"),
    "y": ("nf_Y0", "Dalian soybean oil", "¥/t", "nf"),
    "oi": ("nf_OI0", "Zhengzhou rapeseed oil", "¥/t", "nf"),
    "bo": ("hf_BO", "CBOT soybean oil", "¢/lb", "hf"),
    "brent": ("hf_OIL", "Brent crude", "$/bbl", "hf"),
    "myr": ("fx_susdmyr", "USD/MYR", "", "fx"),
    "cny": ("fx_susdcny", "USD/CNY", "", "fx"),
    "idr": ("fx_susdidr", "USD/IDR", "", "fx"),
}


def snapshot():
    r = requests.get("https://hq.sinajs.cn/list=" + ",".join(v[0] for v in ITEMS.values()), headers=H, timeout=30)
    r.encoding = "gbk"
    raw = {}
    for line in r.text.splitlines():
        if '="' not in line:
            continue
        code = line.split("=")[0].replace("var hq_str_", "").strip()
        raw[code] = line.split('"')[1].split(",")
    out = {}
    for k, (code, name, unit, kind) in ITEMS.items():
        f = raw.get(code)
        try:
            if kind == "hf":        # last, -, bid, ask, high, low, time, prev settle, open, ..., date at [12]
                last, prev, when, day = float(f[0]), float(f[7]), f[6], f[12]
            elif kind == "nf":      # name, time, open, high, low, -, bid, ask, last, -, prev settle, ..., date at [17]
                last, prev, when, day = float(f[8]), float(f[10]), f[1][:2] + ":" + f[1][2:4], f[17]
            else:                   # time, bid, ask, prev close, ..., last at [8], ..., date at [17]
                last, prev, when, day = float(f[8]), float(f[3]), f[0][:5], f[17]
            if last <= 0 or prev <= 0:
                raise ValueError("empty")
            out[k] = {"name": name, "unit": unit, "last": last, "prev": prev, "chg": round(last - prev, 4),
                      "pct": round((last / prev - 1) * 100, 3), "time": when, "date": day}
        except Exception as e:
            print("skip", k, e)
    return out


def save(msg):
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    sh = lambda *c: subprocess.run(c, cwd=ROOT, capture_output=True, text=True)
    sh("git", "add", "data/fcpo_live.json", "data/alerts_state.json")
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    sh("git", "commit", "-m", msg)
    for _ in range(5):
        if sh("git", "pull", "--rebase", "-q").returncode == 0 and sh("git", "push", "-q").returncode == 0:
            return
        time.sleep(10)
    print("push failed; will retry next round")


def chain():
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not (repo and token):
        return
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/update-fcpo-live.yml/dispatches",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, json={"ref": "main"}, timeout=60)
    print("started the next job" if r.status_code == 204 else f"chain failed: HTTP {r.status_code}")


def round_once():
    now = dt.datetime.now(MYT)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    try:
        items = snapshot()
    except Exception as e:
        print("snapshot failed:", e)
        return
    if "fcpo" not in items:
        print("no FCPO quote this round")
        return
    day = items["fcpo"]["date"]
    ticks = old.get("ticks", []) if old.get("day") == day else []
    t = items["fcpo"]["time"][:5]
    if not ticks or ticks[-1][0] != t:
        ticks.append([t, items["fcpo"]["last"]])
    res = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "myt": now.strftime("%Y-%m-%d %H:%M"),
           "day": day, "items": items, "ticks": ticks[-80:]}
    OUT.write_text(json.dumps(res, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    f = items["fcpo"]
    print(f"{now:%H:%M} FCPO {f['last']:.0f} ({f['chg']:+.0f})")
    try:   # alert (GitHub issue) when FCPO moves 2% or more on the day
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import alerts
        mv = sorted((v for k, v in items.items() if k != "fcpo"), key=lambda v: -abs(v["pct"]))[:4]
        alerts.fcpo_move(f, "Biggest moves alongside it: " + ", ".join(f"{v['name']} {v['pct']:+.1f}%" for v in mv) + ".
")
    except Exception as e:
        print("alert failed:", e)
    save(f"FCPO live {now:%H:%M} MYT")


def main():
    t0 = dt.datetime.now(dt.timezone.utc)
    if os.environ.get("ONCE"):
        round_once()
        return
    while True:
        now = dt.datetime.now(MYT)
        if now.weekday() >= 5 or now.hour * 60 + now.minute > 18 * 60 + 5:
            round_once()          # one last snapshot at the close, then stop
            return
        if now.hour * 60 + now.minute >= 10 * 60 + 25:
            round_once()
        if dt.datetime.now(dt.timezone.utc) - t0 > LIMIT:
            chain()
            return
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
