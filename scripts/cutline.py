"""Who entered the top 100, who left, and what rank 100 was worth, close by close.

data/log.json keeps the record:
  {"live": "2026-12-28",       the first close that was logged on its own day
   "first": ["NVDA", ...],     the top 100 of the first row
   "days": [["2026-11-30", "SHOP", 176.12, [], []],
            ["2026-12-01", "SHOP", 177.4, [["ARM", 98, 179.03]], [["NVO", 102, 175.9]]], ...]}
A row holds the close, the company at rank 100, its value in billions of dollars, the companies that
entered and the ones that left. Each of those comes with its rank and its value at that close.

A close run adds one row for every US session since the last row. It writes the row of the latest
session again when it runs twice for one close. An older row stays as it is, so a share count that
is corrected later never changes what the log said. The rows before "live" were worked out later
from the stored closes.
"""
import datetime as dt, json, os

# Every company that was in the top 100 on a close since this day is followed. A few large companies
# fell far down earlier in 2026 and are missing, so an earlier start would log wrong entries.
START = dt.date(2026, 11, 30)


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def save(L, path):
    line = lambda x: json.dumps(x, separators=(",", ":"))
    with open(path, "w") as f:
        f.write('{"live":' + line(L["live"]) + ',\n"first":' + line(L["first"]) + ',\n"days":[\n' + ",\n".join(map(line, L["days"])) + "\n]}\n")


def members(L):
    """The top 100 after the last row."""
    now = set(L["first"])
    for _, _, _, came, left in L["days"]:
        now = now - {x[0] for x in left} | {x[0] for x in came}
    return now


def update(L, sessions, ranking, size):
    """The log with a row for each session. ranking(day) gives [(ticker, value), ...], largest first."""
    sessions = [d for d in sessions if d >= START]
    if not sessions:
        return L
    last = sessions[-1].isoformat()
    days = [x for x in L.get("days", []) if x[0] < last]
    L = {**L, "days": days} if days else {}
    for d in sessions:
        if days and d.isoformat() <= days[-1][0]:
            continue
        order = ranking(d)
        if len(order) < size:
            continue
        if not L:
            L = {"live": last, "first": [t for t, _ in order[:size]], "days": days}
        was, now = members(L), {t for t, _ in order[:size]}
        spot = {t: [t, i + 1, round(v / 1e9, 2)] for i, (t, v) in enumerate(order)}
        came = [spot[t] for t, _ in order[:size] if t not in was]
        left = sorted((spot.get(t, [t, None, None]) for t in was - now), key=lambda x: x[1] or 1e9)
        days.append([d.isoformat(), *spot[order[size - 1][0]][::2], came, left])
    return L


def words(L, names, since=""):
    """The rows after `since` that hold a change, as lines for the run report."""
    say = lambda xs: ", ".join(f"{names.get(t, t)} (#{k}, ${v:.1f} B)" if k else names.get(t, t) for t, k, v in xs)
    return [f"{d}: in {say(came)}, out {say(left)}" for d, _, _, came, left in L.get("days", []) if d > since and came]
