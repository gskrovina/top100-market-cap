#!/usr/bin/env python3
"""Start refresh runs on time, from inside GitHub Actions.

GitHub starts scheduled workflows late, often by hours, so a schedule alone can't hit
4:31 PM. The clock workflow is kicked several times a day. Each kick runs this script,
which stays awake until its time budget runs out and starts the refresh workflow at
the exact minutes below:

- intraday: every 15 minutes from 9:45 AM to 4:15 PM New York time, Monday to Friday
- close: 4:31 PM New York time, every day

Kicks share one concurrency group, so a new kick waits for the running one to finish
and picks up from the next target. Nothing fires twice.

Usage: python scripts/clock.py MINUTES   (needs GH_TOKEN and the gh CLI)
       python scripts/clock.py --skip    (asked by a refresh run, see skip() below)
"""
import datetime as dt, json, os, pathlib, subprocess, sys, time
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def targets(day):
    """(time, mode) pairs for one New York calendar day."""
    out = []
    if day.weekday() < 5:
        t = dt.datetime.combine(day, dt.time(9, 45), ET)
        while t.time() <= dt.time(16, 15):
            out.append((t, "intraday"))
            t += dt.timedelta(minutes=15)
    out.append((dt.datetime.combine(day, dt.time(16, 31), ET), "close"))
    return out


def skip(now, merged):
    """True when a run has to leave the site as it is. An intraday run that starts late, after
    the close, must not replace the page of the close. The close run of a merge must not
    replace the live prices of an open market."""
    t = now.astimezone(ET)
    live = t.weekday() < 5 and dt.time(9, 30) <= t.time() < dt.time(16, 20)
    return live == merged


GRACE = dt.timedelta(minutes=10)


def upcoming(now, end):
    """Targets between now and end. Intraday targets from the last 10 minutes are kept
    too, so a slot that fell in the handoff between two kicks still runs. Repeating an
    intraday run is harmless (it only redeploys the page)."""
    d = now.astimezone(ET).date()
    days = (d - dt.timedelta(days=1), d, d + dt.timedelta(days=1))
    return [(t, m) for day in days for t, m in targets(day)
            if (now < t or (m == "intraday" and now - GRACE < t)) and t <= end]


COVERAGE = pathlib.Path(__file__).resolve().parent.parent / "data" / "site" / "coverage.json"


def last_close_at(path=COVERAGE):
    """When the last close run finished, from the coverage file it commits."""
    try:
        d = json.loads(path.read_text())
        return dt.datetime.fromisoformat(d["at"].replace("Z", "+00:00")) if d.get("mode") == "close" else None
    except (OSError, ValueError, KeyError):
        return None


def missed_close(now, last):
    """True when today's 4:31 PM close time has passed and no close run has finished
    since. GitHub can start a kick hours late; that kick then catches up at once."""
    local = now.astimezone(ET)
    due = dt.datetime.combine(local.date(), dt.time(16, 31), ET)
    return now > due and (last is None or last < due)


def chain_needed(end):
    """True when a target falls within a day after this kick stops, which is always,
    since the close runs daily. So the clock keeps itself running around the clock:
    each kick stays awake for its whole budget, then starts the next. The schedules in
    clock.yml only restart the chain if it ever breaks. To stop the clock, disable the
    Clock workflow."""
    return bool(upcoming(end, end + dt.timedelta(days=1)))


def fire(mode, dry, workflow="refresh.yml"):
    cmd = ["gh", "workflow", "run", workflow, "--ref", "main"] + (["-f", f"mode={mode}"] if mode else [])
    print(" ".join(cmd), flush=True)
    if dry:
        return
    for i in range(3):
        if subprocess.run(cmd).returncode == 0:
            return
        time.sleep(15)
    print(f"could not start the {mode} run", flush=True)


def main():
    if "--skip" in sys.argv:
        stop = skip(dt.datetime.now(dt.timezone.utc), os.environ.get("MERGED") == "true")
        print("skip=" + str(stop).lower())
        return
    budget = float(sys.argv[1]) if len(sys.argv) > 1 else 340
    dry = "--dry" in sys.argv
    start = dt.datetime.now(dt.timezone.utc)
    end = start + dt.timedelta(minutes=budget)
    plan = upcoming(start, end)
    if missed_close(start, last_close_at()):
        print("today's close has not run yet: catching up now", flush=True)
        fire("close", dry)
    print(f"clock awake until {end.astimezone(ET):%H:%M} ET; {len(plan)} runs planned", flush=True)
    for t, mode in plan:
        wait = (t - dt.datetime.now(dt.timezone.utc)).total_seconds()
        if wait > 0 and not dry:
            time.sleep(wait)
        print(f"{t:%a %H:%M} ET -> {mode}", flush=True)
        fire(mode, dry)
    if chain_needed(end):
        # Stay awake for the rest of the budget first. A kick with nothing left to run would
        # otherwise end at once and start the next one, which does the same: from Dec 23 to
        # Dec 25 2026 that made about 2,500 runs a day, and several close runs at 4:31 PM.
        wait = (end - dt.datetime.now(dt.timezone.utc)).total_seconds()
        if wait > 0 and not dry:
            time.sleep(wait)
        print("budget used up: starting the next clock kick", flush=True)
        fire(None, dry, "clock.yml")


if __name__ == "__main__":
    main()
