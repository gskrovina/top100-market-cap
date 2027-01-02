"""The days on which companies report their results, the share price after them, and a calendar feed of the coming ones.

data/earnings.json, edited by people:
  "TSM": {"when": "pre", "days": [["2026-09-30", "2026-10-15", "https://..."], ["2026-12-31", "2027-01-14", "https://..."]]}
  days  one row for each day with results, oldest first: last day of the period, day of the results, link. A day in the
        future is one that the company has announced. Two more fields are optional: the word for a day that brings less
        than full results (see KINDS), and the time of this day where it differs from "when"
  when  "pre", "day" or "post": the results come before, during or after the trading hours of the exchange whose shares
        the site follows. For a company that the SEC reader looks up, the time of its filing tells this, so the field
        stands here only where that time misleads
  cik   the company's number at the SEC, for a company that data/sec.json does not have
  hand  1 for a company whose filings do not show the day, so that people enter it
  why   {day: [sentence, link]}: what lay behind a large move after the results

data/releases.json, written by the close run: {"AAPL": [["2026-09-26", "2026-11-02", "https://...", "16:30"], ...], ...}
with the time in New York. A US company announces its results with form 8-K, item 2.02. Some companies use the same item
for an early notice, such as the cars that they delivered. So the last of these forms before the quarterly or annual
report counts. Until that report is there, the last one near the day on which the results are due stands in, and a 1 ends
its row. A row without the 1 stays as it is, so a wrong day is corrected in the file.

A company that has not announced its next day gets an expected one: the day of a year before plus 364 days, which is the
same weekday. Of 341 reports in 2026 this was right to the day for 57% and within a week for 94%.

The price after the results is the first close that knows them, against the close before it.
"""
import bisect, collections, datetime as dt, json, os, random, re
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import filings as FILINGS
import history as HIST
import unlocks as UNLOCKS

ET, UTC = ZoneInfo("America/New_York"), dt.timezone.utc
HOME = "https://top100marketcap.com/"
START = "2025-11-01"     # the first day of results that is stored. The stored closes begin one day earlier
KINDS = ("", "sales", "trading update", "production report", "first estimate")
WHEN = ("pre", "day", "post")
YEAR = 364               # days: the same weekday a year later
NEAR = 10                # days between two dates of the same results
SPAN = 45                # days. Two results of one kind are further apart
LATE = 45                # days after which an expected day that nobody confirmed is dropped
LEAD = 8                 # days. No results come sooner than this after the end of their period
AHEAD, BACK = 120, 60    # days that the calendar feed looks ahead and back
OPEN, CLOSE = "09:30", "16:00"
SHUT, EARLY = "17:30", "06:00"   # the SEC shows a filing that comes after 5:30 PM at 6 AM on the next working day


