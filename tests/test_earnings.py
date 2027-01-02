"""The days on which companies report: the reader of the SEC's lists, the moves after the results, the page, the calendar and the file."""
import datetime as dt, json, os, re

import pytest

from test_agenda import rows_of
from test_pages import DATA, Tags, fake_draw, no_spans, read, stored   # this import also makes scripts/ known
from test_refresh import flat, go, read_feed, world
import cards as CARDS
import earnings as EARNINGS
import files as FILES
import filings as FILINGS
import history as HIST
import pages as PAGES
import parts as P
import season as SEASON
import worth as WORTH

D = dt.date.fromisoformat
SNAP, START = dt.date(2026, 12, 31), dt.date(2026, 10, 1)
LOOKS = [open(os.path.join(DATA, f), encoding="utf-8").read() for f in ("days.html", "unlocks.html", "earnings.html")]
PEN = CARDS.Pen(os.path.join(DATA, "fonts"))


# The reader of the SEC's lists

def sec(*filed):
    """The list of filings as the SEC sends it. Each one: form, last day of the period, day of the filing, the moment in UTC, items."""
    return {"filings": {"recent": {"form": [x[0] for x in filed], "reportDate": [x[1] for x in filed], "filingDate": [x[2] for x in filed], "acceptanceDateTime": [x[3] for x in filed],
                                   "items": [x[4] if len(x) > 4 else "" for x in filed], "accessionNumber": [f"0000000077-26-{i:06}" for i in range(len(filed))], "primaryDocument": [f"x{i}.htm" for i in range(len(filed))]}}}


RESULTS = ("8-K", "2026-10-29", "2026-10-29", "2026-10-29T20:30:12.000Z", "2.02,9.01")
REPORT = ("10-Q", "2026-09-26", "2026-10-30", "2026-10-30T10:01:00.000Z")


def days_of(*filed, old=(), due=None):
    return [(r[1], r[3], r[2].rsplit("/", 1)[1], len(r)) for r in EARNINGS.read(list(old), sec(*filed), 77, due, D("2026-11-20"))]


def test_the_last_notice_before_the_report_names_the_day():
    assert EARNINGS.read([], sec(RESULTS, REPORT), 77, None, D("2026-11-20")) == [["2026-09-26", "2026-10-29", "https://www.sec.gov/Archives/edgar/data/77/000000007726000000/x0.htm", "16:30"]]
    # Tesla sends the cars that it delivered under the same item three weeks before.
    early = ("8-K", "2026-10-02", "2026-10-02", "2026-10-02T13:02:00.000Z", "2.02")
    assert days_of(early, RESULTS, REPORT) == [("2026-10-29", "16:30", "x1.htm", 4)]
    # Another item tells nothing about results, and without a notice the report itself is the day.
    other = ("8-K", "2026-10-29", "2026-10-29", "2026-10-29T20:30:12.000Z", "5.02,9.01")
    assert days_of(other, REPORT) == [("2026-10-30", "06:01", "x1.htm", 4)]
    # A notice about the quarter before comes too soon after the end of this one.
    assert days_of(("8-K", "2026-09-30", "2026-09-30", "2026-09-30T20:30:12.000Z", "2.02"), REPORT) == [("2026-10-30", "06:01", "x1.htm", 4)]


def test_a_filing_of_the_late_evening_counts_for_the_next_morning():
    late = ("8-K", "2026-10-29", "2026-10-30", "2026-10-29T22:10:00.000Z", "2.02")       # 6:10 PM in New York
    assert days_of(late, REPORT) == [("2026-10-30", "06:00", "x0.htm", 4)]
    winter = ("8-K", "2026-11-03", "2026-11-03", "2026-11-03T21:10:00.000Z", "2.02")     # 4:10 PM, after the clocks changed
    assert days_of(winter, ("10-Q", "2026-09-26", "2026-11-04", "2026-11-04T12:00:00.000Z")) == [("2026-11-03", "16:10", "x0.htm", 4)]


