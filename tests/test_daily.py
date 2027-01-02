"""The daily note, its page and its feed, made from the stored closes and from small worlds of a few companies."""
import datetime as dt, json, os, re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from types import SimpleNamespace

import pytest

from test_pages import DATA, Tags, fake_draw, no_spans, stored   # this import also makes scripts/ known
import cards as CARDS
import daily as DAILY
import days as DAYS
import history as HIST
import notes as NOTES
import pages as PAGES
import refresh
import worth as WORTH

DAY = dt.date.fromisoformat


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """(folder, the notes, report lines) of one build with the stored closes."""
    site, old, w = tmp_path_factory.mktemp("site"), CARDS.draw, stored(days=True)
    CARDS.draw = fake_draw
    try:
        n, said = PAGES.build(DATA, str(site), **w)
    finally:
        CARDS.draw = old
    return site, w["daily"], said


def page(site, address):
    return (site / address / "index.html").read_text(encoding="utf-8")


# A figure in the feed may belong to the whole list, to a group of companies, to a round limit or to a share count.
OPEN = [r"The Top 1?0?0 (gained|lost|had|pulled|fell|rose)\b", r"(The|On the last day the) 100 companies together ", r"That is a (gain|loss) of ", r"Over the week the value of the list ", r"In \w+ the value of the list ", r"The value of the list went ",
        r"Together the \w+ [a-z ]+ on the list ", r"The \w+ [a-z ]+ on the list together ", r"The Top 10 (gained|lost|did not move)", r"[^$%]+ \$\d trillion[^$%]*$", r"[\d.]+ [mb]illion shares of ", r"They are [\d.]+% of all its shares", r"[^$%]+ issued "]


def bare(N, x):
    """What the feed says about a close, without the reason of the day. The reason comes from the news and has a test of its own."""
    return N.plain(" ".join([x.bare_head + "."] + x.bare).replace("{" + str(x.day) + "}", ""))


def figures(text):
    """The sentences with an amount or a percentage that none of OPEN covers."""
    return [s for s in re.split(r"(?<=\.)\s+(?=[A-Z\d])", text) if re.search(r"[$%]", s) and not any(re.match(p, s) for p in OPEN)]


def test_every_close_but_the_first_has_a_note(real):
    site, N, said = real
    assert N.note(0) is None and len(N.days) > 270
    for i in range(1, len(N.days)):
        x, c = N.note(i), N.close(i)
        full, feed = N.plain(x.head + ". " + " ".join(x.text)), N.plain(x.bare_head + ". " + " ".join(x.bare))
        assert 1 <= len(x.text) <= 2 and 10 < len(full.split()) < 140 and 3 < len(x.head.split()) < 16, (x.day, full)
        assert not re.search(r"[{}]|\bNone\b|\bnan\b|\binf\b|  |\.\.|\$0 |\b1 companies", full + feed), (x.day, full, feed)
        assert all(p.endswith(".") and re.match(r"[A-Z\d]", N.plain(p)) for p in x.text + x.bare) and not x.head.endswith("."), (x.day, x.text)
        # The total in the note is the one on the page of the day.
        if abs(c.chg) >= 0.005 and "had its" not in x.head:
            assert NOTES.rate(c.chg) in full, (x.day, c.chg, full)
        assert x.score >= max(f.score for f in N.every[i]) and (x.score > 0 or len(N.every[i]) < 4)
    assert f"daily note: {len(N.days) - 1}, newest {N.days[-1]}: {N.plain(N.note(len(N.days) - 1).bare_head)}" in said


def test_the_feed_gives_away_no_figure_of_a_single_company(real):
    site, N, _ = real
    for i in range(1, len(N.days)):
        assert not figures(bare(N, N.note(i))), (N.days[i], figures(bare(N, N.note(i))))
    assert figures("NVIDIA lost $492 billion in one day. Its shares fell 14.0%. The 100 companies together lost $2 trillion (3.10%).") == ["NVIDIA lost $492 billion in one day.", "Its shares fell 14.0%."]


