"""Offline tests for the refresh: fake sources, no network.  Run: python -m pytest tests"""
import datetime as dt, importlib, json, os, random, re, shutil, sys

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


def run(tmp, sources, now=NOW, data=None, extra=()):
    d = tmp / "d"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir()
    for f in ("template.html", "results.json", "profiles.json", *extra):
        shutil.copy(os.path.join(ROOT, "data", f), d)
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
    assert "{{" not in html and not re.search(r"@@[DHLP]@@", html)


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
    # The same when the bar of that session is there without a close.
    res = body["chart"]["result"][0]
    res["timestamp"].append(tz_ts(2026, 12, 17)); res["indicators"]["quote"][0]["close"].append(None)
    assert S.yahoo_chart("AAPL") == ser
    # A bar with a close stays as it is.
    res["indicators"]["quote"][0]["close"][-1] = 109.5
    assert S.yahoo_chart("AAPL")[-1] == (dt.date(2026, 12, 17), 109.5)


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


def test_a_merge_publishes_outside_market_hours():
    import clock
    at = lambda day, hour, minute: dt.datetime(2027, 1, day, hour, minute, tzinfo=clock.ET)
    # Monday to Friday in market hours the live page stays, and the next intraday run brings the change.
    hours = [at(4, 9, 29), at(4, 9, 30), at(4, 16, 19), at(4, 16, 20), at(5, 21, 10), at(9, 12, 0)]
    assert [clock.skip(t, True) for t in hours] == [False, True, True, False, False, False]
    assert [clock.skip(t, False) for t in hours] == [True, False, False, True, True, True]
    assert clock.skip(at(4, 20, 30).astimezone(dt.timezone.utc), True) is False
    # Only a push to another branch stays a dry run, and every step that changes the site asks for that.
    flow = open(os.path.join(ROOT, ".github", "workflows", "refresh.yml"), encoding="utf-8").read()
    assert "PUBLISH: ${{ (github.event_name != 'push' || github.ref == 'refs/heads/main') && !inputs.dry_run }}" in flow
    steps = re.split(r"\n      - ", flow)
    change = [s for s in steps if re.search(r"git push|pages-artifact@|configure-pages@|id: deploy\n", s)]
    assert len(change) == 4 and all("env.PUBLISH == 'true' && steps.gate.outputs.ok == 'true'" in s for s in change)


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


def test_a_closed_exchange_counts_as_no_change_in_the_total():
    import history as HIST, refresh
    day, start = dt.date.fromisoformat, dt.date(2026, 5, 4)
    px = {"OPEN": {"2026-05-04": 100, "2026-05-05": 101, "2026-05-06": 102}, "SHUT": {"2026-05-04": 50, "2026-05-05": 60}, "MORE": {"2026-05-04": 50, "2026-05-05": 55, "2026-05-06": 66},
          "NEW": {"2026-05-06": 9}, "LATE": {"2026-05-04": 7}}
    px = {t: HIST.encode({day(d): v for d, v in x.items()}, start) for t, x in px.items()}

    def dc(before):
        row = lambda t, pd, d1, **more: {"t": t, "k": "co", "pd": pd, "d1": d1, **more}
        rows = [row("OPEN", "2026-05-06", 0.99, dc=5), row("SHUT", "2026-05-05", 20.0), row("MORE", "2026-05-06", 20.0), row("NEW", "2026-05-06", None), row("LATE", "2026-05-04", None), {"t": "BTC", "k": "coin", "d1": 1.0}]
        refresh.since_close(rows, px, start, before, {"LATE"})
        return {r["t"]: r["dc"] for r in rows if "dc" in r}
    assert dc(day("2026-05-05")) == {"SHUT": 0.0}                  # its exchange was closed on May 6
    assert dc(day("2026-05-04")) == {"OPEN": 2.0, "MORE": 32.0}    # New York was closed on May 5, and "SHUT" is right with its own 20%
    assert dc(None) == {}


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
    assert shares.apply(c, 102.0, {**old, "2026-09-30": 102.0}, today) == (True, "")
    assert c["now"] == ["2026-11-02", 102.0] and c["q"]["2026-09-30"] == 102.0
    # A lone jump waits; a jump that the quarter-end report confirms is used.
    c = copy.deepcopy(base)
    assert shares.apply(c, 118.0, old, today)[0] is False and c == base
    assert shares.apply(c, 118.0, {**old, "2026-09-30": 117.9}, today)[0] and c["now"][1] == 118.0
    # Counts restated for a split wait for the closes: the reading is put in the stored unit.
    c = copy.deepcopy(base)
    assert shares.apply(c, 404.0, {d: n * 4 for d, n in old.items()}, today)[0] and c["now"][1] == 101.0 and c["q"] == old
    # The closes show the split. A source that still gives old counts afterwards changes nothing.
    shares.split(c, 4)
    assert c["now"][1] == 404 and c["q"]["2026-03-31"] == 400 and c["f"] == 360 and c["ev"][0]["n"] == 16
    assert shares.apply(c, 101.0, old, today)[0] and c["now"][1] == 404.0 and c["q"]["2026-03-31"] == 400
    # A company followed for the first time takes the quarter counts of its first reading.
    c = {"q": {}, "now": ["2026-10-20", 100.0]}
    assert shares.apply(c, 101.0, {"2025-12-31": 109.0, "2026-09-30": 102.0, "2025-09-30": 0.1}, today)[0]
    assert c["q"] == {"2025-12-31": 109.0, "2026-09-30": 102.0}


def test_shares_in_a_trust_of_the_company_are_added():
    import copy, shares
    today = dt.date(2026, 11, 2)
    base = {"q": {"2026-03-31": 943.5, "2026-06-30": 941.5}, "now": ["2026-10-20", 941.4], "tr": 50.0}
    # The source leaves the trust out, or starts to count it one day.
    for now, q in ((890.7, 891.2), (940.7, 941.2)):
        c = copy.deepcopy(base)
        assert shares.apply(c, now, {"2026-03-31": 893.5, "2026-06-30": 891.5, "2026-09-30": q}, today) == (True, "")
        assert c["now"][1] == 940.7 and c["q"]["2026-09-30"] == 941.2 and c["q"]["2026-06-30"] == 941.5
    # After a split the trust holds more shares too.
    shares.split(c, 10)
    assert c["tr"] == 500 and shares.apply(c, 8905.0, {}, today)[0] and c["now"][1] == 9405.0


def test_a_count_that_a_person_entered_stands_against_an_old_one():
    import copy, shares
    today = dt.date(2027, 1, 28)
    base = {"q": {"2026-06-30": 384.1, "2026-09-30": 381.4}, "now": ["2026-12-18", 377.2], "own": {"was": 385.4, "x": "From the company.", "u": "https://example.com"}}
    # Yahoo still gives the old count, also for the new quarter, or one that is only a little younger.
    for n in (385.4, 384.1):
        c = copy.deepcopy(base)
        assert shares.apply(c, n, {"2026-12-31": 385.4}, today) == (True, "") and c == base
    # The new count takes over, and an old one does too after 120 days.
    for n, day in ((376.9, today), (385.4, dt.date(2027, 4, 18))):
        c = copy.deepcopy(base)
        assert shares.apply(c, n, {"2026-12-31": 376.8}, day)[0] and c["now"] == [day.isoformat(), n] and "own" not in c and c["q"]["2026-12-31"] == 376.8
    c = copy.deepcopy(base)
    shares.split(c, 4)
    assert c["own"]["was"] == 1541.6
    assert shares.page({"AAA": base}, {"AAA"}, dt.date(2025, 10, 31), "2026-12-31")["AAA"]["own"] == ["From the company.", "https://example.com"]