def test_results_count_before_their_report_is_there():
    due = EARNINGS.entry("A", "2026-09-26", D("2026-11-02"), "", "", "post", False)
    rows = EARNINGS.read([], sec(RESULTS), 77, due, D("2026-10-30"))
    assert [(r[0], r[1], r[4:]) for r in rows] == [("2026-09-26", "2026-10-29", [1])]
    # A bank can take a month for its report. The day stays until then, and a later notice near the due day takes its place.
    assert EARNINGS.read(rows, sec(RESULTS), 77, None, D("2026-11-25")) == EARNINGS.read(rows, sec(), 77, due, D("2026-11-01")) == rows
    again = ("8-K", "2026-11-03", "2026-11-03", "2026-11-03T21:10:00.000Z", "2.02")
    assert days_of(RESULTS, again, old=rows, due=due) == [("2026-11-03", "16:10", "x1.htm", 5)]
    # The report confirms the day, and the mark goes away.
    assert days_of(RESULTS, REPORT, old=rows) == [("2026-10-29", "16:30", "x0.htm", 4)]
    # An announced day has to fit to the day, and an expected one within ten days.
    due.sure = True
    assert EARNINGS.read([], sec(RESULTS), 77, due, D("2026-10-30")) == []
    due.d = D("2026-10-29")
    assert len(EARNINGS.read([], sec(RESULTS), 77, due, D("2026-10-30"))) == 1


def test_stored_days_stay_and_old_periods_stay_out():
    mine = ["2026-09-26", "2026-10-28", "https://example.com/corrected", "post"]
    assert EARNINGS.read([mine], sec(RESULTS, REPORT), 77, None, D("2026-11-20")) == [mine]
    before = (("8-K", "2025-10-28", "2025-10-28", "2025-10-28T20:30:12.000Z", "2.02"), ("10-Q", "2025-09-27", "2025-10-29", "2025-10-29T20:30:12.000Z"))
    assert days_of(*before, RESULTS, REPORT) == [("2026-10-29", "16:30", "x2.htm", 4)]
    assert EARNINGS.read([mine], sec(), 77, None, D("2026-11-20")) == [mine]     # an empty list changes nothing


def test_the_job_asks_only_for_companies_that_are_due():
    row = lambda to, d: [to, d, "https://example.com/" + d, "16:30"]
    X = {"DUE": [row("2025-09-27", "2025-10-30"), row("2026-06-27", "2026-07-30")], "DONE": [row("2025-09-27", "2025-10-30"), row("2026-09-26", "2026-10-29")],
         "FAR": [row("2025-10-31", "2025-11-25"), row("2026-07-31", "2026-08-27")], "OPEN": [row("2025-09-27", "2025-10-30"), [*row("2026-09-26", "2026-10-28"), 1]], "HAND": [row("2025-09-27", "2025-10-30")]}
    E, S = {"HAND": {"hand": 1}, "MORE": {"cik": 5, "days": [["2025-09-30", "2025-10-29", "https://example.com/more"]]}}, {t: {"cik": [i]} for i, t in enumerate(X, 1)}
    asked, names = [], {t: t.title() for t in (*X, "MORE")}
    get = lambda path: asked.append(path) or sec(RESULTS, REPORT)
    log = EARNINGS.refresh(X, E, S, names, D("2026-10-30"), get)
    assert sorted(asked) == ["submissions/CIK0000000001.json", "submissions/CIK0000000004.json", "submissions/CIK0000000005.json"]        # DUE, OPEN and MORE
    assert log == ["new results days from the SEC: 2: Due (2026-10-29), More (2026-10-29)"] and [len(r) for r in X["OPEN"]] == [4, 4] and X["MORE"][0][1] == "2026-10-29"
    # Nobody is due any more, so the next run asks for nothing.
    assert EARNINGS.refresh(X, E, S, names, D("2026-10-30"), lambda path: 1 / 0) == []


def test_the_day_of_a_bank_stays_until_its_annual_report():
    page = "https://example.com/"
    X, S = {"BANK": [["2025-12-31", "2026-01-13", page, "06:45"], ["2026-09-30", "2026-10-13", page, "06:45"]]}, {"BANK": {"cik": [1]}}
    E = {"BANK": {"days": [["2026-12-31", "2027-01-14", page]]}}
    notice, report = ("8-K", "2027-01-14", "2027-01-14", "2027-01-14T11:45:00.000Z", "2.02"), ("10-K", "2026-12-31", "2027-02-16", "2027-02-16T22:00:00.000Z")
    said, last = [], {}
    for i in range(50):
        on = D("2027-01-10") + dt.timedelta(days=i)
        said += EARNINGS.refresh(X, E, S, {"BANK": "Bank"}, on, lambda path: sec(*[x for x in (notice, report) if x[2] <= str(on)]))
        last[str(on)] = X["BANK"][-1][1:2] + X["BANK"][-1][4:]
    assert said == ["new results days from the SEC: 1: Bank (2027-01-14)"]
    assert last["2027-01-13"] == ["2026-10-13"] and {tuple(v) for d, v in last.items() if "2027-01-14" <= d < "2027-02-16"} == {("2027-01-14", 1)} and last["2027-02-16"] == ["2027-01-14"]


