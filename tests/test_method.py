"""The page that shows how each number is made, the files that anyone may reuse, and the share counts as the reports print them."""
import csv, datetime as dt, html, io, json, os, re
from types import SimpleNamespace

import pytest

import test_filings as SEC
from test_days import made, page   # `made` is a build with the stored closes. This import also makes scripts/ known
from test_pages import DATA, Tags, fake_draw, read, stored
import cards as CARDS
import counts as COUNTS
import files as FILES
import filings as FILINGS
import method as METHOD
import pages as PAGES
import parts as P
import shares as SHARES

SIZE = {"trillion": 1e12, "billion": 1e9, "million": 1e6}


def table(site, name):
    return list(csv.DictReader(io.StringIO((site / "data" / f"{name}.csv").read_text(encoding="utf-8-sig"))))


def typed(v, kind):
    return None if v == "" else int(v) if kind == "integer" else {"true": True, "false": False}[v] if kind == "boolean" else v


def main_of(text):
    return text[text.index("<main>"):text.index("</main>") + 7]


# The files

def test_each_file_holds_what_its_description_says(made):
    site, w, said = made
    package = json.loads((site / "data" / "datapackage.json").read_text(encoding="utf-8"))
    names = [x["name"] for x in package["resources"]]
    assert names == ["top-100-by-day", "entries-and-exits", "share-counts", "results", "results-days", "share-events", "companies"]
    line = next(x for x in said if x.startswith("data files: "))
    assert line.startswith("data files: 7, ") and package["licenses"][0]["path"] == FILES.BY_URL
    for x in package["resources"]:
        kinds, rows = {f["name"]: f["type"] for f in x["schema"]["fields"]}, table(site, x["name"])
        assert rows and list(rows[0]) == list(kinds) and f"{x['name']} {len(rows)}" in line
        rows = [{k: typed(v, kinds[k]) for k, v in r.items()} for r in rows]
        for r in rows:
            assert all(v is None or dt.date.fromisoformat(v) for k, v in r.items() if kinds[k] == "date"), r
        other = json.loads((site / "data" / f"{x['name']}.json").read_text(encoding="utf-8"))
        assert other["title"] == x["title"] and other["license"] == FILES.BY_URL and other["updated"] == str(w["snap"]) and "https://top100marketcap.com/" in other["credit"]
        if x["name"] == "top-100-by-day":
            rows = {}
            for r in table(site, x["name"]):
                rows.setdefault(r["date"], []).append(r["ticker"])
            assert other["days"] == rows and set(other["companies"]) == {t for ts in rows.values() for t in ts}
        else:
            assert other["rows"] == rows and list(other["columns"]) == list(kinds)


def test_the_ranks_of_each_close_are_those_of_its_page(made):
    site, w, _ = made
    sessions, order = w["closes"]
    rows = {}
    for r in table(site, "top-100-by-day"):
        rows.setdefault(r["date"], []).append((int(r["rank"]), r["ticker"]))
    assert list(rows) == [str(d) for d in sessions if dt.date(2025, 12, 1) <= d <= w["snap"]]
    for d, got in rows.items():
        assert got == [(i + 1, t) for i, (t, _) in enumerate(order(dt.date.fromisoformat(d))[:100])], d
    # Whoever follows the entries and exits from the first list arrives at the last one.
    on = {t for _, t in rows[min(rows)]}
    for r in table(site, "entries-and-exits"):
        assert (r["ticker"] in on) == (r["change"] == "out"), r
        on ^= {r["ticker"]}
    assert on == {t for _, t in rows[max(rows)]}


def test_no_file_holds_a_price_a_value_or_a_figure_of_another_data_site(made):
    site, _, _ = made
    package = json.loads((site / "data" / "datapackage.json").read_text(encoding="utf-8"))
    columns = {f["name"] for x in package["resources"] for f in x["schema"]["fields"]}
    assert not [c for c in columns if re.search(r"price|value|cap|worth|float|beta|yield|ratio", c)]
    for x in package["resources"]:
        for r in table(site, x["name"]):
            assert not [v for k, v in r.items() if k.endswith("source") and re.search(r"yahoo\.com/(?!news/)|companiesmarketcap|stockanalysis", v)], r
    # The counts are the ones in the reports, and a count that only Yahoo has stays out.
    N = read("counts.json")
    assert {r["ticker"] for r in table(site, "share-counts")} <= set(N) and all(r["source"].startswith("https://www.sec.gov/") for r in table(site, "share-counts"))


