"""Share counts by date, and the share issues and unlocks shown on the company pages.

data/shares.json holds one entry per company. Counts are in millions.
  "AAPL": {
    "q":   {"2025-09-30": 14773.3, ...}   reported count at each quarter end
    "now": ["2026-12-23", 14531.2]        latest count and the day it was read
    "f":   14507.1                        shares in the float (left out when no source is usable)
    "fd":  {"n": 14600, "how": "..."}     fully diluted count, for companies with events
    "u":   "ordinary shares"              set when the count is not in the listed unit
    "tr":  50.0                           shares that a trust of the company holds for its staff. The cover page
                                          of a report counts them and Yahoo leaves them out, so they are added
    "own": {"was": 385.4, "x": "...", "u": "..."}   set when a person has replaced an old count of Yahoo:
                                          the count it replaces, where the new one comes from, and the link
    "ev":  [...]                          issues and unlocks, see below
    "sp":  ["2026-12-23", 1.1]            set by the refresh when a source cut its earlier closes by
                                          a factor that a spin-off or a bonus issue can explain
  }
An event: {"k": "issue" | "unlock" | "buyback", "d": day it took effect or is due,
"w": label when the day is not exact, "n": shares, "x": what happened, "u": source link,
"s": 1 when the count jumped that day, "e": 1 when the day is an estimate, "v": value in billions of
dollars for shares that trade apart from the main listing, such as H shares, "h": the holder when one
person or company owns nearly all of the shares}. An event with no day in sight has a day in the year 9999.

The count of a quarter end belongs to the last day of a report, and it is stored under the closest
month end. The close run takes it from the balance sheet of a new report at the SEC when it can (see
`reported`). For the other companies it comes from Yahoo.

A past market cap is that day's close times that day's share count. Between two quarter
ends the count moves in a straight line, apart from the dated jumps.
"""
import datetime as dt, json, os, re
from concurrent.futures import ThreadPoolExecutor
from statistics import median

NEAR = 0.03        # a new count this close to the stored one is taken as it is
SAME = 0.01        # two readings this close confirm each other
FIRST = 0.15       # quarter counts this close are taken for a company that has none yet
RESTATED = 0.05    # past counts moved by more than this: a share split
LINE = 0.002       # a line of the balance sheet this close to the stored count is the one we follow
QUARTER = 40       # days. Two counts closer than this belong to the same report
OWN_DAYS = 120     # how long a count that a person entered stands against an old one of Yahoo
EVERY_DAYS = 7
WAIT_DAYS = 30     # how long a count can take to show a bonus issue that the closes show
FLOATS_READ = "2026-12-23"   # the day the floats in shares.json were read


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def save(C, path):
    with open(path, "w") as f:
        f.write("{\n" + ",\n".join(json.dumps(t) + ": " + json.dumps(C[t], separators=(",", ":"), ensure_ascii=False) for t in sorted(C)) + "\n}\n")


def factors(c, start):
    """[[day number from start, count that day / latest count], ...], oldest first."""
    day = dt.date.fromisoformat
    last, now = day(c["now"][0]), c["now"][1]
    pts = sorted((day(d), n) for d, n in c["q"].items() if day(d) < last) + [(last, now)]
    jumps = sorted((day(e["d"]), -e["n"] if e["k"] == "buyback" else e["n"]) for e in c.get("ev", []) if e.get("s"))
    out = [pts[0]]
    for (d0, n0), (d1, n1) in zip(pts, pts[1:]):
        inside = [(d, n) for d, n in jumps if d0 < d <= d1]
        drift = (n1 - n0 - sum(n for _, n in inside)) / (d1 - d0).days
        done = 0
        for d, n in inside:
            before = d - dt.timedelta(days=1)
            if before > out[-1][0]:
                out.append((before, n0 + done + drift * (before - d0).days))
            done += n
            at = (d, n0 + done + drift * (d - d0).days)
            if out[-1][0] == d:
                out[-1] = at
            else:
                out.append(at)
        if out[-1][0] < d1:
            out.append((d1, n1))
    return [[(d - start).days, round(n / now, 5)] for d, n in out]