def test_a_silent_or_odd_answer_does_not_stop_the_run():
    X = lambda: {t: [["2025-09-27", "2025-10-30", "https://example.com/a", "16:30"]] for t in "AB"}
    S, names = {"A": {"cik": [1]}, "B": {"cik": [2]}}, {"A": "First", "B": "Second"}

    def busy(path):
        raise FILINGS.Busy("429")
    x = X()
    assert EARNINGS.refresh(x, {}, S, names, D("2026-10-30"), busy) == ["results days: the SEC did not answer (429), the rest waits for the next run"] and x == X()
    log = EARNINGS.refresh(x, {}, S, names, D("2026-10-30"), lambda path: {} if path.endswith("1.json") else sec(RESULTS, REPORT))
    assert sorted(log, reverse=True) == ["results days: odd file of First, KeyError 'filings'", "new results days from the SEC: 1: Second (2026-10-29)"] and x["A"] == X()["A"]
    # Four days after the expected day the report names a company that has filed nothing.
    assert EARNINGS.refresh(X(), {}, {"A": S["A"]}, names, D("2026-11-02"), lambda path: sec()) == ["results days that have passed without a filing: 1: First (2026-10-29)"]


# The days and the moves

def firm(t, price, count, **more):
    return {"t": t, "n": t.title() + " Corp", "k": "co", "c": "USA", "p": price, "m": price * count * 1e6, "pd": str(SNAP), "page": t.lower(), **more}


def steps(*changes):
    """The closes of every weekday from START to SNAP. Each change is a price and its first day."""
    return {d: [p for p, first in changes if D(first) <= d][-1] for d in (START + dt.timedelta(days=i) for i in range((SNAP - START).days + 1)) if d.weekday() < 5}


LINK = "https://example.com/"
COUNT = {"AAA": 1000, "BBB": 500, "CCC": 2000, "DDD": 800, "EEE": 100}
E = {"AAA": {"when": "post", "days": [["2025-12-31", "2026-02-04", LINK + "a1"], ["2026-09-30", "2026-11-05", LINK + "a2"], ["2026-12-31", "2027-01-20", LINK + "a3"]], "why": {"2026-11-05": ["It sold more tests & tools.", LINK + "why"]}},
     "BBB": {"when": "pre", "days": [["2025-12-31", "2026-01-26", LINK + "b1"], ["2026-09-30", "2026-10-20", LINK + "b2"]]},
     "CCC": {"when": "day", "days": [["2025-11-30", "2025-12-29", LINK + "c1"], ["2026-11-30", "2026-12-10", LINK + "c2", "sales"], ["2027-02-28", "2027-03-10", LINK + "c3", "sales"]]},
     "DDD": {"days": [["2025-12-31", "2026-02-28", LINK + "d1", "", "pre"], ["2026-09-30", "2026-10-31", LINK + "d2", "", "pre"]]}}
SHARE = {"AAA": steps((100, "2026-10-01"), (110, "2026-11-06"), (120, "2026-12-01")), "BBB": steps((50, "2026-10-01"), (45, "2026-10-20")),
         "CCC": steps((5, "2026-10-01"), (5.5, "2026-12-10")), "DDD": steps((40, "2026-10-01")), "EEE": {SNAP: 10.0}}


def small(days=None, snap=SNAP, clock=None, px=SHARE):
    """(rows, past, what work() gives back) of five companies. EEE came to the market on the last day."""
    rows = [firm(t, px[t][max(px[t])], n) for t, n in COUNT.items()]
    C = {t: {"q": {"2026-09-30": n}, "now": ["2026-12-31", n]} for t, n in COUNT.items()}
    H = {"start": str(START), "px": {t: HIST.encode(x, START) for t, x in px.items()}, "fx": {}}
    past = WORTH.Past(H, C, {"home": {}, "blocks": {}, "values": {}, "float": {}, "own": {}}, lambda t: "USD", {})
    return rows, past, EARNINGS.work(E if days is None else days, {}, rows, past, snap - dt.timedelta(days=1) if clock else snap)


