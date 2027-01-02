"""The pages of the companies, made from the stored data.  Run: python -m pytest tests"""
import datetime as dt, functools, json, os, re, shutil, struct, sys
from html.parser import HTMLParser

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cards as CARDS
import cutline as CUT
import earnings as EARNINGS
import history as HIST
import notes as NOTES
import pages as PAGES
import parts as PARTS
import reasons as WHY
import refresh
import results as RESULTS
import season as SEASON
import shares as SHARES
import sources as S
import worth as WORTH
from test_refresh import run, src

VOID = {"meta", "link", "br", "img", "input", "path", "circle", "rect"}


def read(name):
    return json.load(open(os.path.join(DATA, name), encoding="utf-8"))


def stored(days=False):
    """What refresh.py hands over at the end of a run, from the files of the last one. `days` adds what the pages of days and years need."""
    D, C, F = read("data.json"), SHARES.load(os.path.join(DATA, "shares.json")), WORTH.load(os.path.join(DATA, "facts.json"))
    past, snap = WORTH.Past(read("history.json"), C, F, refresh.cur_of, S.PEGGED), dt.date.fromisoformat(D["meta"]["snap"])
    # A count that was corrected since that run changes the values, and the next run works them out again like this.
    dated = lambda codes: {k: sorted(HIST.decode(x, past.start).items()) for k, x in codes.items()}
    closes, rates = dated(past.H["px"]), {**dated(past.H["fx"]), **{c: [(past.start, v)] for c, v in S.PEGGED.items()}}
    refresh.value_all(D["rows"], C, F, closes, past.H, rates, [])
    refresh.set_years(D["rows"], snap, closes, past, [])
    P = read("profiles.json")
    for r in D["rows"]:
        if P.get(r["t"], {}).get("page"):
            r["page"] = P[r["t"]]["page"]
    us = HIST.sessions(past.H, [r["t"] for r in D["rows"] if r["k"] == "co" and S.suffix(r["t"]) == ""])
    L, more = read("log.json"), {}
    if days:
        more["closes"] = [past.start + dt.timedelta(days=i) for i in us], functools.cache(refresh.ranking(D["rows"], past, snap))
        L = CUT.update(L, [d for d in more["closes"][0] if d <= snap], more["closes"][1], 100)
        more["daily"] = NOTES.work(D["rows"], PAGES.addresses([r for r in D["rows"] if r["k"] == "co"]), past, more["closes"], snap, NOTES.load(DATA))
    told = EARNINGS.work(read("earnings.json"), read("releases.json"), D["rows"], past, snap)
    EARNINGS.put(D["rows"], told, snap)
    return {**more, "told": told, "rows": D["rows"], "past": past, "C": C, "B": RESULTS.load(os.path.join(DATA, "results.json")), "log": L, "snap": snap, "why": WHY.work(D["rows"], past, F["home"], snap),
            "shown": SHARES.page(C, {r["t"] for r in D["rows"]}, past.start, snap.isoformat(), F["float"]), "logos": read("logos.json")["svg"]}


def no_spans(svg):
    """A picture without the marks that draw the capitals and figures of a headline taller, so that its words can be read."""
    return re.sub(r"</?tspan[^>]*>", "", svg)


def fake_draw(pen, jobs):
    """The pictures are not looked at here, so every company gets an empty file."""
    for path, picture in jobs:
        assert picture.startswith("<svg") and picture.endswith("</svg>")
        open(path, "wb").close()
    return ""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """(folder, companies by value, report lines, {address: page}) of one build."""
    site, old, w = tmp_path_factory.mktemp("site"), CARDS.draw, stored()
    CARDS.draw = fake_draw
    try:
        n, said = PAGES.build(DATA, str(site), **w)
    finally:
        CARDS.draw = old
    co = sorted((r for r in w["rows"] if r["k"] == "co"), key=lambda r: -r["m"])
    assert n == len(co), said
    at = PAGES.addresses(co)
    return site, co, said, {at[r["t"]]: (site / at[r["t"]] / "index.html").read_text(encoding="utf-8") for r in co}