def at(c, day, start):
    """The count on `day` against the latest count."""
    x, d = factors(c, start), (day - start).days
    if d <= x[0][0]:
        return x[0][1]
    for (d0, k0), (d1, k1) in zip(x, x[1:]):
        if d <= d1:
            return k0 + (k1 - k0) * (d - d0) / (d1 - d0)
    return x[-1][1]


def split_of(k):
    """New shares for each old one when a source puts the factor k on its earlier closes: 4 for 0.25.
    1 when k is no plain split. A spin-off lowers the earlier closes and leaves the count alone, a
    small bonus issue looks the same, and the next reading of the count tells them apart (see apply).
    None when k is too large for either, for example pence read as pounds."""
    f = 1 / k
    if not 1 / 50 <= f <= 50:
        return None
    for s in (1.5, *range(2, 51)):
        if abs(f / s - 1) < 0.002:
            return s
        if abs(f * s - 1) < 0.002:
            return 1 / s
    return 1


def split(c, f):
    """Every stored count follows a share split, so past and present counts stay in one unit."""
    c["q"] = {d: round(n * f, 4) for d, n in c["q"].items()}
    c["now"] = [c["now"][0], round(c["now"][1] * f, 4)]
    for e in c.get("ev", []):
        if e.get("n"): e["n"] = round(e["n"] * f, 4)
    if c.get("f"): c["f"] = round(c["f"] * f, 4)
    if c.get("fd"): c["fd"]["n"] = round(c["fd"]["n"] * f, 4)
    if c.get("tr"): c["tr"] = round(c["tr"] * f, 4)
    if c.get("own"): c["own"]["was"] = round(c["own"]["was"] * f, 4)


def yahoo(t):
    """(latest count, {quarter end: count}) in single shares, or None."""
    import yfinance as yf
    k = yf.Ticker(t)
    info = k.info or {}
    now = info.get("impliedSharesOutstanding") or info.get("sharesOutstanding")
    q, b = {}, k.quarterly_balance_sheet
    if b is not None and "Ordinary Shares Number" in b.index:
        q = {c.date().isoformat(): float(v) for c, v in b.loc["Ordinary Shares Number"].items() if v == v and v}
    return (float(now), q) if now else None


def whole(c, n, held):
    """A reading with the shares of the company's own trust, when it leaves them out."""
    return min(n, n + c.get("tr", 0), key=lambda x: abs(x - held))


def apart(a, b):
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)


def key(c, d):
    """The day under which the count of a report to the day `d` is stored: a stored day of the same quarter, or the closest month end."""
    old = min(c["q"], key=lambda k: apart(k, d), default=None)
    if old and apart(old, d) < QUARTER:
        return old
    d = dt.date.fromisoformat(d)
    first = d.replace(day=1)
    return ((first if d.day <= 15 else (first + dt.timedelta(days=32)).replace(day=1)) - dt.timedelta(days=1)).isoformat()


def reported(C, counts):
    """Take the counts of new reports at the SEC: {ticker: [(last day of the report before, count), (last day
    of the new one, count)]}, in millions. They go ahead of Yahoo's, which is now and then the count of the
    report before. A company whose line did not agree with the stored count last time is left alone,
    because that line counts other shares."""
    log, new = [], []
    for t, ((d0, n0), (d1, n1)) in sorted(counts.items()):
        c = C.get(t, {"q": {}})
        held = c["q"].get(key(c, d0))
        if not (held and n0 and n1 and abs(n0 / held - 1) < LINE):
            continue
        if abs(n1 / c["now"][1] - 1) > NEAR:
            log.append(f"shares {t}: the report to {d1} counts {n1:.6g} M, the latest count is {c['now'][1]:.6g} M, left out")
        elif c["q"].get(key(c, d1)) != round(n1, 4):
            c["q"][key(c, d1)] = round(n1, 4)
            new.append(t)
    if new:
        log.append(f"share counts from new reports: {len(new)}: " + ", ".join(new))
    return log