def test_the_time_tells_which_close_knows_the_results():
    days = [D(d) for d in ("2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02")]
    pair = lambda d, when: EARNINGS.closes(days, D(d), when)
    assert pair("2026-10-29", "pre") == pair("2026-10-29", "day") == pair("2026-10-29", None) == (days[0], days[1]) and pair("2026-10-29", "post") == (days[1], days[2])
    assert pair("2026-10-31", "pre") == pair("2026-10-31", "post") == (days[2], days[3])        # a Saturday
    assert pair("2026-11-02", "post") is None and pair("2026-10-28", "pre") is None              # one close is not there yet, or not any more
    assert [EARNINGS.side(c) for c in ("06:00", "09:29", "09:30", "15:59", "16:00", "post", "pre")] == ["pre", "pre", "day", "day", "post", "post", "pre"]


def test_moves_after_the_results():
    rows, _, K = small()
    a, b, c, d = (K[t][0] for t in ("AAA", "BBB", "CCC", "DDD"))
    assert [(str(x.d), x.at and str(x.at), x.pct and round(x.pct, 6), x.usd and round(x.usd)) for x in a] == [("2026-02-04", None, None, None), ("2026-11-05", "2026-11-06", 10.0, 10_000_000_000)]
    assert (round(b[1].pct, 6), round(b[1].usd)) == (-10, -2_500_000_000) and (c[1].kind, round(c[1].pct, 6)) == ("sales", 10)
    assert str(d[1].at) == "2026-11-02" and d[1].pct == 0 and K["EEE"] == ([], [])
    assert a[1].why[0] == "It sold more tests & tools." and a[0].why is None


def test_the_next_day_is_announced_or_expected():
    K = small()[2]
    coming = {t: [(str(x.d), x.to, x.when, x.sure, x.kind) for x in K[t][1]] for t in K}
    assert coming["AAA"] == [("2027-01-20", "2026-12-31", "post", True, ""), ("2027-11-04", "2027-09-30", "post", False, "")]
    assert coming["BBB"] == [("2027-01-25", "2026-12-31", "pre", False, ""), ("2027-10-19", "2027-09-30", "pre", False, "")]
    # Each kind of day has its own rhythm. The day of December has passed and nobody has confirmed it.
    assert coming["CCC"] == [("2026-12-28", "2026-11-30", "day", False, ""), ("2027-03-10", "2027-02-28", "day", True, "sales"), ("2027-12-09", "2027-11-30", "day", False, "sales")]
    assert [str(EARNINGS.coming(K[t][1], SNAP).d) if EARNINGS.coming(K[t][1], SNAP) else None for t in K] == ["2027-01-20", "2027-01-25", None, "2027-02-27", None]
    gone = EARNINGS.work(E, {}, small()[0], small()[1], D("2027-02-12"))      # 46 days later the unconfirmed day is dropped
    assert [str(x.d) for x in gone["CCC"][1]][0] == "2027-03-10"
    assert [EARNINGS.later(x) for x in ("2026-09-26", "2025-12-31", "2026-02-28", "2024-02-29")] == ["2027-09-25", "2026-12-31", "2027-02-28", "2025-02-28"]


def test_a_filing_takes_the_place_of_the_announced_day():
    X = {"AAA": [["2025-12-31", "2026-02-05", LINK + "sec", "16:20"], ["2026-12-31", "2027-01-20", LINK + "sec2", "16:31", 1]]}
    e = {"AAA": {"days": [["2025-12-31", "2026-02-04", LINK + "a"], ["2026-12-31", "2027-01-20", LINK + "b"], ["2026-12-31", "2027-01-19", LINK + "c", "sales"], ["2027-03-31", "2027-04-20", LINK + "d"]]}}
    assert [(str(x.d), x.u.rsplit("/", 1)[1], x.kind, x.when) for x in EARNINGS.known(e, X, "AAA")] == [("2026-02-05", "sec", "", "post"), ("2027-01-19", "c", "sales", "post"), ("2027-01-20", "sec2", "", "post"), ("2027-04-20", "d", "", "post")]


def test_the_rows_of_the_main_page():
    rows, _, K = small()
    for r in rows:
        r.update(nx="1999-01-01", lm=99)        # what the run before wrote
    EARNINGS.put(rows, K, SNAP)
    got = {r["t"]: {k: r[k] for k in ("nx", "nxw", "nxe", "lr", "lm") if k in r} for r in rows}
    assert got == {"AAA": {"nx": "2027-01-20", "nxw": "post", "lr": "2026-11-05", "lm": 10}, "BBB": {"nx": "2027-01-25", "nxw": "pre", "nxe": 1, "lr": "2026-10-20", "lm": -10},
                   "CCC": {"lr": "2025-12-29"}, "DDD": {"nx": "2027-02-27", "nxe": 1, "lr": "2026-10-31", "lm": 0}, "EEE": {}}


