"""Why a value changed: price, count and exchange rate.  Run: python -m pytest tests"""
import datetime as dt, json, os, re, sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import history as HIST
import pages as PAGES
import reasons as WHY
import refresh
import sources as S
import worth as WORTH
from test_pages import DATA, fake_draw, stored
from test_refresh import flat, go, world

A, B = dt.date(2025, 12, 31), dt.date(2026, 12, 30)   # the days that the small examples compare
START = dt.date(2025, 10, 31)


def small(px, fx, C, blocks=None):
    """A Past with closes and rates on the two days: {"SAP": (200, 180)}."""
    code = lambda pair: HIST.encode({A: pair[0], B: pair[1]}, START)
    H = {"start": START.isoformat(), "px": {k: code(v) for k, v in px.items()}, "fx": {k: code(v) for k, v in fx.items()}}
    C = {t: {"q": {A.isoformat(): n0}, "now": [B.isoformat(), n1], **more} for t, (n0, n1, more) in C.items()}
    return WORTH.Past(H, C, {"blocks": blocks or {}}, refresh.cur_of, S.PEGGED)


def test_the_parts_add_up_and_name_the_right_cause():
    # 1,000 million shares: the price goes from $100 to $150, and a tenth of the shares is bought back.
    s = WHY.split(small({"X": (100, 150)}, {}, {"X": (1000, 900, {})}), "X", A, B, {})
    assert s["p"] == [50, -10, 0, 35] and s["v"][0] == 10000 and sum(s["v"]) == 13500
    assert s["v"][1] > 0 > s["v"][2] and s["v"][3] == 0
    # A price that doubles and a count that halves cancel each other.
    s = WHY.split(small({"X": (100, 200)}, {}, {"X": (1000, 500, {})}), "X", A, B, {})
    assert s["v"][1] == -s["v"][2] and s["p"] == [100, -50, 0, 0]
    # Nothing moves.
    assert WHY.split(small({"X": (100, 100)}, {}, {"X": (1000, 1000, {})}), "X", A, B, {}) == {"v": [10000, 0, 0, 0], "p": [0, 0, 0, 0]}


def test_a_us_listing_of_a_company_from_abroad_shows_the_exchange_rate():
    # The share stays at 200 euros while the euro falls from $1.20 to $1.08, so the price in New York falls from $240 to $216.
    past = small({"SAP": (240, 216), "SIE.DE": (200, 200)}, {"EUR": (1.2, 1.08)}, {"SAP": (1000, 1000, {}), "SIE.DE": (1000, 1000, {})})
    want = {"v": [24000, 0, 0, -2400], "p": [0, 0, -10, -10]}
    assert WHY.split(past, "SAP", A, B, {"SAP": "EUR"}) == WHY.split(past, "SIE.DE", A, B, {}) == want
    assert WHY.split(past, "SAP", A, B, {"SAP": "USD"})["v"] == [24000, -2400, 0, 0]


def test_each_listing_counts_at_its_own_price():
    blocks = {"0001.HK": [["600001.SS", 400, 1, "Shanghai (A shares)"], ["0001.HK", None, 1, "Hong Kong (H shares)"]]}
    past = small({"0001.HK": (10, 12), "600001.SS": (7, 7)}, {"HKD": (0.128, 0.128), "CNY": (0.14, 0.15)}, {"0001.HK": (1000, 1000, {})}, blocks)
    s = WHY.split(past, "0001.HK", A, B, {})
    v0, v1 = 600 * 1.28 + 400 * 0.98, 600 * 1.536 + 400 * 1.05   # millions of dollars
    assert s["v"][0] == round(v0 / 10) and sum(s["v"]) == round(v1 / 10)
    assert s["v"][1] == round(600 * 0.256 / 10) and s["v"][2] == 0 and s["v"][3] == round(400 * 0.07 / 10)   # only Hong Kong moved its price, only the yuan moved


def test_a_newer_close_of_the_second_listing_counts():
    """Hong Kong had a holiday, Shanghai traded. The value on the page has the newer close in it."""
    blocks = {"0001.HK": [["600001.SS", 400, 1, "Shanghai (A shares)"], ["0001.HK", None, 1, "Hong Kong (H shares)"]]}
    past = small({"0001.HK": (10, 12), "600001.SS": (7, 7)}, {"HKD": (0.128, 0.128), "CNY": (0.14, 0.14)}, {"0001.HK": (1000, 1000, {})}, blocks)
    px = HIST.decode(past.H["px"]["600001.SS"], START)
    past.H["px"]["600001.SS"] = HIST.encode({**px, B + dt.timedelta(days=1): 7.7}, START)
    worth = (600 * 1.536 + 400 * 1.078) * 1e6
    s = WHY.split(past, "0001.HK", A, B, {}, worth)
    assert sum(s["v"]) == round(worth / 1e7) and s["v"][1] == round((600 * 0.256 + 400 * 0.098) / 10) and s["v"][3] == 0


