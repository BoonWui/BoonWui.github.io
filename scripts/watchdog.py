"""Restart scheduled jobs that GitHub skipped.

GitHub Actions sometimes drops a scheduled run (busy runners, especially at the top of the hour), and nothing
reports it: the data just stops. This script runs every hour. For each workflow it works out the most recent
time a cron line should have fired; if that slot is 75 minutes to 4 hours old and the workflow has not started
(on any trigger) since then, it starts the workflow by hand (workflow_dispatch).
Every restart is appended to data/watchdog.json, which the status page shows.

Run: python scripts/watchdog.py            (needs GH_TOKEN and GITHUB_REPOSITORY; DRY=1 only prints)
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from croniter import croniter

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "watchdog.json"
GRACE = timedelta(minutes=75)      # GitHub often starts scheduled runs 10-40 minutes late
GRACE_FOR = {"update-fcpo-live.yml": timedelta(minutes=25)}   # live prices: restart the morning start quickly
WINDOW = timedelta(hours=int(os.environ.get("WINDOW_H", 4)))        # older misses are left alone; the next slot or the health check covers them
SKIP = {"update-bursa-live.yml"}   # intraday snapshots: a late run adds nothing
DISPATCH_INPUTS = {                # workflows whose inputs depend on which slot was missed
    ("update-sp500.yml", "30 22 * * 1-5"): {"mode": "full"},
}
SKIP_SLOTS = {("update-sp500.yml", "45 15,18 * * 1-5"), ("update-putwrite.yml", "0 16,19 * * 1-5"),
              # stock odds: the 07:50 run covers the whole session; the later slots are only backups for it
              ("update-stock-odds.yml", "20 13 * * 1-5"), ("update-stock-odds.yml", "50 13 * * 1-5"), ("update-stock-odds.yml", "20 14 * * 1-5"),
              # live price sessions: the first start covers the whole session; later slots are only backups
              ("update-fcpo-live.yml", "50 2 * * 1-5"), ("update-fcpo-live.yml", "50 4 * * 1-5"), ("update-fcpo-live.yml", "50 6 * * 1-5"),
              ("update-us-live.yml", "55 14 * * 1-5"), ("update-us-live.yml", "55 16 * * 1-5"), ("update-us-live.yml", "55 18 * * 1-5")}


def crons(path):
    """The cron lines of a workflow file, without comments."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*-\s*cron:\s*[\"']([^\"']+)[\"']", line)
        if m:
            out.append(m.group(1).strip())
    return out


def main():
    now = datetime.now(timezone.utc)
    repo, token, dry = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN"), os.environ.get("DRY")
    if not (repo and token):
        sys.exit("needs GH_TOKEN and GITHUB_REPOSITORY")
    H = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{repo}"
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {"restarts": []}
    restarted = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        if wf.name in SKIP or wf.name == "watchdog.yml":
            continue
        due = []
        for c in crons(wf):
            if "*" in c.split()[0] or "/" in c.split()[0] or (wf.name, c) in SKIP_SLOTS:
                continue   # every-few-minutes lines: the next one comes soon anyway
            slot = croniter(c, now).get_prev(datetime)
            if GRACE_FOR.get(wf.name, GRACE) <= now - slot <= WINDOW:
                due.append((slot, c))
        if not due:
            continue
        slot, c = max(due)
        r = requests.get(f"{api}/actions/workflows/{wf.name}/runs", headers=H, params={"per_page": 10}, timeout=60)
        r.raise_for_status()
        runs = r.json().get("workflow_runs", [])
        started = [datetime.fromisoformat(x["created_at"].replace("Z", "+00:00")) for x in runs]
        if any(t >= slot - timedelta(minutes=5) for t in started):
            continue
        last = max(started).strftime("%Y-%m-%d %H:%M UTC") if started else "never"
        print(f"MISSED {wf.name} slot {slot:%Y-%m-%d %H:%M} UTC ({c}); last start {last}")
        if dry:
            continue
        body = {"ref": "main"}
        if (wf.name, c) in DISPATCH_INPUTS:
            body["inputs"] = DISPATCH_INPUTS[(wf.name, c)]
        d = requests.post(f"{api}/actions/workflows/{wf.name}/dispatches", headers=H, json=body, timeout=60)
        ok = d.status_code == 204
        print("  restarted" if ok else f"  restart failed: HTTP {d.status_code} {d.text[:200]}")
        restarted.append({"at": now.strftime("%Y-%m-%d %H:%M UTC"), "workflow": wf.name, "slot": slot.strftime("%Y-%m-%d %H:%M UTC"),
                          "cron": c, "ok": ok})
    if restarted:
        log["restarts"] = (log["restarts"] + restarted)[-60:]
        log["updated"] = now.strftime("%Y-%m-%d %H:%M UTC")
        LOG.write_text(json.dumps(log, indent=1), encoding="utf-8")
    print(f"checked at {now:%Y-%m-%d %H:%M} UTC; restarted {len(restarted)}")


if __name__ == "__main__":
    main()
