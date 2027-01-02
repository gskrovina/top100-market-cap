#!/usr/bin/env python3
"""Rebuild the Top 100 page and the widget feed from daily closes.

Usage: python scripts/refresh.py DIR [--intraday]
  DIR holds data.json, history.json, shares.json, facts.json, watch.json, results.json, sec.json,
  profiles.json and template.html. The script rewrites data.json, history.json (every daily close,
  see history.py), shares.json (share counts, see shares.py), filings.json (new reports from the SEC,
  see filings.py) and log.json (entries and exits, see cutline.py). It writes DIR/site/index.html,
  DIR/site/widget-data.json, DIR/site/unlocks.ics (the calendar feed, see unlocks.py),
  DIR/site/report.txt and DIR/site/coverage.json.
  People edit facts.json and watch.json (see worth.py), results.json (sales and profit, see
  results.py), sec.json (see filings.py) and profiles.json (see profiles.py), and the script only
  reads them.

The results days have two files of their own (see earnings.py). People edit earnings.json, and a close
run rewrites releases.json. Every run writes DIR/site/earnings.ics, a calendar feed of these days.

Rules:
- Each name is read one at a time from a chain of sources (see sources.py): Yahoo
  query1, Yahoo query2, yfinance, Nasdaq, CoinGecko. The first source with a close for
  the exchange's last session wins. One failed name never stops the run.
- Only closed sessions count. A run during market hours keeps the previous close.
- A company's value is its share count x its close x the exchange rate, worked out again in
  every run (see worth.py). No value is built on the value before it.
- More companies are followed than the page shows. The page takes the 100 largest of them, so
  a company enters or leaves the list by itself.
- Each move is measured inside one source: the new close against that same source's
  close on the held date. Mixing two providers' price levels never moves a figure.
- A move above 25% needs a second source family to agree within 2% before it is used, and so
  does an exchange rate that moves more than 3%. A jump that lasts for a second session is used
  without one, because some markets have no second source.
- A name with no fresh close keeps its older values and date, and the page names it.
- Sales and profit come from the companies' own reports. People enter them, and a close run adds the
  new reports of most US companies by itself (see filings.py). P/E, yield and beta are worked out again
  in every run from those reports, the closes and the dividends that come with the closes (see ratios.py).
- --intraday builds the page from live prices during market hours. It reads the saved
  closes but never writes data.json or history.json, so the evening close run stays the record.
"""
import copy, functools, json, os, sys, datetime as dt
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import counts as COUNTS
import cutline as CUT
import daily as DAILY
import earnings as EARNINGS
import filings as FILINGS
import found as FOUND
import history as HIST
import notes as NOTES
import pages as PAGES
import profiles as PROFILES
import ratios as RATIOS
import reasons as WHY
import results as RESULTS
import scan as SCAN
import shares as SHARES
import sources as S
import unlocks as UNLOCKS
import worth as WORTH

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
DIR = ARGS[0] if ARGS else "."
INTRADAY = "--intraday" in sys.argv[1:]
ET = __import__("zoneinfo").ZoneInfo("America/New_York")
SITE = os.path.join(DIR, "site")
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SYM = {"GOLD": "GC=F", "SILVER": "SI=F", "PLAT": "PL=F", "BTC": "BTC-USD"}
FX = {".SR": "SAR", ".SS": "CNY", ".SZ": "CNY", ".HK": "HKD", ".SW": "CHF", ".PA": "EUR", ".DE": "EUR",
      ".MC": "EUR", ".AS": "EUR", ".MI": "EUR", ".NS": "INR", ".AX": "AUD", ".AE": "AED", ".KS": "KRW",
      ".T": "JPY", ".L": "GBP", ".TO": "CAD", ".TW": "TWD", ".CO": "DKK", ".ST": "SEK"}
FAMILY = {"yahoo": "yahoo", "yahoo2": "yahoo", "yfinance": "yahoo", "nasdaq": "nasdaq", "coingecko": "coingecko", "frankfurter": "frankfurter"}
BIG_MOVE = 0.25
BIG_RATE = 0.03
GAP_DAYS = 10
MIN_UPDATED = 0.5
COVERAGE_TARGET = 95
SIZE = 100
MARKET = "VOO"   # the S&P 500 fund that beta is measured against
LIST_READ = "2026-12-11"   # the close behind the totals for all listed companies in data.json


def short(d): return f"{MON[d.month-1]} {d.day}"
def long(d): return f"{MON[d.month-1]} {d.day}, {d.year}"
def full(d): return f"{DAYS[d.weekday()]}, {long(d)}"


def cur_of(t):
    for suf, c in FX.items():
        if t.endswith(suf):
            return c
    return "USD"


def at_or_before(ser, d):
    best = None
    for day, v in ser:
        if day <= d:
            best = (day, v)
        else:
            break
    return best