# The page

def write(site, rows, past, K, snap=SNAP, clock=None, size=100, at=None):
    """(the page, [(file, picture)], lines for the run report)"""
    at = at or {r["t"]: r["t"].lower() for r in rows}
    url, jobs, said = SEASON.build(str(site), PAGES.shell(DATA)[0], "", lambda r: '<span class="av"></span>', at, rows, K, snap, LOOKS, "<svg></svg>", PEN, clock, {}, size)
    assert url == PAGES.HOME + "earnings/"
    return (site / "earnings" / "index.html").read_text(encoding="utf-8"), jobs, said


def plain(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text[text.index("<main>"):text.index("</main>")])).replace(" .", ".").replace(" ,", ",")


def seats(text, week):
    """{day: [(company, the rest of its words, True for an announced day), ...]} of one week on the board."""
    pane = re.search(rf'<div class="wk p\d+"[^>]*><h2><span>Week of {week}</span>.*?(?=<div class="wk |<ul class="keys">)', text, re.S)[0]
    return {d: [(a, re.sub(r"<[^>]+>", "", rest), 'class="ab"' not in tag) for tag, a, rest in re.findall(r'(<a href="/([^/]+)/"[^>]*>)(.*?)</a>', part, re.S)]
            for d, part in re.findall(r'<h3 data-d="([\d-]+)">(.*?)(?=<h3 |</ol>)', pane, re.S)}


def test_the_page_of_a_small_world(tmp_path):
    text, jobs, said = write(tmp_path, *small())
    words = plain(text)
    assert "Earnings calendar, next date Jan 20 $120 billion Aaa Corp reports on that day. It makes up 64.3% of the Top 100\u2019s total market value at the close of Dec 31, 2026." in words
    assert "Next 30 days 2 companies Busiest week Jan 18 1 company Average move 6.7% after the latest results Rose and fell 1 and 1 after the latest results" in words
    assert "Aaa Corp reports in the week of Jan 18. It is worth $120 billion, 64.3% of the Top 100\u2019s total market value." in words
    # The board: an announced day, an expected one, and past ones with their moves.
    assert seats(text, "Jan 18")["2027-01-20"] == [("aaa", "Aaa Corp", True)] and seats(text, "Jan 25")["2027-01-25"] == [("bbb", "Bbb Corp, expected", False)]
    assert seats(text, "Dec 7")["2026-12-10"] == [("ccc", "Ccc Corpsales+10.0%", True)] and seats(text, "Feb 22")["2027-02-27"] == [("ddd", "Ddd Corp, expected", False)]
    assert 'aria-label="Week of Jan 18: 1 company"' in text and re.search(r'id="w(\d+)" checked aria-label="Week of Jan 18', text)
    assert rows_of(text, "dates")[1:] == [
        ["The day has passed, and no source confirms the results yet", "1 company", "", "", "", ""],
        ["About Dec 28", "Ccc Corp", "During trading", "$11 B", "-", "-", "-"],
        ["Week of Jan 18", "1 company", "$120 B", "", "", ""],
        ["Wed, Jan 20", "Aaa Corp", "After the close", "$120 B", "Nov 5, 2026 +10.0%", "-", "-"],
        ["Week of Jan 25", "1 company", "$22.5 B", "", "", ""],
        ["About Jan 25", "Bbb Corp", "Before the open", "$22.5 B", "Oct 20, 2026 \u221210.0%", "-", "-"],
        ["Week of Feb 22", "1 company", "$32 B", "", "", ""],
        ["About Feb 27", "Ddd Corp", "On the weekend", "$32 B", "Oct 31, 2026 0.0%", "-", "-"],
        ["Week of Mar 8", "1 company", "$11 B", "", "", ""],
        ["Wed, Mar 10", "Ccc Corp sales", "During trading", "$11 B", "-", "-", "-"]]
    assert "No day yet: Eee Corp. It is new on the market, so no day of a year before is known." in words
    assert "1 of 3 share prices rose on the first close after the results, and 1 fell. The average move was 6.7%." in words
    # The largest moves stand with their reasons, and a move without one goes to the weekly check.
    assert rows_of(text, "largest")[1:] == [["Aaa Corp It sold more tests &amp; tools. Source", "Nov 5, 2026", "+10.0% +$10 B"], ["Bbb Corp", "Oct 20, 2026", "\u221210.0% \u2212$2.5 B"], ["Ddd Corp", "Oct 31, 2026", "0.0%"]]
    assert said[0] == "earnings page: 8 past days, 2 announced and 6 expected"
    assert said[1:] == [SEASON.MISSING + "Bbb Corp (BBB), results on 2026-10-20, \u221210.0%", SEASON.MISSING + "Ddd Corp (DDD), results on 2026-10-31, 0.0%"]
    assert [os.path.basename(p) for p, _ in jobs] == ["card.png"] and "Week of Jan 18" in no_spans(jobs[0][1]) and "Aaa Corp reports. It is worth $120 billion." in jobs[0][1]