def test_a_change_of_places_agrees_with_the_values(real):
    _, N, _ = real
    seen = 0
    for i in range(1, len(N.days)):
        for f in N.every[i]:
            m = re.search(r"Its value (rose|fell|did not move) ?([\d.]*)%?, and that of .*? (rose|fell|did not move) ?([\d.]*)%?\. ", N.plain(f.text[2]))
            if m and f.kind in ("one", "ten", "pass"):
                a, b = [float(v or 0) * (-1 if w == "fell" else 1) for w, v in (m.groups()[:2], m.groups()[2:])]
                assert a >= b, (N.days[i], f.text)
                seen += 1
    assert seen > 100


def test_the_rarest_days(real):
    _, N, _ = real
    got = N.rare()
    assert len(got) == NOTES.RARE and [x.day for x in got] == sorted((x.day for x in got), reverse=True)
    kinds = [x.kinds[0] for x in got]
    assert max(map(kinds.count, kinds)) <= NOTES.KIND and len(set(kinds)) > 4
    first = {x.day: N.plain(x.head) for x in got}
    assert "traded for the first time and came in at #6" in first[DAY("2026-06-12")]     # SpaceX


def test_the_feed_is_valid_and_keeps_its_times(real):
    site, N, _ = real
    root = ET.fromstring((site / "feed.xml").read_bytes())
    channel = root.find("channel")
    assert root.tag == "rss" and root.get("version") == "2.0" and channel.find("{http://www.w3.org/2005/Atom}link").get("href") == PAGES.HOME + "feed.xml"
    items = channel.findall("item")
    assert len(items) == DAILY.ITEMS and len({x.findtext("guid") for x in items}) == len(items)
    times = [parsedate_to_datetime(x.findtext("pubDate")) for x in items]
    assert times == sorted(times, reverse=True) and times[0].date() == N.days[-1] and all((t.hour, t.minute) == (16, 31) for t in times)
    for x in items:
        assert x.findtext("link") == x.findtext("guid") and (site / x.findtext("link")[len(PAGES.HOME):] / "index.html").exists()
        text, why = x.findtext("description"), N.news.get(x.findtext("link")[len(PAGES.HOME):-1], [""])[0]
        words = " ".join(re.sub(r"</?p>", " ", re.sub(r"</?a\b[^>]*>", "", text)).split())
        assert text.startswith("<p>") and text.endswith("</p>") and why in words and not figures(words.replace(f"{why} (source) ", "")), text
        for u in re.findall(r'href="([^"]+)"', text):
            assert u.startswith("https://") and (not u.startswith(PAGES.HOME) or (site / u[len(PAGES.HOME):]).exists()), u
    # New York is four hours behind Greenwich in summer and five in winter.
    N2 = SimpleNamespace(days=[DAY("2026-07-01"), DAY("2026-07-02")], note=lambda i: SimpleNamespace(day=DAY("2026-07-02"), bare=["A & B."], bare_head="A < B"), linked=lambda s, h: "A &amp; B.", plain=lambda s: s)
    text = DAILY.feed(N2)
    assert "<pubDate>Thu, 02 Jul 2026 16:31:00 -0400</pubDate>" in text and ET.fromstring(text).find("channel/item/title").text == "A < B"