def test_the_page_of_the_files(made):
    site, w, _ = made
    text = page(site, "data")
    main = main_of(text)
    tags = Tags()
    tags.feed(main)
    assert not tags.wrong and not tags.open and text.count("<h1>") == 1 and "{{" not in text and not re.search(r"\b(None|nan)\b", re.sub(r"<[^>]+>", " ", main))
    for u in re.findall(r'href="([a-z0-9-]+\.(?:csv|json))"', main):
        assert (site / "data" / u).exists(), u
    for u in re.findall(r'https://top100marketcap\.com/(data/[a-z0-9./-]*)', main):
        assert (site / u).exists(), u
    sets = [x for x in json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)[1])["@graph"] if x["@type"] == "Dataset"]
    ids = re.findall(r'<section id="([^"]+)"', main)
    assert len(sets) == 7 and len({x["name"] for x in sets}) == 7
    for x in sets:       # the limits that Google names for a data set
        assert 50 <= len(x["description"]) <= 5000 and "creativecommons.org/licenses/by/4.0" in x["license"] and x["url"].split("#")[1] in ids
        assert all((site / d["contentUrl"].replace(PAGES.HOME, "")).exists() for d in x["distribution"])


def test_the_map_for_assistants_leads_somewhere(made):
    site, w, _ = made
    text = (site / "llms.txt").read_text(encoding="utf-8")
    urls = [u.rstrip(".,") for u in re.findall(r"https://top100marketcap\.com/[^\s)\]]*", text)]
    assert text.startswith("# ") and "\n> " in text and len(urls) > 15
    missing = [u for u in urls if u != PAGES.HOME and not (site / u.replace(PAGES.HOME, "")).exists()]
    assert sorted(missing) == [PAGES.HOME + "earnings.ics", PAGES.HOME + "unlocks.ics"]      # refresh.py writes the two calendars, see test_refresh.py


def test_a_cell_stays_one_cell():
    x = SimpleNamespace(name="x", title="T", text="Words.", cols=[("name", "string", "A"), ("n", "integer", "B"), ("sure", "boolean", "C")], rows=[('A, "B" & C\u00e9', 5, True), ("D", None, False)], latest=False)
    text = FILES.as_csv(x)
    assert text[0] == "\ufeff" and list(csv.reader(io.StringIO(text[1:]))) == [["name", "n", "sure"], ['A, "B" & C\u00e9', "5", "true"], ["D", "", "false"]]
    assert json.loads(FILES.as_json(x, dt.date(2027, 1, 4)))["rows"] == [{"name": 'A, "B" & C\u00e9', "n": 5, "sure": True}, {"name": "D", "n": None, "sure": False}]


# The page with the calculations

def lines_of(text):
    """[(sign, number), ...] of a calculation."""
    out = []
    for op, big in re.findall(r"<div[^>]*><span>(.*?)</span><b>(.*?)</b>", text):
        n, *word = re.sub(r"[^\d. a-z]", "", html.unescape(big).replace("HKD", "")).split()
        out.append((op, float(n) * SIZE.get(word[0] if word else "", 1)))
    return out