def test_a_live_page_keeps_the_day_open(tmp_path):
    days = {**E, "BBB": {"when": "pre", "days": [*E["BBB"]["days"], ["2026-11-30", "2026-12-31", LINK + "b3"]]}}
    text, _, said = write(tmp_path, *small(days, clock="2:15 PM ET"), clock="2:15 PM ET")
    words = plain(text)
    assert "Earnings calendar, today Dec 31 $22.5 billion Bbb Corp reports on that day." in words and "total market value at 2:15 PM ET." in words
    assert said[0] == "earnings page: 8 past days, 3 announced and 5 expected"
    assert seats(text, "Dec 28")["2026-12-31"] == [("bbb", "Bbb Corp", True)]        # once, and without a move
    text, _, said = write(tmp_path, *small(days))           # after the close the day is over
    assert "Earnings calendar, next date Jan 20" in plain(text) and said[0] == "earnings page: 9 past days, 2 announced and 6 expected"


def test_companies_outside_the_list_stand_at_the_end(tmp_path):
    text, *_ = write(tmp_path, *small(), size=3)            # AAA, DDD and BBB are the largest
    assert "when the 3 largest companies report" in text and "Ranks 4 to 5" in text and [r[1] for r in rows_of(text, "more") if len(r) > 6 and r[0].startswith("Wed")] == ["Ccc Corp sales"]
    assert "ccc" not in re.search(r'<section id="dates".*?</section>', text, re.S)[0]


def test_without_a_coming_day_the_page_says_so(tmp_path):
    rows, past, _ = small()
    K = {t: (done, []) for t, (done, _) in small()[2].items()}
    text, jobs, said = write(tmp_path, rows, past, K)
    assert "No coming day is stored after Dec 31, 2026." in plain(text) and not jobs and PAGES.HOME + "og.png" in text and "How share prices moved" in text
    assert SEASON.build(str(tmp_path), "", "", None, {}, rows, {t: ([], []) for t in K}, SNAP, LOOKS, "", PEN) == (None, [], ["earnings page: none, because no day is stored"])


def test_the_part_on_the_page_of_a_company():
    rows, _, K = small()
    part = {r["t"]: SEASON.own(r, *K[r["t"]], SNAP) for r in rows}
    words = {t: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).replace(" ,", ",").replace(" .", ".") for t, x in part.items()}
    assert f'Aaa Corp reports next on <a href="{LINK}a3" rel="noopener"><b>Wednesday, Jan 20, 2027</b></a>, after the close.' in part["AAA"]
    assert "Bbb Corp has not announced its next results day. The results should come about Jan 25, 2027, on the same weekday as a year before." in words["BBB"]
    assert words["CCC"].startswith(" Results days No coming day is known for Ccc Corp. It has also announced Mar 10, 2027 (sales).")
    assert "Nov 5, 2026 It sold more tests &amp; tools. Source Sep 30, 2026 +10.0% +$10 B" in words["AAA"] and part["EEE"] == ""
    assert [SEASON.soon(K[t][1], SNAP) for t in K] == [" Next results on Jan 20, 2027.", " Next results about Jan 25, 2027.", "", " Next results about Feb 27, 2027.", ""]


# With the stored days

@pytest.fixture(scope="module")
def real(tmp_path_factory):
    w = stored()
    at = PAGES.addresses([r for r in w["rows"] if r["k"] == "co"])
    return w, at, *write(tmp_path_factory.mktemp("site"), w["rows"], w["past"], w["told"], w["snap"], at=at)


