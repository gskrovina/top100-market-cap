"""Offline tests for the refresh: fake sources, no network.  Run: python -m pytest tests"""
import datetime as dt, importlib, json, os, random, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import sources as S

# Tuesday Dec 22 2026, 23:00 UTC: every market has closed that day
NOW = dt.datetime(2026, 12, 22, 23, 0, tzinfo=dt.timezone.utc)


def walk(sym, end, n=420, seed=None):
    rnd = random.Random(seed or sym)
    v, out, d = 100.0, [], end - dt.timedelta(days=n)
    while d <= end:
        if d.weekday() < 5 or sym.endswith("-USD"):
            v *= 1 + rnd.uniform(-0.02, 0.02)
            out.append((d, round(v, 4)))
        d += dt.timedelta(days=1)
    return out


def src(end, skip=(), jump=None):
    def fn(sym):
        if any(sym.endswith(x) or sym == x for x in skip):
            return []
        ser = walk(sym, end)
        if jump and sym == jump:
            ser[-1] = (ser[-1][0], ser[-1][1] * 3)
        return ser
    return fn


def run(tmp, sources, now=NOW, data=None):
    d = tmp / "d"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir()
    shutil.copy(os.path.join(ROOT, "data", "template.html"), d)
    D = json.load(open(data or os.path.join(ROOT, "data", "data.json")))
    if not data:  # fake prices start fresh: no stored close to chain from
        for r in D["rows"]:
            r.pop("pl", None); r.pop("src", None); r.pop("fxl", None)
            if r.get("pd", "") > "2026-12-18":
                r["pd"] = "2026-12-18"
    json.dump(D, open(d / "data.json", "w"))
    sys.argv = ["refresh.py", str(d)]
    S._misses.clear()
    import refresh
    importlib.reload(refresh)
    refresh.main(sources=sources, now=now)
    return d, json.load(open(d / "site" / "coverage.json")), open(d / "site" / "report.txt").read()


def test_all_sources_up(tmp_path):
    d, cov, rep = run(tmp_path, [("yahoo", src(dt.date(2026, 12, 22)))])
    assert cov["close"] == "2026-12-22"
    assert cov["pct"] >= 99, rep
    html = open(d / "site" / "index.html").read()
    assert "{{" not in html and "@@D@@" not in html


def test_yahoo_down_falls_back(tmp_path):
    down = lambda s: []
    d, cov, rep = run(tmp_path, [("yahoo", down), ("yahoo2", down), ("nasdaq", src(dt.date(2026, 12, 22)))])
    assert cov["sources"].get("nasdaq", 0) > 90, rep
    assert "yahoo down" in rep or cov["pct"] >= 99


def test_partial_source_filled_by_next(tmp_path):
    srcs = [("yahoo", src(dt.date(2026, 12, 22), skip=(".PA", ".DE", "IHC.AE"))),
            ("nasdaq", src(dt.date(2026, 12, 22)))]
    d, cov, rep = run(tmp_path, srcs)
    assert cov["pct"] == 100, rep
    assert cov["sources"]["nasdaq"] >= 4


def test_open_session_bar_is_ignored(tmp_path):
    # 15:00 UTC Dec 22 = 10:00 New York, Europe has not closed either
    now = dt.datetime(2026, 12, 22, 15, 0, tzinfo=dt.timezone.utc)
    d, cov, rep = run(tmp_path, [("yahoo", src(dt.date(2026, 12, 22)))], now=now)
    rows = {r["t"]: r for r in json.load(open(d / "data.json"))["rows"]}
    assert rows["AAPL"]["pd"] == "2026-12-21"
    assert rows["OR.PA"]["pd"] == "2026-12-21"
    assert rows["005930.KS"]["pd"] == "2026-12-22"  # Seoul closed hours ago
    assert cov["close"] == "2026-12-21"


def test_unconfirmed_big_move_rejected(tmp_path):
    d, cov, rep = run(tmp_path, [("yahoo", src(dt.date(2026, 12, 22), jump="AAPL"))])
    assert "rejected AAPL" in rep


def test_confirmed_big_move_accepted(tmp_path):
    srcs = [("yahoo", src(dt.date(2026, 12, 22), jump="AAPL")), ("nasdaq", src(dt.date(2026, 12, 22), jump="AAPL"))]
    d, cov, rep = run(tmp_path, srcs)
    assert "confirmed AAPL" in rep


