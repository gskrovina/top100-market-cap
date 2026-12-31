"""The weekly look at large companies that the site does not follow."""
import datetime as dt, json, os

from test_refresh import ROOT, S   # this import also makes scripts/ known
import refresh
import scan as SCAN

DAYS = [dt.date(2026, 3, 2) + dt.timedelta(days=i) for i in range(5)]
LINE = [("A", 300e9), ("B", 200e9)]


def test_the_stored_names_are_not_followed_yet():
    W, D = SCAN.load(os.path.join(ROOT, "data", "scan.json")), json.load(open(os.path.join(ROOT, "data", "data.json")))
    watch = json.load(open(os.path.join(ROOT, "data", "watch.json")))
    held = {r["t"] for r in D["rows"] + watch["rows"]}
    assert len(W["names"]) > 250 and not held & set(W["names"]), held & set(W["names"])
    assert all(n and t == t.strip() for t, n in W["names"].items())


def test_a_name_near_rank_100_is_reported(tmp_path):
    W = {"names": {"BIG.PA": "Big", "MID": "Mid", "LOW": "Low", "GONE": "Gone"}}
    got = {"BIG.PA": (190e9, "EUR"), "MID": (181e9, "USD"), "LOW": (179e9, "USD")}
    said = SCAN.words(W, got, {"EUR": 1.1, "USD": 1}.get, LINE, 2)
    assert W["near"] == [["BIG.PA", 104.5], ["MID", 90.5]]
    assert said == ["not followed: 3 of 4 large companies read. At 90% of rank 2 or more: Big 104%, Mid 90%, no answer for GONE"]
    # The file keeps percentages and no values.
    W["read"] = "2026-03-06"
    SCAN.save(W, tmp_path / "scan.json")
    assert SCAN.load(tmp_path / "scan.json") == W and "190" not in (tmp_path / "scan.json").read_text()


def test_a_second_try_for_a_name_without_an_answer():
    asked = []

    def fetch(t):
        asked.append(t)
        if t == "B" and asked.count("B") == 1:
            raise OSError
        return None if t == "C" else (5.0, "USD")
    assert SCAN.read(["A", "B", "C"], fetch) == {"A": (5.0, "USD"), "B": (5.0, "USD")}
    assert sorted(asked) == ["A", "B", "B", "C", "C"]


def test_the_look_back_uses_the_share_count_of_the_day():
    """X was worth more than rank 2 on two days. It had three quarters of its shares then, so with the right count it was not in the list."""
    W, got = {"names": {"X": "Ex", "Y": "Why"}}, {"X": (100e9, "USD"), "Y": (100e9, "USD")}
    closes = {"X": [25, 25, 22, 12, 10], "Y": [21, 10, 10, 10, 10]}
    ranking = lambda d: LINE
    count = {"X": (1000.0, {DAYS[0].isoformat(): 750.0, DAYS[2].isoformat(): 750.0}), "Y": (1000.0, {DAYS[0].isoformat(): 1000.0})}
    now = lambda c, d=None: 1
    said = lambda fetch: SCAN.lookback(W, got, lambda t: list(zip(DAYS, closes[t])), now, ranking, DAYS, 2, fetch)
    lines = said(lambda t: count[t])
    assert lines[0] == "followed list against 2 other companies, from 2026-03-02 on: 1 were in the top 2 on a past day"
    assert lines[1:] == ["  Why (Y): best #2 on 2026-03-02, 1 of 5 closes from 2026-03-02 to 2026-03-02, share count then +0.0%"]
    # Without a dated count the one of today has to do, and the line says so.
    assert "Ex (X): best #2 on 2026-03-02, 3 of 5 closes" in "\n".join(said(lambda t: 1 / 0)) and "count of today" in said(lambda t: 1 / 0)[1]


def test_the_check_runs_once_a_week_and_on_every_branch(tmp_path, monkeypatch):
    path, now = tmp_path / "scan.json", dt.datetime(2026, 3, 6, 22, tzinfo=dt.timezone.utc)
    SCAN.save({"names": {"X": "Ex"}, "read": "2026-03-01"}, path)
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    monkeypatch.setattr(refresh, "SIZE", 2)
    monkeypatch.setattr(SCAN, "read", lambda names: {"X": (195e9, "USD")})
    look = lambda when: refresh.look_around(str(path), lambda d: LINE, DAYS[-1], DAYS, {}, [], when)
    assert look(now) == [] and SCAN.load(path)["read"] == "2026-03-01"          # five days later
    assert look(now + dt.timedelta(days=3))[0].endswith("Ex 98%") and SCAN.load(path)["read"] == "2026-03-09"
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setattr(SCAN, "lookback", lambda *a: ["looked back"])
    assert look(now + dt.timedelta(days=4))[-1] == "looked back"
    # When Yahoo gives no answer at all, the next close run asks again.
    monkeypatch.setattr(SCAN, "read", lambda names: {})
    assert "no answer" in look(now + dt.timedelta(days=30))[0] and SCAN.load(path)["read"] == "2026-03-10"