def test_counts_of_new_reports_go_ahead_of_yahoo():
    import copy, shares
    C = {"AAA": {"q": {"2026-06-30": 353.9, "2026-09-30": 353.278}, "now": ["2026-10-22", 346.6]}}
    old = {"AAA": [("2026-06-27", 353.9), ("2026-09-26", 346.9)]}
    # Yahoo gave the count of the report before for the new quarter. The balance sheet has the right one.
    assert shares.reported(C, old) == ["share counts from new reports: 1: AAA"] and C["AAA"]["q"] == {"2026-06-30": 353.9, "2026-09-30": 346.9}
    assert shares.reported(C, old) == []       # the next day brings nothing new
    # Yahoo's count of the same quarter comes later and changes nothing, also under another day.
    for d in ("2026-09-30", "2026-10-31"):
        assert shares.apply(C["AAA"], 346.6, {d: 353.278}, dt.date(2026, 10, 29))[0] and max(C["AAA"]["q"]) == "2026-09-30" and C["AAA"]["q"]["2026-09-30"] == 346.9
    # A line that did not fit last time counts other shares, a large step needs a second look, and a report can be without a count.
    now = copy.deepcopy(C)
    assert shares.reported(C, {"AAA": [("2026-09-26", 700.0), ("2026-12-26", 690.0)]}) == []
    assert shares.reported(C, {"AAA": [("2026-09-26", 347.0), ("2026-12-26", 390.0)]}) == ["shares AAA: the report to 2026-12-26 counts 390 M, the latest count is 346.6 M, left out"]
    assert shares.reported(C, {"AAA": [("2026-09-26", None), ("2026-12-26", 345.0)], "BBB": [("2026-09-26", 5.0), ("2026-12-26", 5.0)]}) == [] and C == now


def test_the_day_of_a_count():
    import shares
    key = lambda d, *q: shares.key({"q": dict.fromkeys(q, 1.0)}, d)
    assert [key(d) for d in ("2026-09-26", "2026-10-03", "2026-11-01", "2026-12-31", "2027-02-28")] == ["2026-09-30", "2026-09-30", "2026-10-31", "2026-12-31", "2027-02-28"]
    assert key("2026-09-05", "2026-06-30", "2026-09-30") == "2026-09-30"        # a quarter of 12 weeks, stored under another month end
    assert key("2026-12-26", "2026-06-30", "2026-09-30") == "2026-12-31"


def test_split_ratios():
    import shares
    assert [shares.split_of(k) for k in (0.25, 0.1, 10, 2 / 3)] == [4, 10, 0.1, 1.5]
    # A spin-off, a 1-for-10 bonus issue and an 8-for-9 consolidation.
    assert shares.split_of(1 / 1.281) == shares.split_of(1 / 1.1) == shares.split_of(9 / 8) == 1
    assert shares.split_of(0.01) is None and shares.split_of(100) is None


def test_count_reading_tells_bonus_issue_from_spin_off():
    import copy, shares
    today = dt.date(2026, 11, 2)
    base = {"q": {"2026-09-30": 1000.0}, "now": ["2026-10-20", 1000.0], "sp": ["2026-10-30", 1.1]}
    c = copy.deepcopy(base)
    assert shares.apply(c, 1100.5, {"2026-09-30": 1000.0}, today)[0]
    assert c["now"][1] == 1100.5 and c["q"]["2026-09-30"] == 1100 and "sp" not in c
    c = copy.deepcopy(base)
    assert shares.apply(c, 999.0, {"2026-09-30": 1000.0}, today)[0] and c["now"][1] == 999 and c["sp"]
    assert shares.apply(c, 998.0, {}, dt.date(2026, 12, 1))[0] and "sp" not in c


def test_share_file_is_complete():
    import shares
    C = shares.load(os.path.join(ROOT, "data", "shares.json"))
    for t, c in C.items():
        k = [x for _, x in shares.factors(c, dt.date(2025, 10, 31))]
        assert 0.55 < min(k) and max(k) < 1.8 and k[-1] == 1, t   # a count in the wrong unit is off by 2 or more
        for e in c.get("ev", []):
            assert e["k"] in ("issue", "unlock", "buyback") and e["x"] and e["u"].startswith("https://"), t
            assert c["fd"]["n"] >= c["now"][1] * 0.95, t
            assert not set(e) - set("kdwnxusevh") and dt.date.fromisoformat(e["d"]), t
            # A day in the year 9999 stands for no day at all, and an estimated day says so in its label.
            assert not (shares.day_known(e) and e["d"] > "2100") and (e.get("w") or not e.get("e")), (t, e["x"])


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


# A small world with few companies and round prices, so each figure can be checked by hand.
MONDAY, TUESDAY = dt.date(2026, 12, 21), dt.date(2026, 12, 22)


def flat(price, last=None, end=TUESDAY, start=dt.date(2025, 10, 1)):
    """A close of `price` on every weekday from start to end, and `last` on the final day."""
    days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    days = [d for d in days if d.weekday() < 5]
    return [(d, price) for d in days[:-1]] + [(days[-1], price if last is None else last)]


def world(tmp, counts, prices, facts=None, watch=(), held=MONDAY, results=None, profiles=None):
    """data.json with the companies in `counts` (millions of shares), last read on `held`."""
    d = tmp / "w"
    d.mkdir()
    shutil.copy(os.path.join(ROOT, "data", "template.html"), d)
    D = json.load(open(os.path.join(ROOT, "data", "data.json")))
    first, rows = {r["t"]: r for r in D["rows"]}, []
    for t in counts:
        p = dict(prices[t])[held]
        rows.append({**(first.get(t) or {**first["AAPL"], "t": t, "n": t}), "pd": held.isoformat(), "pl": p, "p": p, "m": counts[t] * p * 1e6})
        for k in ("src", "fxl", "v", "ls"):
            rows[-1].pop(k, None)
    share = {t: {"q": {}, "now": [held.isoformat(), n]} for t, n in counts.items()}
    json.dump({**D, "rows": [r for r in rows if r["t"] not in watch]}, open(d / "data.json", "w"))
    json.dump({t: c for t, c in share.items() if t not in watch}, open(d / "shares.json", "w"))
    json.dump({"rows": [r for r in rows if r["t"] in watch], "shares": {t: share[t] for t in watch}}, open(d / "watch.json", "w"))
    json.dump(facts or {}, open(d / "facts.json", "w"))
    json.dump(results or {}, open(d / "results.json", "w"))
    json.dump(profiles or {}, open(d / "profiles.json", "w"))
    return d


def go(d, prices, now=NOW, second=None, size=100, flags=()):
    """One run in `d`. `prices` and `second` are the series of two source families."""
    import refresh
    argv, sys.argv = sys.argv, ["refresh.py", str(d), *flags]
    S._misses.clear()
    try:
        importlib.reload(refresh)
        refresh.SIZE = size
        refresh.main(sources=[("yahoo", lambda s: prices.get(s, [])), ("nasdaq", lambda s: (second or {}).get(s, []))], now=now)
    finally:
        sys.argv, S.LIVE = argv, False
    rows = {r["t"]: r for r in json.load(open(d / "data.json"))["rows"]}
    return rows, json.load(open(d / "site" / "coverage.json")), open(d / "site" / "report.txt").read()


def test_value_is_count_times_close(tmp_path):
    px = {"AAPL": flat(200, 210), "SIE.DE": flat(100, 110), "EURUSD=X": flat(1.2, 1.25), "RR.L": flat(1000, 1100), "GBPUSD=X": flat(1.3)}
    d = world(tmp_path, {"AAPL": 15000, "SIE.DE": 800, "RR.L": 8000}, px)
    D = json.load(open(d / "data.json"))
    D["rows"][0]["m"] *= 1.04   # a value that went wrong on an earlier day
    json.dump(D, open(d / "data.json", "w"))
    rows, cov, rep = go(d, px)
    assert rows["AAPL"]["m"] == 15000 * 210 * 1e6 and rows["AAPL"]["p"] == 210 and rows["AAPL"]["d1"] == 5
    assert rows["SIE.DE"]["m"] == 800 * 110 * 1.25 * 1e6 and rows["SIE.DE"]["p"] == 137.5 and rows["SIE.DE"]["d1"] == 10
    assert rows["RR.L"]["m"] == round(8000 * 11 * 1.3 * 1e6) and rows["RR.L"]["rnow"] == 11   # quoted in pence
    assert go(d, px)[0]["AAPL"]["m"] == 15000 * 210 * 1e6


