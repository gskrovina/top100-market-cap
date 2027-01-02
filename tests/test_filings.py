"""Offline tests for the reader of new SEC reports: made-up figures, no network."""
import copy, datetime as dt, json, os, re, shutil, sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import filings as F
import results as R

REV, OP, NI = "Revenues", "OperatingIncomeLoss", "NetIncomeLoss"
NAMES = {"cik": [77], "rev": [REV], "op": [OP], "ni": [NI]}
# Each report of a company: number of the filing, form, day it was filed, last day, and its columns.
Y24 = ("0000000077-25-000001", "10-K", "2025-02-10", "2024-12-31", {("2024-01-01", "2024-12-31"): (400, 80, 40), ("2023-01-01", "2023-12-31"): (360, 70, 36)})
Q124 = ("0000000077-24-000002", "10-Q", "2024-04-25", "2024-03-31", {("2024-01-01", "2024-03-31"): (90, 18, 9)})
Q125 = ("0000000077-25-000002", "10-Q", "2025-04-25", "2025-03-31", {("2025-01-01", "2025-03-31"): (110, 22, 11), ("2024-01-01", "2024-03-31"): (90, 18, 9)})
Y25 = ("0000000077-26-000001", "10-K", "2026-02-10", "2025-12-31", {("2025-01-01", "2025-12-31"): (480, 96, 48), ("2024-01-01", "2024-12-31"): (400, 80, 40)})
Q126 = ("0000000077-26-000002", "10-Q", "2026-04-25", "2026-03-31", {("2026-01-01", "2026-03-31"): (140, 28, 14), ("2025-01-01", "2025-03-31"): (110, 22, 11)})
ALL = [Q124, Y24, Q125, Y25, Q126]


def facts(reports, shares=10):
    """The SEC's data file for these reports, with earnings per share for ten million shares."""
    g = {}
    for a, form, filed, _, columns in reports:
        for (s, e), v in columns.items():
            for name, unit, x in ((REV, "USD", v[0]), (OP, "USD", v[1]), (NI, "USD", v[2]), ("EarningsPerShareDiluted", "USD/shares", v[2] and v[2] / shares),
                                  ("WeightedAverageNumberOfDilutedSharesOutstanding", "shares", shares)):
                if x is not None:
                    g.setdefault(name, {"units": {unit: []}})["units"][unit].append(
                        {"start": s, "end": e, "val": x if unit == "USD/shares" else x * 1e6, "filed": filed, "accn": a, "form": form})
    return {"facts": {"us-gaap": g}}


def listing(reports):
    return {"filings": {"recent": {"form": [r[1] for r in reports], "reportDate": [r[3] for r in reports], "filingDate": [r[2] for r in reports],
                                   "isXBRL": [1] * len(reports), "accessionNumber": [r[0] for r in reports], "primaryDocument": [f"x{r[0][-2:]}.htm" for r in reports]}}}


def made(reports, end, names=NAMES):
    return F.block(F.lines([facts(reports)], names), R.day(end), lambda a: a)


def changed(report, column, values):
    return (*report[:4], {**report[4], column: values})


def server(reports, asked=None):
    def get(path):
        if asked is not None:
            asked.append(path)
        return listing(reports) if path.startswith("submissions/") else facts(reports)
    return get


def test_rows_of_a_quarter_and_of_a_full_year():
    q = made(ALL, "2026-03-31")
    assert [p[:5] for p in q["p"]] == [["2024-01-01", "2024-03-31", 90, 18, 9], ["2024-01-01", "2024-12-31", 400, 80, 40], ["2025-01-01", "2025-03-31", 110, 22, 11],
                                       ["2025-01-01", "2025-12-31", 480, 96, 48], ["2026-01-01", "2026-03-31", 140, 28, 14]]
    assert [q["u"][p[5]] for p in q["p"]] == [Q125[0], Y25[0], Q126[0], Y25[0], Q126[0]] and set(q) == {"p", "u"}
    x = R.last12(q)
    assert (x["rev"], x["op"], x["ni"], x["to"], x["rg"]) == (510, 102, 51, "2026-03-31", 21.4)    # 480 + 140 - 110 against 400 + 110 - 90
    y = made(ALL[:4], "2025-12-31")
    assert [p[1] for p in y["p"]] == ["2024-12-31", "2025-12-31"] and R.last12(y)["rev"] == 480
    assert made(ALL[2:4], "2026-03-31") is None      # nothing filed for that day yet