def test_every_company_has_a_fixed_address():
    co, P = [r for r in read("data.json")["rows"] if r["k"] == "co"], read("profiles.json")
    at = {r["t"]: P[r["t"]].get("page") for r in co}
    assert not [t for t, a in at.items() if not a], "a company needs a page address in data/profiles.json"
    assert all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", a) for a in at.values())
    assert len(set(at.values())) == len(co) and not set(at.values()) & PAGES.TAKEN
    assert PAGES.addresses([{**r, "page": at[r["t"]]} for r in co]) == at


def test_an_address_comes_from_the_name_when_none_is_set():
    assert [PAGES.address(n) for n in ("L'Oréal", "Johnson & Johnson", "Alphabet (Google)", "T-Mobile US")] == ["loreal", "johnson-and-johnson", "alphabet", "t-mobile-us"]
    row = lambda t, n, **k: {"t": t, "n": n, "k": "co", **k}
    at = PAGES.addresses([row("AAA", "Delta"), row("BBB", "Delta"), row("CCC", "Old Name", page="delta"), row("DDD", "Unlocks")])
    assert at == {"CCC": "delta", "AAA": "delta-aaa", "BBB": "delta-bbb", "DDD": "unlocks-ddd"}


class Tags(HTMLParser):
    """Finds a tag that is closed in the wrong place."""

    def __init__(self):
        super().__init__()
        self.open, self.wrong = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.wrong.append(tag)


def test_each_page_is_complete(made):
    site, co, said, pages = made
    assert said[0] == f"company pages: {len(co)} of {len(co)}, pictures {len(co)}"
    assert re.fullmatch(r"unlock page: \d+ events, \d+ still to come", said[1]), said
    assert re.fullmatch(r"earnings page: \d+ past days, \d+ announced and \d+ expected", said[2]), said
    rest = [x for x in said[3:] if not x.startswith(SEASON.MISSING)]     # a large move can wait for its reason until the weekly check
    assert [x.split(":")[0] for x in rest] == ["data files", "method page"], said
    for r in co:
        a = PAGES.addresses(co)[r["t"]]
        text = pages[a]
        main = text[text.index("<main>"):text.index("</main>")]
        words = re.sub(r"<script.*?</script>|<[^>]+>", " ", main.replace("<dd>None</dd>", "", int((r.get("ni") or 0) < 0)), flags=re.S)   # a loss has no P/E ratio
        assert text.count("<h1>") == 1 and "{{" not in text and "@@" not in text, a
        assert not re.search(r"\b(None|nan|inf|undefined|NaN)\b", words), (a, words)
        assert f'<link rel="canonical" href="{PAGES.HOME}{a}/">' in text and f'{PAGES.HOME}{a}/card.png?' in text, a
        assert 20 < len(re.search(r"<title>(.*?)</title>", text)[1]) < 110, a
        tags = Tags()
        tags.feed(main + "</main>")
        assert not tags.wrong and not tags.open, (a, tags.wrong, tags.open)
        facts = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text)[1])
        assert facts["@graph"][0]["url"] == f"{PAGES.HOME}{a}/"


def test_links_and_logos_lead_somewhere(made):
    site, co, said, pages = made
    for a, text in pages.items():
        for u in set(re.findall(r'(?:href|src)="/([^"#?]*)"', text)):
            assert (site / u).exists() or u == "feed.xml", (a, u)      # data/site keeps the last feed
        for u in set(re.findall(r'href="(http[^"]*)"', text)):
            assert u.startswith("https://") or "companiesmarketcap" not in u, (a, u)
    # The button leads to the details on the main page, which names them after the ticker.
    for r in co:
        assert f'href="/#d-{re.sub(r"[^a-z0-9]+", "-", r["t"].lower())}"' in pages[PAGES.addresses(co)[r["t"]]], r["t"]


def line_of(text, name):
    """[[day number, value in millions], ...] of a line chart."""
    d = re.search(rf'<div class="plot line[^"]*" id="{name}">.*?<script type="application/json">(.*?)</script>', text, re.S)
    return json.loads(d[1])["v"] if d else []


