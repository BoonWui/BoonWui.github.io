"""Market alerts, delivered as GitHub issues (GitHub emails the repository owner about each new issue).

  fcpo_move(item)   FCPO moves 2% or more in a day (called by scripts/fcpo_live.py, once per day and direction)
  daily()           run by the palm signals job: a new cargo surveyor figure, a new MPOB month, and the FCPO Model
                    crossing into bullish (55%+) or bearish (45% or less)
State is kept in data/alerts_state.json so each alert is sent once. Outside GitHub Actions alerts are only printed.
Run: python scripts/alerts.py
"""
import json
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "data" / "alerts_state.json"
SITE = "https://boonwui.github.io"


def load():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def store(st):
    STATE.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")


def issue(title, body):
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    print("ALERT:", title)
    if not (repo and token and os.environ.get("GITHUB_ACTIONS")):
        return
    body += "\n\n_Automatic alert from the site's jobs. Not financial advice. Close this issue once read._"
    r = requests.post(f"https://api.github.com/repos/{repo}/issues", headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"title": title, "body": body, "labels": ["alert"]}, timeout=60)
    print("issue", r.status_code)


def fcpo_move(item, movers=""):
    st = load()
    day, pct = item["date"], item["pct"]
    if abs(pct) < 2:
        return
    key = f"{day}:{'up' if pct > 0 else 'down'}"
    if key in st.get("fcpo_moves", []):
        return
    issue(f"FCPO {'+' if pct > 0 else ''}{pct:.1f}% today: RM{item['last']:,.0f}",
          f"FCPO third month is **RM{item['last']:,.0f}**, {item['chg']:+,.0f} ({pct:+.2f}%) against the settlement of RM{item['prev']:,.0f}, at {item['time'][:5]} Malaysia time on {day}.\n\n"
          f"{movers}\nLive page: {SITE}/palm-connections/")
    st.setdefault("fcpo_moves", []).append(key)
    st["fcpo_moves"] = st["fcpo_moves"][-60:]
    store(st)


def daily():
    st = load()
    # new cargo surveyor figures
    try:
        log = json.loads((ROOT / "data" / "palm_surveys_log.json").read_text(encoding="utf-8"))
        seen = set(st.get("surveys", []))
        new = [r for r in log if r.get("kind") == "exports" and f"{r['who']}:{r['ym']}:{r['d1']}" not in seen]
        if new and st.get("surveys") is not None:        # first run only records what is there
            lines = "\n".join(f"- **{r['who']}** {r['ym']} 1–{r['d1']}: {r['chg'] * 100:+.1f}% on the same days of the previous month" for r in new)
            issue("New cargo surveyor export figures: " + ", ".join(f"{r['who']} {r['chg'] * 100:+.1f}%" for r in new), lines + f"\n\nDetails: {SITE}/palm-signals/#surveys")
        st["surveys"] = sorted(seen | {f"{r['who']}:{r['ym']}:{r['d1']}" for r in log if r.get("kind") == "exports"})
    except Exception as e:
        print("surveys:", e)
    # new MPOB month
    try:
        mp = json.loads((ROOT / "palm-oil-monitor" / "data.json").read_text(encoding="utf-8"))["mpob"]
        last, prev = mp[-1], mp[-2]
        if st.get("mpob") and st["mpob"] != last["month"]:
            c = last["stock"] / prev["stock"] - 1
            issue(f"MPOB {last['month']}: stocks {last['stock'] / 1e6:.2f} Mt ({c * 100:+.1f}%)",
                  f"- Production {last['prod'] / 1e6:.2f} Mt ({(last['prod'] / prev['prod'] - 1) * 100:+.1f}% on the month)\n- Exports {last['exp'] / 1e6:.2f} Mt ({(last['exp'] / prev['exp'] - 1) * 100:+.1f}%)\n"
                  f"- End stocks {last['stock'] / 1e6:.2f} Mt ({c * 100:+.1f}%)\n\nDetails: {SITE}/palm-oil-monitor/")
        st["mpob"] = last["month"]
    except Exception as e:
        print("mpob:", e)
    # FCPO Model crossing into a clear lean
    try:
        m = json.loads((ROOT / "data" / "fcpo_model.json").read_text(encoding="utf-8"))
        zone = "bullish" if m["p4"] >= 0.55 else "bearish" if m["p4"] <= 0.45 else "neutral"
        if st.get("model_zone") and st["model_zone"] != zone and zone != "neutral":
            issue(f"FCPO Model turns {zone}: {m['p4'] * 100:.0f}% chance higher in 4 weeks",
                  f"The model moved from {st['model_zone']} to **{zone}** ({m['p4'] * 100:.0f}% chance FCPO is higher in 4 weeks).\n\nDetails: {SITE}/palm-connections/")
        st["model_zone"] = zone
    except Exception as e:
        print("model:", e)
    store(st)


if __name__ == "__main__":
    daily()