def test_each_calculation_gives_the_market_cap(made):
    site, w, said = made
    text = page(site, "method")
    sums = json.loads(re.search(r'<script type="application/json" id="sums">(.*?)</script>', text, re.S)[1])
    co = sorted((r for r in w["rows"] if r["k"] == "co"), key=lambda r: -r["m"])
    at = PAGES.addresses(co)
    assert set(sums) == set(at.values()) and next(x for x in said if x.startswith("method page: ")).startswith(f"method page: {len(co)} of {len(co)} calculations, ")
    single = 0
    for r in co:
        rows = lines_of(sums[at[r["t"]]])
        assert rows[-1][1] == pytest.approx(r["m"], rel=0.001), r["t"]
        if len(rows) == 1:
            single += 1
            continue
        got = 0 if rows[1][0] == "+" else 1
        for op, n in rows[:-1]:
            got = got + n if rows[1][0] == "+" else got * n
        assert got == pytest.approx(rows[-1][1], rel=0.001), (r["t"], rows)
    assert single <= 1       # International Holding Company, whose closes nobody sends
    # Without scripts the page shows the largest company.
    assert re.search(r'id="sum"[^>]*>(.*?)</div></div></div><script', text, re.S)[1] in sums[at[co[0]["t"]]] and f'<option value="{at[co[0]["t"]]}" selected>' in text


def test_the_page_of_the_method(made):
    site, w, _ = made
    text = page(site, "method")
    main = main_of(text)
    tags = Tags()
    tags.feed(re.sub(r'<script type="application/json".*?</script>', "", main, flags=re.S))
    assert not tags.wrong and not tags.open and text.count("<h1>") == 1 and "{{" not in text and "\u2014" not in text
    assert not re.search(r"\b(None|nan|inf|undefined)\b", re.sub(r"<script.*?</script>|<[^>]+>", " ", main, flags=re.S))
    ids = set(re.findall(r' id="([^"]+)"', main))
    rail = re.findall(r'href="#([^"]+)"', re.search(r'<nav class="rail".*?</nav>', main, re.S)[0])
    assert len(rail) == 10 and set(rail) <= ids
    sums = json.loads(re.search(r'<script type="application/json" id="sums">(.*?)</script>', text, re.S)[1])
    for u in set(re.findall(r'href="/([^"#?]*)"', main + "".join(sums.values()))):
        assert (site / u).exists(), u
    two = [r for r in w["rows"] if r["k"] == "co" and r.get("ls")]
    rows = re.findall(r"<tr><td>.*?</tr>", re.search(r'<table class="twice">.*?</table>', main, re.S)[0], re.S)
    far = [abs(float(re.search(r"([\d.]+)%</b>", r)[1])) for r in rows]
    assert len(rows) == len(two) > 10 and far == sorted(far, reverse=True)


def test_a_company_links_to_its_own_calculation(made):
    site, _, _ = made
    for a in ("nvidia", "icbc", "toyota"):
        part = re.search(r"<h2>How the value is worked out.*?</section>", page(site, a), re.S)[0]
        assert f'href="/method/#{a}"' in part
    assert "on the cover page</a>" not in part and "Its <a href=" in part and "That was after this count, on Apr 28, 2026." in part


def test_stored_corrections():
    fixes = METHOD.load(DATA)
    days = [x["d"] for x in fixes]
    assert len(fixes) > 10 and days == sorted(days, reverse=True) and all(map(dt.date.fromisoformat, days))
    known = {r["t"] for r in read("data.json")["rows"]} | set(read("profiles.json"))
    for x in fixes:
        assert set(x) <= {"d", "t", "x", "what", "r"} and x["t"] and x["x"].endswith(".") and ("what" in x) == ("r" in x), x["t"]
        assert "\u2014" not in x["t"] + x["x"] and all(len(r) == 3 for r in x.get("r", []))
        assert not [k for k, *_ in x.get("r", []) if re.fullmatch(r"[A-Z0-9-]{1,10}(\.[A-Z]{1,2})?", k) and k not in known], x["t"]


