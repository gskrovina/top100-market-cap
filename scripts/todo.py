#!/usr/bin/env python3
"""The work that the daily job leaves to a person, for the weekly check (see README).

Usage: python scripts/todo.py data [YYYY-MM-DD]
Prints the reports to enter, the results days to look up, the net incomes that need a sentence, the unlock
days to confirm and the share counts to look up again. It writes nothing. The day is today when it is left out.
"""
import datetime as dt, json, os, sys

import filings as FILINGS
import results as R
import shares as SHARES

AHEAD = 14      # days to look ahead for unlocks and the end of a quarter, and to wait for a report after that end
HIGH = 100      # a P/E above this one makes a reader wonder


def todo(rows, B, S, C, refused, today):
    """{heading: [line, ...]}. `refused` holds the lines of the run report on reports that the SEC reader left out."""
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
    return {"Reports to enter in data/results.json": enter + refused, "Results days to look up (next in data/results.json)": look,
            "Net incomes that a sentence can explain (why in data/results.json)": why, "Unlock days to confirm (data/shares.json)": unlock,
            "Share counts to look up again (own in data/shares.json)": count}


def main(d, today):
    def read(f):
        return json.load(open(os.path.join(d, f)))
    B = FILINGS.merge(read("results.json"), FILINGS.load(os.path.join(d, "filings.json")))
    path = os.path.join(d, "site", "report.txt")
    mark = "a person has to enter these reports: "
    refused = [line.strip().split(": ", 2)[2] for line in open(path) if line.strip().startswith(mark)] if os.path.exists(path) else []
    for head, L in todo(read("data.json")["rows"], B, FILINGS.load(os.path.join(d, "sec.json")), read("shares.json"), refused, today).items():
        print(f"{head}: {len(L) or 'none'}")
        for line in L:
            print("  " + line)


if __name__ == "__main__":
    main(sys.argv[1], dt.date.fromisoformat(sys.argv[2]) if sys.argv[2:] else dt.date.today())