def test_breaker_stops_retrying_dead_source(tmp_path):
    calls = []
    def dead(sym):
        calls.append(sym); return []
    run(tmp_path, [("yahoo", dead), ("nasdaq", src(dt.date(2026, 12, 22)))])
    assert len(calls) <= S.BREAKER + 1


def test_rerun_same_day_is_stable(tmp_path):
    srcs = [("yahoo", src(dt.date(2026, 12, 22)))]
    d, cov, rep = run(tmp_path, srcs)
    first = json.load(open(d / "data.json"))
    keep = tmp_path / "first.json"
    json.dump(first, open(keep, "w"))
    d2, cov2, rep2 = run(tmp_path, srcs, data=str(keep))
    second = json.load(open(d2 / "data.json"))
    a = {r["t"]: r["m"] for r in first["rows"]}
    b = {r["t"]: r["m"] for r in second["rows"]}
    assert all(abs(a[t] - b[t]) <= 1 for t in a)


def test_nasdaq_symbols():
    assert S.nasdaq_symbol("AAPL") == "AAPL"
    assert S.nasdaq_symbol("BRK-B") == "BRK.B"
    assert S.nasdaq_symbol("SIE.DE") is None
    assert S.nasdaq_symbol("GC=F") is None
    assert S.nasdaq_symbol("BTC-USD") is None


def test_yahoo_meta_adds_missing_latest_session(monkeypatch):
    import json as _j
    tz_ts = lambda y, m, d: int(dt.datetime(y, m, d, 14, 30, tzinfo=dt.timezone.utc).timestamp())
    body = {"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/New_York",
            "regularMarketTime": int(dt.datetime(2026, 12, 17, 21, 0, tzinfo=dt.timezone.utc).timestamp()),
            "regularMarketPrice": 110.0},
            "timestamp": [tz_ts(2026, 12, 15), tz_ts(2026, 12, 16)],
            "indicators": {"quote": [{"close": [100.0, 105.0]}]}}]}}
    monkeypatch.setattr(S, "_get", lambda url, **k: _j.dumps(body))
    ser = S.yahoo_chart("AAPL")
    assert ser[-1] == (dt.date(2026, 12, 17), 110.0)



def test_intraday_uses_live_bar_and_keeps_saved_closes(tmp_path):
    now = dt.datetime(2026, 12, 22, 17, 0, tzinfo=dt.timezone.utc)  # noon in New York
    d = tmp_path / "d"
    d.mkdir()
    shutil.copy(os.path.join(ROOT, "data", "template.html"), d)
    D = json.load(open(os.path.join(ROOT, "data", "data.json")))
    for r in D["rows"]:
        r.pop("pl", None); r.pop("src", None); r.pop("fxl", None)
        r["pd"] = min(r.get("pd") or "2026-12-18", "2026-12-18")
    json.dump(D, open(d / "data.json", "w"))
    before = open(d / "data.json").read()
    argv = sys.argv
    try:
        sys.argv = ["refresh.py", str(d), "--intraday"]
        S._misses.clear()
        import refresh
        importlib.reload(refresh)
        refresh.main(sources=[("yahoo", src(dt.date(2026, 12, 22)))], now=now)
    finally:
        sys.argv = argv
        S.LIVE = False
    assert open(d / "data.json").read() == before
    cov = json.load(open(d / "site" / "coverage.json"))
    assert cov["mode"] == "intraday" and cov["close"] == "2026-12-22"
    assert "12:00 PM ET" in open(d / "site" / "index.html").read()



def test_held_newer_than_source_still_counts(tmp_path):
    # first run moves everyone to Dec 22; a second run whose source lags a day must not abort
    d, cov, rep = run(tmp_path, [("yahoo", src(dt.date(2026, 12, 22)))])
    keep = tmp_path / "first.json"
    shutil.copy(d / "data.json", keep)
    d2, cov2, rep2 = run(tmp_path, [("yahoo", src(dt.date(2026, 12, 21)))], data=str(keep))
    assert cov2["pct"] >= 99 and "source older than held" in rep2
    # the lagging source still fills the history
    import history
    aapl = history.decode(json.load(open(d2 / "history.json"))["px"]["AAPL"])
    assert dt.date(2026, 12, 21) in aapl and dt.date(2026, 12, 22) in aapl