def test_months_of_last_year_stay_on_the_basis_of_their_full_year():
    # Part of the company was sold in the new quarter: the full year still holds it, so the months to take off have to hold it too.
    sold = changed(Q126, ("2025-01-01", "2025-03-31"), (100, 20, 10))
    b = made(ALL[:4] + [sold], "2026-03-31")
    assert b["first"][0][2:5] == [110, 22, 11] and "part" not in b and R.last12(b)["rev"] == 480 + 140 - 110
    # It was sold before the annual report, which restated the year before. Then the months come as they were printed last.
    year = changed(changed(Y25, ("2025-01-01", "2025-12-31"), (450, 90, 45)), ("2024-01-01", "2024-12-31"), (370, 74, 37))
    b = made(ALL[:3] + [year, sold], "2026-03-31")
    assert "first" not in b and b["part"] == 1 and R.last12(b)["rev"] == 450 + 140 - 100
    assert R.last12(b)["rg"] == 40 and R.last12(b)["gm"] == 3       # the months of 2024 are on the old basis, so growth compares the quarters


def test_sums_of_12_months_and_odd_calendars():
    # Some companies print 12 months in every quarterly report. Only an annual report names the full year.
    b = made(ALL[:4] + [changed(Q126, ("2025-04-01", "2026-03-31"), (510, 102, 51))], "2026-03-31")
    assert b == made(ALL, "2026-03-31")
    # Years of 52 weeks end on another day each year.
    move = {"2024-01-01": "2023-12-31", "2024-03-31": "2024-03-30", "2024-12-31": "2024-12-28", "2025-01-01": "2024-12-29", "2025-03-31": "2025-03-29",
            "2025-12-31": "2025-12-27", "2026-01-01": "2025-12-28", "2026-03-31": "2026-03-28"}
    odd = [(*r[:3], move.get(r[3], r[3]), {tuple(move.get(d, d) for d in k): v for k, v in r[4].items()}) for r in ALL]
    b = made(odd, "2026-03-28")
    assert R.last12(b)["rev"] == 510 and b["p"][-1][:2] == ["2025-12-28", "2026-03-28"]


def test_two_names_for_one_line_and_one_line_minus_another():
    file = facts(ALL)
    g = file["facts"]["us-gaap"]
    old = [f for f in g[REV]["units"]["USD"] if f["filed"] < "2026"]
    g[REV]["units"]["USD"] = [f for f in g[REV]["units"]["USD"] if f["filed"] > "2026"]
    g["SalesRevenueNet"] = {"units": {"USD": old}}
    assert F.block(F.lines([file], NAMES), R.day("2026-03-31"), str)["p"][0][2] is None
    assert F.block(F.lines([file], {**NAMES, "rev": [REV, "SalesRevenueNet"]}), R.day("2026-03-31"), str)["p"][0][2] == 90
    b = made(ALL, "2026-03-31", {**NAMES, "ni": [f"{OP} - {NI}"]})
    assert b["p"][-1][4] == 28 - 14 and b["p"][-1][2] == 140


def why(old, reports, end="2026-03-31", names=NAMES, file=None):
    L = F.lines([file or facts(reports)], names)
    return F.doubt(old, F.block(L, R.day(end), str), L)


def test_checks_stop_a_wrong_report():
    old, new = made(ALL[:4], "2025-12-31"), ("2026-01-01", "2026-03-31")

    def quarter(*v):
        return why(old, ALL[:4] + [changed(Q126, new, v)])
    assert why(old, ALL) is None
    assert quarter(None, 28, 14) == "no figure for the sales"
    assert quarter(140, None, 14) == "no figure for the operating income"
    assert quarter(14000, 28, 14) == "sales of 12 months went from 480 to 14,370 million"
    assert quarter(0.14, 28, 14) == "sales of the newest quarter are 0 million after 120 million in an average one"
    assert quarter(140, 90, 14) == "operating income went from 20% of sales to 64% in the newest quarter"
    assert why(old, ALL, names={**NAMES, "ni": [OP]}) == "the net income of the last report cannot be found"
    last_year = ("2025-01-01", "2025-03-31")
    assert why(old, ALL[:4] + [changed(Q126, last_year, (90, 22, 11))]) == "last year's months are restated, sales from 110 to 90 million"
    assert why(old, ALL[:4] + [changed(Q126, last_year, (109, 22, 11))]) is None        # too small to matter


