"""Who entered the top 100, who left, and what rank 100 was worth, close by close.

data/log.json keeps the record:
  {"live": "2026-12-28",       the first close that was logged on its own day, null before that
   "first": ["NVDA", ...],     the top 100 of the first row
   "days": [["2026-11-30", "SHOP", 176.12, [], []],
            ["2026-12-01", "SHOP", 177.4, [["ARM", 98, 179.03]], [["NVO", 102, 175.9]]], ...]}
A row holds the close, the company at rank 100, its value in billions of dollars, the companies that
entered and the ones that left. Each of those comes with its rank and its value at that close.

A close run adds one row for every US session since the last row. It also writes the rows of the two
latest sessions again, because a price that failed or came late is in the stored closes by the next
run. An older row stays as it is, so a share count that is corrected later never changes what the log
said. The rows before "live" were never shown on their own day. Each close run works them out again
from the stored closes and share counts.
"""
import datetime as dt, json, os

# Every company that was in the top 100 on a close since this day is followed (see scan.py).
START = dt.date(2025, 12, 1)
SAID = 12   # rows in one run report


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def save(L, path):
    line = lambda x: json.dumps(x, separators=(",", ":"))
    with open(path, "w") as f:
        f.write('{"live":' + line(L["live"]) + ',\n"first":' + line(L["first"]) + ',\n"days":[\n' + ",\n".join(map(line, L["days"])) + "\n]}\n")


def members(L):
    """The top 100 after the last row."""
    return lists(L)[-1]


def lists(L):
    """The top 100 before the first row, and after each one."""
    out = [set(L["first"])]
    for _, _, _, came, left in L["days"]:
        out.append(out[-1] - {x[0] for x in left} | {x[0] for x in came})
    return out


def places(order):
    """{ticker: [ticker, rank, value in billions]}"""
    return {t: [t, i + 1, round(v / 1e9, 2)] for i, (t, v) in enumerate(order)}


def crossed(was, now, spot):
    """The companies that came in and the ones that left between two lists, by rank."""
    side = lambda ts: sorted((spot.get(t, [t, None, None]) for t in ts), key=lambda x: (x[1] or 1e9, x[0]))
    return [side(now - was), side(was - now)]


def update(L, sessions, ranking, size):
    """The log with a row for each session. ranking(day) gives [(ticker, value), ...], largest first."""
    sessions = [d for d in sessions if d >= START]
    if not sessions:
        return L
    old, live, last = L.get("days", []), L.get("live"), sessions[-1].isoformat()
    stay = {x[0]: i for i, x in enumerate(old) if live and live <= x[0] < sessions[-2:][0].isoformat()}
    known = lists(L) if stay else []
    first, days, was = None, [], None
    for d in sorted({*sessions, *map(dt.date.fromisoformat, stay)}):
        i = stay.get(d.isoformat())
        if i is not None:
            x, now = old[i], known[i + 1]
            if was is None:
                first = L["first"]
            elif was != known[i]:   # the rows before "live" now end with another list
                x = x[:3] + crossed(was, now, places(ranking(d)))
        else:
            order = ranking(d)
            if len(order) < size:
                continue
            spot, top = places(order), [t for t, _ in order[:size]]
            now = set(top)
            x = [d.isoformat(), *spot[top[-1]][::2], *(crossed(was, now, spot) if was is not None else [[], []])]
            first = first or top
        days.append(x)
        was = now
    if not days:
        return L
    return {"live": live or (last if last not in {x[0] for x in old} else None), "first": first, "days": days}


def words(L, names, old):
    """Lines for the run report: the latest close, the rows that `old` did not have and the rows that it had otherwise."""
    say = lambda xs: ", ".join(f"{names.get(t, t)} (#{k}, ${v:.1f} B)" if k else names.get(t, t) for t, k, v in xs)
    moved = lambda x: [[y[0] for y in side] for side in x[3:]]
    was, days, out = {x[0]: moved(x) for x in old.get("days", [])}, L.get("days", []), []
    for x in days:
        fixed = x[0] in was and was[x[0]] != moved(x)
        if fixed or x[3] and (x[0] not in was or x is days[-1]):
            out.append(f"{x[0]}: " + (f"in {say(x[3])}, out {say(x[4])}" if x[3] else "no change") + (" (corrected)" if fixed else ""))
    return ([f"log: {len(out) - SAID} earlier rows are new or changed"] if len(out) > SAID else []) + out[-SAID:]