def test_the_page_shows_the_newest_note_and_the_ones_before(real):
    site, N, _ = real
    text, x = page(site, "daily"), N.note(len(N.days) - 1)
    main = text[text.index("<main>"):text.index("</main>")]
    tags = Tags()
    tags.feed(main + "</main>")
    assert not tags.wrong and not tags.open, (tags.wrong, tags.open)
    assert text.count("<h1") == 1 and N.shown(x.head) in main and "{{" not in text and not re.search(r"\b(None|nan|inf|undefined)\b", re.sub(r"<[^>]+>", " ", main))
    days = re.findall(r'<h3><a href="/(\d{4}-\d\d-\d\d)/">', main)
    assert days == [str(d) for d in N.days[-2:-2 - DAILY.EARLIER:-1]]
    for u in set(re.findall(r'(?:href|src)="/([^"#?]*)"', text)):
        assert (site / u).exists(), u
    assert f'content="{PAGES.HOME}{x.day}/card.png?{x.day}"' in text and (site / str(x.day) / "card.png").exists()
    assert f"<loc>{PAGES.HOME}daily/</loc><lastmod>{x.day}</lastmod>" in (site / "sitemap.xml").read_text()
    assert text.count(f'data-copy="{PAGES.HOME}feed.xml"') == 1 and f'data-copy="/feed subscribe {PAGES.HOME}feed.xml"' in text


def test_the_page_of_a_day_carries_its_note(real):
    site, N, _ = real
    own = {str(d) for d in N.days[1:][-DAYS.SHOWN:]} | {str(x.day) for x in N.rare()}
    for i in (1, 77, len(N.days) - 1):
        x, text = N.note(i), page(site, str(N.days[i]))
        assert f'<p class="news">{N.shown(x.head)}</p>' in text and all(f'<p class="say">{N.linked(p)}</p>' in text for p in x.text)
        assert f'data-url="{PAGES.HOME}{x.day}/"' in text and PAGES.esc(N.plain(x.text[0])) in text
        assert f'<meta property="og:title" content="{PAGES.esc(N.plain(x.head))} ({PAGES.long(x.day)})">' in text
        want = f"{x.day}/card.png?{x.day}" if str(x.day) in own else f"2026/card.png?{N.days[-1]}" if x.day.year == 2026 else "og.png"
        assert f'<meta property="og:image" content="{PAGES.HOME}{want}">' in text
    first = page(site, str(N.days[0]))
    assert "was the largest company in the world</p>" in first and "data-copy=" not in first.replace("button[data-copy]", "")
    drawn = {p.parent.name for p in site.glob("20*-*-*/card.png")}
    assert drawn == own and len(own) < 45


def test_the_description_ends_with_a_whole_sentence(real):
    _, N, _ = real
    for i in range(1, len(N.days)):
        s = DAYS.summary(N, N.note(i))
        assert s.endswith(".") and len(s) < 260 and N.plain(N.note(i).head) in s and "{" not in s, s


def test_the_main_page_names_the_newest_close(real):
    _, N, _ = real
    x, text = N.note(len(N.days) - 1), DAILY.teaser(N)
    assert text.startswith(f'<a class="news" id="h-news" href="{PAGES.HOME}daily/">') and f"{PAGES.short(x.day)} close" in text and N.shown(x.head) in text
    assert DAILY.teaser(None) == ""
    tpl = open(os.path.join(DATA, "template.html"), encoding="utf-8").read()
    assert tpl.count("@@N@@") == 1 and 'href="https://top100marketcap.com/feed.xml"' in tpl


def test_stored_reasons_have_a_source(real):
    _, N, _ = real
    news = NOTES.load(DATA)
    assert list(news) == sorted(news) and len(news) > 20
    for d, (text, url) in news.items():
        assert DAY(d) in N.days[1:], d
        # The feed shows the reason too, so it names no change of a share price.
        assert url.startswith("https://") and text.endswith(".") and 30 < len(text) < 170 and not re.search("[\u2014%{}]|n't", text), d
        x = N.note(N.days.index(DAY(d)))
        assert text in N.plain(x.text[0]) and f'href="{PAGES.esc(url)}"' in N.linked(x.text[0]) and text in N.plain(x.bare[0])


def test_a_large_move_asks_for_its_reason(real):
    _, N, _ = real
    assert not N.asks()
    have = {d: x for d, x in N.news.items() if d < "2026-12-17"}
    some = NOTES.Notes(SimpleNamespace(**{**vars(N.K), "days": N.K.days}), have)
    assert [str(x.day) for x in some.asks()] == ["2026-12-17"]
    some.news = {}
    assert [str(x.day) for x in some.asks()] == ["2026-12-10", "2026-12-17"]