def test_two_listings_count_at_their_own_price(tmp_path):
    facts = {"blocks": {"1398.HK": [["601398.SS", 270000, 1, "Shanghai"], ["1398.HK", None, 1, "Hong Kong"]],
                        "TSM": [["TSM", 1000, 5, "New York"], ["2330.TW", None, 1, "Taipei"]]}}
    px = {"1398.HK": flat(8), "601398.SS": flat(9), "HKDUSD=X": flat(0.125), "CNYUSD=X": flat(0.15),
          "TSM": flat(400), "2330.TW": flat(2000), "TWDUSD=X": flat(0.03)}
    d = world(tmp_path, {"1398.HK": 356000, "TSM": 25000}, px, facts)
    C = json.load(open(d / "shares.json"))
    C["TSM"]["r"] = 5
    json.dump(C, open(d / "shares.json", "w"))
    rows, cov, rep = go(d, px)
    assert rows["1398.HK"]["m"] == round((270000 * 9 * 0.15 + 86000 * 8 * 0.125) * 1e6)
    assert [x[2] for x in rows["1398.HK"]["ls"]] == [270000, 86000]
    assert rows["TSM"]["m"] == round((1000 * 400 + 20000 * 2000 * 0.03) * 1e6) and rows["TSM"]["p"] == 400
    # When the source of the second listing lags a session, its newer stored close stays.
    px["601398.SS"] = flat(9, 9.5)
    newer = go(d, px)[0]["1398.HK"]["m"]
    px["601398.SS"] = flat(9, end=MONDAY)
    assert go(d, px)[0]["1398.HK"]["m"] == newer == round((270000 * 9.5 * 0.15 + 86000 * 8 * 0.125) * 1e6)
    px["601398.SS"] = flat(9)
    assert go(d, px)[0]["1398.HK"]["m"] == rows["1398.HK"]["m"]
    # A wild close for the second listing waits for a second session. Its last stored close is used.
    day = dt.date(2026, 12, 23)
    px["601398.SS"] = flat(9, 90, end=day)
    again, cov, rep = go(d, px, now=NOW + dt.timedelta(days=1))
    assert "rejected 601398.SS" in rep and again["1398.HK"]["m"] == rows["1398.HK"]["m"]
    # So it is when no source answers for that listing.
    del px["601398.SS"]
    assert go(d, px)[0]["1398.HK"]["m"] == rows["1398.HK"]["m"]
    # With none at all, every share counts at the main price, and the report says so.
    os.remove(d / "history.json")
    again, cov, rep = go(d, px)
    assert again["1398.HK"]["m"] == round(356000 * 8 * 0.125 * 1e6) and "no close for 601398.SS" in rep


def test_rates_are_checked(tmp_path):
    import refresh
    ask = lambda c, stored, a, b=(): refresh.read_rate(c, stored, [("yahoo", lambda s: a), ("frankfurter", lambda s: list(b))], NOW, [])
    # The riyal and the dirham are fixed to the dollar. Yahoo's quotes for them jump about by 3%.
    assert ask("SAR", {}, flat(0.2754))[-1][1] == S.PEGGED["SAR"]
    held = dict(flat(0.65, end=MONDAY))
    assert ask("AUD", held, flat(0.65, 0.66))[-1] == (TUESDAY, 0.66)
    assert ask("AUD", held, flat(0.65, 0.80))[-1] == (MONDAY, 0.65)
    assert ask("AUD", held, flat(0.65, 0.80), flat(0.65, 0.801))[-1] == (TUESDAY, 0.80)
    assert ask("AUD", held, [])[-1] == (MONDAY, 0.65)
    # The Taiwan dollar rose 4% in a day in May 2025 and has no second source: a second day settles it.
    assert ask("TWD", dict(flat(0.031, end=dt.date(2026, 12, 18))), flat(0.031, end=dt.date(2026, 12, 18)) + [(MONDAY, 0.0325), (TUESDAY, 0.033)])[-1] == (TUESDAY, 0.033)


def test_big_move_without_a_second_source_waits_one_session(tmp_path):
    px = {"000660.KS": flat(100, 70), "KRWUSD=X": flat(0.001), "AAPL": flat(200)}
    d = world(tmp_path, {"000660.KS": 700, "AAPL": 15000}, px)
    rows, cov, rep = go(d, px)
    assert "rejected 000660.KS" in rep and rows["000660.KS"]["pl"] == 100
    for sym, v in (("000660.KS", 72), ("KRWUSD=X", 0.001), ("AAPL", 201)):
        px[sym].append((dt.date(2026, 12, 23), v))
    rows, cov, rep = go(d, px, now=NOW + dt.timedelta(days=1))
    assert "holds for a second session" in rep and rows["000660.KS"]["m"] == round(700 * 72 * 0.001 * 1e6)


def test_split_spin_off_and_wrong_unit(tmp_path):
    px = {t: flat(100) for t in ("AAPL", "MSFT", "V", "MA")}
    d = world(tmp_path, dict.fromkeys(px, 1000), px)
    go(d, px)                                          # the first run stores the closes
    D = json.load(open(d / "data.json"))
    next(r for r in D["rows"] if r["t"] == "AAPL")["dv"] = 4
    json.dump(D, open(d / "data.json", "w"))
    day = dt.date(2026, 12, 23)
    px = {"AAPL": flat(25, 26, end=day), "MSFT": flat(80, 81, end=day), "V": flat(1, end=day), "MA": flat(100, 101, end=day)}
    rows, cov, rep = go(d, px, now=NOW + dt.timedelta(days=1))
    C = json.load(open(d / "shares.json"))
    assert "split AAPL: 4 shares for each one" in rep and C["AAPL"]["now"][1] == 4000
    assert rows["AAPL"]["m"] == 4000 * 26 * 1e6 and rows["AAPL"]["d1"] == 4
    assert rows["AAPL"]["dv"] == 1 and rows["AAPL"]["dy"] == round(1 / 26 * 100, 2)
    # Closes cut by a fifth for a company that gave part of itself away: the count stays.
    assert "restated MSFT" in rep and C["MSFT"]["now"][1] == 1000 and rows["MSFT"]["m"] == 1000 * 81 * 1e6
    assert C["MSFT"]["sp"] == ["2026-12-23", 1.25] and rows["MSFT"]["d1"] == 1.25
    # Pounds where pence stood before: nothing is taken.
    assert "rejected V" in rep and rows["V"]["m"] == 1000 * 100 * 1e6 and rows["V"]["pd"] == "2026-12-22"


def test_companies_enter_and_leave(tmp_path):
    counts = {"AAPL": 1000, "MSFT": 900, "OLD": 800, "NEW": 700, "SMALL": 300}   # the last three are made up
    px = {t: flat(100) for t in counts}
    d = world(tmp_path, counts, px, watch=("NEW", "SMALL"))
    rows, cov, rep = go(d, px, size=3)
    assert len(rows) == 5 and cov["total"] == 3 and cov["followed"] == 5 and cov["entered"] == cov["left"] == []
    assert "followed from now on: 2 companies" in rep
    assert set(json.load(open(d / "shares.json"))) == set(counts)
    # NEW rises past OLD on the next day. The list of companies to follow is read once more and adds nobody twice.
    day = dt.date(2026, 12, 23)
    px = {t: flat(100, 120 if t == "NEW" else 100, end=day) for t in counts}
    rows, cov, rep = go(d, px, size=3, now=NOW + dt.timedelta(days=1))
    assert len(rows) == 5 and cov["entered"] == ["NEW"] and cov["left"] == ["OLD"]
    assert "entered the top 100: NEW" in rep


