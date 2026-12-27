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
said. The rows before "live" were worked out later from the stored closes.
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
    last, had = sessions[-1].isoformat(), {x[0] for x in L.get("days", [])}
    days = [x for x in L.get("days", []) if x[0] < sessions[-2:][0].isoformat()]
    L = {**L, "days": days} if days else {}
    for d in sessions:
        if days and d.isoformat() <= days[-1][0]:
            continue
        order = ranking(d)
        if len(order) < size:
            continue
        if not L:
            L = {"live": None, "first": [t for t, _ in order[:size]], "days": days}
        was, now = members(L), {t for t, _ in order[:size]}
        spot = {t: [t, i + 1, round(v / 1e9, 2)] for i, (t, v) in enumerate(order)}
        came = [spot[t] for t, _ in order[:size] if t not in was]
        left = sorted((spot.get(t, [t, None, None]) for t in was - now), key=lambda x: x[1] or 1e9)
        days.append([d.isoformat(), *spot[order[size - 1][0]][::2], came, left])
    if L and not L["live"] and last not in had:
        L["live"] = last
    return L


def words(L, names, old):
    """Lines for the run report: the latest close, the rows that `old` did not have and the rows that it had otherwise."""
    say = lambda xs: ", ".join(f"{names.get(t, t)} (#{k}, ${v:.1f} B)" if k else names.get(t, t) for t, k, v in xs)
    moved = lambda x: [[y[0] for y in side] for side in x[3:]]
    was, days, out = {x[0]: moved(x) for x in old.get("days", [])}, L.get("days", []), []
    for x in days:
        fixed = x[0] in was and was[x[0]] != moved(x)
        if fixed or x[3] and (x[0] not in was or x is days[-1]):
            out.append(f"{x[0]}: " + (f"in {say(x[3])}, out {say(x[4])}" if x[3] else "no change") + (" (corrected)" if fixed else ""))
    return out