def test_the_days_on_which_new_york_is_closed(real):
    _, N, _ = real
    have, d, out = set(N.days), N.days[0], []
    while d <= N.days[-1]:
        if d.weekday() < 5 and d not in have:
            out.append(d)
        assert (d.weekday() > 4 or d in have) or NOTES.shut(d), d
        assert not (d in have and NOTES.shut(d)), d
        d += dt.timedelta(days=1)
    assert len(out) > 9
    year = lambda y: [f"{d:%m-%d}" for d in (dt.date(y, 1, 1) + dt.timedelta(days=i) for i in range(366)) if d.year == y and d.weekday() < 5 and NOTES.shut(d)]
    assert year(2027) == "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24".split()
    assert year(2022) == "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26".split() and not NOTES.shut(DAY("2021-12-31"))


# Small worlds: each value is a close in dollars, and every company has one billion shares.
def world(monkeypatch, values, days=None, size=3, ten=1, near=3, events=None, ind=None):
    monkeypatch.setattr(NOTES, "SIZE", size); monkeypatch.setattr(NOTES, "TEN", ten); monkeypatch.setattr(NOTES, "NEAR", near); monkeypatch.setattr(NOTES, "LONG", 4)
    n = len(next(iter(values.values())))
    if not days:
        days, d = [], DAY("2026-03-02")
        while len(days) < n:
            days += [d] * (d.weekday() < 5 and not NOTES.shut(d)); d += dt.timedelta(days=1)
    H = {"start": str(days[0]), "px": {t: HIST.encode({d: v for d, v in zip(days, x) if v}, days[0]) for t, x in values.items()}, "fx": {}}
    C = {t: {"q": {}, "now": [str(days[-1]), 1000], "ev": (events or {}).get(t, [])} for t in values}
    past = WORTH.Past(H, C, {"home": {}, "blocks": {}}, lambda t: "USD", {})
    rows = [{"t": t, "n": t.title(), "k": "co", "m": (x[-1] or 0) * 1e9, "pd": str(days[-1]), "ind": (ind or {}).get(t)} for t, x in values.items()]
    return NOTES.work(rows, {t: t.lower() for t in values}, past, (days, refresh.ranking(rows, past, days[-1])), days[-1])


def facts(N, i, kind, bare=False):
    return [N.plain(" / ".join(f.bare if bare else f.text)) for f in N.every[i] if f.kind == kind]


def said(N, x, bare=False):
    return [N.plain(s) for s in ([x.bare_head] + x.bare if bare else [x.head] + x.text)]


def test_first_place_and_a_new_company(monkeypatch):
    N = world(monkeypatch, dict(AAA=[50, 50, 50, 50, 50, 50], BBB=[40, 40, 40, 40, 40, 60], CCC=[10] * 6, DDD=[9] * 6, NEW=[None, None, None, 30, 30, 30]))
    assert facts(N, 5, "one") == ["Bbb passed Aaa and is the largest company in the world / Bbb passed Aaa and is the largest company in the world. / "
                                  "Its value rose 50.0%, and that of Aaa did not move. Aaa had held first place for at least a week."]
    x = N.note(3)
    assert said(N, x) == ["New traded for the first time and came in at #3", "It was worth $30 billion at the close. The 100 companies together did not move, and 0 of them rose.", "Ccc dropped out of the Top 100."]
    assert said(N, x, bare=True) == ["New traded for the first time and came in at #3", "The 100 companies together did not move, and 0 of them rose.", "Ccc dropped out of the Top 100."]


