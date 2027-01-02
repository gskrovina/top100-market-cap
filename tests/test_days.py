"""The pages of days and years, made from the stored closes and from a small world of three companies."""
import datetime as dt, json, os, re

import pytest

from test_pages import DATA, Tags, fake_draw, line_of, read, stored   # this import also makes scripts/ known
import cards as CARDS
import cutline as CUT
import days as DAYS
import found as FOUND
import history as HIST
import pages as PAGES
import parts as P
import sources as S
import refresh
import worth as WORTH


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """(folder, what refresh.py handed over, report lines) of one build with the stored closes."""
    site, old, w = tmp_path_factory.mktemp("site"), CARDS.draw, stored(days=True)
    CARDS.draw = fake_draw
    try:
        n, said = PAGES.build(DATA, str(site), **w)
    finally:
        CARDS.draw = old
    return site, w, said


def page(site, address):
    return (site / address / "index.html").read_text(encoding="utf-8")


def ranking_of(text):
    """[address of the company, ...] in the table of a day."""
    return re.findall(r'<td><a href="/([^/"]+)/">', text[text.index('<table class="full">'):text.index("</table>", text.index('<table class="full">'))])


def test_every_close_has_a_page_with_its_ranking(made):
    site, w, said = made
    sessions, order = w["closes"]
    days, at = [d for d in sessions if CUT.START <= d <= w["snap"]], PAGES.addresses([r for r in w["rows"] if r["k"] == "co"])
    assert days[0] == dt.date(2025, 12, 1) and len(days) > 270
    assert f"pages of days: {len(days)}, from {days[0]} to {days[-1]}, and of years: 2026" in said, said
    assert sorted(x.name for x in site.iterdir() if re.fullmatch(r"\d{4}(-\d\d-\d\d)?", x.name)) == sorted(["2026"] + [str(d) for d in days])
    for d in days:
        text = page(site, str(d))
        assert ranking_of(text) == [at[t] for t, _ in order(d)[:100]], d
        assert f'<link rel="canonical" href="{DAYS.HOME}{d}/">' in text and text.count("<h1>") == 1 and "{{" not in text and "@@" not in text, d
        assert f'<dt>All 100 together</dt><dd>{P.cap(sum(v for _, v in order(d)[:100]))}</dd>' in text, d
        assert len(re.findall(r'<nav class="month".*?</nav>', text, re.S)[0].split('aria-current="page"')) == 2, d
    # The last page agrees with the ranking on the main page, which can already show the next close of Asia.
    same = {at[r["t"]]: -r["m"] for r in w["rows"] if r["k"] == "co" and r["pd"] == str(days[-1])}
    shown = [a for a in ranking_of(page(site, str(days[-1]))) if a in same]
    assert len(shown) > 60 and shown == sorted(shown, key=same.get)


def test_pages_are_well_formed_and_their_links_lead_somewhere(made):
    site, w, said = made
    for a in ["2026", "2025-12-01", "2026-03-31", str(w["snap"]), "schneider-electric", "spacex", "nvidia"]:
        text = page(site, a)
        main = text[text.index("<main>"):text.index("</main>")]
        words = re.sub(r"<script.*?</script>|<[^>]+>", " ", main.replace("<dd>None</dd>", ""), flags=re.S)   # a loss has no P/E ratio
        assert not re.search(r"\b(None|nan|inf|undefined|NaN)\b", words), (a, words)
        tags = Tags()
        tags.feed(main + "</main>")
        assert not tags.wrong and not tags.open, (a, tags.wrong, tags.open)
        assert text.count(".goatcounter.com/count") == text.count("stores no IP addresses") == bool(FOUND.COUNTER), a
        for u in set(re.findall(r'(?:href|src)="/([^"#?]*)"', text)):
            assert (site / u).exists(), (a, u)
        if a[0] == "2":
            x = re.search(r'<script type="application/ld\+json">(.*?)</script>', text)[1]
            assert json.loads(x)["itemListElement"][-1]["item"] == f"{DAYS.HOME}{a}/"


def test_the_text_on_the_main_page_agrees_with_the_year(made):
    site, w, _ = made
    text = FOUND.brief(w["rows"], 100, w["closes"][1], w["closes"][0], w["snap"], None, w["log"])
    hit = re.search(r"([\d.]+)% (more|less) than at the end of " + str(w["snap"].year - 1), text)
    said = f"a {'rise' if hit[2] == 'more' else 'fall'} of {hit[1]}%" if hit else " of 0.0%"
    assert said in page(site, str(w["snap"].year)), text


