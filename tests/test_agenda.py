"""The page of the unlock calendar, made from the stored events and from a small world of four companies."""
import datetime as dt, json, os, re, shutil, subprocess

import pytest

from test_pages import DATA, Tags, no_spans, stored   # this import also makes scripts/ known
import agenda as AGENDA
import cards as CARDS
import history as HIST
import pages as PAGES
import shares as SHARES
import unlocks as UNLOCKS
import worth as WORTH

SNAP, START = dt.date(2026, 12, 31), dt.date(2026, 12, 1)
LOOKS = [open(os.path.join(DATA, f), encoding="utf-8").read() for f in ("days.html", "unlocks.html")]
PEN = CARDS.Pen(os.path.join(DATA, "fonts"))


def write(site, rows, past, shown, snap, at=None, clock=None):
    """(the page, [(file, picture)], the line for the run report)"""
    at = at or {r["t"]: r["t"].lower() for r in rows}
    url, jobs, said = AGENDA.build(str(site), PAGES.shell(DATA)[0], "", lambda r: '<span class="av"></span>', at, rows, past, shown, snap, LOOKS, "<svg></svg>", PEN, clock)
    assert url == PAGES.HOME + "unlocks/"
    return (site / "unlocks" / "index.html").read_text(encoding="utf-8"), jobs, said


def rows_of(text, at):
    """The rows of one section, as lists of words: day, company and event, shares, value, percent of the float, percent of all shares."""
    part = re.search(rf'<section id="{at}".*?</section>', text, re.S)
    clean = lambda c: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r'<small class="vn">.*?</small>', "", c)).replace("&ndash;", "-").replace("\u00a0", " ")).strip()
    return [[clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr.*?</tr>", part[0], re.S)] if part else []


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    w = stored()
    co = [r for r in w["rows"] if r["k"] == "co"]
    at = PAGES.addresses(co)
    return w, at, *write(tmp_path_factory.mktemp("site"), w["rows"], w["past"], w["shown"], w["snap"], at)


def test_every_stored_event_is_on_the_page_once(real):
    w, at, text, jobs, said = real
    ev = [(r, e) for r in w["rows"] if r["k"] == "co" for e in w["shown"].get(r["t"], {}).get("ev") or []]
    body = text[text.index("<main>"):text.index("</main>")]
    got = [re.search(r'<td><a href="/([^"]+)/">.*?<small>(.*?) <a href="([^"]+)" rel="noopener">Source</a></small>', r, re.S).groups()
           for r in re.findall(r"<tr.*?</tr>", body, re.S) if ">Source</a>" in r]
    assert sorted(got) == sorted((at[r["t"]], PAGES.esc(e["x"]), PAGES.esc(e["u"])) for r, e in ev) and len(ev) > 80
    assert said.startswith(f"unlock page: {len(ev)} events, ")


def test_the_page_is_well_formed_and_its_links_lead_somewhere(real):
    w, at, text, jobs, _ = real
    main = text[text.index("<main>"):text.index("</main>")]
    tags = Tags()
    tags.feed(main + "</main>")
    assert not tags.wrong and not tags.open, (tags.wrong, tags.open)
    assert text.count("<h1>") == 1 and "{{" not in text and not re.search(r"\b(None|nan|inf)\b", re.sub(r"<[^>]+>", " ", main))
    ids = re.findall(r' id="([^"]+)"', text)
    assert len(ids) == len(set(ids))
    bars = re.findall(r'<a href="#(on-[\d-]+)"', main)
    assert len(bars) > 5 and not set(bars) - set(ids)
    assert not {a for a in re.findall(r'href="/([^"#]+)/"', main)} - set(at.values())
    title, desc = re.search(r"<title>(.*?)</title>", text)[1], re.search(r'<meta name="description" content="(.*?)">', text)[1]
    assert 30 < len(title) < 80 and "unlock" in desc and len(desc) < 300
    facts = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text)[1])["@graph"]
    data = next(x for x in facts if x["@type"] == "Dataset")
    assert 50 < len(data["description"]) < 5000 and data["distribution"][0]["contentUrl"] == PAGES.HOME + "unlocks.ics"
    assert len(jobs) == 1 and jobs[0][1].startswith("<svg") and "Infinity" not in jobs[0][1]