def test_clock_plan():
    import clock
    ny = clock.ET
    start = dt.datetime(2026, 12, 22, 9, 0, tzinfo=ny)  # Tuesday
    plan = clock.upcoming(start, start + dt.timedelta(minutes=340))
    modes = [m for _, m in plan]
    assert modes.count("intraday") == 20 and plan[0][0].strftime("%H:%M") == "09:45"
    late = dt.datetime(2026, 12, 22, 13, 0, tzinfo=ny)
    plan = clock.upcoming(late, late + dt.timedelta(minutes=340))
    assert ("close" in [m for _, m in plan]) and plan[-1][0].strftime("%H:%M") == "16:31"
    sat = dt.datetime(2026, 12, 26, 12, 0, tzinfo=ny)
    assert [m for _, m in clock.upcoming(sat, sat + dt.timedelta(minutes=340))] == ["close"]



def test_clock_catch_up_and_chain():
    import clock
    ny = clock.ET
    late = dt.datetime(2026, 12, 21, 18, 0, tzinfo=ny)
    before_close = dt.datetime(2026, 12, 21, 21, 25, tzinfo=dt.timezone.utc)  # 4:25 PM ET
    after_close = dt.datetime(2026, 12, 21, 21, 40, tzinfo=dt.timezone.utc)  # 4:40 PM ET
    assert clock.missed_close(late, before_close)
    assert clock.missed_close(late, None)
    assert not clock.missed_close(late, after_close)
    assert not clock.missed_close(dt.datetime(2026, 12, 21, 15, 0, tzinfo=ny), None)
    # A morning kick ends at 2:40 PM with the 2:45 PM run still due: chain on.
    assert clock.chain_needed(dt.datetime(2026, 12, 21, 14, 40, tzinfo=ny))
    # The chain never stops: an evening kick still starts the next one for the morning.
    assert clock.chain_needed(dt.datetime(2026, 12, 21, 17, 0, tzinfo=ny))
    assert clock.chain_needed(dt.datetime(2026, 12, 26, 23, 0, tzinfo=ny))  # Saturday night
    # A kick that starts 5 minutes after a slot (handoff between kicks) still runs it,
    # but a close from earlier is never repeated this way.
    handoff = dt.datetime(2026, 12, 22, 11, 5, tzinfo=ny)
    plan = clock.upcoming(handoff, handoff + dt.timedelta(minutes=30))
    assert [t.strftime("%H:%M") for t, _ in plan] == ["11:00", "11:15", "11:30"]
    after = dt.datetime(2026, 12, 22, 16, 35, tzinfo=ny)
    assert clock.upcoming(after, after + dt.timedelta(hours=1)) == []