def test_a_company_page_shows_its_past_ranks(made):
    site, w, said = made
    sessions, order = w["closes"]
    days = [d for d in sessions if CUT.START <= d <= w["snap"]]
    rank = lambda t: [(d, i + 1) for d in days for i, (x, _) in enumerate(order(d)) if x == t]
    section = lambda a: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.search(r"<h2>Place in the Top 100</h2>.*?</section>", page(site, a), re.S)[0]))
    for t, a in (("NVDA", "nvidia"), ("SU.PA", "schneider-electric"), ("SPCX", "spacex")):
        there, end = [(k, d) for d, k in rank(t) if k <= 100], [k for d, k in rank(t) if d == dt.date(2025, 12, 31)]
        best, on = min(there)
        assert f"Closes in the Top 100 since Dec 1, 2025 {len(there)} of {len(days)}" in section(a), section(a)
        assert re.search(rf"Best rank (first )?on {P.long(on)} #{best} ", section(a)), (section(a), best, on)
        assert "Rank at the end of 2025 " + ("not listed yet" if not end else f"#{end[0]}" if end[0] <= 100 else "below 100") in section(a), section(a)
    assert "earlier crossings" in section("schneider-electric") and "crossings" not in section("nvidia")


def test_the_year_adds_up(made):
    site, w, said = made
    sessions, order = w["closes"]
    text = page(site, "2026")
    first, last = max(d for d in sessions if d.year < 2026), [d for d in sessions if d <= w["snap"]][-1]
    total = lambda d: sum(v for _, v in order(d)[:100])
    assert f'{P.sign(total(last) - total(first))}{P.words(abs(total(last) - total(first)))}</b>' in text
    at = PAGES.addresses([r for r in w["rows"] if r["k"] == "co"])
    names = lambda d: {at[t] for t, _ in order(d)[:100]}
    listed = lambda name: re.findall(r'<th scope="row"><a href="/([^/"]+)/">', re.search(rf'<section[^>]*id="{name}".*?</section>', text, re.S)[0])
    came, left = listed("in"), listed("out")
    assert set(came) == names(last) - names(first) and set(left) == names(first) - names(last) and len(came) == len(set(came)) == len(left)
    # One lamp for each close, and one dark place for each weekday without one.
    board = text[text.index('<div class="board">'):text.index('<div class="wrap annals">')]
    closes = [d for d in sessions if d.year == 2026 and d <= w["snap"]]
    assert re.findall(r'href="/(\d{4}-\d\d-\d\d)/"', board) == [str(d) for d in closes]
    assert len(re.findall(r"<i[ >]", board)) == 261 - len(closes)
    v = line_of(text, "all")
    assert len(v) == len(closes) + 1 and abs(v[-1][1] * 1e6 / total(last) - 1) < 1e-6
    assert text.count('data-r="') == len(closes)


def test_addresses_of_days_reach_visitors(made):
    site, w, said = made
    urls = re.findall(r"<loc>(.*?)</loc>", (site / "sitemap.xml").read_text())
    assert f"{DAYS.HOME}2026/" in urls and f"{DAYS.HOME}2025-12-01/" in urls and f"{DAYS.HOME}nvidia/" in urls and len(urls) == len(set(urls))
    lost = (site / "404.html").read_text(encoding="utf-8")
    dates = json.loads(re.search(r'id="dates">(.*?)</script>', lost)[1])
    assert dates[0] == "2025-12-01" and dates[-1] == str(w["snap"]) and dates == sorted(dates)
    assert "The pages of past days start on Dec 1, 2025." in lost