def test_the_real_page_is_well_formed_and_its_links_lead_somewhere(real):
    w, at, text, jobs, _ = real
    main = text[text.index("<main>"):text.index("</main>")]
    tags = Tags()
    tags.feed(main + "</main>")
    assert not tags.wrong and not tags.open, (tags.wrong, tags.open)
    assert text.count("<h1>") == 1 and "{{" not in text and "\u2014" not in main and not re.search(r"\b(None|nan|inf)\b", re.sub(r"<[^>]+>", " ", main))
    ids = re.findall(r' id="([^"]+)"', text)
    assert len(ids) == len(set(ids)) and set(re.findall(r'<label for="(w\d+)"', text)) == {f"w{i}" for i in range(SEASON.BEFORE + SEASON.AFTER + 1)}
    assert not {a for a in re.findall(r'href="/([^"#]+)/"', main)} - set(at.values()) - {"data"}
    title, desc = re.search(r"<title>(.*?)</title>", text)[1], re.search(r'<meta name="description" content="(.*?)">', text)[1]
    assert 30 < len(title) < 80 and "results" in desc and len(desc) < 300
    facts = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text)[1])["@graph"]
    assert next(x for x in facts if x["@type"] == "Dataset")["distribution"][0]["contentUrl"] == PAGES.HOME + "earnings.ics"
    assert len(jobs) == 1 and jobs[0][1].startswith("<svg")
    assert re.findall(r'<a href="([^"]+)"[^>]* aria-current="page">', text) == ["/earnings/"]     # the tray at the top marks the page


def test_the_calendar_leads_to_the_rows(real):
    w, at, text, *_ = real
    ev = read_feed(EARNINGS.feed(w["told"], w["rows"], w["snap"], 100))
    days = [x["URL"].split("#")[1] for x in ev]
    assert len({x["UID"] for x in ev}) == len(ev) > 40 and days == sorted(days)
    coming = {d for d in days if d > f"on-{w['snap']}"}
    assert len(coming) > 20 and not coming - set(ids_of(text))
    # Neither a price nor a value nor a change may leave the site with this file.
    assert not re.search(r"[$%\u20ac\u00a3\u2212]|\d\.\d", "".join(x["SUMMARY"] + x["DESCRIPTION"] for x in ev))


def ids_of(text):
    return re.findall(r'<tr id="(on-[\d-]+)">', text)


def test_the_calendar_groups_the_companies_of_a_day():
    rows, _, K = small({**E, "BBB": {"when": "pre", "days": [*E["BBB"]["days"], ["2026-12-31", "2027-01-20", LINK + "b3"]]}})
    ev = {x["UID"][8:16]: x for x in read_feed(EARNINGS.feed(K, rows, SNAP, 100))}
    assert list(ev) == ["20261105", "20261210", "20270120", "20270227", "20270310"]      # sixty days back, and 120 days ahead
    x = ev["20270120"]
    assert (x["SUMMARY"], x["STATUS"], x["DTSTART;VALUE=DATE"], x["DTEND;VALUE=DATE"]) == ("Results: Aaa Corp\\, Bbb Corp", "CONFIRMED", "20270120", "20270121")
    assert x["DESCRIPTION"].startswith("Before the market opens:\\nBbb Corp\\n\\nAfter the market closes:\\nAaa Corp\\n\\n")
    assert (ev["20270227"]["SUMMARY"], ev["20270227"]["STATUS"]) == ("Results expected: Ddd Corp", "TENTATIVE") and "Ccc Corp (sales)" in ev["20270310"]["DESCRIPTION"]


def test_the_file_of_the_results_days():
    rows, _, K = small()
    x = FILES.report_days({r["t"]: r["n"] for r in rows}, K, SNAP)
    got = [dict(zip([c for c, *_ in x.cols], r)) for r in x.rows]
    assert [(r["date"], r["status"], r["ticker"], r["brings"], r["time"]) for r in got if "2026-12-01" < r["date"] < "2027-04-01"] == [
        ("2026-12-10", "past", "CCC", "sales", "during trading"), ("2027-01-20", "announced", "AAA", "full results", "after the close"), ("2027-01-25", "expected", "BBB", "full results", "before the open"),
        ("2027-02-27", "expected", "DDD", "full results", ""), ("2027-03-10", "announced", "CCC", "sales", "during trading")]
    assert all(bool(r["source"]) == (r["status"] != "expected") for r in got) and len(got) == 8 + 2 + 6