def test_a_count_read_after_midnight_belongs_to_the_close_before_it():
    past = small({"X": (100, 150)}, {}, {"X": (1000, 900, {})})
    past.C["X"]["now"][0] = (B + dt.timedelta(days=1)).isoformat()
    assert WHY.split(past, "X", A, B, {}, 135e9) == {"v": [10000, 4729, -1229, 0], "p": [50, -10, 0, 35]}


def test_no_parts_without_a_price_or_away_from_the_value_on_the_page():
    past = small({"X": (100, 150), "Y.DE": (100, 150)}, {}, {"X": (1000, 1000, {}), "Y.DE": (1000, 1000, {})})
    assert WHY.split(past, "Y.DE", A, B, {}) is None   # no exchange rate
    assert WHY.split(past, "X", A, B, {}, 150.1e9)["v"] == [10000, 5010, 0, 0]
    assert WHY.split(past, "X", A, B, {}, 155e9) is None
    log = []
    assert WHY.work([{"t": "X", "k": "co", "pd": B.isoformat(), "m": 155e9}], past, {}, B, log) == {} and "no reasons for the change of X" in log[0]
    # A close of zero costs one company its reasons. The others keep theirs.
    past, log = small({"X": (100, 0), "Z": (100, 110)}, {}, {"X": (1000, 1000, {}), "Z": (1000, 1000, {})}), []
    assert list(WHY.work([{"t": t, "k": "co", "pd": B.isoformat(), "m": m} for t, m in (("X", 1e11), ("Z", 1.1e11))], past, {}, B, log)) == ["Z"]
    assert log == ["no reasons for the change of X: its parts do not give the value on the page, or a price is missing"]


def test_periods():
    day = dt.date
    assert WHY.starts(START, day(2026, 12, 30), day(2026, 12, 30)) == [("d7", day(2026, 12, 23)), ("d30", day(2026, 11, 30)), ("ytd", A), ("y1", day(2025, 12, 30))]
    # Listed in June: its whole life takes the place of the longer ones. Listed yesterday: only that is left.
    assert WHY.starts(day(2026, 6, 12), day(2026, 12, 30), day(2026, 12, 30)) == [("d7", day(2026, 12, 23)), ("d30", day(2026, 11, 30)), ("new", day(2026, 6, 12))]
    assert WHY.starts(day(2026, 12, 29), day(2026, 12, 30), day(2026, 12, 30)) == [("new", day(2026, 12, 29))]
    assert WHY.starts(day(2026, 12, 30), day(2026, 12, 30), day(2026, 12, 30)) == []
    # At the last close of a year the 12 months would repeat the year. 2032 has 366 days, and January 1 takes the close of the day before.
    for end in (day(2026, 12, 31), day(2032, 12, 31), day(2032, 12, 30)):
        assert [k for k, _ in WHY.starts(START, end, end)] == ["d7", "d30", "ytd"]
    # A market that was closed since Dec 31 has no 2027 yet. A company listed last year keeps its whole life next to the new year.
    assert [k for k, _ in WHY.starts(START, day(2026, 12, 31), day(2027, 1, 4))] == ["d7", "d30", "y1"]
    assert [k for k, _ in WHY.starts(day(2026, 6, 12), day(2027, 1, 8), day(2027, 1, 8))] == ["d7", "d30", "ytd", "new"]


@pytest.fixture(scope="module")
def real():
    w = stored()
    return w, w["why"]


def test_every_company_with_closes_has_its_parts(real):
    w, W = real
    for r in w["rows"]:
        if r["k"] != "co" or not w["past"].H["px"].get(r["t"]):
            assert r["t"] not in W
            continue
        one = W[r["t"]]
        assert {"ytd", "y1", "new"} & set(one), r["t"]
        for k in one["from"]:
            (start, *parts), (p, n, x, whole) = one[k]["v"], one[k]["p"]
            assert start + sum(parts) == WHY.step(r["m"]), (r["t"], k)
            assert abs((1 + p / 100) * (1 + n / 100) * (1 + x / 100) - 1 - whole / 100) < 3e-4, (r["t"], k)
            assert abs(r["m"] / (start * WHY.UNIT) - 1 - whole / 100) < 3e-4, (r["t"], k)
            for part, own in zip(parts, (p, n, x)):   # a part has the sign of its cause, and no cause means no part
                assert part * own > 0 or abs(own) < 0.02, (r["t"], k, one[k])
        if "ytd" in one:   # the start is the bar of last year
            assert one["ytd"]["v"][0] == WHY.step(dict(map(tuple, r["h"]))[w["snap"].year - 1]), r["t"]


