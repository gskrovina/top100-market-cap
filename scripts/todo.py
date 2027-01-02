#!/usr/bin/env python3
"""The work that the daily job leaves to a person, for the weekly check (see README).

Usage: python scripts/todo.py data [YYYY-MM-DD]
Prints the reports to enter, the results days to look up, the net incomes that need a sentence, the unlock
days to confirm, the share counts and the values to look up again, the printed share counts to enter, the companies to
follow, the companies whose move into or out of the top 100 needs a sentence, and the days whose large move needs a reason.
It writes nothing. The day is today when it is left out.
"""
import datetime as dt, json, os, sys

import counts as COUNTS
import cutline as CUT
import daily as DAILY
import days as DAYS
import filings as FILINGS
import results as R
import scan as SCAN
import shares as SHARES
import worth as WORTH

AHEAD = 14      # days to look ahead for unlocks and the end of a quarter, and to wait for a report after that end
HIGH = 100      # a P/E above this one makes a reader wonder
STAYED = 20     # closes on the same side of the line before a move gets a sentence in a year that is still going on


def moved(L, notes, today):
    """[(year, ticker, "came into" or "dropped out of"), ...] of the companies without a sentence on the page of a year."""
    days, after, out = [x[0] for x in L["days"]], CUT.lists(L)[1:], []
    for y in sorted({d[:4] for d in days}):
        start = max((i for i, d in enumerate(days) if d[:4] < y), default=None)
        if start is None:
            continue
        end = max(i for i, d in enumerate(days) if d[:4] == y)
        back = 1 if today.year > int(y) else STAYED
        if end - start < back:
            continue
        for what, side in (("came into", lambda now: now - after[start]), ("dropped out of", lambda now: after[start] - now)):
            out += [(y, t, what) for t in sorted(set.intersection(*(side(after[i]) for i in range(end - back + 1, end + 1)))) if t not in notes.get(y, {})]
    return out


def todo(rows, B, S, C, refused, today, W=None, L=None, notes=None, F=None, N=None, large=()):
    """{heading: [line, ...]}. `refused` holds the lines of the run report on reports that the SEC reader left out,
    W is data/scan.json, L is data/log.json, `notes` are the sentences of data/years.json, F is data/facts.json,
    N is data/counts.json, and `large` holds the lines of the run report on large moves without a reason."""
    rank = {r["t"]: i for i, r in enumerate(sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"]), 1)}
    name = {r["t"]: r["n"] for r in rows}
    enter, look, why, unlock, count = [], [], [], [], []
    for t in sorted((t for t in rank if t in B), key=rank.get):
        b, who = B[t], f"{name[t]} ({t}, rank {rank[t]})"
        x, last = R.last12(b), FILINGS.last(b)
        if t not in S:
            day, old = b.get("next", ""), (today - R.day(last)).days
            if day and day <= today.isoformat():
                enter.append(f"{who}: results came out on {day}. Last report here: to {last}, {b['u'][-1]}")
            elif not day and old >= R.QUARTER + AHEAD:
                enter.append(f"{who}: the next report can be out. Last report here: to {last}, {b['u'][-1]}")
            elif not day and old >= R.QUARTER - AHEAD:
                look.append(f"{who}: last report to {last}")
        r = next(r for r in rows if r["t"] == t)
        odd = x["ni"] is not None and (x["ni"] <= 0 or r.get("pe", 0) > HIGH and (x["ng"] or 0) < 0)
        if rank[t] <= 100 and odd and (b.get("why") or [None])[0] != x["to"]:
            why.append(f"{who}: net income of the 12 months to {x['to']} is {x['ni']:,.0f} million {b['cur']}, {b['u'][-1]}")
    for t, c in C.items():
        for e in c.get("ev", []):
            if e["k"] == "unlock" and e.get("e") and (R.day(e["d"]) - today).days <= AHEAD:
                unlock.append(f"{name.get(t, t)}: {e['x']} Estimated for {e['d']}")
        day, n = c.get("now", ["9999-12-31", 0])
        if c.get("own") and (today - R.day(day)).days > SHARES.OWN_DAYS - 2 * AHEAD:
            count.append(f"{name.get(t, t)}: {n:,.1f} million shares, entered for {day}, {c['own']['u']}")
    old = [f"{r['n']} ({r['t']}): the value here is that of {r['pd']}" for r in rows if r["t"] in (F or {}).get("values", {}) and (today - R.day(r["pd"])).days > AHEAD]
    return {"Reports to enter in data/results.json": enter + refused, "Results days to look up (next in data/results.json)": look,
            "Net incomes that a sentence can explain (why in data/results.json)": why, "Unlock days to confirm (data/shares.json)": unlock,
            "Share counts to look up again (own in data/shares.json)": count,
            "Share counts to enter from a new report (data/counts.json)": [f"{name.get(t, t)} ({t}): the newest count here is that of {day}, {N[t]['u'][-1]}" for t, day in
                                                                           COUNTS.missing(N or {}, lambda t: FILINGS.last(B[t]) if t in B else None, today)],
            "Values to look up again (values in data/facts.json)": old,
            "Companies to follow (data/watch.json)": [f"{W['names'].get(t, t)} ({t}): {p:.0f}% of the value at rank 100 on {W['read']}" for t, p in (W or {}).get("near", [])],
            "Moves that need a sentence (data/years.json)": [f"{name.get(t, t)} ({t}) {what} the top 100 in {y}" for y, t, what in (moved(L, notes or {}, today) if L else [])],
            "Large moves that need a reason (data/news.json)": list(large)}


def main(d, today):
    def read(f):
        return json.load(open(os.path.join(d, f)))
    B = FILINGS.merge(read("results.json"), FILINGS.load(os.path.join(d, "filings.json")))
    path = os.path.join(d, "site", "report.txt")
    said = [line.strip() for line in open(path, encoding="utf-8")] if os.path.exists(path) else []
    refused = [x.split(": ", 2)[2] for x in said if x.startswith("a person has to enter these reports: ")]
    large = [x[len(DAILY.MISSING):] for x in said if x.startswith(DAILY.MISSING)]
    for head, lines in todo(read("data.json")["rows"], B, FILINGS.load(os.path.join(d, "sec.json")), read("shares.json"), refused, today,
                            SCAN.load(os.path.join(d, "scan.json")), read("log.json"), DAYS.load(d), WORTH.load(os.path.join(d, "facts.json")),
                            COUNTS.load(os.path.join(d, "counts.json")), large).items():
        print(f"{head}: {len(lines) or 'none'}")
        for line in lines:
            print("  " + line)


if __name__ == "__main__":
    main(sys.argv[1], dt.date.fromisoformat(sys.argv[2]) if sys.argv[2:] else dt.date.today())