def fill_gaps(ser, stored):
    """Add recent stored closes for sessions the source skipped.

    Right after the bell a source can list today and still miss the session before. Its
    older close would then stand in for the missing one, and a 2-day move would be read
    as one day. A stored close far from its neighbor (a split) is left out.
    """
    have, last = {d for d, _ in ser}, ser[-1][0]
    add = []
    for d, v in stored.items():
        near = at_or_before(ser, d) if d not in have and last - dt.timedelta(days=GAP_DAYS) <= d < last else None
        if near and abs(v / near[1] - 1) <= BIG_MOVE:
            add.append((d, v))
    return sorted(ser + add), sorted(d for d, _ in add)


def open_today(rows, srcs, now):
    """True when one of the largest US companies has a price of today. On a holiday in New York none has one."""
    us = [t for t in (SYM.get(r["t"], r["t"]) for r in rows if r["k"] == "co") if S.suffix(t) == ""][:3]
    return any(ser and ser[-1][0] == now.astimezone(ET).date() for ser in (S.fetch(t, srcs, now)[1] for t in us))


def other_family(sym, fam, now, sources):
    """A series from a source outside `fam`, for a second opinion."""
    srcs = [x for x in sources if FAMILY[x[0]] != fam]
    name, ser, _ = S.fetch(sym, srcs, now)
    return name, ser


def ratio_in(ser, pd, close_day, close):
    then = at_or_before(ser, pd)
    return (close / then[1]) if then else None


def settled(ser, held, limit):
    """True when the source has two sessions after `held` at about one level. A jump that lasts is real."""
    later = [v for d, v in ser if held and d > held]
    return len(later) > 1 and abs(later[-1] / later[-2] - 1) <= limit


def read_rate(c, stored, srcs, now, log):
    """[(day, US dollars for one unit of c), ...]. A large jump from the last stored rate needs a second source."""
    sym = c + "USD=X"
    if c in S.PEGGED:
        return [(dt.date(2000, 1, 1), S.PEGGED[c])]
    name, ser, _ = S.fetch(sym, srcs, now)
    if not stored:
        return ser
    if not ser:
        log.append(f"no rate for {c}, used the one of {max(stored)}")
        return sorted(stored.items())
    old, (day, new) = stored[max(stored)], ser[-1]
    if abs(new / old - 1) > BIG_RATE:
        n2, s2 = other_family(sym, FAMILY[name], now, srcs)
        r2 = at_or_before(s2, day) if s2 else None
        if r2 and abs(r2[1] / new - 1) < 0.01:
            log.append(f"confirmed {c}: rate {new:.6g} matches {n2}")
        elif settled(ser, max(stored), BIG_RATE):
            log.append(f"confirmed {c}: rate {new:.6g} against {old:.6g} before, for a second day")
        else:
            log.append(f"rejected {c}: rate {new:.6g} against {old:.6g} before, not confirmed by a second source")
            return [x for x in ser if abs(x[1] / old - 1) <= BIG_RATE] or sorted(stored.items())
    return ser


def top(rows):
    return sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"])[:SIZE]


def ranking(rows, past, snap):
    """A function from a day to [(ticker, value), ...], largest first. The latest close takes the values on
    the page. An earlier day takes the closes and share counts of that day, like the date picker does.
    A company without closes takes the last value that a person entered up to that day ("values" in facts.json)."""
    def value(r, day):
        if day == snap and (r.get("pd") or "") <= snap.isoformat():
            return r["m"]
        if not past.H["px"].get(r["t"]):
            return day.isoformat() < (r.get("pd") or "") and WORTH.typed(past.F, r["t"], day) or r["m"]
        return past.at_close(r["t"], day)
    return lambda day: sorted(((r["t"], v) for r in rows if r["k"] == "co" and (v := value(r, day))), key=lambda x: (-x[1], x[0]))


def value_all(rows, C, F, closes, H, fx, log):
    """Share count x close x exchange rate for every company with a count, block by block."""
    start = dt.date.fromisoformat(H["start"])
    def usd(sym, day, close):
        c = cur_of(sym)
        rate = (day, 1) if c == "USD" else at_or_before(fx.get(c) or [], day)
        return close * rate[1] * (0.01 if sym.endswith(".L") else 1) if rate else None
    for r in rows:
        t, c = r["t"], C.get(r["t"])
        main = usd(t, dt.date.fromisoformat(r["pd"]), r["pl"]) if r["k"] == "co" and c and r.get("pl") else None
        if not main:
            continue
        parts = []
        for sym, n, per, name in WORTH.split(t, c["now"][1], c, F):
            p = main
            if sym != t:
                ser = closes.get(sym) or sorted(HIST.decode(H["px"].get(sym, ""), start).items())
                p = usd(sym, *ser[-1]) if ser else None
                if not p:
                    log.append(f"no close for {sym}: {r['n']} is valued at its {t} price")
                    p = main / c.get("r", 1) * per
                elif (dt.date.fromisoformat(r["pd"]) - ser[-1][0]).days > GAP_DAYS:
                    log.append(f"old close for {sym}: {ser[-1][0]}")
            parts.append([sym, name, round(n, 4), round(p, 6)])
        m, before = sum(n * p for _, _, n, p in parts) * 1e6, r["m"]
        if abs(m / before - 1) > (0.05 if r.get("ls") else 0.01):
            log.append(f"value {t}: ${m / 1e9:.1f} B from count and price, ${before / 1e9:.1f} B before")
        r["m"] = round(m)
        if len(parts) > 1:
            r["ls"] = parts
            r["v"] = round(m / 1e6 / (c["now"][1] / c.get("r", 1)), 6)   # an average share, in units of the main listing