def test_new_year(tmp_path):
    # The first close of 2027: last year's bar is the Dec 31 value and a bar for 2027 starts. A company's bar for last year is always count x price.
    d31, d4 = dt.date(2026, 12, 31), dt.date(2027, 1, 4)
    ser = lambda a, b, c: [(x, a) for x, _ in flat(1, end=dt.date(2026, 12, 30))] + [(d31, b), (d4, c)]
    px = {"AAPL": ser(100, 110, 121), "GC=F": ser(4000, 4100, 4200)}
    d = world(tmp_path, {"AAPL": 1000}, px)
    D = json.load(open(d / "data.json"))
    gold = [r for r in json.load(open(os.path.join(ROOT, "data", "data.json")))["rows"] if r["t"] == "GOLD"][0]
    D["rows"].append({**gold, "pd": "2026-12-21", "pl": 4000, "p": 4000, "m": 28e12, "h": [[2025, 27e12], [2026, 28e12]]})
    D["rows"][0].update(h=[[2024, 9e10], [2025, 9.5e10], [2026, 1e11]])
    json.dump(D, open(d / "data.json", "w"))
    at = lambda day: dt.datetime(day.year, day.month, day.day, 23, tzinfo=dt.timezone.utc)
    rows, cov, rep = go(d, {t: [x for x in s if x[0] <= d31] for t, s in px.items()}, now=at(d31))
    assert rows["AAPL"]["h"][-1] == [2026, 1.1e11] and rows["AAPL"]["ytd"] == 10
    assert "end of 2025 from count and price: 1 value moved by more than 2%, the most AAPL $100.0 B, before $95.0 B" in rep
    rows, cov, rep = go(d, px, now=at(d4))
    assert cov["close"] == "2027-01-04"
    assert rows["AAPL"]["h"] == [[2024, 9e10], [2025, 1e11], [2026, 1.1e11], [2027, 1.21e11]]   # 2025: 1,000 million shares at $100, in place of the stored 95 billion
    assert rows["AAPL"]["ytd"] == 10 and rows["AAPL"]["d1"] == 10
    assert [y for y, _ in rows["GOLD"]["h"]] == [2025, 2026, 2027] and rows["GOLD"]["h"][1][1] == round(28e12 * 1.025)
    # The same close read twice adds nothing.
    assert go(d, px, now=at(d4))[0]["AAPL"]["h"] == rows["AAPL"]["h"]


def test_intraday_page_knows_every_followed_company(tmp_path):
    px = {t: flat(100, 101) for t in ("AAPL", "MSFT", "NEW")}
    d = world(tmp_path, dict.fromkeys(px, 1000), px, watch=("NEW",))
    before = {f: open(d / f).read() for f in ("data.json", "shares.json")}
    rows, cov, rep = go(d, px, now=dt.datetime(2026, 12, 22, 17, tzinfo=dt.timezone.utc), flags=("--intraday",))
    assert cov["followed"] == 3 and cov["updated"] == 3
    assert {f: open(d / f).read() for f in before} == before and not (d / "history.json").exists()
    assert '"NEW":"100,' in open(d / "site" / "index.html").read()   # its earlier closes come from this reading


def test_on_a_holiday_in_new_york_the_page_shows_closes(tmp_path):
    # The runs during market hours start on a holiday too. On Jan 18, 2027 Frankfurt trades and New York does not.
    friday, monday = dt.date(2027, 1, 15), dt.date(2027, 1, 18)
    px = {"AAPL": flat(100, 101, end=friday), "SIE.DE": flat(50, 52, end=monday), "EURUSD=X": flat(1.2, end=monday)}
    d = world(tmp_path, {"AAPL": 1000, "SIE.DE": 800}, px)
    def at(day, hour):
        seen = {s: [x for x in ser if x[0] <= dt.date(2027, 1, day)] for s, ser in px.items()}
        go(d, seen, now=dt.datetime(2027, 1, day, hour, tzinfo=dt.timezone.utc), flags=("--intraday",))
        html = open(d / "site" / "index.html").read()
        return html, {r["t"]: r for r in json.loads(re.search(r"^const D = (.*);$", html, re.M).group(1))["rows"]}
    page, rows = at(18, 15)
    assert "Prices are the close on Friday, Jan 15, 2027, read on Jan 18, 2027." in page and " ET on " not in page
    assert rows["SIE.DE"]["pd"] == "2027-01-15" and rows["AAPL"]["pd"] == "2027-01-15"   # 4 PM in Frankfurt, so its session is still open
    assert at(18, 17)[1]["SIE.DE"]["pd"] == "2027-01-18"   # 6 PM there, and its close counts
    page, rows = at(15, 15)
    assert "Prices are intraday, read at 10:00 AM ET on Friday, Jan 15, 2027" in page


def test_date_typed_by_hand_gives_way_to_the_source(tmp_path):
    # Dec 24 2026: Deutsche Telekom came with that date, Frankfurt was closed, and Siemens then looked a day old.
    px = {"SIE.DE": flat(100, end=MONDAY), "NEW.DE": flat(50, 51, end=MONDAY), "EURUSD=X": flat(1.2)}
    d = world(tmp_path, {"SIE.DE": 800, "NEW.DE": 1000}, px, watch=("NEW.DE",))
    W = json.load(open(d / "watch.json"))
    W["rows"][0].update(pd="2026-12-22", pl=None)
    json.dump(W, open(d / "watch.json", "w"))
    rows, cov, rep = go(d, px)
    assert rows["NEW.DE"]["pd"] == "2026-12-21" and rows["NEW.DE"]["m"] == round(1000 * 51 * 1.2 * 1e6)
    assert cov["stale"] == [] and cov["fresh"] == 2


def test_facts_correct_stored_figures():
    import worth
    F = {**worth.load(""), "bars": {"1398.HK": {"2018": 269.3}}, "fix": [{"t": "1398.HK", "k": "ceo", "old": None, "new": "A"}]}
    row = {"t": "1398.HK", "ceo": None, "h": [[2017, 7], [2018, 9], [2019, 6]]}
    for _ in range(2):
        worth.fix([row], F)
        assert row == {"t": "1398.HK", "ceo": "A", "h": [[2017, 7], [2018, 269300000000], [2019, 6]]}
    row["ceo"] = "B"
    worth.fix([row], F)
    assert row["ceo"] == "B"   # a newer reading stays


def test_report_names_the_counts_that_nobody_answered_for():
    import shares
    C = {t: {"q": {}, "now": ["2026-12-01", 100]} for t in ("AAPL", "MSFT")}
    log = shares.refresh(C, [{"t": t} for t in C], TUESDAY, fetch=lambda t: (101e6, {}) if t == "AAPL" else None)
    assert log == ["share counts read: 1 of 2 due, no answer for MSFT"] and C["AAPL"]["now"] == ["2026-12-22", 101]


def test_float_grows_when_a_lockup_ends():
    import shares
    c = {"q": {}, "now": ["2026-12-20", 1000], "f": 100, "fw": "Shares sold in the IPO. Read by hand",
         "ev": [{"k": "unlock", "d": "2026-12-01", "n": 50}, {"k": "unlock", "d": "2026-12-24", "n": 200}, {"k": "unlock", "d": "2027-02-01", "n": 300}]}
    start = dt.date(2025, 10, 31)
    f = lambda day, read={}: shares.page({"ANT": c}, {"ANT"}, start, day, read)["ANT"]["f"]
    assert f("2026-12-23") == 100 and f("2026-12-24") == 300 and f("2027-02-01") == 600
    assert f("2026-12-24", {"ANT": "2026-11-18"}) == 350 and c["f"] == 100


def test_share_count_can_pass_the_diluted_count():
    import shares
    fd = lambda now: shares.page({"TSLA": {"q": {}, "now": ["2027-01-28", now], "fd": {"n": 100, "how": "read by hand"}}},
                                 {"TSLA"}, dt.date(2025, 10, 31), "2027-01-28")["TSLA"]["fd"]
    assert fd(99) == {"n": 100, "how": "read by hand"} and fd(101) == {"n": 101, "how": "read by hand"}


# Written by every run from results.json, the closes, the dividends and the results days (see results.py, ratios.py and earnings.py).
WORKED_OUT = {"rev", "op", "ni", "pe", "rg", "ng", "to", "gm", "src_u", "bc", "bx", "lines", "nx", "nxw", "nxe", "lr", "lm", "dv", "xd", "dy", "beta"}


