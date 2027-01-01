"""What search engines, assistants and readers without scripts get from the site.  Run: python -m pytest tests"""
import datetime as dt, html, json, os, re

import pytest

from test_pages import DATA, fake_draw, read, stored   # this import also makes scripts/ known
import cards as CARDS
import cutline as CUT
import found as FOUND
import pages as PAGES
import parts as P

day = dt.date


def firm(t, m, **more):
    return {"t": t, "n": t.title(), "k": "co", "page": t.lower(), "m": m, "p": 10, "d1": 1.0, "d7": None, "d30": -2.5, "c": "USA", "y": 1990, **more}


@pytest.fixture(scope="module")
def real():
    w = stored(days=True)
    for r in w["rows"]:
        r.setdefault("page", PAGES.address(r["n"]))
    return w


def told(w, size=100, clock=None):
    return FOUND.plain(w["rows"], size, w["closes"][1], w["closes"][0], w["snap"], CUT.START, clock, w["log"])


def test_the_rows_hold_the_ranking_of_the_page(real):
    rows = re.findall(r"<tr>(.*?)</tr>", told(real)["R"], re.S)
    co = sorted((r for r in real["rows"] if r["k"] == "co"), key=lambda r: -r["m"])[:100]
    assert len(rows) == 100
    for i, (row, r) in enumerate(zip(rows, co)):
        words = [html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<td.*?>(.*?)</td>", row, re.S)]
        assert words[1] == str(i + 1) and words[2].startswith(r["n"]) and r["t"].split(".")[0] in words[2] and words[3] == P.cap(r["m"]), r["t"]
        assert f'href="https://top100marketcap.com/{r["page"]}/"' in row and "None" not in row


def test_a_row_without_a_figure_shows_a_dash():
    row = FOUND.table([firm("A&B", 5e9, n="A&B <Co>", w7="Listed this week", d1=0.001, yn="See note")], 100)
    assert "A&amp;B &lt;Co&gt;" in row and '<span class="na" title="Listed this week">&ndash;</span>' in row
    assert '<span class="chg flat">0.00%</span>' in row and '<span class="chg down">\u22122.50%</span>' in row and '<span title="See note">1990 <span class="dag">&dagger;</span></span>' in row


def test_the_text_says_what_the_ranking_says():
    rows = [firm("ONE", 3e12), firm("TWO", 2e12, n="Two (Holding)"), firm("SUN", 1e12, c="UK"), firm("LOW", 9e11, c="Japan")]
    before = {day(2026, 12, 31): [("ONE", 3e12), ("TWO", 1.9e12), ("LOW", 1e12)], day(2025, 12, 31): [("ONE", 1)]}
    log = {"days": [["2027-01-04", "SUN", 1000, [["SUN", 3, 1000]], [["LOW", 4, 900]]], ["2027-01-05", "SUN", 1000, [], []]]}
    say = lambda snap=day(2027, 1, 5), **more: FOUND.brief(rows, 3, before.get, list(before), snap, **more)
    assert say(log=log) == ("One is the largest company in the world by market cap. It was worth $3.000 trillion at the close on Jan 5, 2027, and Two came second with $2.000 trillion. "
                            "Together the 3 largest companies were worth $6.000 trillion, 1.7% more than at the end of 2026. 2 of them have their home in the United States and 1 in the United Kingdom. "
                            "Number 3 was Sun with $1.000 trillion, and a company outside the list needs more than that to get in. "
                            "The list last changed on Jan 4, 2027, when Sun came in and Low dropped out.")
    assert "at 2:15 PM ET on Jan 5, 2027, and Two" in say(clock="2:15 PM ET") and "last changed" not in say()
    before[day(2026, 12, 31)][2] = ("LOW", 1.2e12)
    assert ", 1.6% less than at the end of 2026." in say()
    before[day(2026, 12, 31)][2] = ("LOW", 1.1e12)
    assert ", as much as at the end of 2026." in say()
    assert FOUND.brief(rows, 5, before.get, list(before), day(2027, 1, 5)) == ""


def test_the_text_fits_the_stored_data(real):
    text = told(real)["B"]
    first = max((r for r in real["rows"] if r["k"] == "co"), key=lambda r: r["m"])
    assert text.startswith(f"{P.called(first)} is the largest company") and "None" not in text and text.endswith(".") and 300 < len(text) < 900, text
    assert f"{first['n'].split(' ')[0]}" in text and "the end of " in text and "The list last changed on " in text


def test_facts_for_search_engines(real):
    site, data = json.loads(re.match(r'<script type="application/ld\+json">(.*?)</script>', told(real)["J"])[1])["@graph"]
    assert site["@type"] == "WebSite" and site["url"] == data["url"] == "https://top100marketcap.com/"
    assert data["temporalCoverage"] == f"2025-12-01/{real['snap']}" and data["dateModified"] == str(real["snap"]) and 50 < len(data["description"]) < 5000
    assert "distribution" not in data   # prices and values stay out of downloads


def test_the_main_page_has_a_place_for_each_part():
    page = open(os.path.join(DATA, "template.html"), encoding="utf-8").read()
    assert {k: page.count(f"@@{k}@@") for k in FOUND.NOTHING} == dict.fromkeys(FOUND.NOTHING, 1)
    assert page.index("@@J@@") < page.index("</head>") < page.index("@@R@@") < page.index("@@B@@")


def test_the_letter_of_a_name_without_a_logo_is_no_text(real, tmp_path, monkeypatch):
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    monkeypatch.setattr(FOUND, "COUNTER", "example")
    bare = next(r for r in real["rows"] if r["k"] == "co" and r["t"] not in real["logos"])
    PAGES.build(DATA, str(tmp_path), **{k: v for k, v in real.items() if k != "closes"})
    page = (tmp_path / bare["page"] / "index.html").read_text(encoding="utf-8")
    assert f'<span class="av" data-l="{bare["n"][0]}" aria-hidden="true"></span><b>{P.esc(bare["n"])}</b>' in page and ".av[data-l]::before{content:attr(data-l)}" in page
    # A counter is on every page, and the page says so.
    for name in (bare["page"], "unlocks"):
        page = (tmp_path / name / "index.html").read_text(encoding="utf-8")
        assert page.count('"https://example.goatcounter.com/count"') == 1 and "It works without cookies" in page, name
    assert (tmp_path / f"{FOUND.KEY}.txt").read_bytes() == FOUND.KEY.encode() and re.fullmatch(r"[0-9a-f]{32}", FOUND.KEY)


def test_the_counter_runs_on_the_site_only_and_from_a_pinned_script(real, monkeypatch):
    for name, n in (("example", 1), ("", 0)):
        monkeypatch.setattr(FOUND, "COUNTER", name)
        said = told(real)
        assert said["J"].count("goatcounter.com/count") == n and said["V"].count("stores no IP addresses") == n
        assert ("goatcounter" in json.dumps([said, FOUND.counter(), FOUND.counted()]).lower()) == bool(n)   # nobody is counted without an account
        if n:
            assert said["J"].count('if (location.hostname === "top100marketcap.com")') == 1 and "<script src" not in said["J"] and "<script async" not in said["J"]
    assert re.fullmatch(r"https://gc\.zgo\.at/count\.v\d+\.js", FOUND.SCRIPT) and re.fullmatch(r"sha384-[A-Za-z0-9+/]{64}", FOUND.PRINT)


def test_search_engines_hear_about_a_close_once(tmp_path):
    (tmp_path / "sitemap.xml").write_text("<urlset>" + "".join(f"<url><loc>https://top100marketcap.com/{u}</loc><lastmod>{d}</lastmod></url>" for u, d in
                                                                (("", "2027-01-05"), ("nvidia/", "2027-01-05"), ("2027-01-04/", "2027-01-04"))) + "</urlset>")
    sent = []
    class Answer:
        status = 202
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def send(ask, timeout):
        sent.append(ask)
        return Answer()
    assert FOUND.tell(tmp_path, "2027-01-04", send) == "IndexNow: 2 addresses sent, answer 202"
    assert sent[0].full_url == "https://api.indexnow.org/indexnow" and sent[0].get_method() == "POST" and sent[0].headers["Content-type"] == "application/json; charset=utf-8"
    assert json.loads(sent[0].data) == {"host": "top100marketcap.com", "key": FOUND.KEY, "keyLocation": f"https://top100marketcap.com/{FOUND.KEY}.txt",
                                        "urlList": ["https://top100marketcap.com/", "https://top100marketcap.com/nvidia/"]}
    for before in ("2027-01-05", "2027-01-06", "", "no date"):   # the same close again, and a file that could not be read
        assert "no message" in FOUND.tell(tmp_path, before, send)
    assert len(sent) == 1
