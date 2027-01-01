"""The largest companies that the site does not follow, and whether one of them belongs in the top 100.

The page ranks the companies it follows, so its list is right only while no larger company is missing.
data/scan.json names the next largest companies in the world:
  {"names": {"PRX.AS": "Prosus", ...},   ticker on Yahoo and name, a person edits these
   "read": "2027-01-02",                 the day of the last weekly reading
   "near": [["PRX.AS", 88.7], ...]}      the ones close to rank 100 that day, in percent of its value

Once a week a close run reads what each of them is worth. The names at 90% of rank 100 or more go into
"near", and the weekly check asks a person to follow them (see todo.py). No value is stored.

A push to a branch also looks back. It takes the value of each name from its closes on every past session
and ranks it among the followed companies. The run report then names each one that was in the top 100
on a past day, because the rankings of those days miss it until it is followed.
"""
import json, os
from concurrent.futures import ThreadPoolExecutor

import shares as SHARES

EVERY_DAYS = 7
NEAR = 0.9         # of the value at rank 100
REACH = 0.8        # of the value at rank 100 on a past day, with the share count of today
CLOSE_CALL = 0.95  # the same with the share count of that day


def load(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"names": {}}


def save(W, path):
    line = lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"read":' + line(W.get("read")) + ',\n"near":' + line(W.get("near", [])) + ',\n"names":{\n'
                + ",\n".join(line(t) + ": " + line(n) for t, n in W["names"].items()) + "\n}}\n")


def yahoo(sym):
    """(value of the company in its listing currency, that currency), or None. A price in pence comes with a value in pounds."""
    import yfinance as yf
    i = yf.Ticker(sym).info or {}
    m, c = i.get("marketCap"), i.get("currency")
    return (float(m), c.upper()) if m and c else None


def read(names, fetch=yahoo):
    """{ticker: (value, currency)} for the names that answered."""
    def one(t):
        try:
            return fetch(t)
        except Exception:
            return None
    out = {}
    for _ in range(2):   # a second try for the names without an answer
        left = [t for t in names if t not in out]
        with ThreadPoolExecutor(4) as ex:
            out.update({t: g for t, g in zip(left, ex.map(one, left)) if g})
    return out


def near(got, rate, line):
    """[[ticker, percent of the value at rank 100], ...] for the names close to it, largest first."""
    share = {t: m * rate(c) / line for t, (m, c) in got.items() if rate(c)}
    return [[t, round(x * 100, 1)] for t, x in sorted(share.items(), key=lambda x: -x[1]) if x >= NEAR]


def back(worth, ranking, sessions, size):
    """How each name stood against the followed companies on past sessions: {ticker: [best rank, its day, days in the
    list, first of them, last of them, best share of the value at rank 100]}. worth(day) gives {ticker: dollars}."""
    out = {}
    for d in sessions:
        have = sorted([(v, t, 0) for t, v in ranking(d)[:size + 5]] + [(v, t, 1) for t, v in worth(d).items()], key=lambda x: (-x[0], x[1]))
        line = have[size - 1][0]
        for i, (v, t, new) in enumerate(have, 1):
            if not new:
                continue
            x = out.setdefault(t, [i, d, 0, None, None, 0])
            if i < x[0]:
                x[:2] = i, d
            x[5] = max(x[5], v / line)
            if i <= size:
                x[2] += 1
                x[3], x[4] = x[3] or d, d
    return out


def words(W, got, rate, order, size):
    """Reads the value of each name against rank 100 of `order`, [(ticker, value), ...]. Returns the lines of the run report."""
    line = order[size - 1][1]
    W["near"] = near(got, rate, line)
    none = [t for t in W["names"] if t not in got]
    return [f"not followed: {len(got)} of {len(W['names'])} large companies read. At {NEAR * 100:.0f}% of rank {size} or more: "
            + (", ".join(f"{W['names'][t]} {p:.0f}%" for t, p in W["near"]) or "none")
            + (", no answer for " + ", ".join(none) if none else "")]


def lookback(W, got, closes, rate, ranking, sessions, size, fetch=SHARES.yahoo):
    """The lines of the run report on past days. closes(ticker) gives [(day, close), ...]."""
    held, count, start = {}, {}, sessions[0]
    for t in got:
        ser = closes(t)
        if ser:     # the last close up to each session, against the latest one
            days, i, v, at = [d for d, _ in ser], 0, None, {}
            for d in sessions:
                while i < len(days) and days[i] <= d:
                    v, i = ser[i][1], i + 1
                at[d] = v and v / ser[-1][1]
            held[t] = at
    def worth(d):
        out = {}
        for t, at in held.items():
            m, c = got[t]
            r = rate(c, d)
            if at[d] and r:
                out[t] = m * at[d] * r * (SHARES.at(count[t], d, start) if t in count else 1)
        return out
    # The share counts of today stand in for those of the past, until a name comes within reach of the list.
    for t in [t for t, x in back(worth, ranking, sessions, size).items() if x[5] >= REACH]:
        try:
            n, q = fetch(t)
            # A count that is far from today's counts other shares, such as two for each US share.
            count[t] = {"now": [sessions[-1].isoformat(), n], "q": {d: v for d, v in q.items() if 0.7 < v / n < 1.4}}
        except Exception:
            continue
    found = {t: x for t, x in back(worth, ranking, sessions, size).items() if x[2] or x[5] >= CLOSE_CALL}
    say = lambda t, x: (f"{W['names'][t]} ({t}): best #{x[0]} on {x[1]}, " + (f"{x[2]} of {len(sessions)} closes from {x[3]} to {x[4]}" if x[2] else f"{x[5] * 100:.1f}% of rank {size}")
                        + (f", share count then {SHARES.at(count[t], x[1], start) * 100 - 100:+.1f}%" if t in count and count[t]["q"] else ", count of today"))
    out = [f"followed list against {len(held)} other companies, from {start} on: {sum(1 for x in found.values() if x[2])} were in the top {size} on a past day"]
    return out + ["  " + say(t, x) for t, x in sorted(found.items(), key=lambda y: (-y[1][2], -y[1][5]))]