def test_net_income_has_to_agree_with_the_earnings_per_share():
    old = made(ALL[:4], "2025-12-31")

    def file(wrong=1, without=()):
        x = facts(ALL)
        for f in x["facts"]["us-gaap"][NI]["units"]["USD"]:
            if f["end"] == "2026-03-31":
                f["val"] *= wrong
        for name in without:
            del x["facts"]["us-gaap"][name]
        return x
    count, each = "WeightedAverageNumberOfDilutedSharesOutstanding", "EarningsPerShareDiluted"
    for wrong in (1 / 1000, 1000, -1, 0.7):
        assert why(old, None, file=file(wrong)) == "the net income does not agree with the earnings per share"
        assert why(old, None, file=file(wrong, [count])) == "the net income does not agree with the earnings per share"      # held against the reports before
    assert why(old, None, file=file()) is None and why(old, None, file=file(1, [count, each])) is None
    assert why(old, None, file=file(-10, [count, each])) == "net income went from 10% of sales to -100% in the newest quarter"


def test_the_quarters_have_to_add_up():
    q225 = ("0000000077-25-000003", "10-Q", "2025-07-25", "2025-06-30", {("2025-01-01", "2025-06-30"): (230, 46, 23), ("2025-04-01", "2025-06-30"): (120, 24, 12), ("2024-01-01", "2024-06-30"): (190, 38, 19)})
    q224 = ("0000000077-24-000003", "10-Q", "2024-07-25", "2024-06-30", {("2024-01-01", "2024-06-30"): (190, 38, 19)})
    q226 = ("0000000077-26-000003", "10-Q", "2026-07-25", "2026-06-30", {("2026-01-01", "2026-06-30"): (290, 58, 29), ("2026-04-01", "2026-06-30"): (150, 30, 15), ("2025-01-01", "2025-06-30"): (230, 46, 23)})
    before = [Q124, q224, Y24, Q125, q225, Y25, Q126]
    old = made(ALL, "2026-03-31")
    assert why(old, before + [q226], "2026-06-30") is None
    assert R.last12(made(before + [q226], "2026-06-30"))["rev"] == 480 + 290 - 230
    assert why(old, before + [changed(q226, ("2026-01-01", "2026-06-30"), (310, 58, 29))], "2026-06-30") == "the sales of the quarters do not add up"
    assert F.quarter(["2026-01-01", "2026-06-30", 290, 58, 29], F.lines([facts(before + [q226])], NAMES)) == [150, 30, 15]


def test_a_new_report_is_read_once_and_a_person_can_correct_it():
    B = {"AAA": {"cur": "USD", "names": [None, None, "Net income for common shares"], "part": 1, "why": ["2026-03-31", "A sale."], **made(ALL[:4], "2025-12-31")}}
    X, S, asked = {}, {"AAA": NAMES}, []
    today = dt.date(2026, 4, 26)
    assert F.refresh(X, B, S, {"AAA": "Triple A"}, today, server(ALL, asked)) == ["new reports from the SEC: 1: Triple A (to 2026-03-31)"]
    assert asked == ["submissions/CIK0000000077.json", "api/xbrl/companyfacts/CIK0000000077.json"]
    assert X["AAA"]["u"][-1] == "https://www.sec.gov/Archives/edgar/data/77/000000007726000002/x02.htm"
    b = F.merge(B, X)["AAA"]
    assert R.last12(b)["rev"] == 510 and b["names"] == B["AAA"]["names"] and b["why"] == B["AAA"]["why"] and "part" not in b
    asked.clear()
    assert F.refresh(X, B, S, {}, today, server(ALL, asked)) == [] and not asked      # the next report cannot be out yet
    B["AAA"] = {"cur": "USD", **copy.deepcopy(X["AAA"])}       # a person enters the same report
    B["AAA"]["p"][-1][2] = 141
    assert F.merge(B, X)["AAA"]["p"][-1][2] == 141
    F.refresh(X, B, S, {}, today, server(ALL))
    assert X == {}