def load(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def save(X, path):
    """One line for each company."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(t) + ": " + json.dumps(X[t], separators=(",", ":"), ensure_ascii=False) for t in sorted(X)) + "\n}\n" if X else "{}\n")


def day(s):
    return dt.date.fromisoformat(s)


def side(clock):
    """Before, during or after the trading hours of New York. A row that a person corrected can hold the word itself."""
    return clock if clock in WHEN else "pre" if clock < OPEN else "day" if clock < CLOSE else "post"


def later(to):
    """The end of the same period one year later. A year that does not end with a month has 52 weeks."""
    d, n = day(to), day(to) + dt.timedelta(days=1)
    return ((n.replace(year=n.year + 1) - dt.timedelta(days=1)) if n.day == 1 else d + dt.timedelta(days=YEAR)).isoformat()


# The stored days.

def entry(t, to, d, u, kind, when, sure):
    """One day with results. work() fills in the move after it."""
    return SimpleNamespace(t=t, to=to, d=d, u=u, kind=kind, when=when, sure=sure, at=None, pct=None, usd=None, why=None)


def known(E, X, t):
    """Every stored day of a company, oldest first. What the SEC reader found takes the place of the day announced before it."""
    e, read = E.get(t, {}), X.get(t, [])
    habit = e.get("when") or next(iter(collections.Counter(side(r[3]) for r in read).most_common(1)), (None,))[0]
    out = [entry(t, r[0], day(r[1]), r[2], "", e.get("when") or side(r[3]), True) for r in read]
    for to, d, u, *more in e.get("days", []):
        kind, when = (more + ["", ""])[:2]
        if kind or not any(abs((day(d) - x.d).days) <= NEAR for x in out if not x.kind):
            out.append(entry(t, to, day(d), u, kind, when or habit, True))
    return sorted(out, key=lambda x: (x.d, x.kind))


def expected(rows, today):
    """The days on which a company should report again and that it has not announced, for the next twelve months."""
    out = []
    for r in rows:
        d = r.d + dt.timedelta(days=YEAR)
        if r.d <= today and -LATE <= (d - today).days <= 366 and not any(x.kind == r.kind and abs((x.d - d).days) <= SPAN for x in rows + out):
            out.append(entry(r.t, later(r.to), d, "", r.kind, r.when, False))
    return out


def closes(days, d, when):
    """(the close before the results, the first close that knows them), or None while one of the two is missing."""
    i = bisect.bisect_right(days, d) if when == "post" else bisect.bisect_left(days, d)
    return (days[i - 1], days[i]) if 0 < i < len(days) else None


def work(E, X, rows, past, today):
    """{ticker: (past days with their moves, coming days)} for the companies in `rows`, both oldest first. `today` is the last day
    that is over: on a page with live prices it is the day before, so the results of this day are still coming ones.
    `past` is worth.Past. A day gets `pct`, the change of the share price in percent, and `usd`, the change of the value."""
    out = {}
    for r in rows:
        t = r["t"]
        if r["k"] != "co":
            continue
        have = known(E, X, t)
        px = HIST.decode(past.H["px"].get(t, ""), past.start)
        days, done, next_ = sorted(px), [x for x in have if x.d <= today], [x for x in have if x.d > today]
        for x in done:
            two = closes(days, x.d, x.when)
            x.at = two and two[1]
            x.pct = 100 * (px[two[1]] / px[two[0]] - 1) if two else None
            v = past.value(t, two[0]) if two else None
            x.usd = v * x.pct / 100 if v else None
            x.why = (E.get(t, {}).get("why") or {}).get(x.d.isoformat())
        out[t] = (done, sorted(next_ + expected(have, today), key=lambda x: (x.d, x.kind)))
    return out


def coming(next_, today):
    """The next day with full results, or None. A company that listed a short while ago has no day of a year before, so nothing is expected."""
    full = [x for x in next_ if not x.kind and x.d > today]
    return full[0] if full else None


def put(rows, K, today):
    """Write the days into the rows of the main page. "nx" is the next day, "nxw" its time, and "nxe" is 1 when it is an expected day.
    "lr" is the day of the last full results, and "lm" the change of the share price after them, in percent."""
    for r in rows:
        for k in ("nx", "nxw", "nxe", "lr", "lm"):
            r.pop(k, None)
        done, next_ = K.get(r["t"], ((), ()))
        x, last = coming(next_, today), next((x for x in reversed(done) if not x.kind), None)
        if x and (x.sure or (x.d - today).days <= 2 * SPAN + NEAR):
            r.update({"nx": x.d.isoformat(), **({"nxw": x.when} if x.when and x.d.weekday() < 5 else {}), **({} if x.sure else {"nxe": 1})})
        if last:
            r.update({"lr": last.d.isoformat(), **({} if last.pct is None else {"lm": round(last.pct, 2)})})


# The SEC reader.

def read(old, listing, cik, due, today):
    """The rows of a company after a look at its list of filings. `due` is the day on which results should come, as known() and
    expected() give it, or None."""
    f, ends, told = listing["filings"]["recent"], {}, []
    for form, end, filed, at, items, a, doc in zip(f["form"], f["reportDate"], f["filingDate"], f["acceptanceDateTime"], f["items"], f["accessionNumber"], f["primaryDocument"]):
        if form in ("10-Q", "10-K") and end or form == "8-K" and "2.02" in items.split(","):
            at = dt.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(ET)
            at = (at.date().isoformat(), at.strftime("%H:%M"))
            on, clock = (filed, EARLY) if at[1] >= SHUT and filed > at[0] else at
            x = (on, f"https://www.sec.gov/Archives/edgar/data/{cik}/{a.replace('-', '')}/{doc}", clock)
            if form == "8-K":
                told.append(x)
            else:
                ends[end] = x
    told.sort(key=lambda x: (x[0], x[2]))
    rows = [r for r in old if len(r) < 5]
    for end, report in sorted(ends.items()):
        if not any(abs((day(end) - day(r[0])).days) <= NEAR for r in rows):
            x = next((x for x in reversed(told) if (day(x[0]) - day(end)).days >= LEAD and x[0] <= report[0]), report)
            if x[0] >= START:
                rows.append([end, *x])
    rows.sort()
    last, slack = rows[-1][1] if rows else "", 1 if due and due.sure else NEAR
    x = next((x for x in reversed(told) if x[0] > last and abs((day(x[0]) - due.d).days) <= slack), None) if due else None
    if x:
        rows.append([due.to, *x, 1])
    else:       # the report of a bank can take a month, and until then the day stays
        rows += [r for r in old if len(r) > 4 and not any(abs((day(q[0]) - day(r[0])).days) <= NEAR for q in rows)]
    return rows or old


def refresh(X, E, S, names, today, get=None):
    """Look for the results of the companies in S, and of those with a number in E, that are due or that have a row ending in 1.
    Returns lines for the report of the run."""
    get, log, came, none = get or FILINGS.ask, [], [], []
    who = {**{t: s["cik"][0] for t, s in S.items()}, **{t: e["cik"] for t, e in E.items() if e.get("cik")}}
    who = [(t, c) for t, c in who.items() if t in names and not E.get(t, {}).get("hand")]
    random.shuffle(who)       # when the SEC cuts a run short, the next one starts with other companies
    for t, c in who:
        firm = [r for r in X.get(t, []) if len(r) < 5]
        have = known(E, {t: firm}, t)
        waits = [x for x in have + expected(have, today) if not x.kind and (not x.sure or x.d >= today - dt.timedelta(days=NEAR)) and (x.d - today).days <= (1 if x.sure else NEAR)
                 and not any(abs((day(r[1]) - x.d).days) <= NEAR for r in firm)]
        if not waits and len(firm) == len(X.get(t, [])):
            continue
        try:
            rows = read(X.get(t, []), get(f"submissions/CIK{c:010d}.json"), c, waits[-1] if waits else None, today)
        except FILINGS.Busy as e:
            log.append(f"results days: the SEC did not answer ({e}), the rest waits for the next run")
            break
        except Exception as e:       # an odd file must not stop the run
            log.append(f"results days: odd file of {names[t]}, {type(e).__name__} {e}")
            continue
        if rows != X.get(t, []):
            if len(rows) > len(X.get(t, [])):
                came.append(f"{names[t]} ({rows[-1][1]})")
            X[t] = rows
        elif waits and len(firm) == len(rows) and (today - waits[-1].d).days > 3:
            none.append(f"{names[t]} ({waits[-1].d})")
    if came:
        log.append(f"new results days from the SEC: {len(came)}: " + ", ".join(sorted(came)))
    if none:
        log.append(f"results days that have passed without a filing: {len(none)}: " + ", ".join(sorted(none)))
    return log


# The calendar feed.

def dates(K, rows, today, size):
    """[(day, [results, ...])] of the `size` largest companies, largest company first on each day."""
    by = {}
    for r in sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"])[:size]:
        for x in [x for part in K.get(r["t"], ()) for x in part]:
            if -BACK <= (x.d - today).days <= AHEAD and (x.sure or x.d > today) and not any(y.t == x.t for y in by.get(x.d, [])):
                by.setdefault(x.d, []).append(x)
    return sorted(by.items())


def feed(K, rows, today, size):
    """The calendar file: one entry for each day, with every company that reports on it. It holds no price and no value, because
    the licence of the price source does not cover a download."""
    name = {r["t"]: re.sub(r"\s*\(.*?\)", "", r["n"]) for r in rows}
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//top100marketcap.com//Results//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           "X-WR-CALNAME:Top 100 results", "X-WR-CALDESC:" + UNLOCKS.text("The days on which the 100 largest public companies report their results, from top100marketcap.com"),
           "REFRESH-INTERVAL;VALUE=DURATION:P1D", "X-PUBLISHED-TTL:P1D"]
    for d, xs in dates(K, rows, today, size):
        sure, rest = [x for x in xs if x.sure], [x for x in xs if not x.sure]
        lead = [name[x.t] for x in (sure or rest)]
        more = len(xs) - min(3, len(lead))
        title = ("Results: " if sure else "Results expected: ") + ", ".join(lead[:3]) + (f" and {more} more" if more else "")
        note = []
        for head, some in (("Before the market opens", [x for x in sure if x.when == "pre"]), ("During trading", [x for x in sure if x.when == "day"]),
                           ("After the market closes", [x for x in sure if x.when == "post"]), ("Time not known", [x for x in sure if not x.when]), ("Expected, the company has not announced a day yet", rest)):
            if some:
                note += [head + ":"] + [name[x.t] + (f" ({x.kind})" if x.kind else "") for x in some] + [""]
        page = f"{HOME}earnings/#on-{d}"   # the first row of this day on the page (season.py)
        note.append("Opens and closes are those of the exchange of each company. All dates: " + page)
        out += ["BEGIN:VEVENT", f"UID:results-{d:%Y%m%d}@top100marketcap.com", f"DTSTAMP:{today:%Y%m%d}T000000Z", f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                f"DTEND;VALUE=DATE:{d + dt.timedelta(days=1):%Y%m%d}", "SUMMARY:" + UNLOCKS.text(title), "DESCRIPTION:" + UNLOCKS.text("\n".join(note)), "URL:" + page,
                "STATUS:" + ("CONFIRMED" if sure else "TENTATIVE"), "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "\r\n".join(map(UNLOCKS.fold, out + ["END:VCALENDAR"])) + "\r\n"
