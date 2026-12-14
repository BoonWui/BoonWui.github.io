"""Live FCPO and its daily movers for the Palm Oil Connections page: data/fcpo_live.json.

During Bursa Malaysia's session (10:30 to 12:30 and 14:30 to 18:00 Malaysia time, weekdays) this saves, every 15 minutes:
FCPO third month, Dalian palm olein and soybean oil, Zhengzhou rapeseed oil, CBOT soybean oil, Brent, and the
ringgit, yuan and rupiah, each with its last price, the previous close or settlement and the change. Prices come
from Sina Finance's public quote feed (the browser cannot read it directly, so this job copies it to the site).
Each snapshot also adds a short written session update (morning open, every 15 minutes, midday break, afternoon
open, close) saying where FCPO is and which markets are pushing it, shown on the page under "Session updates".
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
EVERY = 15       # minutes between snapshots, on the quarter hour (plus LAG seconds for the quote to arrive)
LAG = 60
SESSIONS = [(10 * 60 + 30, 12 * 60 + 30), (14 * 60 + 30, 18 * 60)]   # Bursa FCPO trading hours, Malaysia time
# live key, label, usual effect on FCPO (+1 moves with it, -1 against), threshold % - same as the page's MOVERS
MOVERS = [("p", "Dalian palm olein", 1, 0.3), ("y", "Dalian soybean oil", 1, 0.3), ("oi", "Zhengzhou rapeseed oil", 1, 0.3),
          ("bo", "CBOT soybean oil", 1, 0.3), ("brent", "Brent crude", 1, 0.5), ("myr", "Ringgit", 1, 0.15),
          ("cny", "Yuan", -1, 0.15), ("idr", "Rupiah", -1, 0.2)]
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


def fmt(x, d=0):
    return f"{x:,.{d}f}"


def kind_of(m):
    """Which session update a snapshot at minute-of-day m is."""
    if m >= 18 * 60:
        return "Close"
    if 12 * 60 + 30 <= m < 14 * 60 + 30:
        return "Midday break"
    if m < 10 * 60 + 45:
        return "Morning open"
    if 14 * 60 + 30 <= m < 14 * 60 + 45:
        return "Afternoon open"
    return "Update"


def write_note(items, kind, last_note):
    """Plain-language update: where FCPO is, the change since the last update, and the markets pushing it."""
    f = items["fcpo"]
    up = f["chg"] >= 0
    sign = "+" if up else "\u2212"
    # the update's kind (Morning open, Close...) is shown as its tag on the page, so the text starts with the price
    out = [f"FCPO RM{fmt(f['last'])}, {sign}{fmt(abs(f['chg']))} ({sign}{abs(f['pct']):.2f}%) on the day."]
    if last_note and last_note.get("px") is not None:
        d = f["last"] - last_note["px"]
        out.append("Little changed since " + last_note["t"] + "." if abs(d) < 5 else
                   f"{'Up' if d > 0 else 'Down'} RM{fmt(abs(d))} since {last_note['t']}.")
    dirn = 1 if up else -1
    rows = []
    for k, name, eff, thr in MOVERS:
        it = items.get(k)
        if not it:
            continue
        push = it["pct"] * eff
        fx = k in ("myr", "cny", "idr")
        txt = (f"{name} {'weaker' if it['pct'] > 0 else 'stronger'} {abs(it['pct']):.2f}%" if fx else
               f"{name} {'+' if it['pct'] >= 0 else chr(0x2212)}{abs(it['pct']):.1f}%")
        rows.append((abs(push), push, abs(it["pct"]) >= thr, txt))
    rows.sort(key=lambda r: -r[0])
    sup = [r[3] for r in rows if r[2] and r[1] * dirn > 0]
    opp = [r[3] for r in rows if r[2] and r[1] * dirn < 0]
    if abs(f["pct"]) < 0.3:
        moving = [r[3] for r in rows if r[2]]
        out.append("Little net move so far" + ("; the biggest moves alongside it: " + ", ".join(moving[:3]) + "." if moving else
                                                ", and the related markets are quiet too."))
    else:
        out.append(("Helping the move: " + ", ".join(sup[:3]) + "." if sup else
                    "None of the related markets moved the same way much, so palm\u2019s own news (exports, MPOB, Indonesia) is the more likely cause."))
        if opp:
            out.append("Pulling the other way: " + ", ".join(opp[:2]) + ".")
    return " ".join(out)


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
    notes = old.get("notes", []) if old.get("day") == day else []
    m = now.hour * 60 + now.minute
    q = (m // EVERY) * EVERY if m < 18 * 60 else 18 * 60           # the quarter hour this update belongs to
    label = f"{q // 60:02d}:{q % 60:02d}"
    if day == now.strftime("%Y-%m-%d") and m >= SESSIONS[0][0] and not any(n["t"] == label for n in notes):
        kind = kind_of(q)
        if not (kind == "Close" and any(n["kind"] == "Close" for n in notes)):
            notes.append({"t": label, "kind": kind, "px": items["fcpo"]["last"],
                          "text": write_note(items, kind, notes[-1] if notes else None)})
    res = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "myt": now.strftime("%Y-%m-%d %H:%M"),
           "day": day, "items": items, "ticks": ticks[-80:], "notes": notes[-40:]}
    OUT.write_text(json.dumps(res, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    f = items["fcpo"]
    print(f"{now:%H:%M} FCPO {f['last']:.0f} ({f['chg']:+.0f})")
    try:   # alert (GitHub issue) when FCPO moves 2% or more on the day
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import alerts
        mv = sorted((v for k, v in items.items() if k != "fcpo"), key=lambda v: -abs(v["pct"]))[:4]
        alerts.fcpo_move(f, "Biggest moves alongside it: " + ", ".join(f"{v['name']} {v['pct']:+.1f}%" for v in mv) + ".")
    except Exception as e:
        print("alert failed:", e)
    save(f"FCPO live {now:%H:%M} MYT")


def wait_next():
    """Sleep until the next quarter hour inside a trading session (skips the lunch break)."""
    now = dt.datetime.now(MYT)
    m = now.hour * 60 + now.minute
    nxt = (m // EVERY + 1) * EVERY
    for a, b in SESSIONS:
        if nxt < a:
            nxt = a
        if a <= nxt <= b:
            break
    else:
        nxt = 18 * 60
    target = now.replace(hour=nxt // 60, minute=nxt % 60, second=0, microsecond=0) + dt.timedelta(seconds=LAG)
    time.sleep(max(5, (target - now).total_seconds()))


def main():
    t0 = dt.datetime.now(dt.timezone.utc)
    if os.environ.get("ONCE"):
        round_once()
        return
    while True:
        now = dt.datetime.now(MYT)
        m = now.hour * 60 + now.minute
        if now.weekday() >= 5 or m > 18 * 60 + 5:
            round_once()          # one last snapshot at the close, then stop
            return
        if m >= SESSIONS[0][0] and not (12 * 60 + 35 <= m < 14 * 60 + 30):
            round_once()
        if m >= 18 * 60:
            return
        if dt.datetime.now(dt.timezone.utc) - t0 > LIMIT:
            chain()
            return
        wait_next()


if __name__ == "__main__":
    main()