def set_years(rows, snap, closes, past, log):
    """The change since the end of last year, and one bar per year. The last bar is the latest value.
    Last year's bar of a company is count x price as well, so that it agrees with the daily values."""
    end, moved = dt.date(snap.year - 1, 12, 31), []
    for r in rows:
        t, ser, h = r["t"], closes.get(r["t"]), r.get("h")
        if ser:
            ref = at_or_before(ser, end)
            r["ytd"] = round((ser[-1][1] / ref[1] - 1) * 100, 2) if ref and (end - ref[0]).days <= GAP_DAYS else None
        elif (r.get("pd") or "") <= end.isoformat():
            r["ytd"] = None
        v = past.at_close(t, end) if r["k"] == "co" else None
        if v:
            was = dict(map(tuple, h or [])).get(end.year)
            if was and abs(v / was - 1) > 0.02:
                moved.append((abs(v / was - 1), f"{t} ${v / 1e9:.1f} B, before ${was / 1e9:.1f} B"))
            h = r["h"] = [x for x in h or [] if x[0] < end.year] + [[end.year, round(v)]] + [x for x in h or [] if x[0] > end.year]
        if h and h[-1][0] < snap.year:
            h.append([snap.year, r["m"]])
        elif h:
            h[-1][1] = r["m"]
    if moved:
        moved.sort(reverse=True)
        log.append(f"end of {end.year} from count and price: {len(moved)} value{'s' if len(moved) > 1 else ''} moved by more than 2%, the most {', '.join(x for _, x in moved[:3])}")


def look_around(path, order, snap, sessions, fx, srcs, now):
    """Once a week, compare the large companies that nobody follows with rank 100 (see scan.py). A push to a branch always does it,
    and it looks at the past sessions as well."""
    W, today, push = SCAN.load(path), now.astimezone(ET).date(), os.environ.get("GITHUB_EVENT_NAME") == "push"
    if not push and W.get("read") and (today - dt.date.fromisoformat(W["read"])).days < SCAN.EVERY_DAYS:
        return []
    more = {}
    def rate(c, day=snap):
        if c == "USD" or c in S.PEGGED:
            return S.PEGGED.get(c, 1)
        if c not in fx and c not in more:
            more[c] = S.fetch(c + "USD=X", srcs, now)[1]
        x = at_or_before(fx.get(c) or more.get(c) or [], day)
        return x and x[1]
    got = SCAN.read(W["names"])
    if not got:
        return ["not followed: no answer for any name in scan.json"]
    log = SCAN.words(W, got, rate, order(snap), SIZE)
    W["read"] = today.isoformat()
    SCAN.save(W, path)
    if push:
        log += SCAN.lookback(W, got, lambda t: S.closed_only(S.yahoo_chart(t) or S.yahoo_chart(t, "query2"), t, now), rate, order,
                             [d for d in sessions if CUT.START <= d <= snap], SIZE)
    return log


def since_close(rows, px, start, before, late):
    """Give a company "dc", the change of its price since the US close on `before`, where that differs from "d1", the change on its last day.

    It does when the exchange was closed today, or open on a day on which only New York was closed. The total of the list needs "dc",
    and chgOf() on the page reads it. `late` holds the companies whose newest price is missing."""
    for r in rows:
        r.pop("dc", None)
        if r["k"] != "co" or r["t"] in late or not r.get("pd") or not before:
            continue
        ser = sorted((d, v) for d, v in HIST.decode(px.get(r["t"], ""), start).items() if d.isoformat() <= r["pd"])
        ref = at_or_before(ser, before)
        dc = round((ser[-1][1] / ref[1] - 1) * 100, 2) if ref else None
        if dc is not None and (r.get("d1") is None or abs(dc - r["d1"]) > 0.02):   # the rest is rounding
            r["dc"] = dc