def test_followed_list_and_facts_are_complete():
    import profiles, refresh, worth
    data = lambda f: json.load(open(os.path.join(ROOT, "data", f)))
    F, W, C = worth.load(os.path.join(ROOT, "data", "facts.json")), data("watch.json"), data("shares.json")
    have, rows = data("data.json")["rows"], W["rows"]
    model = [r for r in have if r["k"] == "co"]
    everyone = {r["t"] for r in have} | {r["t"] for r in rows}
    assert len({r["t"] for r in rows}) == len(rows) and {r["t"] for r in rows} == set(W["shares"])
    must = set.intersection(*(set(r) for r in model)) - {"pl", "src", "fxl", "rng", "rlo", "rhi", "rnow", "rp", "off", "d30ref", "ls", "v"} - WORKED_OUT - set(profiles.KEYS + profiles.GONE)
    for r in rows:
        assert not must - set(r), (r["t"], must - set(r))
        assert r["h"][-1][0] == int(r["pd"][:4]) and all(v > 0 for _, v in r["h"]), r["t"]
        assert abs(W["shares"][r["t"]]["now"][1] * r["p"] * 1e6 / r["m"] - 1) < 0.03 or r["t"] in F["blocks"], r["t"]
    counts = {**W["shares"], **C}
    for t, bs in F["blocks"].items():
        fixed = sum(n * per for _, n, per, _ in bs if n is not None)
        assert t in everyone and t in [b[0] for b in bs] and [b[1] for b in bs].count(None) == 1, t
        assert 0 < fixed < counts[t]["now"][1], t
    bars = {r["t"]: dict(r["h"]) for r in have if r["t"] in F["bars"]}
    for t, years in F["bars"].items():
        assert all(int(y) in bars[t] and int(y) < 2025 and 50 < v < 2000 for y, v in years.items()), t


def test_log_of_entries_and_exits():
    import cutline as CUT
    days = [dt.date(2026, 12, d) for d in (1, 2, 3)]
    caps = {days[0]: dict(A=9e9, B=8e9, C=7e9), days[1]: dict(A=9e9, B=6e9, C=7e9), days[2]: dict(A=5e9, B=6e9, C=7e9)}
    rank = lambda d: sorted(caps[d].items(), key=lambda x: -x[1])
    L = CUT.update({}, days[:1], rank, 2)
    assert L == {"live": "2026-12-01", "first": ["A", "B"], "days": [["2026-12-01", "B", 8.0, [], []]]}
    # The next run comes two closes later and fills both.
    L = CUT.update(L, days, rank, 2)
    assert L["days"][1:] == [["2026-12-02", "C", 7.0, [["C", 2, 7.0]], [["B", 3, 6.0]]],
                             ["2026-12-03", "B", 6.0, [["B", 2, 6.0]], [["A", 3, 5.0]]]]
    assert CUT.members(L) == {"B", "C"} and L["live"] == "2026-12-01"
    names = {"A": "Ay", "C": "Cee"}
    assert CUT.words(L, names, {}) == ["2026-12-02: in Cee (#2, $7.0 B), out B (#3, $6.0 B)", "2026-12-03: in B (#2, $6.0 B), out Ay (#3, $5.0 B)"]
    # A price that came late changes the latest row. The row before it is worked out once more too.
    old, caps[days[2]]["A"] = L, 6.5e9
    L = CUT.update(L, days, rank, 2)
    assert L["days"] == old["days"][:2] + [["2026-12-03", "A", 6.5, [], []]] and CUT.members(L) == {"A", "C"}
    assert CUT.words(L, names, old) == ["2026-12-03: no change (corrected)"]
    # At the next close the older rows stay as they are, although a count was corrected.
    old, caps[days[1]]["B"] = L, 99e9
    days, caps[dt.date(2026, 12, 4)] = days + [dt.date(2026, 12, 4)], dict(A=5e9, B=6e9, C=7e9)
    L = CUT.update(L, days, rank, 2)
    assert L["days"] == old["days"] + [["2026-12-04", "B", 6.0, [["B", 2, 6.0]], [["A", 3, 5.0]]]]
    assert CUT.words(L, names, old) == ["2026-12-04: in B (#2, $6.0 B), out Ay (#3, $5.0 B)"]
    assert CUT.words(L, names, L) == CUT.words(L, names, old)   # the latest close is always in the report
    # A log that was worked out later has no day of its own until the next new close.
    seed = CUT.update({**L, "live": None}, days, rank, 2)
    assert seed["live"] is None
    days, caps[dt.date(2026, 12, 7)] = days + [dt.date(2026, 12, 7)], caps[days[-1]]
    assert CUT.update(seed, days, rank, 2)["live"] == "2026-12-07"


def test_the_log_before_its_first_day_online_is_worked_out_again():
    import cutline as CUT
    days = [dt.date(2025, 11, 28)] + [dt.date(2025, 12, d) for d in range(1, 6)]
    caps = {d: dict(A=9e9, B=8e9, C=7e9) for d in days}
    caps[days[2]], caps[days[4]] = dict(A=9e9, B=6e9, C=7e9), dict(A=9e9, B=6e9, C=7e9)
    rank = lambda d: sorted(caps[d].items(), key=lambda x: -x[1])
    # A log that started late: its first close online is Dec 4, and the row before that was worked out later.
    late = {"live": "2025-12-04", "first": ["A", "B"], "days": [["2025-12-03", "B", 8.0, [], []], ["2025-12-04", "C", 7.0, [["C", 2, 7.0]], [["B", 3, 6.0]]]]}
    L = CUT.update(late, days, rank, 2)
    assert L["live"] == "2025-12-04" and L["first"] == ["A", "B"] and [x[0] for x in L["days"]] == [d.isoformat() for d in days[1:]]   # nothing before START
    assert [[[y[0] for y in side] for side in x[3:]] for x in L["days"]] == [[[], []], [["C"], ["B"]], [["B"], ["C"]], [["C"], ["B"]], [["B"], ["C"]]]
    # A company that is followed from now on takes its place in the rows from before Dec 4. The later rows keep their
    # lists, so it leaves with the first of them.
    for d in days:
        caps[d]["N"] = 8.5e9
    more = CUT.update(L, days + [dt.date(2025, 12, 8)], lambda d: rank(d if d in caps else days[-1]), 2)
    assert more["first"] == ["A", "N"] and [x[3:] for x in more["days"][:3]] == [[[], []]] * 3
    assert more["days"][3] == ["2025-12-04", "C", 7.0, [["C", 3, 7.0]], [["N", 2, 8.5]]]
    assert CUT.members(more) == {"A", "N"} and more["days"][4][3:] == [[["N", 2, 8.5]], [["C", 4, 7.0]]]
    assert CUT.words(more, {}, L)[-1].startswith("2025-12-05: in N") and len(CUT.words(more, {}, L)) == 4
    # The report names the latest changes and counts the others.
    many = {**L, "days": [[f"2025-12-{i:02}", "B", 8.0, [["C", 2, 7.0]], [["B", 3, 6.0]]] for i in range(1, 31)]}
    said = CUT.words(many, {}, {})
    assert said[0] == f"log: {30 - CUT.SAID} earlier rows are new or changed" and len(said) == CUT.SAID + 1 and said[-1].startswith("2025-12-30")


def test_values_that_a_person_entered(tmp_path):
    import refresh, worth
    typed = [["2025-12-31", 100, "https://example.com/a", "Report A"], ["2026-06-30", 92, "https://example.com/b", "Report B"]]
    F = {"values": {"MSFT": typed}}
    assert [worth.typed(F, "MSFT", dt.date.fromisoformat(d)) for d in ("2025-12-30", "2025-12-31", "2026-06-29", "2026-12-01")] == [None, 1e11, 1e11, 92e9]
    assert worth.typed(F, "AAPL", dt.date(2026, 12, 1)) is None
    # Nobody sends the closes of Microsoft here. Its row holds the value of December 11.
    px = {"AAPL": flat(95), "NVDA": flat(85)}
    d = world(tmp_path, {"AAPL": 1000, "NVDA": 1000, "MSFT": 1000}, {**px, "MSFT": flat(80)}, F)

    def row(**new):
        D = json.load(open(d / "data.json"))
        r = next(r for r in D["rows"] if r["t"] == "MSFT")
        r.pop("pl", None)
        r.update(new)
        json.dump(D, open(d / "data.json", "w"))
    row(m=80e9, p=80.0, pd="2026-12-11", rnow=300.0, rlo=300.0, rhi=400.0, ytd=-20.0)
    rows, cov, rep = go(d, px, size=2)
    assert rows["MSFT"]["m"] == 80e9 and rows["MSFT"]["pd"] == "2026-12-11"
    # It comes in with the $100 B of December 31, 2025, stays second with $92 B and leaves with the $80 B of December 11.
    L = json.load(open(d / "log.json"))
    assert L["first"] == ["AAPL", "NVDA"] and [[x[0], *x[3], *x[4]] for x in L["days"] if x[3] or x[4]] == [
        ["2025-12-31", ["MSFT", 1, 100.0], ["NVDA", 3, 85.0]], ["2026-12-11", ["NVDA", 2, 85.0], ["MSFT", 3, 80.0]]]
    page = open(d / "site" / "index.html").read()
    assert '"val":{"MSFT":[["2025-12-31",100000000000],["2026-06-30",92000000000]]}' in page
    # A newer value goes onto the page, with the price and the place in the 52 weeks that belong to it.
    typed.append(["2026-12-18", 88, "https://example.com/c", "Report C"])
    json.dump(F, open(d / "facts.json", "w"))
    rows, cov, rep = go(d, px, size=2)
    r = rows["MSFT"]
    assert (r["m"], r["p"], r["pd"], r["ytd"], r["rnow"], r["rng"], r["rp"], r["off"]) == (88e9, 88.0, "2026-12-18", -12.0, 330.0, "300.00 to 400.00", 30.0, -17.5)
    assert "value MSFT: $88.0 B entered for 2026-12-18" in rep
    assert go(d, px, size=2)[0]["MSFT"] == r