def apply(c, now, q, today):
    """Merge one reading. `now` and `q` are in millions. Returns (True when it is used, note)."""
    now = whole(c, now * c.get("r", 1), c["now"][1])
    q = {d: whole(c, n, now) for d, n in q.items()}
    if c.get("sp"):
        day, f = c["sp"]
        moved = abs(now / c["now"][1] / f - 1) < SAME
        if moved:
            split(c, f)
        if moved or (today - dt.date.fromisoformat(day)).days > WAIT_DAYS:
            del c["sp"]
    held = c["now"][1]
    common = [q[d] / c["q"][d] for d in q if c["q"].get(d)]
    k = median(common) if common else 1
    if abs(k - 1) > RESTATED:
        # A split that the closes do not show yet, or a source that has not caught up with one.
        # The closes decide (see split), so the reading is put in the unit they are in.
        q = {d: n / k for d, n in q.items()}
        if abs(now / k / held - 1) < NEAR:
            now /= k
    newest = max(c["q"], default="")
    fresh = {d: n for d, n in q.items() if d > newest and not (newest and apart(d, newest) < QUARTER)}
    if abs(now / held - 1) > NEAR and not any(abs(n / now - 1) < SAME for n in fresh.values()):
        return False, f"count {held:.6g} M to {now:.6g} M not confirmed, kept the old one"
    limit, own = NEAR if c["q"] else FIRST, c.get("own")
    for d, n in fresh.items():
        if min(abs(n / now - 1), abs(n / held - 1)) < limit and not (own and abs(n / own["was"] - 1) < 1e-4):
            c["q"][d] = round(n, 4)
    if own and abs(now - own["was"]) <= abs(now - held) and (today - dt.date.fromisoformat(c["now"][0])).days <= OWN_DAYS:
        return True, ""     # still the old count, or one close to it
    c.pop("own", None)
    c["now"] = [today.isoformat(), round(now, 4)]
    return True, ""


def refresh(C, rows, today, fetch=yahoo):
    """Read each company's count again once a week, and at once when it has no quarter counts yet
    or its closes were restated."""
    due = [r for r in rows if r["t"] in C and (not C[r["t"]]["q"] or C[r["t"]].get("sp") or
           (today - dt.date.fromisoformat(C[r["t"]].get("read", C[r["t"]]["now"][0]))).days >= EVERY_DAYS)]
    def one(r):
        try:
            return fetch(r["t"])
        except Exception:
            return None
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(one, due))
    log, n = [], 0
    for r, g in zip(due, got):
        if not g:
            continue
        c = C[r["t"]]
        used, note = apply(c, g[0] / 1e6, {d: v / 1e6 for d, v in g[1].items()}, today)
        c["read"] = today.isoformat()
        n += used
        if note:
            log.append(f"shares {r['t']}: {note}")
    if due:
        none = [r["t"] for r, g in zip(due, got) if not g]
        log.append(f"share counts read: {n} of {len(due)} due" + (", no answer for " + ", ".join(none) if none else ""))
    return log


def unlocked(c, since, day):
    """Shares in the lockups that ended after `since`, up to `day`."""
    return sum(e["n"] for e in c.get("ev", []) if e["k"] == "unlock" and e.get("n") and since < e["d"] <= day)


def day_known(e):
    """False for an event whose label names a span or a condition, such as "Q1 2026" or "If targets are met"."""
    return not e.get("w") or bool(re.search(r"[A-Z][a-z]{2} \d{1,2}, \d{4}$", e["w"])) or e["w"].startswith("After ")


def page(C, held, start, day, float_read={}):
    """The part the page needs. A float grows with every lockup that ended after it was read.
    A fully diluted count is read by hand, so a newer share count can pass it and then takes its place."""
    out = {}
    for t, c in C.items():
        if t in held:
            f, fw, fd, own = c.get("f"), c.get("fw"), c.get("fd"), c.get("own")
            if fd and fd["n"] < c["now"][1]:
                fd = {**fd, "n": c["now"][1]}
            more = unlocked(c, float_read.get(t, FLOATS_READ), day) if f else 0
            if more:
                f = round(f + more, 4)
                fw = (fw.split(". ")[0].rstrip(".") + ", plus " if fw else "Includes ") + f"{more:,.0f} million shares unlocked since."
            q = [[d, n] for d, n in sorted(c["q"].items())]
            ev = [e if day_known(e) else {**e, "o": 1} for e in c.get("ev", [])]   # "o": the page lists it apart from the dates
            out[t] = {"q": q, **{k: v for k, v in {"x": factors(c, start), "now": c["now"], "f": f, "fw": fw, "fd": fd,
                                                   "u": c.get("u"), "tr": c.get("tr"), "own": own and [own["x"], own["u"]], "ev": ev}.items() if v}}
    return out
