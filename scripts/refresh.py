#!/usr/bin/env python3
"""Rebuild the Top 100 page and the widget feed from daily closes.

Usage: python scripts/refresh.py DIR [--intraday]
  DIR holds data.json, history.json, shares.json and template.html. The script rewrites data.json and
  history.json (every daily close, see history.py) and writes
  DIR/site/index.html, DIR/site/widget-data.json, DIR/site/report.txt and
  DIR/site/coverage.json.

Rules:
- Each name is read one at a time from a chain of sources (see sources.py): Yahoo
  query1, Yahoo query2, yfinance, Stooq, CoinGecko. The first source with a close for
  the exchange's last session wins. One failed name never stops the run.
- Only closed sessions count. A run during market hours keeps the previous close.
- Each move is measured inside one source: the new close against that same source's
  close on the held date. Mixing two providers' price levels never moves a figure.
- A move above 25% needs a second source family to agree within 2% before it is used.
- A name with no fresh close keeps its older values and date, and the page names it.
- --intraday builds the page from live prices during market hours. It reads the saved
  closes but never writes data.json or history.json, so the evening close run stays the record.
"""
import json, os, sys, datetime as dt
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import history as HIST
import shares as SHARES
import sources as S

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
GAP_DAYS = 10
MIN_UPDATED = 60
COVERAGE_TARGET = 95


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


def other_family(sym, fam, now, sources):
    """A series from a source outside `fam`, for a second opinion."""
    srcs = [x for x in sources if FAMILY[x[0]] != fam]
    name, ser, _ = S.fetch(sym, srcs, now)
    return name, ser


def ratio_in(ser, pd, close_day, close):
    then = at_or_before(ser, pd)
    return (close / then[1]) if then else None