def test_the_numbers_are_those_of_the_main_page(made):
    site, co, said, pages = made
    at = PAGES.addresses(co)
    for i, r in enumerate(co):
        text = pages[at[r["t"]]]
        assert f'<p class="worth"><b>{PAGES.words(r["m"])}</b>' in text, r["t"]
        assert f'<span class="vh">Rank </span>{i + 1}</span>' in text, r["t"]
        v = line_of(text, "days")
        if v:
            assert abs(v[-1][1] * 1e6 / r["m"] - 1) < 1e-4, r["t"]
            assert all(a[0] < b[0] for a, b in zip(v, v[1:])), r["t"]
            # A day without a share issue moves the value like the price: no jump above 40% may stay unseen.
            assert all(0.6 < b[1] / a[1] < 1.67 for a, b in zip(v, v[1:])), r["t"]
        if "How the value is worked out" in text and r.get("ls"):
            assert abs(sum(n * p for *_, n, p in r["ls"]) * 1e6 / r["m"] - 1) < 1e-3, r["t"]


def test_the_changes_at_the_top_belong_to_the_share_price(made):
    """They are in the currency of the listing, and the table of the years is in US dollars."""
    site, co, said, pages = made
    R = {r["page"]: r for r in co}
    top = lambda a: re.search(r'<dl class="moves"><div><dt>Share price</dt><dd>(.*?)</dd></div><div><dt>Today</dt>', pages[a])[1]
    assert top("nvidia") == PAGES.price(R["nvidia"]["p"]) and top("tsmc") == PAGES.price(R["tsmc"]["p"])
    assert top("allianz") == PAGES.number(R["allianz"]["rnow"]) + " EUR" and top("samsung").endswith(" KRW")
    note = {a: re.search(r"The number of shares[^<]*a part in it\.", pages[a])[0] for a in ("nvidia", "allianz", "tsmc", "saudi-aramco")}
    assert note["nvidia"] == note["saudi-aramco"] == "The number of shares plays a part in it."   # the riyal is pegged to the dollar
    assert note["allianz"] == note["tsmc"] == "The number of shares and the exchange rate play a part in it."   # most TSMC shares trade in Taipei


def test_a_company_without_daily_closes_says_so(made):
    site, co, said, pages = made
    for r in co:
        text = pages[PAGES.addresses(co)[r["t"]]]
        assert ('id="days"' in text) != ("The chart starts after five closes." in text or "No free source gives the daily closes" in text), r["t"]
    # What a person entered for earlier days stands there with its source, the newest value first.
    for t, xs in read("facts.json")["values"].items():
        text = pages[PAGES.addresses(co)[t]]
        seen = [text.index(f"<td>{PARTS.long(PARTS.day(d))}</td><td>{PARTS.cap(v * 1e9)}</td><td>{PARTS.link(u, name)}</td>") for d, v, u, name in reversed(xs)]
        assert seen == sorted(seen) and "stands until the next one" in text, t


def test_a_new_company_has_a_page_before_its_first_price(tmp_path, monkeypatch):
    """A row from watch.json has no price in the listing currency until a source sends one."""
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    w = stored()
    new = next(r for r in w["rows"] if r["t"] == "SIE.DE")
    for k in ("rnow", "rlo", "rhi", "rng", "rp", "off", "pl"):
        new.pop(k, None)
    w["past"].H["px"].pop("SIE.DE")
    n, said = PAGES.build(DATA, str(tmp_path), **w)
    text = (tmp_path / "siemens" / "index.html").read_text(encoding="utf-8")
    assert n == sum(r["k"] == "co" for r in w["rows"]), said
    assert "Prices are in US dollars." in text and "The last price of SIE.DE" not in text


