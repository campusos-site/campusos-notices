"""python3 health.py : one line per college, so a silently stale or missing feed is visible.
On GitHub the table also appears on the run's summary page, with a warning for each problem."""
import json, os
from datetime import datetime, timezone
from colleges import COLLEGES

STALE_HOURS = {"jdmc": 36}      # JDMC only rewrites its file when something changes (at least daily)
DEFAULT_STALE = 12

def check(cid, now):
    try:
        with open(f"data/{cid}.json", encoding="utf8") as f: d = json.load(f)
        age = (now - datetime.fromisoformat(d["updated"])).total_seconds() / 3600
        count = len(d["notices"])
    except Exception:
        return "MISSING", 0, None
    state = "EMPTY" if not count else "STALE" if age > STALE_HOURS.get(cid, DEFAULT_STALE) else "ok"
    return state, count, age

if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    ids = list(COLLEGES) + ["jdmc"]
    rows, good = [], 0
    for cid in ids:
        state, count, age = check(cid, now)
        good += state == "ok"
        rows.append(f"| {cid} | {state} | {count} | {'-' if age is None else f'{age:.0f} h'} |")
        if state != "ok" and os.environ.get("GITHUB_ACTIONS"): print(f"::warning::{cid}: {state}")
    table = "\n".join([f"{good} of {len(ids)} colleges fresh", "", "| college | state | notices | age |", "|---|---|---|---|"] + rows)
    print(table)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as f: f.write(table + "\n")