def test_the_calendar_feed_leads_to_the_rows(real):
    w, at, text, *_ = real
    feed = UNLOCKS.feed(w["C"], {r["t"]: r["n"] for r in w["rows"]}, w["snap"]).replace("\r\n ", "")
    days = re.findall(r"URL:" + re.escape(PAGES.HOME) + r"unlocks/#(on-[\d-]+)", feed)
    assert len(days) == feed.count("BEGIN:VEVENT") > 50
    assert not set(days) - set(re.findall(r'<tr id="(on-[\d-]+)">', text))


def firm(t, price, count, **more):
    return {"t": t, "n": t.title() + " Corp", "k": "co", "c": "USA", "p": price, "m": price * count * 1e6, "pd": "2026-12-31", "page": t.lower(), **more}


def small(events, two=False):
    """(rows, past, shown) of four companies. AAA closes at 10 dollars through December and at 20 on the last day."""
    flat = {START + dt.timedelta(days=i): 10.0 for i in range(0, 30)} | {SNAP: 20.0}
    count = {"AAA": 1000, "BBB": 500, "CCC": 2000, "DDD": 800}
    rows = [firm("AAA", 20, 1000), firm("BBB", 50, 500), firm("CCC", 5, 2000), firm("DDD", 40, 800)]
    C = {t: {"q": {"2026-09-30": n}, "now": ["2026-12-31", n], "f": n / 2, "fw": "a test", "u": "shares", "ev": [e for who, e in events if who == t]} for t, n in count.items()}
    C["AAA"]["fd"] = {"n": 1250, "how": "a test"}
    H = {"start": str(START), "px": {t: HIST.encode(flat, START) for t in ("AAA", "BBB", "CCC")} | {"DDD": ""}, "fx": {}}
    past = WORTH.Past(H, C, {"home": {}, "blocks": {}, "values": {}, "float": {}, "own": {}}, lambda t: "USD", {})
    shown = SHARES.page(C, set(C), START, str(SNAP), dict.fromkeys(C, str(SNAP)))
    return rows, past, shown


def event(k, d, n, x, **more):
    return {"k": k, "d": d, "n": n, "x": x, "u": "https://example.com/" + x.replace(" ", "-"), **more}


WORLD = [("AAA", event("unlock", "2027-01-20", 100, "First part")), ("AAA", event("unlock", "2027-03-05", 400, "Last part", w="About Mar 5, 2027", e=1)),
         ("BBB", event("unlock", "2027-01-20", 10, "Founder", h="Jo Doe")), ("CCC", event("issue", "2027-01-25", 50, "New shares")),
         ("CCC", event("unlock", "2027-02-01", None, "Not counted yet")), ("CCC", event("unlock", "2026-12-28", 7, "Passed but not confirmed", w="About Dec 28, 2026", e=1)),
         ("AAA", event("unlock", "2026-12-10", 30, "At the old price")), ("DDD", event("issue", "2026-12-12", 5, "No close is stored")),
         ("DDD", event("issue", "2026-12-14", 20, "Sold apart", v=1.5)), ("DDD", event("issue", "9999-01-01", 8, "Warrants", w="No fixed date"))]