def test_one_bad_company_costs_one_calculation(tmp_path, monkeypatch):
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    real = METHOD.sums
    monkeypatch.setattr(METHOD, "sums", lambda r, *more: 1 / 0 if r["t"] == "MSFT" else real(r, *more))
    n, said = PAGES.build(DATA, str(tmp_path), **stored())
    line = next(x for x in said if x.startswith("method page: "))
    assert f"{n - 1} of {n} calculations" in line and "failed: Microsoft (ZeroDivisionError" in line
    assert 'value="apple"' in page(tmp_path, "method") and 'value="microsoft"' not in page(tmp_path, "method")
    monkeypatch.setattr(METHOD, "sections", lambda *a: 1 / 0)
    monkeypatch.setattr(FILES, "tables", lambda *a: 1 / 0)
    n, said = PAGES.build(DATA, str(tmp_path), **stored())
    assert {"data files: none, ZeroDivisionError: division by zero", "method page: none, ZeroDivisionError: division by zero"} <= set(said)
    assert "/method/" not in (tmp_path / "sitemap.xml").read_text() and "/apple/" in (tmp_path / "sitemap.xml").read_text()


# The counts

def firm(now, q=None, **more):
    return {"q": q or {}, "now": ["2026-12-31", now], **more}


def test_a_count_of_a_new_report_goes_in_when_it_fits():
    u, N = "https://www.sec.gov/new", {"TWO": {"n": [["2026-09-30", "cover", 5_000_000, 0, "Class A"]], "u": ["https://www.sec.gov/old"]}}
    C = {"AAA": firm(99, {"2026-09-30": 100}), "BAD": firm(99, {"2026-09-30": 100}), "TWO": firm(10, {"2026-09-30": 10})}
    new = {"AAA": [("2026-09-26", "sheet", 100_100_000, u), ("2026-10-20", "cover", 99_500_000, u)], "BAD": [("2026-09-26", "sheet", 90_000_000, u), ("2026-10-20", "cover", 9_950_000, u)],
           "TWO": [("2026-12-31", "cover", 10_000_000, u)], "NEW": [("2026-09-26", "sheet", 1, u)]}
    log = COUNTS.add(N, C, new)
    assert N["AAA"] == {"n": [["2026-09-26", "sheet", 100_100_000, 0], ["2026-10-20", "cover", 99_500_000, 0]], "u": [u]} and "BAD" not in N and "NEW" not in N and len(N["TWO"]["n"]) == 1
    assert log[0].startswith("share count BAD: the report prints 9,950,000 for 2026-10-20") and log[1:] == ["printed share counts added: 2: AAA"]
    assert COUNTS.add(N, C, {"AAA": new["AAA"]}) == [] and len(N["AAA"]["n"]) == 2      # the same report once more
    assert COUNTS.add(N, C, {"AAA": [("2026-12-31", "cover", None, u)]})[0].startswith("share count AAA: not read, TypeError") and len(N["AAA"]["n"]) == 2


def test_an_old_count_is_shown_in_shares_of_today():
    x = {"n": [["2025-12-31", "sheet", 2_500_000_000, 0], ["2026-03-31", "sheet", 2_490_000_000, 1], ["2026-06-30", "sheet", 9_960_000_000, 2], ["2026-07-20", "cover", 9_950_000_000, 2]], "u": ["a", "b", "c"]}
    assert COUNTS.splits(x, firm(9940)) == {"2026-07-20": 1, "2026-06-30": 1, "2026-03-31": 4, "2025-12-31": 4}
    assert COUNTS.splits({"n": [["2026-03-31", "cover", 12_000_000_000, 0]], "u": ["a"]}, firm(10800)) == {"2026-03-31": 1}      # a buyback is no split
    two = {"n": [["2026-09-30", "cover", 480_000, 0, "Class A"], ["2026-09-30", "cover", 1_400_000_000, 0, "Class B"]], "u": ["a"], "per": {"Class B": 1500}}
    assert COUNTS.splits(two, firm(480_000 / 1e6 + 1_400_000_000 / 1500 / 1e6))["2026-09-30"] == 1


def test_which_counts_a_person_has_to_enter():
    row = lambda *days: {"n": [[d, "cover", 1, i] for i, d in enumerate(days)], "u": ["x"] * len(days)}
    N = {"Q": row("2026-06-30", "2026-09-30"), "Y": row("2025-03-31"), "FRESH": row("2026-03-31")}
    last = {"Q": "2026-12-31", "Y": "2026-03-31", "FRESH": "2026-06-30"}.get
    assert COUNTS.missing(N, last, dt.date(2027, 2, 1)) == [("Q", "2026-09-30"), ("Y", "2025-03-31")]
    assert COUNTS.missing(N, {"Q": "2026-09-30"}.get, dt.date(2026, 7, 1)) == []