def test_the_dates_under_a_chart_never_touch():
    for first in (dt.date(2025, 10, 31), dt.date(2026, 6, 12), dt.date(2026, 11, 19)):
        for n in range(101, 1200, 7):
            last = first + dt.timedelta(days=n)
            for width, hidden in ((270, True), (590, False)):
                end, at = -99, [x for x in PAGES.months(first, last) if not (hidden and "hn" in x[2])]
                assert 2 <= len(at) <= 14 and " " in at[0][1], (first, last, at)
                for d, w, c in at:
                    x, wide = width * (d - first).days / n, 6.4 * len(w)
                    left = x if c.startswith("a") else x - wide if c.startswith("z") else x - wide / 2
                    assert left > end + 4, (first, last, width, w)
                    end = left + wide


def test_small_share_counts_are_written_in_full():
    assert [PAGES.mil(v) for v in (15115.8, 1059.4, 147.2, 3.6, 0.0128, 0.0026, 0.0003)] == ["15.12 B", "1.059 B", "147 M", "3.6 M", "13 K", "2,600", "300"]


def test_a_half_is_rounded_as_browsers_round_it():
    assert [CARDS.fix(v, 1) for v in (34.25, 43.25, 34.24, -14.06, -0.04, 0.05)] == ["34.3", "43.3", "34.2", "\u221214.1", "0.0", "0.1"]
    assert [CARDS.fix(v) for v in (1234.5, 2.5, 0.4)] == ["1,235", "3", "0"] and CARDS.fix(0.125, 2) == "0.13"
    assert [PAGES.price(v) for v in (0.125, 999.99, 1000.5)] == ["$0.13", "$999.99", "$1,001"]
    assert [PAGES.each(v) for v in (273874, 1254000)] == ["$274,000", "$1.25 M"] and PAGES.cap(-2.125e9) == "\u2212$2.13 B"


def test_lists_for_visitors_and_search_engines(made):
    site, co, said, pages = made
    names = json.loads((site / "names.json").read_text(encoding="utf-8"))
    assert [n[2] for n in names] == [r["t"] for r in co]
    urls = re.findall(r"<loc>(.*?)</loc>", (site / "sitemap.xml").read_text())
    assert urls == [PAGES.HOME] + [f"{PAGES.HOME}{n[1]}/" for n in names] + [PAGES.HOME + a for a in ("unlocks/", "earnings/", "data/", "method/")]
    assert f"Sitemap: {PAGES.HOME}sitemap.xml" in (site / "robots.txt").read_text()
    lost = (site / "404.html").read_text(encoding="utf-8")
    assert 'id="lost"' in lost and 'content="noindex"' in lost and "{{" not in lost
    links = PAGES.listed([{**r, "page": a} for r, a in zip(co, (n[1] for n in names))])
    assert links.count("<li>") == len(co) and f'href="{PAGES.HOME}nvidia/"' in links


def test_one_bad_row_costs_one_page(tmp_path, monkeypatch):
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    w = stored()
    bad = next(r for r in w["rows"] if r["t"] == "NVDA")
    bad["d1"] = "x"
    n, said = PAGES.build(DATA, str(tmp_path), **w)
    co = sum(r["k"] == "co" for r in w["rows"])
    assert n == co - 1 and said[0].startswith(f"company pages: {co - 1} of {co}") and any("NVIDIA failed" in x for x in said)
    assert "/nvidia/" not in (tmp_path / "sitemap.xml").read_text() and "NVDA" not in (tmp_path / "names.json").read_text()
    assert (tmp_path / "apple" / "index.html").exists()


def test_a_page_without_a_picture_names_the_one_of_the_site(tmp_path, monkeypatch):
    monkeypatch.setattr(CARDS, "draw", lambda pen, jobs: "ModuleNotFoundError: no resvg_py")
    n, said = PAGES.build(DATA, str(tmp_path), **stored())
    assert f'content="{PAGES.HOME}og.png"' in (tmp_path / "apple" / "index.html").read_text(encoding="utf-8")
    assert any("ModuleNotFoundError" in x for x in said) and said[0].endswith("pictures 0")
    for a in ("unlocks", "earnings", "method", "data"):
        assert f'content="{PAGES.HOME}og.png"' in (tmp_path / a / "index.html").read_text(encoding="utf-8"), a