def test_stored_values_have_a_source():
    import worth
    data = lambda f: json.load(open(os.path.join(ROOT, "data", f)))
    F, rows, H = worth.load(os.path.join(ROOT, "data", "facts.json")), {r["t"]: r for r in data("data.json")["rows"]}, data("history.json")
    for t, xs in F["values"].items():
        days = [dt.date.fromisoformat(x[0]) for x in xs]
        assert days == sorted(set(days)) and days[0] <= dt.date(2025, 12, 1) and not H["px"].get(t), t
        assert all(len(x) == 4 and 50 < x[1] < 5000 and x[2].startswith("https://") and x[3] for x in xs) and 0.5 < rows[t]["m"] / 1e9 / xs[-1][1] < 2, t


def test_close_run_writes_the_log(tmp_path):
    px = {"AAPL": flat(100), "MSFT": flat(90, 80), "NVDA": flat(85)}
    d = world(tmp_path, dict.fromkeys(px, 1000), px)
    noon = dt.datetime(2026, 12, 22, 17, tzinfo=dt.timezone.utc)
    page = lambda: open(d / "site" / "index.html").read()
    go(d, px, now=noon, size=2, flags=("--intraday",))
    assert not (d / "log.json").exists() and '"log":null' in page()
    rows, cov, rep = go(d, px, size=2)
    L = json.load(open(d / "log.json"))
    weekdays = [x for x in (dt.date(2025, 12, 1) + dt.timedelta(days=i) for i in range(387)) if x.weekday() < 5]
    assert L["live"] == "2026-12-22" and L["first"] == ["AAPL", "MSFT"] and [x[0] for x in L["days"]] == [x.isoformat() for x in weekdays]
    assert L["days"][-2:] == [["2026-12-21", "MSFT", 90.0, [], []], ["2026-12-22", "NVDA", 85.0, [["NVDA", 2, 85.0]], [["MSFT", 3, 80.0]]]]
    assert "2026-12-22: in NVIDIA (#2, $85.0 B), out Microsoft (#3, $80.0 B)" in rep
    assert '"log":' + json.dumps(L, separators=(",", ":")) in page()
    before = open(d / "log.json").read()
    go(d, px, size=2)   # a backup run for the same close
    assert open(d / "log.json").read() == before


def read_feed(text):
    """The events of a calendar file as dicts, with the rules of the format checked on the way."""
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    assert max(len(line.encode()) for line in text.split("\r\n")) <= 75
    lines, out = text.replace("\r\n ", "").split("\r\n")[:-1], []
    assert lines[:2] == ["BEGIN:VCALENDAR", "VERSION:2.0"] and lines[-1] == "END:VCALENDAR"
    for line in lines[1:-1]:
        if line == "BEGIN:VEVENT":
            out.append({})
        elif out and line != "END:VEVENT":
            k, v = line.split(":", 1)
            assert k not in out[-1], line
            out[-1][k] = v
    return out


def test_calendar_feed():
    import unlocks
    u = "https://example.com/" + "long-path-" * 12
    C = {"ANT": {"ev": [{"k": "unlock", "d": "2027-02-18", "w": "About Feb 18, 2027", "e": 1, "n": 1699.6, "x": "Release, after results; all holders", "u": u},
                        {"k": "unlock", "d": "2027-01-05", "n": 303, "x": "Second release", "u": u},
                        {"k": "issue", "d": "2027-03-31", "w": "Q1 2027", "n": 5, "x": "A span has no day", "u": u},
                        {"k": "issue", "d": "9999-01-01", "w": "If targets are met", "e": 1, "n": 5, "x": "Neither has a condition", "u": u},
                        {"k": "issue", "d": "2027-04-01", "n": None, "x": "No number yet", "u": u}]},
         "OR.PA": {"ev": [{"k": "buyback", "d": "2027-01-05", "n": 0.45, "x": "Offer closed", "u": u}]},
         "GONE": {"ev": [{"k": "issue", "d": "2027-01-06", "n": 1, "x": "Not on the page", "u": u}]}}
    text = unlocks.feed(C, {"ANT": "Anthropic", "OR.PA": "L\u2019Or\u00e9al, S.A."}, dt.date(2026, 12, 24))
    a, b, c = read_feed(text)
    assert [e["DTSTART;VALUE=DATE"] for e in (a, b, c)] == ["20270105", "20270105", "20270218"] and c["DTEND;VALUE=DATE"] == "20270219"
    assert a["SUMMARY"] == "Anthropic: 303 million shares unlock" and b["SUMMARY"] == "L\u2019Or\u00e9al\\, S.A.: 0.45 million shares bought back"
    assert c["SUMMARY"] == "Anthropic: 1.7 billion shares unlock (about Feb 18\\, 2027)" and c["DESCRIPTION"].startswith("Release\\, after results\\; all holders\\nThis day is an estimate")
    assert (a["STATUS"], c["STATUS"]) == ("CONFIRMED", "TENTATIVE") and u in a["DESCRIPTION"] and a["DTSTAMP"] == "20261224T000000Z"
    # An event that gets another day keeps its id, so a calendar moves it and shows no second one.
    C["ANT"]["ev"][0] = {**C["ANT"]["ev"][0], "d": "2027-02-11", "w": None, "e": None}
    assert c["UID"] in [e["UID"] for e in read_feed(unlocks.feed(C, {"ANT": "Anthropic"}, dt.date(2027, 2, 9)))]


def test_calendar_of_the_stored_events():
    import shares, unlocks
    C = shares.load(os.path.join(ROOT, "data", "shares.json"))
    ev = read_feed(unlocks.feed(C, {t: t for t in C}, dt.date(2026, 12, 24)))
    assert len({e["UID"] for e in ev}) == len(ev) == sum(1 for c in C.values() for e in c.get("ev", []) if e.get("n") and shares.day_known(e)) > 80
    # The page gets a mark on every event without a day, and the stored file stays as it is.
    page = shares.page(C, set(C), dt.date(2025, 10, 31), "2026-12-24")
    assert {e["w"] for c in page.values() for e in c.get("ev", []) if e.get("o")} >= {"Q1 2026", "By December 2027", "No fixed date"}
    assert not any("o" in e for c in C.values() for e in c.get("ev", []))


def test_every_run_writes_the_calendar(tmp_path):
    px = {"AAPL": flat(100), "MSFT": flat(90)}
    d = world(tmp_path, dict.fromkeys(px, 1000), px)
    C = json.load(open(d / "shares.json"))
    C["MSFT"].update(ev=[{"k": "unlock", "d": "2027-01-05", "n": 40, "x": "End of a lockup", "u": "https://example.com/a"}], fd={"n": 1000, "how": "a test"})
    json.dump(C, open(d / "shares.json", "w"))
    for flags in (("--intraday",), ()):
        (d / "site" / "unlocks.ics").unlink(missing_ok=True)
        go(d, px, now=dt.datetime(2026, 12, 22, 17 if flags else 22, tzinfo=dt.timezone.utc), flags=flags)
        assert [e["SUMMARY"] for e in read_feed(open(d / "site" / "unlocks.ics", newline="").read())] == ["Microsoft: 40 million shares unlock"]
    assert 'id="tab-unlocks"' in open(d / "site" / "index.html").read()