def test_clock_kick_uses_its_whole_budget(monkeypatch):
    # Dec 23 to 25 2026: a kick with nothing left to run ended at once and started the
    # next one, about 2,500 times a day.
    import clock, types
    ny = clock.ET
    def kick(start):
        at, fired = [start.astimezone(dt.timezone.utc)], []
        class Now(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return at[0].astimezone(tz)
        def sleep(s):
            at[0] += dt.timedelta(seconds=s)
        with monkeypatch.context() as m:
            m.setattr(clock, "dt", types.SimpleNamespace(datetime=Now, timedelta=dt.timedelta, time=dt.time, timezone=dt.timezone))
            m.setattr(clock, "time", types.SimpleNamespace(sleep=sleep))
            m.setattr(clock, "last_close_at", lambda: start)
            m.setattr(clock, "fire", lambda mode, dry, workflow="refresh.yml": fired.append((at[0].astimezone(ny).strftime("%H:%M"), mode, workflow)))
            m.setattr(sys, "argv", ["clock.py", "340"])
            clock.main()
        return fired
    # Friday 5:20 PM, nothing due before Saturday's close: one new kick, 340 minutes later.
    assert kick(dt.datetime(2026, 12, 25, 17, 20, tzinfo=ny)) == [("23:00", None, "clock.yml")]
    # Tuesday 11:20 AM: the day's runs on time, one close, then the next kick.
    day = kick(dt.datetime(2026, 12, 22, 11, 20, tzinfo=ny))
    assert day[0][:2] == ("11:15", "intraday") or day[0][:2] == ("11:20", "intraday")
    assert [f for f in day if f[1] == "close"] == [("16:31", "close", "refresh.yml")]
    assert day[-1] == ("17:00", None, "clock.yml")


def test_history_backfills_and_reaches_the_page(tmp_path):
    d, cov, rep = run(tmp_path, [("yahoo", src(dt.date(2026, 12, 22)))])
    import history
    H = json.load(open(d / "history.json"))
    aapl = history.decode(H["px"]["AAPL"])
    want = dict(walk("AAPL", dt.date(2026, 12, 22)))
    assert min(aapl) == history.START and max(aapl) == dt.date(2026, 12, 22)
    assert abs(aapl[dt.date(2026, 3, 2)] - want[dt.date(2026, 3, 2)]) < 0.01
    assert "KRW" in H["fx"]
    html = open(d / "site" / "index.html").read()
    assert "@@H@@" not in html and H["px"]["AAPL"] in html


def test_history_keeps_stored_closes_and_follows_splits():
    import history as h
    day = lambda n: dt.date(2026, 11, 2) + dt.timedelta(days=n)
    old = {day(i): 100.0 + i for i in range(20)}
    # Another source is off by a hair: old closes stay, a new day is added.
    m = h.merge(old, [(day(i), (100.0 + i) * 1.001) for i in range(21)])
    assert m[day(3)] == 103.0 and abs(m[day(20)] - 120.12) < 1e-9
    # A 4-for-1 split restates the source; days it no longer covers are scaled too.
    m = h.merge(old, [(day(i), (100.0 + i) / 4) for i in range(5, 21)])
    assert abs(m[day(0)] - 25) < 1e-9 and abs(m[day(10)] - 27.5) < 1e-9
    assert h.decode(h.encode(m)) == {d: float(f"{v:.6g}") for d, v in m.items()}


def test_history_not_written_intraday(tmp_path, monkeypatch):
    now = dt.datetime(2026, 12, 22, 17, 0, tzinfo=dt.timezone.utc)
    d = tmp_path / "d"
    d.mkdir()
    for f in ("template.html", "data.json"):
        shutil.copy(os.path.join(ROOT, "data", f), d)
    import refresh
    monkeypatch.setattr(sys, "argv", ["refresh.py", str(d), "--intraday"])
    S._misses.clear()
    importlib.reload(refresh)
    try:
        refresh.main(sources=[("yahoo", lambda s: [(a, b) for a, b in walk(s, dt.date(2026, 12, 22))])], now=now)
    except SystemExit:
        pass
    finally:
        S.LIVE = False
    assert not (d / "history.json").exists()


def test_source_that_skips_the_held_session(tmp_path):
    # Dec 23 2026: Nasdaq gave the Dec 22 close, then Yahoo listed Dec 23 but not Dec 22.
    D = json.load(open(os.path.join(ROOT, "data", "data.json")))
    before = {}
    for r in D["rows"]:
        r["pd"] = min(r.get("pd") or "2026-12-21", "2026-12-21")
        if r["k"] == "co" and S.suffix(r["t"]) == "" and r.get("pl"):
            r["pl"], r["src"] = dict(walk(r["t"], dt.date(2026, 12, 22)))[dt.date(2026, 12, 21)], "nasdaq"
            before[r["t"]] = (r["m"], r["pl"])
    full = lambda s: walk(s, dt.date(2026, 12, 22))
    held = tmp_path / "held.json"
    json.dump(D, open(held, "w"))
    d, cov, rep = run(tmp_path, [("yahoo", lambda s: [(a, b) for a, b in full(s) if a != dt.date(2026, 12, 21)])], data=held)
    assert "gap filled: AAPL" in rep
    new = {r["t"]: r for r in json.load(open(d / "data.json"))["rows"]}
    for t in ("AAPL", "NVDA", "V"):
        m, pl = before[t]
        assert new[t]["pd"] == "2026-12-22"
        assert abs(new[t]["m"] / m / (new[t]["pl"] / pl) - 1) < 1e-6
        assert abs(new[t]["d1"] - (new[t]["pl"] / pl - 1) * 100) < 0.01


def test_fill_gaps_leaves_splits_and_old_days_alone():
    import refresh
    day = lambda n: dt.date(2026, 12, n)
    ser = [(day(1), 100.0), (day(18), 101.0), (day(21), 102.0), (day(23), 104.0)]
    got, gaps = refresh.fill_gaps(ser, {day(2): 100.5, day(21): 99.0, day(22): 103.0, day(23): 90.0})
    assert gaps == [day(22)] and dict(got)[day(21)] == 102.0 and dict(got)[day(23)] == 104.0
    assert refresh.fill_gaps(ser, {day(22): 412.0})[1] == []


def test_share_factors_step_on_issue_dates():
    import shares
    c = {"q": {"2026-03-31": 100.0, "2026-06-30": 130.0}, "now": ["2026-07-10", 130.0],
         "ev": [{"k": "issue", "d": "2026-05-01", "n": 40, "s": 1}, {"k": "buyback", "d": "2026-06-01", "n": 10, "s": 1}, {"k": "issue", "d": "2026-04-10", "n": 5}]}
    start = dt.date(2026, 3, 31)
    got = {start + dt.timedelta(days=d): round(k * 130, 2) for d, k in shares.factors(c, start)}
    assert got[dt.date(2026, 4, 30)] == 100 and got[dt.date(2026, 5, 1)] == 140
    assert got[dt.date(2026, 5, 31)] == 140 and got[dt.date(2026, 6, 1)] == 130 and got[dt.date(2026, 7, 10)] == 130


def test_share_counts_follow_changes_and_splits():
    import copy, shares
    today = dt.date(2026, 11, 2)
    base = {"q": {"2026-03-31": 100.0, "2026-06-30": 101.0}, "now": ["2026-10-20", 101.0], "f": 90, "ev": [{"k": "issue", "d": "2026-05-01", "n": 4}]}
    old = base["q"]
    c = copy.deepcopy(base)
    k, _ = shares.apply(c, 102.0, {**old, "2026-09-30": 102.0}, today)
    assert abs(k - 102 / 101) < 1e-9 and c["now"] == ["2026-11-02", 102.0] and c["q"]["2026-09-30"] == 102.0
    # A lone jump waits; a jump that the quarter-end report confirms is used.
    c = copy.deepcopy(base)
    assert shares.apply(c, 118.0, old, today)[0] is None and c == base
    assert abs(shares.apply(c, 118.0, {**old, "2026-09-30": 117.9}, today)[0] - 118 / 101) < 1e-9
    # A 4-for-1 split scales the counts and leaves the market cap alone.
    c = copy.deepcopy(base)
    k, note = shares.apply(c, 404.0, {d: n * 4 for d, n in old.items()}, today)
    assert abs(k - 1) < 1e-9 and c["q"]["2026-03-31"] == 400 and c["f"] == 360 and c["ev"][0]["n"] == 16 and "split" in note


def test_share_file_is_complete():
    import shares
    C = shares.load(os.path.join(ROOT, "data", "shares.json"))
    for t, c in C.items():
        k = [x for _, x in shares.factors(c, dt.date(2025, 10, 31))]
        assert 0.7 < min(k) and max(k) < 1.3 and k[-1] == 1, t
        for e in c.get("ev", []):
            assert e["k"] in ("issue", "unlock", "buyback") and e["x"] and e["u"].startswith("https://"), t
            assert c["fd"]["n"] >= c["now"][1] * 0.999, t


def test_same_day_reading_from_another_source_corrects_the_close(tmp_path):
    # Dec 24 2026: Bitcoin's close went from CoinGecko's to Yahoo's, the price shown did not.
    D = json.load(open(os.path.join(ROOT, "data", "data.json")))
    end = dt.date(2026, 12, 21)
    for r in D["rows"]:
        r["pd"] = min(r.get("pd") or "2026-12-21", "2026-12-21")
        r["pl"] = walk({"GOLD": "GC=F", "SILVER": "SI=F", "PLAT": "PL=F", "BTC": "BTC-USD"}.get(r["t"], r["t"]), end)[-1][1]
        if r["t"] == "BTC":
            r["pl"], r["src"] = round(r["pl"] * 1.017, 4), "coingecko"
            old = (r["m"], r["p"], r["pl"])
    held = tmp_path / "held.json"
    json.dump(D, open(held, "w"))
    d, cov, rep = run(tmp_path, [("yahoo", src(end))], now=dt.datetime(2026, 12, 22, 3, tzinfo=dt.timezone.utc), data=held)
    r = [r for r in json.load(open(d / "data.json"))["rows"] if r["t"] == "BTC"][0]
    assert r["src"] == "yahoo" and r["pl"] < old[2]
    assert abs(r["m"] / old[0] - r["pl"] / old[2]) < 1e-6 and abs(r["p"] / old[1] - r["pl"] / old[2]) < 1e-6