def main(sources=None, now=None):
    D = json.load(open(os.path.join(DIR, "data.json")))
    tpl = open(os.path.join(DIR, "template.html")).read()
    os.makedirs(SITE, exist_ok=True)
    now = now or dt.datetime.now(dt.timezone.utc)
    srcs = S.SOURCES if sources is None else sources
    S.LIVE = INTRADAY
    S.DIVIDENDS.clear()
    if INTRADAY and sources is None:
        # live prices come from Yahoo only; the other sources publish closes
        srcs = [x for x in srcs if FAMILY[x[0]] == "yahoo"]
    if INTRADAY and not open_today(D["rows"], srcs, now):
        S.LIVE = False   # New York is closed today, so each market counts with its last close
    log, done, used, kept, closes = [], [], Counter(), [], {}
    shares_path, hist_path = os.path.join(DIR, "shares.json"), os.path.join(DIR, "history.json")
    C, H, F = SHARES.load(shares_path), HIST.load(hist_path), WORTH.load(os.path.join(DIR, "facts.json"))
    B, filed_path = RESULTS.load(os.path.join(DIR, "results.json")), os.path.join(DIR, "filings.json")
    filed, printed_path = FILINGS.load(filed_path), os.path.join(DIR, "counts.json")
    N = COUNTS.load(printed_path)
    E, told_path = EARNINGS.load(os.path.join(DIR, "earnings.json")), os.path.join(DIR, "releases.json")
    told = EARNINGS.load(told_path)
    if not INTRADAY and sources is None:
        counts, prints, ask, sec = {}, {}, FILINGS.once(), FILINGS.load(os.path.join(DIR, "sec.json"))
        names, today = {r["t"]: r["n"] for r in D["rows"]}, now.astimezone(ET).date()
        log += FILINGS.refresh(filed, B, sec, names, today, get=ask, counts=counts, prints=prints)
        log += SHARES.reported(C, counts) + COUNTS.add(N, C, prints) + EARNINGS.refresh(told, E, sec, names, today, get=ask)
    B = FILINGS.merge(B, filed)
    members = [r["t"] for r in top(D["rows"])]
    new = WORTH.join(D, C, os.path.join(DIR, "watch.json"))
    if new:
        log.append(f"followed from now on: {len(new)} companies")
    WORTH.fix(D["rows"], F)
    log += PROFILES.put(D, PROFILES.load(os.path.join(DIR, "profiles.json")))
    syms = {r["t"]: SYM.get(r["t"], r["t"]) for r in D["rows"]}
    start = dt.date.fromisoformat(H["start"])
    for c in S.PEGGED:
        H["fx"].pop(c, None)
    fx = {c: read_rate(c, HIST.decode(H["fx"].get(c, ""), start), srcs, now, log)
          for c in sorted({cur_of(t) for t in list(syms) + WORTH.others(F)} | (RESULTS.currencies(B) | set(F["home"].values())) - {"USD"})}

    for r in D["rows"]:
        t = r["t"]; sym = syms[t]
        held = dt.date.fromisoformat(r["pd"]) if r.get("pd") else None
        name, ser, tried = S.fetch(sym, srcs, now, want=held)
        if not name:
            log.append(f"no data: {t} {r['n']} (tried " + ", ".join(f"{a} {b or 'none'}" for a, b in tried) + ")")
            WORTH.renew(r, F, log)
            continue
        last_day, close = ser[-1]
        if held and last_day < held and r.get("pl"):   # without "pl" the held date was typed by hand
            log.append(f"source older than held: {t} ({name} {last_day}, held {held})")
            # A source that lags a session still has the earlier closes for the history.
            closes[t] = ser + [(held, r["pl"])]
            kept.append(t); continue
        fam = FAMILY[name]
        stored = HIST.decode(H["px"].get(t, ""), start)
        if held and r.get("pl"):
            stored[held] = r["pl"]
        k = HIST.restated(stored, ser) if r["k"] in ("co", "etf") else 1
        if k != 1:
            f = SHARES.split_of(k)
            if f is None:
                log.append(f"rejected {t}: {name} has its earlier closes at {k:.4g} times the stored ones"); continue
            if f != 1:
                log.append(f"split {t}: {f:.4g} shares for each one")
            else:
                log.append(f"restated {t}: earlier closes times {k:.4g} (a spin-off or a bonus issue), share count kept until a new reading")
            if t in C and f != 1:
                SHARES.split(C[t], f)
            elif t in C:
                C[t]["sp"] = [last_day.isoformat(), round(1 / k, 6)]
            stored = {d: v * k for d, v in stored.items()}
            for x in ("pl", "p", "v", "dv"):
                if r.get(x): r[x] *= k
        ser, gaps = fill_gaps(ser, stored)
        if gaps:
            log.append(f"gap filled: {t} ({name} had no close for " + ", ".join(map(str, gaps)) + ")")
        # Base for the move: the exact close stored last time when it came from the same
        # family (rows written before sources were recorded came from Yahoo), otherwise
        # this source's own close on the held date.
        # A second reading of the held day corrects that close, so it is measured against
        # the stored one whichever source it came from.
        if r.get("pl") and held and (r.get("src", "yahoo") == fam or last_day == held):
            base = r["pl"]
        elif held:
            b = at_or_before(ser, held)
            if not b:
                log.append(f"no base close: {t} ({name} has nothing on or before {held})"); continue
            base = b[1]
        else:
            base = ser[-2][1]
        c = cur_of(t); scale = 0.01 if t.endswith(".L") else 1.0
        rate = 1.0
        if c != "USD":
            fs = fx.get(c) or []
            rate_now = at_or_before(fs, last_day)
            if not rate_now:
                log.append(f"no FX for {t}"); continue
            then = r.get("fxl") or (at_or_before(fs, held)[1] if held and at_or_before(fs, held) else None)
            rate = (rate_now[1] / then) if then else 1.0
        else:
            rate_now = None
        ratio_usd = (close / base) * rate
        if abs(ratio_usd - 1) > BIG_MOVE:
            n2, s2 = other_family(sym, fam, now, srcs)
            ok = False
            if s2 and held:
                c2 = at_or_before(s2, last_day)
                r2 = ratio_in(s2, held, last_day, c2[1]) if c2 and c2[0] == last_day else None
                ok = r2 is not None and abs(r2 * rate / ratio_usd - 1) < 0.02
            if not ok and not settled(ser, held, BIG_MOVE):
                log.append(f"rejected {t}: {name} move {ratio_usd:.2f}x not confirmed by a second source"); continue
            log.append(f"confirmed {t}: {name} move {ratio_usd:.2f}x " + (f"matches {n2}" if ok else "holds for a second session"))
        prev = ser[-2][1]
        if abs(close / prev - 1) > BIG_MOVE:
            log.append(f"note {t}: 1-day move {(close / prev - 1) * 100:.1f}% on {name}")
        # A company's price is its close in dollars. Metals and Bitcoin are read from another
        # market than the one their value was taken from, so their price follows the move.
        p = close * scale * (rate_now[1] if rate_now else 1) if r["k"] == "co" else r["p"] * ratio_usd
        r["m"] = round(r["m"] * ratio_usd)   # stands only for a name without a share count
        r["p"] = round(p, 4)
        r["pl"] = close
        r["src"] = fam
        r.pop("fxl", None)
        if rate_now and c not in S.PEGGED:
            r["fxl"] = rate_now[1]
        r["d1"] = round((close / prev - 1) * 100, 2)
        for k, n in (("d7", 7), ("d30", 30)):
            ref = at_or_before(ser, last_day - dt.timedelta(days=n))
            r[k] = round((close / ref[1] - 1) * 100, 2) if ref else None
        yr = [v for d, v in ser if d > last_day - dt.timedelta(days=365)]
        if r["k"] in ("co", "etf") or r.get("rhi"):
            lo, hi = min(yr) * scale, max(yr) * scale
            r["rlo"], r["rhi"], r["rnow"] = round(lo, 2), round(hi, 2), round(close * scale, 2)
            r["rng"] = f"{lo:.2f} to {hi:.2f}"
            r["rp"] = round((close * scale - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0
            r["off"] = round((close * scale / hi - 1) * 100, 1)
        r["pd"] = last_day.isoformat()
        r["d30ref"] = None
        closes[t] = ser
        done.append(t)
        used[name] += 1

    # A name the sources have not caught up with yet still counts if what we hold is newer.
    if len(done) + len(kept) < MIN_UPDATED * len(D["rows"]):
        print("\n".join(log)); sys.exit(f"Only {len(done)} names had fresh data; keeping the last page.")
    if not INTRADAY and sources is None:
        log += SHARES.refresh(C, D["rows"], now.astimezone(ET).date())
    for sym in WORTH.others(F):
        ser, old = S.fetch(sym, srcs, now)[1], HIST.decode(H["px"].get(sym, ""), start)
        if not ser:
            continue
        k = HIST.restated(old, ser)
        if k != 1:
            log.append(f"restated {sym}: check its share count in data/facts.json")
        if old and abs(ser[-1][1] / (old[max(old)] * k) - 1) > BIG_MOVE and not settled(ser, max(old), BIG_MOVE):
            log.append(f"rejected {sym}: a move above 25% waits for a second session, used the close of {max(old)}")
            continue
        closes[sym] = ser + [(d, v * k) for d, v in sorted(old.items()) if d > ser[-1][0]]   # the source can lag a session
    value_all(D["rows"], C, F, closes, H, fx, log)
    D["rows"].sort(key=lambda r: -r["m"])
    shown = {r["t"] for r in top(D["rows"])} | {r["t"] for r in D["rows"] if r["k"] != "co"}
    # The snapshot is the US close most rows sit on; a late run that also sees Asia's
    # next session must not move the page date ahead of New York.
    us = Counter(r.get("pd") for r in top(D["rows"]) if S.suffix(syms[r["t"]]) == "" and r.get("pd"))
    allco = Counter(r.get("pd") for r in top(D["rows"]) if r.get("pd"))
    snap = dt.date.fromisoformat((us or allco).most_common(1)[0][0]) if (us or allco) else now.date()
    # Stale: older than the newest close seen for another name on the same exchange (it
    # missed a session its peers got), or more than 4 days behind the snapshot.
    newest = {}
    for r in D["rows"]:
        sx = S.suffix(syms[r["t"]])
        if r.get("pd"):
            newest[sx] = max(newest.get(sx, ""), r["pd"])
    stale = [r for r in D["rows"] if not r.get("pd") or r["pd"] < newest[S.suffix(syms[r["t"]])]
             or (snap - dt.date.fromisoformat(r["pd"])).days > 4]
    for r in stale:
        r["d1"] = None
    stale = [r for r in stale if r["t"] in shown]
    missed = [r for r in D["rows"] if r["t"] in shown and r["t"] not in done and r not in stale]
    away = {t: (S.fetch(sym, srcs, now)[1] or [(None, None)])[-1][1:] + (S.DIVIDENDS.get(sym),) for t, sym in F["dividends"].items()}
    RATIOS.put(D["rows"], closes, S.DIVIDENDS, MARKET, snap, away)
    log += RESULTS.put(D["rows"], B, {c: at_or_before(ser, snap)[1] for c, ser in fx.items() if at_or_before(ser, snap)}, snap)
    d30ref = snap - dt.timedelta(days=30)
    D.setdefault("meta", {}).update({"snap": snap.isoformat(), "read": now.date().isoformat(), "d30ref": d30ref.isoformat(),
                                     "source": "Yahoo Finance, with Nasdaq and CoinGecko as fallbacks"})
    D["meta"].setdefault("home", "https://gskrovina.github.io/top100-market-cap/")
    note = title = lst = ""
    if stale:
        names = ", ".join(r["n"] for r in stale)
        note = f" · {len(stale)} {'name' if len(stale) == 1 else 'names'} older"
        title = "Still on an older close: " + names
        lst = f" {len(stale)} {'name keeps' if len(stale) == 1 else 'names keep'} an older close because no source had a new close: " + names + "."
    t, clock = now.astimezone(ET), None
    if INTRADAY and t.date() == snap:   # on a holiday in New York the pages show closes, and they say so
        clock = t.strftime("%I:%M %p").lstrip("0") + " ET"
        tpl = (tpl.replace("Prices are the close on {{SNAPFULL}}", "Prices are intraday, read at {{SNAPFULL}}")
                  .replace("at the {{SNAPLONG}} close", "at {{SNAPLONG}} prices"))
    if not INTRADAY:
        HIST.update(H, closes, {c: ser for c, ser in fx.items() if ser and c not in S.PEGGED})
        HIST.save(H, hist_path)
        SHARES.save(C, shares_path)
        FILINGS.save(filed, filed_path)
        COUNTS.save(N, printed_path)
        if told:
            EARNINGS.save(told, told_path)
    else:
        # A name followed since today has no stored closes yet. This page takes them from the series just read.
        HIST.update(H, {t: ser for t, ser in closes.items() if not H["px"].get(t)},
                    {c: ser for c, ser in fx.items() if ser and c not in S.PEGGED and not H["fx"].get(c)})
    past = WORTH.Past(H, C, F, cur_of, S.PEGGED)
    over = snap - dt.timedelta(days=1) if clock else snap   # the last day that is over
    try:
        K = EARNINGS.work(E, told, D["rows"], past, over)
    except Exception as e:   # a slip in a file that people edit must not stop the run
        K = {}
        log.append(f"results days: none, {type(e).__name__}: {e}")
    EARNINGS.put(D["rows"], K, over)
    us_days = HIST.sessions(H, [t for t in syms if S.suffix(syms[t]) == ""])
    order = functools.cache(ranking(D["rows"], past, snap))
    log_path = os.path.join(DIR, "log.json")
    L = logged = CUT.load(log_path)
    if not INTRADAY:
        L = CUT.update(L, [d for d in (start + dt.timedelta(days=i) for i in us_days) if d <= snap], order, SIZE)
        if L:
            CUT.save(L, log_path)
    scan_path = os.path.join(DIR, "scan.json")
    if not INTRADAY and sources is None and os.path.exists(scan_path):
        log += look_around(scan_path, order, snap, [start + dt.timedelta(days=i) for i in us_days], fx, srcs, now)
    set_years(D["rows"], snap, closes, past, log)
    # An intraday run leaves the stored closes alone, so the prices of this moment go into a copy.
    live = past if not INTRADAY else WORTH.Past(HIST.update(copy.deepcopy(H), closes, {c: ser for c, ser in fx.items() if ser and c not in S.PEGGED}), C, F, cur_of, S.PEGGED)
    why = WHY.work(D["rows"], live, F["home"], snap, log)
    since_close(D["rows"], live.H["px"], start, max((d for d in (start + dt.timedelta(days=i) for i in us_days) if d < snap), default=None),
                {r["t"] for r in D["rows"] if not r.get("pd") or r["pd"] < newest[S.suffix(syms[r["t"]])]})
    if D.get("agg"):   # the total of all listed companies, read by hand
        D["agg"] = {"asof": LIST_READ, **{k: D["agg"][k] for k in ("asof", "all") if k in D["agg"]}}
    cur = {t: cur_of(t) for t in syms if cur_of(t) not in ("USD", *S.PEGGED)}
    page_hist = {"start": H["start"], "fx": {c: v for c, v in H["fx"].items() if c in cur.values()},
                 "px": {t: v for t, v in H["px"].items() if t in syms}, "cur": cur,
                 "mx": {t: HIST.encode(past.mix(t), start) for t in F["blocks"] if t in syms and t in C},
                 "s": us_days, "log": L or None,
                 "sh": SHARES.page(C, set(syms), start, snap.isoformat(), F["float"]), "why": WHY.page(why),
                 "val": {t: [[d, round(v * 1e9)] for d, v, *_ in xs] for t, xs in F["values"].items() if t in syms}}
    at = PAGES.addresses([r for r in D["rows"] if r["k"] == "co"])
    for r in D["rows"]:
        if r["t"] in at:
            r["page"] = at[r["t"]]
    try:
        plain = FOUND.plain(D["rows"], SIZE, order, [start + dt.timedelta(days=i) for i in us_days], snap, CUT.START, clock, L)
    except Exception as e:   # the script of the page draws everything without them
        plain = dict(FOUND.NOTHING)
        log.append(f"plain text of the main page: none, {type(e).__name__}: {e}")
    sessions, daily, plain["N"] = [start + dt.timedelta(days=i) for i in us_days], None, ""
    try:
        daily = NOTES.work(D["rows"], at, past, (sessions, order), snap, NOTES.load(DIR))
        plain["N"] = DAILY.teaser(daily)
    except Exception as e:
        log.append(f"daily note: none, {type(e).__name__}: {e}")
    html = tpl
    for k, v in {"P": PAGES.listed(D["rows"]), **plain}.items():
        html = html.replace(f"@@{k}@@", v)
    html = html.replace("@@D@@", json.dumps(D, separators=(",", ":"), ensure_ascii=False))
    html = html.replace("@@H@@", json.dumps(page_hist, separators=(",", ":")))
    logos = os.path.join(DIR, "logos.json")   # one picture per ticker; a name without one shows its first letter
    marks = json.load(open(logos, encoding="utf-8"))["svg"] if os.path.exists(logos) else {}
    html = html.replace("@@L@@", json.dumps({t: marks[t] for t in syms if t in marks}, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/"))
    labels = {"SNAPLONG": long(snap), "SNAPSHORT": short(snap), "SNAPFULL": full(snap)}
    if clock:
        labels = {"SNAPLONG": f"{short(snap)}, {clock}", "SNAPSHORT": f"{short(snap)} {clock}",
                  "SNAPFULL": f"{clock} on {full(snap)}"}
    for k, v in {**labels, "READ": long(now.date()),
                 "SNAPWORD": "" if clock else " close",
                 "D30REF": short(d30ref), "YEAR": str((snap - dt.timedelta(days=31)).year), "STALENOTE": note, "STALETITLE": title.replace('"', "'"), "STALELIST": lst}.items():
        html = html.replace("{{" + k + "}}", v)
    open(os.path.join(SITE, "index.html"), "w", encoding="utf-8").write(html)

    co = top(D["rows"])
    def ch(k):
        by = {r["t"]: r["dc"] if k == "d1" and "dc" in r else r.get(k) for r in co}
        rows = [r for r in co if by[r["t"]] is not None]
        if not rows: return None
        n = sum(r["m"] for r in rows); t0 = sum(r["m"] / (1 + by[r["t"]] / 100) for r in rows)
        ten = [r for r in co[:10] if by[r["t"]] is not None]
        n10 = sum(r["m"] for r in ten); t10 = sum(r["m"] / (1 + by[r["t"]] / 100) for r in ten)
        return {"all": round((n / t0 - 1) * 100, 2), "top10": round((n10 / t10 - 1) * 100, 2) if ten else None,
                "rest": round(((n - n10) / (t0 - t10) - 1) * 100, 2) if len(rows) > len(ten) else None, "shareThen": round(t10 / t0 * 100, 2),
                "shareNow": round(n10 / n * 100, 2), "up": sum(1 for r in rows if by[r["t"]] > 0), "count": len(rows)}
    names = {"Alphabet (Google)": "Alphabet", "Meta Platforms": "Meta", "Berkshire Hathaway": "Berkshire"}
    w = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "close": snap.isoformat(),
         "totalT": round(sum(r["m"] for r in co) / 1e12, 2), "top10T": round(sum(r["m"] for r in co[:10]) / 1e12, 2),
         "d1": ch("d1"), "d7": ch("d7"), "d30": ch("d30"),
         "top": [{"name": names.get(r["n"], r["n"])[:12], "ticker": r["t"][:7], "capT": round(r["m"] / 1e12, 3),
                  "d1": r.get("d1"), "d7": r.get("d7"), "d30": r.get("d30"),
                  "url": "https://finance.yahoo.com/quote/" + syms[r["t"]]} for r in co[:10]],
         "board": D.get("meta", {}).get("home", "")}
    json.dump(w, open(os.path.join(SITE, "widget-data.json"), "w"), indent=1)
    with open(os.path.join(SITE, "unlocks.ics"), "w", encoding="utf-8", newline="") as f:
        f.write(UNLOCKS.feed(C, {r["t"]: r["n"] for r in D["rows"]}, snap))
    if K:   # without the days the feed of the run before stays, so nobody's calendar loses its entries
        with open(os.path.join(SITE, "earnings.ics"), "w", encoding="utf-8", newline="") as f:
            f.write(EARNINGS.feed(K, D["rows"], over, SIZE))
    if not INTRADAY:
        json.dump(D, open(os.path.join(DIR, "data.json"), "w"), separators=(",", ":"))
    stale_t = {r["t"] for r in stale}
    cov = {"close": snap.isoformat(), "at": w["at"], "mode": "intraday" if INTRADAY else "close", "total": len(co), "fresh": sum(1 for r in co if r["t"] not in stale_t),
           "stale": [r["n"] for r in co if r["t"] in stale_t], "updated": len(done), "rows": len(D["rows"]),
           "sources": dict(used), "target": COVERAGE_TARGET}
    cov["pct"] = round(cov["fresh"] / cov["total"] * 100, 1) if cov["total"] else 0.0
    all_co, names_of = [r for r in D["rows"] if r["k"] == "co"], {r["t"]: r["n"] for r in D["rows"]}
    cov["followed"] = len(all_co)
    cov["entered"] = [r["n"] for r in co if r["t"] not in members]
    cov["left"] = [names_of[t] for t in members if t not in {r["t"] for r in co}]
    if os.path.exists(os.path.join(DIR, "company.html")):
        try:
            cov["pages"], said = PAGES.build(DIR, SITE, D["rows"], past, C, B, page_hist["sh"], L, marks, snap, clock, why,
                                            (sessions, order), cov, daily, K)
        except Exception as e:   # the main page is done, so it goes online without them, and the coverage check of the workflow reports it
            cov["pages"], said = 0, [f"company pages: none, {type(e).__name__}: {e}"]
        log += said
    json.dump(cov, open(os.path.join(SITE, "coverage.json"), "w"), indent=1)
    rep = [f"close {snap}, read {now.isoformat(timespec='minutes')}", f"updated {len(done)} of {len(D['rows'])}", "sources: " + ", ".join(f"{k} {v}" for k, v in used.most_common()),
           f"coverage: {cov['fresh']} of {cov['total']} top-100 companies current ({cov['pct']}%, target {COVERAGE_TARGET}%)",
           f"not re-read this run but still current: {len(missed)}" + (": " + ", ".join(r['n'] for r in missed) if missed else ""),
           f"older close kept: {len(stale)}" + (": " + ", ".join(r['n'] for r in stale) if stale else ""),
           f"history: {len(page_hist['px'])} names, {len(page_hist['s'])} US sessions from {H['start']}",
           f"top 100 total ${w['totalT']} T, 1-day {w['d1']['all'] if w['d1'] else None}%",
           f"followed: {len(all_co)} companies. Number {len(co)} is {co[-1]['n']} at ${co[-1]['m'] / 1e9:.1f} B, the smallest followed is {all_co[-1]['n']} at ${all_co[-1]['m'] / 1e9:.1f} B",
           "entered the top 100: " + (", ".join(cov["entered"]) or "none"), "left the top 100: " + (", ".join(cov["left"]) or "none")] + \
          CUT.words(L, names_of, logged) + log
    open(os.path.join(SITE, "report.txt"), "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))
    if os.environ.get("GITHUB_ACTIONS"):
        # The run page of the workflow shows this without opening the log. One notice holds 4,096 characters.
        parts = [[]]
        for x in rep:
            if parts[-1] and sum(len(y) + 1 for y in parts[-1]) + len(x) > 3800:
                parts.append([])
            parts[-1].append(x)
        for i, part in enumerate(parts):
            print(f"::notice title=Refresh report{f' part {i + 1}' if i else ''}::" + "%0A".join(x.replace("%", "%25") for x in part))
        if os.environ.get("GITHUB_EVENT_NAME") == "push":
            # A branch has no page to look at, so its dry run also lists what was worked out from the closes and the dividends.
            fig = [f"{r['t']} P/E {r.get('pe')}, yield {r.get('dy')} ({r.get('dn')} x, {r.get('dv')} a share, last {r.get('xd')}), beta {r.get('beta')}"
                   for r in D["rows"] if r["k"] in ("co", "etf")]
            for i in range(0, len(fig), 40):
                print(f"::notice title=Figures from {i + 1}::" + "%0A".join(fig[i:i + 40]))


if __name__ == "__main__":
    main()