# A small world: each value is a close, and every company has one billion shares.
def small(tmp_path, days, values, size=2, notes=None, homes=None):
    start = days[0]
    H = {"start": start.isoformat(), "px": {t: HIST.encode({d: v for d, v in zip(days, x) if v}, start) for t, x in values.items()}, "fx": {}}
    C = {t: {"q": {}, "now": [days[-1].isoformat(), 1000]} for t in values}
    past = WORTH.Past(H, C, {"home": {}, "blocks": {}}, lambda t: "USD", {})
    rows = [{"t": t, "n": t.title(), "k": "co", "m": (x[-1] or 0) * 1e9, "c": "USA", "sec": "Energy", "pd": days[-1].isoformat()} for t, x in values.items()]
    at = {r["t"]: r["t"].lower() for r in rows}
    tpl = "<head>{{TITLE}}|{{DESC}}|{{META}}{{STYLE}}</head><main>{{MAIN}}</main>{{FOOT}}"
    look = open(os.path.join(DATA, "days.html"), encoding="utf-8").read()
    pen = CARDS.Pen(os.path.join(DATA, "fonts"))
    got = DAYS.build(str(tmp_path), tpl, "", lambda r: "", at, rows, {t: i + 1 for i, t in enumerate(values)}, past, (days, refresh.ranking(rows, past, days[-1])), days[-1], size, notes or {}, look, "<svg></svg>", pen)[:4]
    return got, lambda a: (tmp_path / a / "index.html").read_text(encoding="utf-8")


DAY = lambda text: dt.date.fromisoformat(text)
TURN = [DAY(x) for x in ("2025-12-30", "2025-12-31", "2026-01-02", "2026-01-05", "2026-12-30", "2026-12-31", "2027-01-04")]


def test_a_year_ends_and_the_next_one_begins(tmp_path):
    prices = dict(AAA=[50, 50, 60, 60, 60, 70, 70], BBB=[40, 40, 30, 30, 30, 30, 90], CCC=[10, 10, 20, 35, 10, 45, 45], NEW=[None, None, None, 33, 33, 20, 20])
    (urls, days, jobs, said), at = small(tmp_path, TURN, prices, notes={"2026": {"CCC": ["It grew & grew.", "https://example.com/a"]}})
    assert [u.split("/")[-2] for u, _ in urls] == ["2026", "2027"] + [str(d) for d in TURN] and [j[0][-13:] for j in jobs] == ["2026/card.png", "2027/card.png"]
    y = at("2026")
    assert "from $90.00 billion at the end of 2025 to $115.00 billion at the close of Dec 31, 2026" in y and "a rise of 27.8%" in y
    assert "Rank 100 at the end" in y and "still going on" not in y and "so far" not in y       # 2026 is over
    came, left = y[y.index('id="in"'):y.index('id="out"')], y[y.index('id="out"'):]
    assert "It grew &amp; grew." in came and 'href="https://example.com/a"' in came and "<td>$10.00 B</td>" in came and "#2<small>$45.00 B</small>" in came and "+350%" in came
    assert "Bbb" in left and "Share price \u221225.0%" in left and "#2<small>$40.00 B</small>" in left and "<td>$30.00 B</td>" in left     # no rank below the list
    guest = y[y.index("In the Top 100 for a while"):y.index("Number one")]
    assert "New" in guest and '#2<small><a href="/2026-12-30/">' in guest     # NEW was #3 on Jan 5 and #2 on Dec 30
    after = at("2027")
    assert "Rank 100 now" in after and "still going on" in after and "2027 so far" in after and "Bbb" in after[after.index('id="in"'):after.index('id="out"')]
    # A day links to the close before it and after it, over the end of a year as well.
    d = at("2027-01-04")
    assert 'rel="prev" href="/2026-12-31/"' in d and '<a rel="next"' not in d and 'href="/2027/">The year 2027' in d
    assert 'rel="next" href="/2025-12-31/"' in at("2025-12-30") and "The year 2025" not in at("2025-12-30")


def test_a_year_that_goes_on_says_so(tmp_path):
    got, at = small(tmp_path, TURN[:4], dict(AAA=[50, 50, 60, 60], BBB=[40, 40, 30, 30], CCC=[10, 10, 20, 35]))
    text = at("2026")
    assert "Rank 100 now" in text and "still going on" in text and "it now shows Jan 5, 2026" in text
    # The last US session of a year can come before Dec 31. The year is over when no weekday is left.
    got, at = small(tmp_path, [DAY("2027-12-31"), DAY("2028-01-03"), DAY("2028-12-28"), DAY("2028-12-29")], dict(AAA=[5, 5, 6, 6], BBB=[4, 4, 3, 3]))
    assert "still going on" not in at("2028")