def test_trillion_lines(monkeypatch):
    N = world(monkeypatch, dict(AAA=[990, 1010, 990, 980, 970, 960, 950, 940, 930, 920, 1020], BBB=[500] * 11, CCC=[400] * 11))
    assert facts(N, 1, "tier") == ["Aaa climbed above $1 trillion / Aaa closed above $1 trillion for the first time. / Its value rose 2.02%."]
    assert facts(N, 2, "tier") == ["Aaa fell below $1 trillion / Aaa fell below $1 trillion again. / Its value fell 1.98%. It had been above that line since Mar 3."]
    assert facts(N, 10, "tier") == ["Aaa climbed above $1 trillion / Aaa closed above $1 trillion for the first time since Mar 3. / Its value rose 10.9%. It had been below that line since Mar 4."]
    assert not facts(N, 5, "tier")
    assert facts(N, 10, "tier", bare=True) == ["Aaa climbed above $1 trillion / Aaa closed above $1 trillion for the first time since Mar 3. / It had been below that line since Mar 4."]


def test_companies_that_come_and_go(monkeypatch):
    N = world(monkeypatch, dict(AAA=[90] * 8, BBB=[80] * 8, CCC=[50, 50, 50, 50, 50, 50, 39.9, 50], DDD=[40] * 8), size=3, near=2)
    assert facts(N, 6, "swap") == ["Ddd took the place of Ccc in the Top 100 / Ddd took the place of Ccc in the Top 100. / It had been outside for at least a week."]
    assert said(N, N.note(6))[-1] == "Ddd took the place of Ccc in the Top 100. Ccc missed it by 0.25%." and said(N, N.note(6), bare=True)[-1] == "Ddd took the place of Ccc in the Top 100. Ccc missed it narrowly."
    assert facts(N, 7, "swap") == ["Ccc took the place of Ddd in the Top 100 / Ccc is back in the Top 100 in the place of Ddd. / It had been outside since Mar 10."]
    # Two companies that change places again and again stay out of the headline.
    N = world(monkeypatch, dict(AAA=[90] * 12, BBB=[80, 82] * 6, CCC=[81] * 12, DDD=[40] * 12), size=4)
    assert all(f.part < 0.9 for i in range(3, 12) for f in N.every[i] if f.kind == "pass")


def test_lockups_runs_and_industries(monkeypatch):
    names = ["A", "B", "C", "D", "E", "F"]
    walk = [100, 101, 102, 103, 104, 105, 106, 90]
    N = world(monkeypatch, {t: [v + i for v in walk] for i, t in enumerate(names)}, size=6, events={"A": [
        {"k": "unlock", "d": "2026-03-05", "n": 50}, {"k": "issue", "d": "2026-03-07", "n": 20}, {"k": "unlock", "d": "2026-03-10", "n": 50, "e": 1}, {"k": "unlock", "d": "2026-03-06", "n": 1}]}, ind=dict.fromkeys(names, "Banks"))
    assert facts(N, 3, "free") == ["50 million shares of A left their lockup / 50 million shares of A left their lockup, 5.0% of all its shares. / They are 5.0% of all its shares."]
    assert facts(N, 5, "free") == ["A issued 20 million new shares / A issued 20 million new shares, 2.0% of all its shares. / They are 2.0% of all its shares."]   # a Saturday belongs to the close after it
    assert not facts(N, 4, "free") and not facts(N, 6, "free")        # too small, and an estimated day
    assert facts(N, 6, "run") == ["The Top 100 rose at six closes in a row / The list has now risen at six closes in a row. / "] and not facts(N, 7, "run")
    assert facts(N, 7, "crowd") == ["The banks had their worst day in at least a week / The six banks on the list together lost 14.7%, their worst day in at least a week. / Together the six banks on the list lost 14.7%."]