def test_the_price_part_is_the_change_on_the_page(real):
    """For a company with one listing in its home currency, the price moves by the percentage at the top of its page."""
    w, W = real
    for r in w["rows"]:
        one = W.get(r["t"])
        if one and not r.get("ls") and w["past"].F["home"].get(r["t"], "USD") == "USD":
            for k in ("d7", "d30", "ytd"):
                if k in one and r.get(k) is not None:
                    assert abs(one[k]["p"][0] - r[k]) <= 0.011, (r["t"], k)


def test_known_cases(real):
    w, W = real
    assert W["TM"]["cur"] == ["JPY"] and -11 < W["TM"]["y1" if "y1" in W["TM"] else "ytd"]["p"][1] < 0   # the tender offer of April 2026
    assert W["2222.SR"]["cur"] == [] and all(W["2222.SR"][k]["v"][3] == 0 for k in W["2222.SR"]["from"])   # the riyal has a fixed rate
    assert W["1398.HK"]["cur"] == ["CNY", "HKD"] and W["TSM"]["cur"] == ["TWD"]
    assert W["SHOP"]["cur"] == W["LIN"]["cur"] == W["AAPL"]["cur"] == []


def test_every_us_listing_from_abroad_has_a_home_currency():
    rows = [r for f in ("data.json", "watch.json") for r in json.load(open(os.path.join(DATA, f), encoding="utf-8"))["rows"]]
    home, fx = WORTH.load(os.path.join(DATA, "facts.json"))["home"], json.load(open(os.path.join(DATA, "history.json")))["fx"]
    away = {r["t"] for r in rows if r["k"] == "co" and refresh.cur_of(r["t"]) == "USD" and r["c"] != "USA"}
    assert away == set(home), "a company from abroad with a US listing needs the currency of its home exchange in data/facts.json"
    assert all(c == "USD" or (c in WHY.NAMES and c in fx) for c in home.values())
    assert {refresh.cur_of(r["t"]) for r in rows} - {"USD"} <= set(WHY.NAMES)


def amount(text):
    """The dollars in "+$40.33 B"."""
    m = re.fullmatch(r"([+\u2212]?)\$([\d.]+) ([TBM])", text)
    return (-1 if m[1] == "\u2212" else 1) * float(m[2]) * {"T": 1e12, "B": 1e9, "M": 1e6}[m[3]]


def test_the_section_on_the_page(real, tmp_path, monkeypatch):
    w, W = real
    monkeypatch.setattr(PAGES.CARDS, "draw", fake_draw)
    PAGES.build(DATA, str(tmp_path), **w)
    for r in w["rows"]:
        if r["k"] != "co":
            continue
        text = (tmp_path / r["page"] / "index.html").read_text(encoding="utf-8")
        if r["t"] not in W:
            assert 'id="why"' not in text
            continue
        sec = re.search(r'<section id="why".*?</section>', text, re.S)[0]
        keys = re.findall(r'id="w-(\w+)"', sec)
        assert keys == list(W[r["t"]]["from"]) == re.findall(r'for="w-(\w+)"', sec) == re.findall(r'<div class="w-(\w+)">', sec), r["t"]
        assert sec.count(" checked") == 1
        for k, table in zip(keys, re.findall(r'<table class="bridge">.*?</table>', sec)):
            said = [re.sub("<.*?>", "", x) for x in re.findall(r"</span></td><td[^>]*>(.*?)</td>", table)]
            assert len(said) == (5 if W[r["t"]]["cur"] else 4), r["t"]
            got = [0 if x == "No change" else amount(x) for x in said]
            off = 3e9 if max(map(abs, got)) >= 1e12 else 1e6   # trillions have three decimals
            assert abs(sum(got[:-1]) - got[-1]) < off, (r["t"], k, said)
            assert said[-1] == PAGES.cap(r["m"]) and all(-0.01 <= float(x) <= 100.01 for x in re.findall(r"left:(-?[\d.]+)%", table)), (r["t"], k)


def test_a_live_run_takes_the_prices_of_that_moment(tmp_path):
    monday, noon = dt.date(2026, 12, 21), dt.datetime(2026, 12, 22, 17, tzinfo=dt.timezone.utc)
    px = {"AAPL": flat(100, 110, end=monday)}
    d = world(tmp_path, {"AAPL": 1000}, px)
    go(d, px, now=dt.datetime(2026, 12, 21, 23, tzinfo=dt.timezone.utc))
    kept = open(d / "history.json").read()
    go(d, {"AAPL": px["AAPL"] + [(dt.date(2026, 12, 22), 121)]}, now=noon, flags=("--intraday",))
    assert open(d / "history.json").read() == kept
    page = re.search(r"^const HX = (.*);$", open(d / "site" / "index.html").read(), re.M)[1]
    why = json.loads(page)["why"]
    assert why == {"cur": {}, "co": {"AAPL": {"c": [], **{k: [10000, 2100, 0, 0, 21, 0, 0, 21] for k in ("d7", "d30", "ytd", "y1")}}}}