def test_a_day_counts_the_change_of_the_share_prices(tmp_path):
    got, at = small(tmp_path, TURN[:4], dict(AAA=[50, 50, 60, 60], BBB=[40, 40, 30, 30], CCC=[10, 10, 20, 35]))
    # Jan 2: 60 and 30 against 50 and 40 the close before. The gain and the loss cancel each other out.
    assert '<dt>On the day</dt><dd><span>0.00%</span></dd>' in at("2026-01-02") or "0.00%" in at("2026-01-02")
    d = at("2026-01-05")
    assert "Ccc came in, and Bbb dropped out." in d and "It had a market cap of $60.00 billion." in d
    assert '<em>in</em>' in d and re.search(r'On the day</dt><dd><span class="up">\+18\.75%', d)     # 60 and 35 against 60 and 20
    assert "<i" in at("2026-01-02") and at("2026-01-02").count('aria-current="page"') == 1


def test_words_about_a_split_leave_out_what_did_not_move():
    K = type("K", (), {})()
    H = {"start": "2025-12-30", "px": {"AAA": "10,10,20", "SIE.DE": "10,10,9"}, "fx": {"EUR": "1,1,1.1"}}
    C = {t: {"q": {"2025-12-30": 900.0}, "now": ["2026-01-01", 1000]} for t in H["px"]}
    K.past = WORTH.Past(H, C, {"home": {}, "blocks": {}}, lambda t: "EUR" if t.endswith(".DE") else "USD", {})
    a, b = DAY("2025-12-30"), DAY("2026-01-01")
    assert DAYS.split(K, "AAA", a, b) == "Share price +100%, number of shares +11.1%"
    assert DAYS.split(K, "SIE.DE", a, b).startswith("Share price \u221210.0%, number of shares +11.1%, ") and DAYS.split(K, "SIE.DE", a, b).endswith("+10.0%")
    assert DAYS.split(K, "NONE", a, b) == ""


def test_the_change_of_a_day_counts_from_the_us_close_before():
    D, size = [DAY(x) for x in ("2026-04-30", "2026-05-04", "2026-05-05", "2026-05-06", "2026-05-08")], 2
    # Seoul is closed on May 5 and open on May 7, a holiday in New York (made up). Each company has a billion shares.
    px = {"US": dict(zip(D, (100, 100, 101, 101, 101))), "KS": {D[0]: 50, D[1]: 60, D[3]: 60, DAY("2026-05-07"): 66, D[4]: 65}}
    H = {"start": str(D[0]), "px": {t: HIST.encode(x, D[0]) for t, x in px.items()}, "fx": {}}
    past = WORTH.Past(H, {t: {"q": {}, "now": [str(D[-1]), 1000], "ev": []} for t in px}, {"home": {}, "blocks": {}}, lambda t: "USD", {})
    got = DAYS.read(past, lambda d: sorted(((t, 1e9 * x[max(k for k in x if k <= d)]) for t, x in px.items()), key=lambda y: -y[1]), D, size)
    assert [got[d].d1["KS"] for d in D] == [None, 20.0, None, 0.0, -1.52] and [got[d].dc["KS"] for d in D] == [None, 20.0, 0.0, 0.0, 8.33]
    assert [round(got[d].chg, 2) for d in D] == [0.0, 6.67, 0.63, 0.0, 3.1]      # with the 20% of May 4 again it would be 6.62 on May 5


def test_stored_sentences_have_a_source():
    names = {r["t"] for r in read("data.json")["rows"]} | {r["t"] for r in read("watch.json")["rows"]}
    for y, notes in DAYS.load(DATA).items():
        assert re.fullmatch(r"20\d\d", y)
        for t, (text, url) in notes.items():
            assert t in names, t
            assert url.startswith("https://") and text.endswith(".") and 40 < len(text) < 260 and "\u2014" not in text, t


def test_a_broken_page_of_a_day_keeps_the_others_online(tmp_path, monkeypatch):
    w = {**stored(days=True), "daily": None}
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    monkeypatch.setattr(DAYS, "read", lambda *a: 1 / 0)
    n, said = PAGES.build(DATA, str(tmp_path), **w)
    assert n == sum(r["k"] == "co" for r in read("data.json")["rows"]) and "pages of days: none, ZeroDivisionError: division by zero" in said
    assert (tmp_path / "nvidia" / "index.html").exists() and 'id="dates">[]</script>' in (tmp_path / "404.html").read_text()