def test_sums_and_values(tmp_path):
    text, jobs, said = write(tmp_path, *small(WORLD), SNAP)
    assert said == "unlock page: 10 events, 7 still to come"
    # 100 shares of AAA at 20 dollars and 10 of BBB at 50 dollars, in millions, unlock on the same day.
    words = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text[text.index("<main>"):]))
    assert "Unlock calendar, next date Jan 20 $2.5 billion 110 million Aaa Corp and Bbb Corp shares can trade from that day. Values are at the close of Dec 31, 2026." in words
    assert "Next 30 days $2.5 B 2 unlocks Next 90 days $10.5 B 3 unlocks Next 180 days $10.5 B 3 unlocks Largest day Mar 5 $8 B" in words
    assert "$10.5 billion of shares leave their lockups from January to December 2027. March is the largest month." in words
    assert rows_of(text, "coming")[1:] == [
        ["The day has passed, and no source confirms the event yet", "", "", "", ""],
        ["About Dec 28, 2026", "Ccc Corp Passed but not confirmed Source", "7 M", "$70 M", "0.70%", "0.35%"],
        ["January 2027", "", "$2.5 B", "", ""],
        ["Jan 20", "Aaa Corp First part Source", "100 M", "$2 B", "20.0%", "8.00%"],
        ["Jan 20", "Bbb Corp Founder Source", "10 M", "$500 M", "4.00%", "2.00%"],
        ["Jan 25", "Ccc Corp Issuance New shares Source", "50 M", "$250 M", "5.00%", "2.50%"],
        ["February 2027", "", "", "", ""],
        ["Feb 1", "Ccc Corp Not counted yet Source", "-", "-", "-", "-"],
        ["March 2027", "", "$8 B", "", ""],
        ["About Mar 5", "Aaa Corp Last part Source", "400 M", "$8 B", "80.0%", "32.0%"]]
    assert rows_of(text, "locked")[1:] == [["Aaa Corp", "", "40.0%", "500 M", "$10 B", "Jan 20, 2027", "About Mar 5, 2027"], ["Bbb Corp", "", "2.00%", "10 M", "$500 M", "Jan 20, 2027", "Jan 20, 2027"]]
    assert rows_of(text, "open")[1:] == [["No fixed date", "Ddd Corp Issuance Warrants Source", "8 M", "$320 M", "1.00%"]]
    # A past event counts at the close of its own day, or at the price that was paid, or not at all.
    assert rows_of(text, "done")[1:] == [["Dec 14, 2026", "Ddd Corp Issuance Sold apart Source", "20 M", "$1.5 B", "2.50%"], ["Dec 12, 2026", "Ddd Corp Issuance No close is stored Source", "5 M", "-", "0.63%"],
                                         ["Dec 10, 2026", "Aaa Corp Unlock At the old price Source", "30 M", "$300 M", "2.40%"]]
    # One bar for each day with an unlock that has a number. A day with two companies has two colors.
    bars = re.findall(r'<a href="#on-([\d-]+)" style="left:([\d.]+)%;height:([\d.]+)%".*?>(.*?)</a>', text)
    assert [(d, h, re.findall(r'class="(g\d)"', u)) for d, _, h, u in bars] == [("2027-01-20", "31.25", ["g1", "g2"]), ("2027-03-05", "100.00", ["g1"])]
    assert float(bars[0][1]) == pytest.approx(100 * 19 / 365, abs=0.01)
    assert "The next shares unlock on" in jobs[0][1] and "110 million Aaa Corp and Bbb Corp shares, at the price of Dec 31, 2026" in jobs[0][1]


def test_an_estimate_and_a_holder_are_named(tmp_path):
    text, *_ = write(tmp_path, *small([WORLD[1], ("BBB", event("unlock", "2027-03-20", 100, "Founder", h="Jo Doe"))]), SNAP, clock="2:15 PM ET")
    words = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text[text.index("<main>"):]))
    assert "Unlock calendar, next estimated date Mar 5" in words and "Values are at 2:15 PM ET on Dec 31, 2026." in words
    assert "400 million Aaa Corp shares worth $8 billion unlock about Mar 5, 2027. See every" in text
    assert "80.0% of the shares that trade freely now" in words
    assert "March is the largest month, and one Aaa Corp release makes up $8 billion of it." in words
    text, *_ = write(tmp_path, *small([WORLD[1], ("BBB", event("unlock", "2027-03-20", 200, "Founder", h="Jo Doe"))]), SNAP)
    assert "and Jo Doe\u2019s Bbb Corp shares make up $10 billion of it." in text


def test_without_a_coming_unlock_the_page_says_so(tmp_path):
    text, jobs, said = write(tmp_path, *small(WORLD[6:]), SNAP)
    assert "No unlock with a number and a day is stored after Dec 31, 2026." in text and "gates" not in text[text.index("<main>"):text.index("</main>")]
    assert not jobs and PAGES.HOME + "og.png" in text and not rows_of(text, "coming") and len(rows_of(text, "done")) == 4


