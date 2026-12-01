"""Run the US Stock Odds Desk through a whole US session in one GitHub Actions job.

GitHub drops or delays frequent scheduled runs (on 30 Nov 2026 none of the 24 in-session runs fired), so instead
of one cron per snapshot this job starts before the open and loops: run update_stock_odds.main(), commit and push,
sleep to the next 20-minute mark, until 16:25 New York. GitHub stops a job after 6 hours, so near that limit it
starts a fresh copy of the workflow (workflow_dispatch) to carry on. Outside the session it runs once and exits
(settling bets, saving the next session's reference closes).

Run: python scripts/stock_odds_session.py   (in Actions: needs GH_TOKEN and GITHUB_REPOSITORY to chain)
"""
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_stock_odds as u  # noqa: E402

ET = ZoneInfo("America/New_York")
START, END = dt.time(9, 0), dt.time(16, 25)     # loop window, New York time
STEP = 20                                       # minutes between snapshots
LIMIT = dt.timedelta(hours=5, minutes=40)       # leave margin under GitHub's 6-hour job limit
ROOT = Path(__file__).resolve().parents[1]


def sh(*cmd):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)


def save(msg):
    """Commit data/stock_odds.json if it changed and push (retrying over other jobs' pushes)."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    sh("git", "add", "data/stock_odds.json")
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    sh("git", "commit", "-m", msg)
    for _ in range(5):
        if sh("git", "pull", "--rebase", "-q").returncode == 0 and sh("git", "push", "-q").returncode == 0:
            return
        time.sleep(10)
    print("push failed; will retry next round")


def once(label):
    try:
        u.main()
    except Exception as e:   # one bad round (a feed down) must not end the session
        print("round failed:", e)
    save(f"Update stock odds desk ({label})")


def chain():
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not (repo and token):
        print("cannot chain: no token")
        return
    import requests
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/update-stock-odds.yml/dispatches",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, json={"ref": "main"}, timeout=60)
    print("started the next job" if r.status_code == 204 else f"chain failed: HTTP {r.status_code} {r.text[:200]}")


def main():
    t0 = dt.datetime.now(dt.timezone.utc)
    now = dt.datetime.now(ET)
    # started early (the 07:50 slot): get the references ready, then wait for 09:00
    if now.weekday() < 5 and now.time() < START and (dt.datetime.combine(now.date(), START, ET) - now) < dt.timedelta(hours=3):
        once("pre-open")
        time.sleep(max(0, (dt.datetime.combine(now.date(), START, ET) - dt.datetime.now(ET)).total_seconds()))
        now = dt.datetime.now(ET)
    if now.weekday() >= 5 or not (START <= now.time() <= END):
        once(now.strftime("%H:%M ET"))
        return
    print("session loop from", now.strftime("%H:%M ET"))
    while True:
        now = dt.datetime.now(ET)
        if now.time() > END:
            break
        if dt.datetime.now(dt.timezone.utc) - t0 > LIMIT:
            save("Update stock odds desk (handover)")
            chain()
            return
        once(now.strftime("%H:%M ET"))
        # sleep to the next 20-minute mark (plus a minute so quotes have settled)
        nxt = now.replace(second=0, microsecond=0) + dt.timedelta(minutes=STEP - now.minute % STEP)
        nxt += dt.timedelta(minutes=1)
        time.sleep(max(30, (nxt - dt.datetime.now(ET)).total_seconds()))
    once("after close")
    print("session done")


if __name__ == "__main__":
    main()