def test_a_page_in_market_hours_names_the_time(tmp_path, monkeypatch):
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    PAGES.build(DATA, str(tmp_path), clock="2:15 PM ET", **stored())
    assert "market cap read at 2:15 PM ET on " in (tmp_path / "apple" / "index.html").read_text(encoding="utf-8")


def test_words_on_the_picture_fit():
    pen, co = CARDS.Pen(os.path.join(DATA, "fonts")), [r for r in read("data.json")["rows"] if r["k"] == "co"]
    for r in co:
        missing = [c for c in r["n"] + r["t"] + (r.get("ex") or "") if c not in pen.wide["Anybody-900-italic"]]
        assert not missing, f"{r['n']}: data/fonts has no letter {missing}"
        lines, size = pen.fit(r["n"], CARDS.W - 250 - 380, 62, 38)
        assert len(lines) <= 2 and size > 22, r["n"]
    # The line under the value gets smaller when it is long, and it ends at the right margin at the latest.
    days = [(dt.date(2026, 1, 1) + dt.timedelta(days=i), 1e12) for i in range(9)]
    for when, moves in (("Market cap, Dec 3, 2026 close", [(0.1, "today")]), ("Market cap, 12:45 PM ET, Dec 31, 2026", [(-10.4, "today"), (-1234.5, "in 2026")]), ("Market cap, Dec 3, 2026 close", [])):
        row = re.findall(r'<text x="([\d.]+)" y="374.0" [^>]*?font-weight="(\d+)" font-size="([\d.]+)"[^>]*>(.*?)</text>',
                         CARDS.svg(pen, "Apple", "AAPL", "1", "$4.000 trillion", when, moves, days, "Value since", None, "<svg></svg>"))
        x, weight, size, words = row[-1]
        assert float(x) + pen.width(words, float(size), f"Archivo-{weight}") <= CARDS.W - CARDS.EDGE + 1 and 24 < float(size) <= 29, when
        assert ("Share price" in [w for *_, w in row]) == bool(moves)


def test_the_picture_is_drawn_in_a_program_of_its_own(tmp_path):
    """With the package the file is a PNG of the right size. Without it, or with a broken picture, there is a reason and no error."""
    pen = CARDS.Pen(os.path.join(DATA, "fonts"))
    days = [(dt.date(2026, 1, 1) + dt.timedelta(days=i), 1e12 + i * 1e9) for i in range(90)]
    good = CARDS.svg(pen, "L'Oréal", "OR.PA on Euronext", "12", "$1.234 trillion", "Market cap, Dec 30, 2026 close", [(1.2, "today"), (-3.4, "in 2026")], days, "Value since", None, "<svg></svg>")
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    why = CARDS.draw(pen, [(str(a), good), (str(b), "<svg")])
    assert why and not b.exists()
    if a.exists():
        head = a.read_bytes()[:24]
        assert head[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", head[16:]) == (CARDS.W, CARDS.H)
    else:
        assert "ModuleNotFoundError" in why


def test_the_refresh_makes_the_pages(tmp_path, monkeypatch):
    sources, copy_all = [("yahoo", src(dt.date(2026, 12, 22)))], shutil.copy
    # The folder of the fonts comes along with the page template.
    monkeypatch.setattr(shutil, "copy", lambda a, b: (copy_all(a, b), a.endswith("company.html") and shutil.copytree(os.path.join(DATA, "fonts"), os.path.join(b, "fonts"))))
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    d, cov, rep = run(tmp_path, sources, extra=("company.html", "logos.json"))
    assert cov["pages"] == cov["followed"] > 100, rep
    assert f'href="{PAGES.HOME}nvidia/"' in (d / "site" / "index.html").read_text(encoding="utf-8")
    assert (d / "site" / "nvidia" / "card.png").exists() and "company pages: " in rep
    def broken(*a):
        raise ValueError("no template")
    monkeypatch.setattr(PAGES, "build", broken)
    d, cov, rep = run(tmp_path, sources, extra=("company.html", "logos.json"))
    assert cov["pages"] == 0 and "company pages: none, ValueError: no template" in rep and (d / "site" / "index.html").exists()