# Sales and profit from the reports, and the ratios built on them.
def book(*rows, **more):
    """One company as data/results.json holds it. Every row links to the first page."""
    return {"cur": "USD", "names": ["Sales", None, "Profit"], "p": [[*r, 0] for r in rows], "u": ["https://example.com/report"], **more}


def test_last_12_months_from_a_year_and_two_parts():
    import results as R
    y24, y25 = ["2024-01-01", "2024-12-31", 100, 20, 10], ["2025-01-01", "2025-12-31", 110, 22, 12]
    p24, p25, p26 = (["%d-01-01" % y, "%d-09-30" % y, *v] for y, v in ((2024, (70, 14, 7)), (2025, (80, 16, 8)), (2026, (100, 21, 10))))
    x = R.last12(book(y24, y25, p24, p25, p26))
    assert (x["rev"], x["op"], x["ni"], x["to"]) == (130, 27, 14, "2026-09-30")
    assert x["rg"] == round((130 / 110 - 1) * 100, 1) and x["ng"] == round((14 / 11 - 1) * 100, 1)   # the 12 months before: 100 + 80 - 70
    assert R.last12(book(y24, y25))["rev"] == 110 and R.last12(book(y24, y25))["rg"] == 10
    # A later report shows last year without a business that was sold. The sum needs the figures of that time,
    # and growth the ones that compare like with like.
    x = R.last12(book(y24, y25, ["2025-01-01", "2025-09-30", 60, 12, 6], p26, first=[p24, p25], part=1))
    assert (x["rev"], x["op"], x["ni"]) == (130, 27, 14) and x["gm"] == 9
    assert x["rg"] == round((100 / 60 - 1) * 100, 1) and x["ng"] == round((10 / 6 - 1) * 100, 1)


def test_last_12_months_with_odd_calendars():
    import results as R
    # Years of 52 and 53 weeks: the last Saturday of September, and quarters of 13 weeks.
    x = R.last12(book(["2024-09-29", "2025-09-27", 416, 133, 112], ["2025-09-28", "2025-12-27", 124, 42, 36], ["2025-09-28", "2026-09-26", 450, 150, 120],
                      ["2023-10-01", "2024-09-28", 391, 123, 94], ["2024-09-29", "2024-12-28", 120, 40, 34], ["2026-09-27", "2026-12-26", 130, 45, 40]))
    assert (x["rev"], x["ni"], x["to"]) == (450 + 130 - 124, 120 + 40 - 36, "2026-12-26")
    # Quarters of 12 weeks with one of 16 or 17: PepsiCo and Costco report 12, 24 and 36 weeks.
    x = R.last12(book(["2024-01-01", "2024-12-28", 92, 13, 9], ["2024-01-01", "2024-09-07", 64, 9, 7], ["2025-01-01", "2025-12-27", 94, 14, 10],
                      ["2025-01-01", "2025-09-06", 65, 8, 6], ["2025-12-28", "2026-09-05", 69, 10, 8]))
    assert (x["rev"], x["op"], x["ni"], x["to"]) == (94 - 65 + 69, 14 - 8 + 10, 10 - 6 + 8, "2026-09-05") and x["rg"] == round((98 / 93 - 1) * 100, 1)
    # A company that has printed no full year yet: four quarters in a row.
    q = [["2025-10-01", "2025-12-31", 1, None, -1], ["2026-01-01", "2026-03-31", 2, None, -1], ["2026-04-01", "2026-06-30", 3, None, 1], ["2026-07-01", "2026-09-30", 4, None, 2]]
    x = R.last12(book(*q))
    assert (x["rev"], x["op"], x["ni"], x["rg"]) == (10, None, 1, None)
    assert R.last12(book(*q[1:]))["rev"] is None   # nine months are no year
    # Growth from or to a loss means nothing.
    x = R.last12(book(["2024-01-01", "2024-12-31", 100, 1, -5], ["2025-01-01", "2025-12-31", 120, 1, 5]))
    assert x["rg"] == 20 and x["ng"] is None


def test_dividends_of_one_round():
    import ratios as R
    d = dt.date
    quarters = [(d(2025, 11, 10), .25), (d(2026, 2, 9), .25), (d(2026, 5, 11), .26), (d(2026, 8, 10), .26), (d(2026, 11, 9), .26)]
    total = lambda l, day=TUESDAY: round(sum(v for _, v in R.paid(l, day)), 2)
    assert [total(quarters, day) for day in (d(2026, 11, 8), TUESDAY)] == [1.02, 1.03]                 # never five quarters
    assert R.paid(quarters, TUESDAY)[-1][0] == d(2026, 11, 9)
    assert total([(d(2025, 4, 25), 3), (d(2026, 5, 4), 4), (d(2026, 9, 1), 1)]) == 5                   # a year and a special one
    assert total([(d(2025, 1, 6), 1), (d(2025, 7, 13), 2), (d(2025, 12, 15), 1.1), (d(2026, 7, 10), 2.1), (d(2026, 10, 9), 1.2)]) == 3.3   # an earlier half-year date
    assert total([(d(2025, 5, 20), 5), (d(2026, 3, 30), 6)]) == 6                                      # an earlier yearly date
    assert R.paid([(d(2025, 10, 1), 9)], TUESDAY) == [] == R.paid([], TUESDAY)                         # stopped, and never paid


def test_dividends_from_another_listing_and_one_large_payment():
    import ratios as R
    d = dt.date
    rows = [{"t": "TM", "k": "co", "pl": 200, "p": 200}, {"t": "TTE", "k": "co", "pl": 80, "p": 80, "dv": 4, "dn": 4, "xd": "2026-09-30"},
            {"t": "COST", "k": "co", "pl": 1000, "p": 1000}]
    cost = [(d(2026, 2, 6), 1), (d(2026, 5, 1), 1), (d(2026, 8, 7), 1), (d(2026, 10, 30), 1), (d(2026, 11, 24), 30)]
    R.put(rows, {}, {"TM": [], "TTE": [(d(2026, 9, 30), 1)], "COST": cost}, "VOO", TUESDAY,
          {"TM": (3000, [(d(2026, 3, 30), 45), (d(2026, 9, 29), 45)]), "TTE": (None, None)})
    assert [(r["dy"], r["dn"], r["xd"], r.get("dx")) for r in rows] == [
        (3, 2, "2026-09-29", None), (5, 4, "2026-09-30", None), (3.4, 5, "2026-11-24", ["2026-11-24", 88])]


def test_beta_is_the_slope_of_weekly_moves():
    import ratios as R
    market, twice, still, day, m, t = [], [], [], dt.date(2025, 1, 3), 100.0, 100.0
    rnd = random.Random(1)
    while day <= dt.date(2026, 12, 18):
        x = rnd.uniform(-.03, .03)
        m, t, day = m * (1 + x), t * (1 + 2 * x), day + dt.timedelta(days=7)
        market.append((day, m)); twice.append((day, t)); still.append((day, 50))
    assert R.beta(twice, market) == 2 and R.beta(market, market) == 1 and R.beta(still, market) == 0
    assert R.beta(twice[-40:], market) is None   # less than a year of trading