def test_what_the_run_report_says():
    B, S = {"AAA": {"cur": "USD", **made(ALL[:4], "2025-12-31")}}, {"AAA": NAMES}
    bad = ALL[:4] + [changed(Q126, ("2026-01-01", "2026-03-31"), (None, 28, 14))]
    assert F.refresh({}, B, S, {}, dt.date(2026, 4, 26), server(bad)) == ["a person has to enter these reports: 1: AAA (to 2026-03-31, no figure for the sales)"]

    def behind(path):      # the list has the new report and the data file does not have it yet
        return listing(ALL) if path.startswith("submissions/") else facts(ALL[:4])
    assert F.refresh({}, B, S, {}, dt.date(2026, 4, 27), behind) == []
    assert "its figures are not in the SEC's data" in F.refresh({}, B, S, {}, dt.date(2026, 4, 30), behind)[0]

    def busy(path):
        raise F.Busy("answer 429")
    assert F.refresh({}, B, S, {}, dt.date(2026, 4, 26), busy) == ["the SEC did not answer (answer 429), 1 of 1 companies wait for the next run"]
    assert F.refresh({}, B, S, {}, dt.date(2026, 3, 1), busy) == []         # too early to ask
    assert F.refresh({}, B, S, {}, dt.date(2026, 6, 10), server(ALL[:4])) == ["the SEC should have a newer report: 1: AAA (2025-12-31)"]
    # A file in another shape names the company and leaves the others alone.
    two = {"AAA": B["AAA"], "BBB": copy.deepcopy(B["AAA"])}
    odd = server(ALL)
    log = F.refresh({}, two, {"AAA": NAMES, "BBB": {**NAMES, "cik": [88]}}, {}, dt.date(2026, 4, 26), lambda path: {"filings": {}} if "88" in path else odd(path))
    assert log == ["new reports from the SEC: 1: AAA (to 2026-03-31)", "a person has to enter these reports: 1: BBB (odd file, KeyError 'recent')"]


def balance(file, *rows):
    """Adds counts of shares to a data file: (name, last day, value, day it was filed)."""
    for name, end, n, filed in rows:
        file["facts"]["us-gaap"].setdefault(name, {"units": {"shares": []}})["units"]["shares"].append({"end": end, "val": n, "filed": filed, "accn": filed, "form": "10-Q"})
    return file


def test_the_number_of_shares_on_the_last_day():
    out, issued, own = "CommonStockSharesOutstanding", "CommonStockSharesIssued", "TreasuryStockCommonShares"
    file = balance(facts(ALL), (out, "2025-12-31", 10_100_000, "2026-02-10"), (out, "2025-12-31", 10_050_000, "2026-04-25"), (out, "2026-03-31", 10_000_000, "2026-04-25"), (out, "2026-03-31", 9_987_654, "2026-04-25"))
    assert F.count([file], "2025-12-31") == 10.05 and F.count([file], "2026-03-31") == 9.987654       # the last printing, and the figure in full
    assert F.count([file], "2026-06-30") is None and F.count([facts(ALL)], "2026-03-31") is None
    file = balance(facts(ALL), (issued, "2026-03-31", 12_000_000, "2026-04-25"), (own, "2026-03-31", 2_000_000, "2026-04-25"), (issued, "2025-12-31", 12_000_000, "2026-02-10"))
    assert F.count([file], "2026-03-31") == 10 and F.count([file], "2025-12-31") is None
    # The reader hands over the count of the report before and of the new one, also when a person has to enter the figures.
    for reports, note in ((ALL, "new reports from the SEC"), (ALL[:4] + [changed(Q126, ("2026-01-01", "2026-03-31"), (None, 28, 14))], "a person has to enter")):
        full = balance(facts(reports), (out, "2025-12-31", 10_100_000, "2026-02-10"), (out, "2026-03-31", 10_000_000, "2026-04-25"))
        counts, B = {}, {"AAA": {"cur": "USD", **made(ALL[:4], "2025-12-31")}}
        log = F.refresh({}, B, {"AAA": NAMES}, {}, dt.date(2026, 4, 26), lambda p: listing(reports) if p.startswith("submissions/") else full, counts)
        assert log[0].startswith(note) and counts == {"AAA": [("2025-12-31", 10.1), ("2026-03-31", 10.0)]}