def main(sources=None, now=None):
    D = json.load(open(os.path.join(DIR, "data.json")))
    tpl = open(os.path.join(DIR, "template.html")).read()
    os.makedirs(SITE, exist_ok=True)
    now = now or dt.datetime.now(dt.timezone.utc)
    srcs = S.SOURCES if sources is None else sources
    S.LIVE = INTRADAY
    if INTRADAY and sources is None:
        # live prices come from Yahoo only; the other sources publish closes
        srcs = [x for x in srcs if FAMILY[x[0]] == "yahoo"]
    syms = {r["t"]: SYM.get(r["t"], r["t"]) for r in D["rows"]}
    curs = sorted({cur_of(t) for t in syms} - {"USD"})
    fx = {}
    for c in curs:
        fx[c] = S.fetch(c + "USD=X", srcs, now)[1]
    log, done, used, kept = [], [], Counter(), []
    closes = {}
    hist_path = os.path.join(DIR, "history.json")
    H = HIST.load(hist_path)

    for r in D["rows"]:
        t = r["t"]; sym = syms[t]
        held = dt.date.fromisoformat(r["pd"]) if r.get("pd") else None
        name, ser, tried = S.fetch(sym, srcs, now, want=held)
        if not name:
            log.append(f"no data: {t} {r['n']} (tried " + ", ".join(f"{a} {b or 'none'}" for a, b in tried) + ")")
            continue
        last_day, close = ser[-1]
        if held and last_day < held:
            log.append(f"source older than held: {t} ({name} {last_day}, held {held})")
            # A source that lags a session still has the earlier closes for the history.
            closes[t] = ser + ([(held, r["pl"])] if r.get("pl") else [])
            kept.append(t); continue
        fam = FAMILY[name]
        stored = HIST.decode(H["px"].get(t, ""), dt.date.fromisoformat(H["start"]))
        if held and r.get("pl"):
            stored[held] = r["pl"]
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
            if not ok:
                log.append(f"rejected {t}: {name} move {ratio_usd:.2f}x not confirmed by a second source"); continue
            log.append(f"confirmed {t}: {name} move {ratio_usd:.2f}x matches {n2}")
        prev = ser[-2][1]
        if abs(close / prev - 1) > BIG_MOVE:
            log.append(f"note {t}: 1-day move {(close / prev - 1) * 100:.1f}% on {name}")
        r["p"] = round(r["p"] * ratio_usd, 4)
        r["m"] = round(r["m"] * ratio_usd)
        r["pl"] = close
        r["src"] = fam
        if rate_now:
            r["fxl"] = rate_now[1]
        r["d1"] = round((close / prev - 1) * 100, 2)
        for k, n in (("d7", 7), ("d30", 30)):
            ref = at_or_before(ser, last_day - dt.timedelta(days=n))
            r[k] = round((close / ref[1] - 1) * 100, 2) if ref else None
        ye = at_or_before(ser, dt.date(last_day.year - 1, 12, 31))
        if ye and ye[0].year == last_day.year - 1 and r.get("ytd") is not None:
            r["ytd"] = round((close / ye[1] - 1) * 100, 2)
        yr = [v for d, v in ser if d > last_day - dt.timedelta(days=365)]
        if r.get("rhi") and yr:
            lo, hi = min(yr) * scale, max(yr) * scale
            r["rlo"], r["rhi"], r["rnow"] = round(lo, 2), round(hi, 2), round(close * scale, 2)
            r["rng"] = f"{lo:.2f} to {hi:.2f}"
            r["rp"] = round((close * scale - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0
            r["off"] = round((close * scale / hi - 1) * 100, 1)
        for k in ("pe", "fpe", "pe2"):
            if isinstance(r.get(k), (int, float)): r[k] = round(r[k] * ratio_usd, 2)
        if isinstance(r.get("dy"), (int, float)): r["dy"] = round(r["dy"] / ratio_usd, 2)
        if r.get("h") and r["h"][-1][0] == last_day.year:
            r["h"][-1][1] = r["m"]
        gap = (last_day - held).days if held else 0
        for k in ("vg", "pg"):
            if isinstance(r.get(k), (int, float)): r[k] = r[k] + gap
        r["pd"] = last_day.isoformat()
        r["d30ref"] = None
        closes[t] = ser
        done.append(t)
        used[name] += 1

    shares_path = os.path.join(DIR, "shares.json")
    C = SHARES.load(shares_path)
    if not INTRADAY and sources is None:
        log += SHARES.refresh(C, D["rows"], now.astimezone(ET).date())
        SHARES.save(C, shares_path)

    # A name the sources have not caught up with yet still counts if what we hold is newer.
    if len(done) + len(kept) < MIN_UPDATED:
        print("\n".join(log)); sys.exit(f"Only {len(done)} names had fresh data; keeping the last page.")
    D["rows"].sort(key=lambda r: -r["m"])
    # The snapshot is the US close most rows sit on; a late run that also sees Asia's
    # next session must not move the page date ahead of New York.
    us = Counter(r.get("pd") for r in D["rows"] if r["k"] == "co" and S.suffix(syms[r["t"]]) == "" and r.get("pd"))
    allco = Counter(r.get("pd") for r in D["rows"] if r["k"] == "co" and r.get("pd"))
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
    missed = [r for r in D["rows"] if r["t"] not in done and r not in stale]
    for r in stale:
        r["d1"] = None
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
    if INTRADAY:
        t = now.astimezone(ET)
        clock = t.strftime("%I:%M %p").lstrip("0") + " ET"
        tpl = (tpl.replace("Prices are the close on {{SNAPFULL}}", "Prices are intraday, read at {{SNAPFULL}}")
                  .replace("at the {{SNAPLONG}} close", "at {{SNAPLONG}} prices"))
    if not INTRADAY:
        HIST.update(H, closes, {c: ser for c, ser in fx.items() if ser})
        HIST.save(H, hist_path)
    held_t = {r["t"] for r in D["rows"]}
    page_hist = {"start": H["start"], "fx": H["fx"], "px": {t: v for t, v in H["px"].items() if t in held_t},
                 "cur": {t: cur_of(t) for t in syms if cur_of(t) != "USD"},
                 "s": HIST.sessions(H, [t for t in syms if S.suffix(syms[t]) == ""]),
                 "sh": SHARES.page(C, held_t, dt.date.fromisoformat(H["start"]))}
    html = tpl.replace("@@D@@", json.dumps(D, separators=(",", ":"), ensure_ascii=False))
    html = html.replace("@@H@@", json.dumps(page_hist, separators=(",", ":")))
    labels = {"SNAPLONG": long(snap), "SNAPSHORT": short(snap), "SNAPFULL": full(snap)}
    if INTRADAY:
        labels = {"SNAPLONG": f"{short(snap)}, {clock}", "SNAPSHORT": f"{short(snap)} {clock}",
                  "SNAPFULL": f"{clock} on {full(snap)}"}
    for k, v in {**labels, "READ": long(now.date()),
                 "SNAPWORD": "" if INTRADAY else " close",
                 "D30REF": short(d30ref), "STALENOTE": note, "STALETITLE": title.replace('"', "'"), "STALELIST": lst}.items():
        html = html.replace("{{" + k + "}}", v)
    open(os.path.join(SITE, "index.html"), "w", encoding="utf-8").write(html)

    co = [r for r in D["rows"] if r["k"] == "co"][:100]
    def ch(k):
        rows = [r for r in co if r.get(k) is not None]
        if not rows: return None
        n = sum(r["m"] for r in rows); t0 = sum(r["m"] / (1 + r[k] / 100) for r in rows)
        top = [r for r in co[:10] if r.get(k) is not None]
        n10 = sum(r["m"] for r in top); t10 = sum(r["m"] / (1 + r[k] / 100) for r in top)
        return {"all": round((n / t0 - 1) * 100, 2), "top10": round((n10 / t10 - 1) * 100, 2) if top else None,
                "rest": round(((n - n10) / (t0 - t10) - 1) * 100, 2), "shareThen": round(t10 / t0 * 100, 2),
                "shareNow": round(n10 / n * 100, 2), "up": sum(1 for r in rows if r[k] > 0), "count": len(rows)}
    names = {"Alphabet (Google)": "Alphabet", "Meta Platforms": "Meta", "Berkshire Hathaway": "Berkshire"}
    w = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "close": snap.isoformat(),
         "totalT": round(sum(r["m"] for r in co) / 1e12, 2), "top10T": round(sum(r["m"] for r in co[:10]) / 1e12, 2),
         "d1": ch("d1"), "d7": ch("d7"), "d30": ch("d30"),
         "top": [{"name": names.get(r["n"], r["n"])[:12], "ticker": r["t"][:7], "capT": round(r["m"] / 1e12, 3),
                  "d1": r.get("d1"), "d7": r.get("d7"), "d30": r.get("d30"),
                  "url": "https://finance.yahoo.com/quote/" + syms[r["t"]]} for r in co[:10]],
         "board": D.get("meta", {}).get("home", "")}
    json.dump(w, open(os.path.join(SITE, "widget-data.json"), "w"), indent=1)
    if not INTRADAY:
        json.dump(D, open(os.path.join(DIR, "data.json"), "w"), separators=(",", ":"))
    stale_t = {r["t"] for r in stale}
    cov = {"close": snap.isoformat(), "at": w["at"], "mode": "intraday" if INTRADAY else "close", "total": len(co), "fresh": sum(1 for r in co if r["t"] not in stale_t),
           "stale": [r["n"] for r in co if r["t"] in stale_t], "updated": len(done), "rows": len(D["rows"]),
           "sources": dict(used), "target": COVERAGE_TARGET}
    cov["pct"] = round(cov["fresh"] / cov["total"] * 100, 1) if cov["total"] else 0.0
    json.dump(cov, open(os.path.join(SITE, "coverage.json"), "w"), indent=1)
    rep = [f"close {snap}, read {now.isoformat(timespec='minutes')}", f"updated {len(done)} of {len(D['rows'])}", "sources: " + ", ".join(f"{k} {v}" for k, v in used.most_common()),
           f"coverage: {cov['fresh']} of {cov['total']} top-100 companies current ({cov['pct']}%, target {COVERAGE_TARGET}%)",
           f"not re-read this run but still current: {len(missed)}" + (": " + ", ".join(r['n'] for r in missed) if missed else ""),
           f"older close kept: {len(stale)}" + (": " + ", ".join(r['n'] for r in stale) if stale else ""),
           f"history: {len(page_hist['px'])} names, {len(page_hist['s'])} US sessions from {H['start']}",
           f"top 100 total ${w['totalT']} T, 1-day {w['d1']['all'] if w['d1'] else None}%"] + log
    open(os.path.join(SITE, "report.txt"), "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))


if __name__ == "__main__":
    main()
