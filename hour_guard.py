"""Decide after acquiring the workflow lock and checking out the branch tip."""
from datetime import datetime, timezone
import os

from snapshot import bundled


def due(mode, automatic, snapshot, now):
    if mode != "hourly" or not automatic or snapshot is None:
        return True
    hour = now.replace(minute=0, second=0, microsecond=0)
    return datetime.fromisoformat(snapshot["issued"]) != hour


if __name__ == "__main__":
    automatic = os.environ["GITHUB_EVENT_NAME"] == "schedule" or os.getenv("WATCHDOG") == "true"
    run = due(os.environ["MODE"], automatic, bundled(), datetime.now(timezone.utc))
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        print("run=" + str(run).lower(), file=f)
    if not run:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            print("Current UTC hour already published. No duplicate forecast.", file=f)