def test_news_is_no_report():
    news = listing([Q126, ("0000000077-26-000009", "6-K", "2026-05-12", "2026-05-12", {}), ("0000000077-26-000008", "8-K", "2026-06-30", "2026-06-01", {})])
    assert F.newest(news, dt.date(2025, 12, 31)) == ("2026-03-31", "2026-04-25")
    assert F.newest(news, dt.date(2026, 3, 31)) is None


def test_a_busy_server_is_left_alone(monkeypatch):
    import urllib.error
    tries, naps = [], []

    def no(req, timeout):
        tries.append(req.get_header("User-agent"))
        raise urllib.error.HTTPError(req.full_url, code[0], "no", {}, None)
    monkeypatch.setattr(F.urllib.request, "urlopen", no)
    monkeypatch.setattr(F.time, "sleep", naps.append)
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    for c, n in ((429, 3), (403, 1)):
        code, tries[:] = [c], []
        with pytest.raises(F.Busy):
            F.ask("submissions/CIK0000000077.json")
        assert tries == [F.AGENT] * n
    assert sum(naps) < 60
    monkeypatch.setenv("SEC_CONTACT", "someone")
    with pytest.raises(F.Busy):
        F.ask("submissions/CIK0000000077.json")
    assert tries[-1] == F.AGENT + " (someone)"