def test_the_reader_hands_over_what_a_report_prints():
    file = SEC.balance(SEC.facts(SEC.ALL), ("CommonStockSharesOutstanding", "2026-03-31", 9_987_654, "2026-04-25"))
    file["facts"]["us-gaap"]["CommonStockSharesOutstanding"]["units"]["shares"][-1]["accn"] = SEC.Q126[0]
    cover = lambda end, n, a: {"end": end, "val": n, "accn": a, "filed": "x", "form": "10-Q"}
    file["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [cover("2026-02-01", 10_050_000, SEC.Y25[0]), cover("2026-04-20", 9_980_000, SEC.Q126[0])]}}}
    B, prints = {"AAA": {"cur": "USD", **SEC.made(SEC.ALL[:4], "2025-12-31")}}, {}
    FILINGS.refresh({}, B, {"AAA": SEC.NAMES}, {}, dt.date(2026, 4, 26), lambda p: SEC.listing(SEC.ALL) if p.startswith("submissions/") else file, prints=prints)
    u = "https://www.sec.gov/Archives/edgar/data/77/000000007726000002/x02.htm"
    assert prints == {"AAA": [("2026-03-31", "sheet", 9_987_654, u), ("2026-04-20", "cover", 9_980_000, u)]}


def test_stored_counts_fit_the_counts_of_the_ranking():
    N, C = COUNTS.load(os.path.join(DATA, "counts.json")), SHARES.load(os.path.join(DATA, "shares.json"))
    assert len(N) > 100
    for t, x in N.items():
        assert [r[0] for r in x["n"]] == sorted(r[0] for r in x["n"]) and {r[3] for r in x["n"]} == set(range(len(x["u"]))) and len({(r[0], r[1], COUNTS.kind(r)) for r in x["n"]}) == len(x["n"]), t
        assert all(r[1] in COUNTS.PLACE and isinstance(r[2], int) and dt.date.fromisoformat(r[0]) for r in x["n"]) and all(u.startswith("https://www.sec.gov/Archives/") for u in x["u"]), t
        if t not in C or len({COUNTS.kind(r) for r in x["n"]}) > 1:
            continue       # a company that joins with the next close run, or one whose kinds of shares count in different ways
        k, r = COUNTS.splits(x, C[t]), COUNTS.newest(x)[-1]
        gap = r[2] * k[r[0]] / (C[t]["now"][1] * 1e6) - 1
        why = [e for e in C[t].get("ev", []) if e.get("s") and e["d"] > r[0]]
        assert abs(gap) < 0.03 or why, (t, gap)


def test_a_large_difference_comes_with_its_reason():
    x = {"n": [["2026-03-31", "cover", 13_000_000_000, 0]], "u": ["https://www.sec.gov/x"]}
    c = firm(11700, ev=[{"k": "buyback", "d": "2026-04-28", "n": 1200, "x": "It bought back its own shares.", "u": "y", "s": 1}, {"k": "issue", "d": "2026-05-02", "n": 5, "x": "It paid with new shares.", "u": "y", "s": 1}])
    said = re.sub(r"<[^>]+>", "", METHOD.source(c, x))
    assert said == ("Its report prints 13,000,000,000 on the cover page, as of Mar 31, 2026. That is 11.11% more. It bought back its own shares. That was after this count, on Apr 28, 2026. "
                    "The site reads the count from Yahoo Finance, last on Dec 31, 2026.")
    assert "prints the same number on the cover page" in METHOD.source(firm(13000), x) and "bought back" not in METHOD.source(firm(12990, ev=c["ev"]), x)
    assert re.sub(r"<[^>]+>", "", METHOD.source(firm(10, own={"was": 9, "x": "The company printed it.", "u": "z"}), None)) == "The company printed it. Source"