def test_the_next_release_in_the_description_of_a_company():
    _, _, shown = small(WORLD)
    assert AGENDA.soon(shown["AAA"], SNAP) == " Its next lockup release comes on Jan 20, 2027 with 100 million shares."
    assert AGENDA.soon(shown["AAA"], dt.date(2027, 1, 20)) == " Its next lockup release comes about Mar 5, 2027 with 400 million shares."
    assert AGENDA.soon(shown["CCC"], SNAP) == AGENDA.soon(shown["DDD"], SNAP) == AGENDA.soon(None, SNAP) == ""


def test_numbers_have_three_digits():
    assert [AGENDA.usd(v) for v in (43.84e9, 1.5249e12, 999.4e6, 999.6e6, 8e9, 72_650_000, 0)] == ["$43.8 B", "$1.52 T", "$999 M", "$1 B", "$8 B", "$72.7 M", "$0"]
    assert [AGENDA.count(n) for n in (303, 999.4, 999.5, 1521.2, 27824.6, 0.45)] == ["303 M", "999 M", "1 B", "1.52 B", "27.8 B", "0.45 M"]
    assert AGENDA.worth(1.03e12) == "$1.03 trillion" and AGENDA.shares(6400) == "6.4 billion"


def test_the_colors_are_those_of_the_main_page():
    """The top of the page and the picture are black, so they use the colors of the dark theme."""
    main = open(os.path.join(DATA, "template.html"), encoding="utf-8").read()
    dark = re.search(r':root\[data-theme="dark"\]\{.*?\}', main[main.index("<style>"):], re.S)[0]
    of = lambda text: [re.search(rf"--u{i}:(#\w+)", text)[1] for i in (1, 2, 3, 4)]
    assert of(dark) == of(re.search(r"\.gate\{.*?\}", LOOKS[1])[0]) == list(CARDS.HUES)


def test_words_on_the_picture_stay_inside():
    months = [(i / 12, m) for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())]
    for place in (0.01, 0.5, 0.99):
        svg = CARDS.gates(PEN, "Nov 24", "$1.03 trillion", "27.8 billion shares", [(place, 1, 0), (0.3, 0.2, 3)], months, ("$1.03 trillion", "China Construction Bank and 2 others, Nov 24"), "<svg></svg>")
        for x, size, weight, words in re.findall(r'<text x="([\d.-]+)".*?font-weight="(\d+)".*?font-size="([\d.]+)".*?>(.*?)</text>', no_spans(svg)):
            font = "Anybody-900-italic" if size == "900" else f"Archivo-{size}"
            assert float(x) + PEN.width(words, float(weight), font) < CARDS.W - 30, (place, words)
        assert svg.count("China Construction Bank") == 1


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run the script of the page")
def test_shares_without_a_price_show_their_number():
    """On a day before the listing of a company, the main page names the number of shares that unlock next."""
    main = open(os.path.join(DATA, "template.html"), encoding="utf-8").read()
    lines = [re.search(rf"^const {name} = .*$", main, re.M)[0] for name in ("sig3", "cnt3", "counted", "worthOr")]
    ask = ["const evWorth = (x, at) => at < 10 ? null : x.e.n * 1e6 * 83;", *lines, "const a = [{e:{n:315}}, {e:{n:2}}];",
           "console.log(JSON.stringify([worthOr(a, 5, usd3, cnt3), worthOr(a, 10, usd3, cnt3), worthOr(a.slice(1), 5, usd3, cnt3)]));"]
    r = subprocess.run(["node", "-e", "\n".join(ask)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == ["317 M shares", "$26.3 B", "2 M shares"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run the script of the page")
def test_a_long_holiday_keeps_the_last_price():
    """China closes for a week in October, and its shares keep the value of the last close on the days in between."""
    main = open(os.path.join(DATA, "template.html"), encoding="utf-8").read()
    ask = ["const SNAP = 1000, dn = s => +s, baseRow = t => ({ls:1}), rowAt = (b, n) => n < 100 ? null : {pd:'100', p:7.5};", re.search(r"^function perShare\(.*?^}$", main, re.M | re.S)[0],
           "console.log(JSON.stringify([99, 100, 108, 112, 115].map(n => perShare('X', n))));"]
    r = subprocess.run(["node", "-e", "\n".join(ask)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [None, 7.5, 7.5, 7.5, None]