def test_the_list_for_the_weekly_check(tmp_path, capsys):
    import todo
    row = {"k": "co", "m": 5}
    rows = [{**row, "t": t, "n": n, **x} for t, n, x in (("US", "Sec Co", {}), ("OUT", "Out Co", {}), ("SOON", "Soon Co", {}), ("OLD", "Old Co", {}), ("KNOWN", "Known Co", {}),
                                                          ("LOSS", "Loss Co", {}), ("DEAR", "Dear Co", {"pe": 400}))] + [{"k": "coin", "m": 9, "t": "BTC", "n": "Bitcoin"}]

    def company(end, ni=48, **more):
        return {"cur": "EUR", "u": [f"https://example.com/{end}"], "p": [["2024-01-01", "2024-12-31", 400, 80, 60, 0], ["2025-01-01", end, 480, 96, ni, 0]], **more}
    B = {"US": company("2025-12-31"), "OUT": company("2025-12-31"), "SOON": company("2025-12-31"), "OLD": company("2025-12-31"), "KNOWN": company("2025-12-31"),
         "LOSS": company("2025-12-31", -5), "DEAR": company("2025-12-31", 1)}
    page = "https://example.com/day"
    known = {"days": [["2025-12-31", "2026-02-20", page], ["2026-03-31", "2026-04-20", page]]}      # it has announced its next day
    E = {"OUT": {"days": [["2025-12-31", "2026-02-20", page], ["2026-02-28", "2026-03-25", page + "/new"]]}, "SOON": {"days": [["2025-03-31", "2025-04-20", page], ["2025-12-31", "2026-02-20", page]]},
         "KNOWN": known, "LOSS": known, "DEAR": {"days": [["2025-02-28", "2025-03-20", page, "sales"], *known["days"]]}}
    X = {"US": [["2025-02-28", "2025-03-20", page, "08:00"], ["2025-12-31", "2026-01-20", page, "08:00"]]}
    C = {"SOON": {"ev": [{"k": "unlock", "d": "2026-04-05", "e": 1, "x": "Shares of the founders."}, {"k": "unlock", "d": "2026-09-05", "e": 1, "x": "Far away."}, {"k": "unlock", "d": "2026-04-06", "x": "A fixed day."}]},
         "OLD": {"now": ["2025-12-20", 384.5], "own": {"was": 390, "x": "Its site.", "u": "https://example.com/shares"}}, "OUT": {"now": ["2026-01-10", 50], "own": {"was": 51, "x": "", "u": ""}}}
    del B["SOON"]["p"][1], B["OLD"]["p"][1]       # one year each: the newest report is a year old
    B["SOON"]["p"][0][:2] = ["2025-01-01", "2025-12-31"]

    def ask(head, B=B, refused=(), on=dt.date(2026, 3, 30), rows=rows, C=C, S={"US": NAMES}, E=E, **more):
        """The lines under the heading that starts with these words."""
        lists = todo.todo(rows, B, S, C, list(refused), on, E=E, X=X, **more)
        return next(v for k, v in lists.items() if k.startswith(head))
    who = lambda lines: [x.split(" (")[0] for x in lines]
    enter = ask("Reports to enter", refused=["Odd Co (to 2026-03-31, no figure for the sales)"])
    assert who(enter) == ["Out Co", "Old Co", "Odd Co"] and "results came out on 2026-03-25, https://example.com/day/new. Last report here: to 2025-12-31" in enter[0]
    assert who(ask("Net incomes")) == ["Loss Co", "Dear Co"]
    assert ask("Unlock days") == ["Soon Co: Shares of the founders. Estimated for 2026-04-05"]
    assert ask("Share counts to look up") == ["Old Co: 384.5 million shares, entered for 2025-12-20, https://example.com/shares"]
    # The day of a year before, moved by 364 days: 2026-03-19 has passed, and 2026-04-19 comes within three weeks.
    assert ask("Results days that have passed") == ["Sec Co (US, rank 1): results expected on 2026-03-19, last day here: 2026-01-20, https://example.com/day",
                                                    "Dear Co (DEAR, rank 7): sales expected on 2026-03-19, last day here: 2026-02-20, https://example.com/day"]
    assert ask("Results days to look up") == ["Soon Co (SOON, rank 3): results expected on 2026-04-19, last day here: 2026-02-20, https://example.com/day"]
    assert not ask("Results days to look up", on=dt.date(2026, 3, 28))
    # The close run looks for the day of a US company at the SEC by itself, and a person has to help after ten days.
    assert who(ask("Results days that have passed", on=dt.date(2026, 3, 29))) == ["Dear Co"] and who(ask("Results days that have passed", on=dt.date(2026, 3, 29), S={})) == ["Sec Co", "Dear Co"]
    assert ask("Large moves after results", jumps=["Dear Co (DEAR), results on 2026-02-20, +16.0%"]) == ["Dear Co (DEAR), results on 2026-02-20, +16.0%"]
    # Nobody sends the closes of the first one, so a person renews its value every two weeks.
    old = lambda pd: ask("Values", rows=[{**rows[1], "pd": pd}], F={"values": {"OUT": []}})
    assert old("2026-03-16") == [] and old("2026-03-15") == ["Out Co (OUT): the value here is that of 2026-03-15"]
    # A company with several kinds of shares: the SEC's data has no count for it, so a person copies the new one.
    N = {"OUT": {"n": [["2025-06-30", "cover", 5, 0, "Class A"], ["2025-09-30", "cover", 5, 1, "Class A"]], "u": ["https://example.com/q2", "https://example.com/q3"]}}
    assert ask("Share counts to enter", N=N) == ["Out Co (OUT): the newest count here is that of 2025-09-30, https://example.com/q3"]
    # A sentence for these 12 months is there already.
    B["LOSS"]["why"], B["DEAR"]["why"] = ["2025-12-31", "It paid a fine."], ["2025-09-30", "An older one."]
    assert who(ask("Net incomes")) == ["Dear Co"]
    # With the stored data, and with a report of the run that names a company.
    for f in ("data.json", "results.json", "shares.json", "sec.json", "filings.json", "scan.json", "log.json", "facts.json", "counts.json", "earnings.json", "releases.json"):
        shutil.copy(os.path.join(ROOT, "data", f), tmp_path / f)
    os.mkdir(tmp_path / "site")
    (tmp_path / "site" / "report.txt").write_text("Top 100\n  a person has to enter these reports: 1: Odd Co (to 2026-03-31, no figure for the sales)\n  a large move has no reason yet, 2026-03-02: The Top 100 lost $2.00 trillion\n"
                                                 "  a move after results without a reason: Odd Co (ODD), results on 2026-03-02, -18.0%\n")
    todo.main(str(tmp_path), dt.date(2026, 12, 29))
    out = capsys.readouterr().out
    assert "  Odd Co (to 2026-03-31, no figure for the sales)\n" in out and out.endswith(
        "Large moves that need a reason (data/news.json): 1\n  2026-03-02: The Top 100 lost $2.00 trillion\n"
        "Large moves after results that need a reason (why in data/earnings.json): 1\n  Odd Co (ODD), results on 2026-03-02, -18.0%\n")


