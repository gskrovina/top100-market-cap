"""The share counts that companies print in their reports at the SEC, each with its day and a link.

shares.json holds the one count that the ranking uses. This file keeps what the reports say, as they were printed:
  "AAPL": {"n": [["2026-09-26", "sheet", 14532259000, 4], ["2026-10-23", "cover", 14532182000, 4], ...], "u": ["https://...", ...]}
A row is [day, place in the report, shares, number of the link in "u"], oldest first. A company with several kinds of
shares has a row for each kind, with its name at the end: ["2026-10-16", "cover", 2214472367, 4, "Class A"].
  sheet       the balance sheet or its notes, or the shares issued less the ones that the company holds itself
  cover       the first page of the report, which gives a day a few weeks later
  prospectus  the prospectus of a new company
More fields, both optional:
  "per":  {"Class B": 1500}   how many shares of a kind make one share of the unit that shares.json counts in
  "note": a sentence about what the counts leave out

The close run adds the counts of every new report that filings.py reads. A count goes in when it agrees with the stored
one, because a line of a report can stand for other shares. People enter the rest: the SEC's data has no count for a
company with several kinds of shares, and none for some foreign ones. todo.py names them when a new report is out.
"""
import copy, datetime as dt, json, os

import shares as SHARES

PLACE = {"sheet": "balance sheet", "cover": "cover page", "prospectus": "prospectus"}
LINE = 0.0025      # a balance sheet this close to the stored count of that day shows the shares that we follow
NEAR = 0.03        # the same for a cover page, which has a day between two stored counts
SPLITS = (1, 1.5, *range(2, 51))
BACK = 0.1         # two counts in a row that lie further apart than this, and close to one of these numbers, show a split
SEASON = 150       # days. A company with two reports closer than this reports every quarter
YEARLY = 490       # days from one annual report to the time when the next one is out for sure
START = dt.date(2025, 8, 1)


def load(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def save(N, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(t) + ": " + json.dumps(N[t], separators=(",", ":"), ensure_ascii=False) for t in sorted(N)) + "\n}\n" if N else "{}\n")


def kind(row):
    return row[4] if len(row) > 4 else ""


def newest(x):
    """The rows of the latest day."""
    last = max(r[0] for r in x["n"])
    return [r for r in x["n"] if r[0] == last]


def held(c, day):
    """The stored count of a day, in single shares of today."""
    return c["now"][1] * 1e6 * (SHARES.at(c, dt.date.fromisoformat(day), START) if c["q"] else 1)


def fits(c, day, place, n):
    """The count is the one that the ranking uses, give or take the days between."""
    if place == "sheet":
        q = c["q"].get(SHARES.key(c, day))
        return bool(q) and abs(n / (q * 1e6) - 1) < LINE
    return abs(n / held(c, day) - 1) < NEAR


def put(x, c, t, rows):
    """Put the counts of one report into the entry `x` of a company. Returns (how many went in, lines for the run report)."""
    have, n, log = {(r[0], r[1]) for r in x["n"]}, 0, []
    for day, place, shares, url in rows:
        if (day, place) in have:
            continue
        if fits(c, day, place, shares):
            if url not in x["u"]:
                x["u"].append(url)
            x["n"] = sorted(x["n"] + [[day, place, shares, x["u"].index(url)]])
            n += 1
        elif place == "cover":
            log.append(f"share count {t}: the report prints {shares:,} for {day}, the stored count is {held(c, day):,.0f}, left out of counts.json")
    return n, log


def add(N, C, printed):
    """Put in the counts of new reports: {ticker: [(day, place, shares, link), ...]}. Returns lines for the run report."""
    came, log = {}, []
    for t, rows in sorted(printed.items()):
        x = copy.deepcopy(N.get(t, {"n": [], "u": []}))
        if t not in C or any(map(kind, x["n"])):
            continue
        try:
            n, said = put(x, C[t], t, rows)
        except Exception as e:   # an odd count must not stop the run
            log.append(f"share count {t}: not read, {type(e).__name__}: {e}")
            continue
        log += said
        if n:
            N[t], came[t] = x, n
    if came:
        log.append(f"printed share counts added: {sum(came.values())}: " + ", ".join(came))
    return log


def ratio(r):
    """The split that turned a count into one r times as large, or 1."""
    if r < 1:
        return 1 / ratio(1 / r)
    s = min(SPLITS, key=lambda s: abs(r / s - 1))
    return s if abs(r / s - 1) < BACK else 1


def splits(x, c):
    """{day: how many shares of today one share of that day has become by splits}. From the stored count of the latest day
    back to the first one, each count is held against the one after it."""
    size, out = {}, {}
    for r in x["n"]:
        size.setdefault(r[0], {}).setdefault(r[1], []).append(r[2] / x.get("per", {}).get(kind(r), 1))
    after = held(c, max(size))
    for day in sorted(size, reverse=True):
        n = sum(next(iter(size[day].values())))
        out[day] = ratio(after / n)
        after = n * out[day]
    return out


def missing(N, last, today):
    """[(ticker, newest day here), ...] for the companies with a newer report. `last` gives the last day of the newest
    report on the page for a ticker, or None."""
    out = []
    for t, x in N.items():
        days = [min(r[0] for r in x["n"] if r[3] == i) for i in range(len(x["u"]))]
        gaps = [(dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days for a, b in zip(sorted(days), sorted(days)[1:])]
        new = newest(x)[0][0]
        if (last(t) or "") > new if gaps and min(gaps) < SEASON else (today - dt.date.fromisoformat(new)).days > YEARLY:
            out.append((t, new))
    return out