def test_yahoo_dividends_come_with_the_closes(monkeypatch):
    ts = lambda y, m, d: int(dt.datetime(y, m, d, 14, 30, tzinfo=dt.timezone.utc).timestamp())
    body = {"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/New_York"}, "timestamp": [ts(2026, 12, 15), ts(2026, 12, 16)],
            "events": {"dividends": {"b": {"amount": 0.26, "date": ts(2026, 11, 9)}, "a": {"amount": 0.25, "date": ts(2026, 8, 10)}}},
            "indicators": {"quote": [{"close": [100.0, 105.0]}]}}]}}
    asked = []
    monkeypatch.setattr(S, "_get", lambda url, **k: asked.append(url) or json.dumps(body))
    S.DIVIDENDS.clear()
    assert len(S.yahoo_chart("AAPL")) == 2 and "events=div" in asked[0]
    assert S.DIVIDENDS == {"AAPL": [(dt.date(2026, 8, 10), 0.25), (dt.date(2026, 11, 9), 0.26)]}
    del body["chart"]["result"][0]["events"]
    S.yahoo_chart("BRK-B")
    assert S.DIVIDENDS["BRK-B"] == []    # asked, and it pays none
    monkeypatch.setattr(S, "_get", lambda url, **k: "")
    S.yahoo_chart("MSFT")
    assert "MSFT" not in S.DIVIDENDS     # nobody answered
    S.DIVIDENDS.clear()


def test_run_works_out_the_ratios(tmp_path, monkeypatch):
    px = {"AAPL": flat(200, 210), "SIE.DE": flat(100, 110), "NEW": flat(50), "EURUSD=X": flat(1.2, 1.25)}
    year, before = ["2025-07-01", "2026-06-30"], ["2024-07-01", "2025-06-30"]
    d = world(tmp_path, {"AAPL": 1000, "SIE.DE": 800, "NEW": 10}, px, results={
        "AAPL": book([*before, 50000, None, 8000], [*year, 60000, None, 10000]),
        "SIE.DE": book([*before, 70000, 9000, 9500], [*year, 80000, 10000, -400], cur="EUR", why=[year[1], "One bad deal."])},
        profiles={"AAPL": {"hq": "Here", "sec": "Technology", "u": {"hq": "https://example.com"}}})
    D = json.load(open(d / "data.json"))
    for r in D["rows"]:
        r.update(fpe=30, pe=99, ped="Dec 11", vq="Dec 11", earn=5, ceo="Old Name", ipo="Dec 12, 1980", beta=9)
    json.dump({**D, "meta": {}, "xchk": {"n": 1}}, open(d / "data.json", "w"))
    div = {"AAPL": [(dt.date(2026, 11, 9), 2.1)], "SIE.DE": [(dt.date(2026, 2, 13), 5.5)]}
    paid = lambda s: S.DIVIDENDS.update({s: div[s]} if s in div else {}) or px.get(s, [])
    import refresh
    argv, sys.argv = sys.argv, ["refresh.py", str(d)]
    try:
        importlib.reload(refresh)
        refresh.main(sources=[("yahoo", paid)], now=NOW)
    finally:
        sys.argv = argv
    D = json.load(open(d / "data.json"))
    rows, rep = {r["t"]: r for r in D["rows"]}, open(d / "site" / "report.txt").read()
    a, s = rows["AAPL"], rows["SIE.DE"]
    assert (a["rev"], a["ni"], a["pe"], a["rg"], a["ng"], a["to"]) == (6e10, 1e10, 21, 20, 25, "2026-06-30") and "op" not in a and "bc" not in a
    assert (s["rev"], s["op"], s["ni"], s["bc"], s["bx"]) == (1e11, 1.25e10, -5e8, "EUR", 1.25) and "pe" not in s and "ng" not in s
    assert s["why"] == "One bad deal." and "why" not in a
    assert (a["dy"], a["xd"], s["dy"]) == (1, "2026-11-09", 5)
    assert "no reported figures: 1: NEW" in rep and "no profile: 2: " in rep
    # Nothing of the old source stays, and the names keep what the profile says.
    old = {"fpe", "ped", "vq", "earn", "ipo"}
    assert not any(old & set(r) for r in rows.values()) and "xchk" not in D and (a["hq"], a.get("ceo")) == ("Here", None) and a.get("beta") != 9
    # The next run hears nothing about dividends. The yield follows the price from the stored dividend.
    S.DIVIDENDS.clear()
    later, _, _ = go(d, {t: s + [(dt.date(2026, 12, 23), s[-1][1] / 1.05)] for t, s in px.items()}, now=NOW + dt.timedelta(days=1))
    assert later["AAPL"]["dy"] == 1.05 and later["AAPL"]["pe"] == 20


def test_stored_reports_and_profiles_are_complete():
    import results as R
    text = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()
    B, P, page = json.loads(text("data", "results.json")), json.loads(text("data", "profiles.json")), text("data", "template.html")
    rows = json.loads(text("data", "data.json"))["rows"] + json.loads(text("data", "watch.json"))["rows"]
    co, etf = ({r["t"] for r in rows if r["k"] == k} for k in ("co", "etf"))
    assert set(B) == co and set(P) == co | etf, (co ^ set(B), (co | etf) ^ set(P))
    for t, b in B.items():
        assert all(u.startswith("https://") for u in b["u"]) and len(b.get("names", [0] * 3)) == 3, t
        for p in b["p"] + b.get("first", []):
            assert len(p) == 6 and R.day(p[0]) < R.day(p[1]) and 80 < R.length(p) < 380 and b["u"][p[5]], (t, p)
            assert p[2] is None or p[2] > 0 and all(v is None or abs(v) < 100 * p[2] for v in p[3:5]), (t, p)
        x = R.last12(b)
        assert x["rev"] and x["ni"] is not None and x["u"] and x["rg"] is not None, (t, x)
        assert "next" not in b, t      # the next day stands in earnings.json
        assert "why" not in b or b["why"][0] == x["to"] and len(b["why"]) == 2, t    # a new report needs a new sentence, or none
    hues = set(re.findall(r'"?([A-Z][A-Za-z ]+)"?:\d', re.search(r"const HUE = \{(.+?)\}", page).group(1)))
    for t in co:
        p = P[t]
        assert all(p.get(k) for k in ("hq", "ceo", "sec", "ind", "ex", "u")) and p["sec"] in hues, (t, p.get("sec"), hues)
        assert "emp" not in p or p["emp"] > 0 and p["u"].get("emp"), t
        assert "empd" not in p or re.fullmatch(r"202\d", p["empd"]) or R.day(p["empd"]) > dt.date(2024, 1, 1), t
    assert all(u.startswith("https://") for p in P.values() for u in p.get("u", {}).values())
    # The figures come from the companies' own reports now, and none of the old source may come back.
    assert not any("stockanalysis" in text(*f).lower() for f in (("data", "template.html"), ("data", "results.json"), ("data", "profiles.json"), ("data", "watch.json"), ("data", "facts.json")))


def test_a_report_that_is_overdue_is_named():
    import results as R
    rows = [{"t": "A", "n": "A", "k": "co", "m": 1000e6}]
    B = {"A": book(["2025-01-01", "2025-12-31", 100, 10, 5])}
    assert R.put(rows, B, {}, dt.date(2026, 6, 1)) == [] and rows[0]["pe"] == 200
    assert R.put(rows, B, {}, dt.date(2026, 9, 1)) == ["a newer report should be out: 1: A (2025-12-31)"]


def test_an_exchange_rate_that_is_missing_today_stays():
    import results as R
    rows, day = [{"t": "A", "n": "A", "k": "co", "m": 1000e6}], dt.date(2026, 6, 1)
    B = {"A": book(["2025-01-01", "2025-12-31", 100, 10, 5], cur="CAD")}
    assert R.put(rows, B, {}, day) == ["no reported figures: 1: A"] and "pe" not in rows[0]
    R.put(rows, B, {"CAD": .5}, day)
    assert rows[0]["pe"] == 400 and rows[0]["bx"] == .5
    assert R.put(rows, B, {}, day) == [] and rows[0]["pe"] == 400       # nobody answered: the rate of the last run
    B["A"]["cur"] = "AUD"
    assert R.put(rows, B, {}, day) == ["no reported figures: 1: A"]     # another currency needs its own rate


def test_logos_are_plain_pictures():
    L = json.load(open(os.path.join(ROOT, "data", "logos.json"), encoding="utf-8"))
    assert set(L["svg"]) == set(L["from"]) and len(L["svg"]) >= 90
    for t, v in L["svg"].items():
        assert v.startswith("data:image/webp;base64,") or v.startswith("<svg") and "xmlns" in v[:600], t
        assert not re.search(r"<script|<foreignObject|\son\w+=|href=\"https?:", v, re.I), t