def test_the_weekly_list_names_companies_to_follow_and_moves_without_a_sentence():
    import todo
    W = {"read": "2026-03-28", "names": {"PRX.AS": "Prosus", "CB": "Chubb"}, "near": [["PRX.AS", 97.4]]}
    row = lambda d, came="", left="": [d, "A", 1.0, [[t, 1, 1.0] for t in came], [[t, 9, 1.0] for t in left]]
    march = [f"2026-03-{i:02}" for i in range(1, 31)]
    L = {"live": None, "first": ["A", "B", "C"], "days": [row("2025-12-30"), row("2025-12-31", "D", "A")] + [row(march[0], "A", "B")] + [row(d) for d in march[1:26]] + [row(march[26], "E", "C")] + [row(d) for d in march[27:]]}
    rows = [{"k": "co", "m": 5 - i, "t": t, "n": f"{t} Co"} for i, t in enumerate("ABCDE")]
    lists = lambda notes, day: [v for k, v in todo.todo(rows, {}, {}, {}, [], dt.date.fromisoformat(day), W, L, notes).items() if k.startswith(("Companies to follow", "Moves that need"))]
    # A and B crossed the line 26 closes ago. E and C did so in the last days, so they can still come back.
    assert lists({}, "2026-03-30") == [["Prosus (PRX.AS): 97% of the value at rank 100 on 2026-03-28"], ["A Co (A) came into the top 100 in 2026", "B Co (B) dropped out of the top 100 in 2026"]]
    assert lists({"2026": {"A": ["Why.", "https://example.com"]}}, "2026-03-30")[1] == ["B Co (B) dropped out of the top 100 in 2026"]
    # Once the year is over, its last close decides.
    assert [x.split(" Co")[0] for x in lists({}, "2027-01-01")[1]] == ["A", "E", "B", "C"]


def test_stored_settings_fit_the_stored_reports():
    S, B, X = (json.load(open(os.path.join(ROOT, "data", f))) for f in ("sec.json", "results.json", "filings.json"))
    assert len(S) >= 80 and set(X) <= set(S)
    for t, s in S.items():
        b = B[t]
        assert set(s) <= {"cik", "rev", "op", "ni"} and b["cur"] == "USD", t
        assert s["cik"] and all(isinstance(c, int) for c in s["cik"]), t
        assert s["rev"] and s["ni"] and all(re.fullmatch(r"[A-Za-z]+( - [A-Za-z]+)?", n) for k in R.KEYS for n in s.get(k, [])), t
        assert bool(s.get("op")) == any(p[3] is not None for p in b["p"]), t
    for t, b in F.merge(B, X).items():
        x = R.last12(b)
        assert x["rev"] and x["ni"] is not None and x["u"], t


def test_the_page_uses_the_newer_report(tmp_path):
    import refresh
    import test_refresh as T
    days = [("yahoo", T.src(dt.date(2026, 12, 22)))]
    d, _, _ = T.run(tmp_path, days)
    B = json.load(open(d / "results.json"))
    years = [["2024-09-01", "2025-08-31", 100, 50, 40, 0], ["2025-09-01", "2026-08-31", 200, 100, 80, 0], ["2025-12-21", "2026-12-20", 300, 150, 120, 0], ["2024-12-21", "2025-12-20", 150, 75, 60, 0]]
    B["MU"] = {"cur": "USD", "p": years[:2], "u": ["https://www.sec.gov/old"], "why": ["2026-08-31", "An older sentence."]}
    json.dump(B, open(d / "results.json", "w"))
    json.dump({"MU": {"p": years[2:], "u": ["https://www.sec.gov/new"]}}, open(d / "filings.json", "w"))
    sys.argv = ["refresh.py", str(d)]
    refresh.main(sources=days, now=T.NOW)
    r = next(r for r in json.load(open(d / "data.json"))["rows"] if r["t"] == "MU")
    assert r["to"] == "2026-12-20" and r["src_u"] == "https://www.sec.gov/new" and "why" not in r and r["rg"] == 100
    assert "MU" in json.load(open(d / "filings.json"))      # the close run keeps it