def test_the_end_of_a_week_a_month_and_a_year(monkeypatch):
    days = [DAY(x) for x in ("2026-11-30", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-31", "2027-01-04", "2027-01-08", "2027-01-29")]
    N = world(monkeypatch, dict(AAA=[50, 50, 51, 52, 60, 60, 61, 90], BBB=[40] * 8, CCC=[10] * 8), days=days)
    assert facts(N, 2, "span") == [" / Over the week the value of the list rose 1.00%. / "]            # Dec 25 is a holiday, so the week is over
    assert facts(N, 1, "span") == facts(N, 3, "span") == facts(N, 5, "span") == []
    assert "In December the value of the list rose 10.0%" in facts(N, 4, "span")[0]                   # no close before 2026 is stored
    assert "In January the value of the list rose 27.3%, from $110.00 billion to $140.00 billion." in facts(N, 7, "span")[0]
    days = [DAY(x) for x in ("2025-12-31", "2026-06-01", "2026-12-30", "2026-12-31")]
    N = world(monkeypatch, dict(AAA=[50, 50, 55, 60], BBB=[40, 40, 40, 39], CCC=[10, 10, 20, 20], DDD=[20, 20, 5, 5]), days=days)
    x = N.note(3)
    assert N.plain(x.head) == "The Top 100 gained 8.18% in 2026" and x.kinds[0] == "span"
    assert N.plain(x.text[0]) == "The value of the list went from $110.00 billion to $119.00 billion. Since the start of the year, one company came in and as many dropped out."
    assert N.plain(x.text[1]).startswith("On the last day the 100 companies together gained")


def test_words_for_numbers():
    assert [NOTES.age(n) for n in (9, 14, 60, 61, 364, 365, 366, 800)] == ["at least a week", "at least two weeks", "at least eight weeks", "at least two months", "at least eleven months", "at least eleven months", "more than a year", "more than two years"]
    assert NOTES.dollars(9.995e11) == "$1.00 trillion" and NOTES.dollars(5.9e10) == "$59 billion" and NOTES.dollars(-4.25e9) == "$4.3 billion"
    assert NOTES.shares(1300) == "1.30 billion" and NOTES.shares(15.0) == "15 million" and NOTES.shares(7.25) == "7.3 million"
    assert NOTES.went(-3.2) == "fell 3.20%" and NOTES.went(0.001) == "did not move" and NOTES.went(12.34, "gained", "lost") == "gained 12.3%"


def test_the_picture_of_a_day_fits():
    pen = CARDS.Pen(os.path.join(DATA, "fonts"))
    for head in ("The Top 100 lost $1.42 trillion", "Anthropic passed Saudi Aramco, Meta Platforms and Broadcom for #7", "International Holding Company took the place of Foxconn Industrial Internet in the Top 100"):
        for logos in ([], ["A"], ["<svg></svg>", "B", "data:image/webp;base64,AA", "C", "D"]):
            svg = CARDS.news(pen, "Thursday, Dec 31, 2026", head, logos, "$61.790 trillion", -0.89, [0.5, None, -2.5, -0.89], "<svg></svg>")
            lines = re.findall(r'<text x="60.0" y="([\d.]+)"[^>]*font-size="([\d.]+)" fill="#ffffff">(.*?)</text>', no_spans(svg))
            assert " ".join(x for *_, x in lines) == head and all(pen.width(x, float(z)) <= CARDS.W - 2 * CARDS.EDGE for _, z, x in lines), (head, lines)
            assert max(float(y) for y, *_ in lines) < 450 and svg.count('rx="13"') == min(4, len(logos)) and svg.count("<circle") > 4


def test_a_run_without_notes_still_has_its_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(CARDS, "draw", fake_draw)
    w = {**stored(days=True), "daily": None}
    n, said = PAGES.build(DATA, str(tmp_path), **w)
    assert any(x.startswith("pages of days: 27") for x in said) and not (tmp_path / "daily").exists() and not any(x.startswith("daily note") for x in said)
    assert not any('"/daily/"' in (tmp_path / a / "index.html").read_text(encoding="utf-8") for a in ("nvidia", "2026", "2026-12-22", "method", "unlocks"))
    monkeypatch.setattr(DAILY, "build", lambda *a: 1 / 0)
    n, said = PAGES.build(DATA, str(tmp_path), **stored(days=True))
    assert "daily note: none, ZeroDivisionError: division by zero" in said and any(x.startswith("pages of days: 27") for x in said)