def test_words_and_logos_on_the_picture_stay_inside():
    logo = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><path d="M0 0h9v9z"/></svg>'
    for n in (1, 2, 4, 5, 9, 10, 16, 23):
        days = [(f"{d} 31", [(logo if i % 3 else "A", i % 2 == 0) for i in range(n if d == "Wed" else 0)]) for d in "Mon Tue Wed Thu Fri".split()]
        svg = CARDS.week(PEN, "Week of Mar 31", "A" * 60, days, "A dashed frame marks a day.", "<svg></svg>")
        boxes = [tuple(map(float, m)) for m in re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="[\d.]+" fill="#fff"/>', svg)]
        wide, left = (CARDS.W - 2 * CARDS.EDGE) / 5, CARDS.EDGE + 2 * (CARDS.W - 2 * CARDS.EDGE) / 5
        assert len(boxes) == (n if n <= 16 else 15) and all(left <= x and x + a <= left + wide and y > 282 and y + b <= 282 + 288 for x, y, a, b in boxes), n
        assert ("+8" in svg) == (n == 23), n


# The stored files

def test_stored_days_are_complete():
    E, X, S = read("earnings.json"), read("releases.json"), read("sec.json")
    rows = read("data.json")["rows"] + read("watch.json")["rows"]
    co = {r["t"] for r in rows if r["k"] == "co"}
    assert set(E) | set(X) <= co and set(X) <= {t for t in S if not E.get(t, {}).get("hand")} | {t for t, e in E.items() if e.get("cik")}
    for t, e in E.items():
        assert set(e) <= {"when", "days", "cik", "hand", "why"} and e.get("when", "pre") in EARNINGS.WHEN, t
        days = e.get("days", [])
        assert [x[1] for x in days] == sorted(x[1] for x in days), t
        for to, d, u, *more in days:
            kind, when = (more + ["", ""])[:2]
            assert kind in EARNINGS.KINDS and when in ("", *EARNINGS.WHEN) and len(more) < 3 and u.startswith("https://"), (t, d)
            assert d >= EARNINGS.START and -20 < (D(d) - D(to)).days < 190, (t, to, d)      # sales of a quarter can come before its last day, and some annual reports take half a year
        told = {str(x.d) for x in EARNINGS.known(E, X, t)}
        for d, (words, u) in e.get("why", {}).items():
            assert d in told and 30 <= len(words) <= 170 and words.endswith(".") and "%" not in words and "\u2014" not in words and u.startswith("https://"), (t, d)
    for t, xs in X.items():
        assert xs == sorted(xs) and all(r[1] >= EARNINGS.START and 0 < (D(r[1]) - D(r[0])).days < 120 and r[2].startswith("https://") and re.fullmatch(r"\d\d:\d\d|pre|day|post", r[3]) for r in xs), t
    # Every company of the list has a past day, apart from those that came to the market a short while ago.
    top = sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"])[:100]
    bare = [r["n"] for r in top if not EARNINGS.known(E, X, r["t"])]
    assert len(bare) < 4, bare


def test_every_run_writes_the_days(tmp_path):
    px = {"AAPL": flat(200, 210), "SIE.DE": flat(100), "EURUSD=X": flat(1.2)}
    d = world(tmp_path, {"AAPL": 1000, "SIE.DE": 800}, px)
    days = {"AAPL": {"when": "post", "days": [["2026-09-26", "2026-12-21", LINK + "a"], ["2026-12-26", "2027-01-28", LINK + "b"]]}, "SIE.DE": {"days": [["2025-12-31", "2026-02-12", LINK + "c", "", "pre"]]}}
    json.dump(days, open(d / "earnings.json", "w"))
    for flags in (("--intraday",), ()):
        (d / "site" / "earnings.ics").unlink(missing_ok=True)
        go(d, px, now=dt.datetime(2026, 12, 22, 17 if flags else 22, tzinfo=dt.timezone.utc), flags=flags)
        assert [e["SUMMARY"] for e in read_feed(open(d / "site" / "earnings.ics", newline="").read())] == ["Results: Apple", "Results: Apple", "Results expected: Siemens"]
    row = {r["t"]: r for r in json.load(open(d / "data.json"))["rows"]}
    assert [row["AAPL"].get(k) for k in ("nx", "nxw", "nxe", "lr", "lm")] == ["2027-01-28", "post", None, "2026-12-21", 5] and row["SIE.DE"]["nxe"] == 1
    # A slip in the file costs the calendar of this run and nothing else. The feed of the run before stays.
    json.dump({"AAPL": {"days": [["2026-09-26", "21 Dec", LINK]]}}, open(d / "earnings.json", "w"))
    rows, cov, rep = go(d, px)
    assert "results days: none, ValueError" in rep and "nx" not in rows["AAPL"] and cov["pct"] == 100 and (d / "site" / "earnings.ics").exists()
