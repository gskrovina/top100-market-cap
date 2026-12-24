"""Share counts by date, and the share issues and unlocks shown on the company pages.

data/shares.json holds one entry per company. Counts are in millions.
  "AAPL": {
    "q":   {"2025-09-30": 14773.3, ...}   reported count at each quarter end
    "now": ["2026-12-23", 14531.2]        latest count and the day it was read
    "f":   14507.1                        shares in the float (left out when no source is usable)
    "fd":  {"n": 14600, "how": "..."}     fully diluted count, for companies with events
    "u":   "ordinary shares"              set when the count is not in the listed unit
    "ev":  [...]                          issues and unlocks, see below
  }
An event: {"k": "issue" | "unlock" | "buyback", "d": day it took effect or is due,
"w": label when the day is not exact, "n": shares, "x": what happened, "u": source link,
"s": 1 when the count jumped that day, "e": 1 when the day is an estimate}.

A past market cap is that day's close times that day's share count. Between two quarter
ends the count moves in a straight line, apart from the dated jumps.
"""
import datetime as dt, json, os
from concurrent.futures import ThreadPoolExecutor
from statistics import median

NEAR = 0.03        # a new count this close to the stored one is taken as it is
SAME = 0.01        # two readings this close confirm each other
RESTATED = 0.05    # past counts moved by more than this: a share split
EVERY_DAYS = 7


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


def apply(c, now, q, today):
    """Merge one reading. `now` and `q` are in millions. Returns (change in the count that
    the market cap must follow, or None when the reading is not used; note)."""
    held = c["now"][1]
    now *= c.get("r", 1)
    common = [q[d] / c["q"][d] for d in q if c["q"].get(d)]
    if len(common) > 1 and abs(median(common) - 1) > RESTATED and abs(now / held / median(common) - 1) < NEAR:
        k = median(common)          # a split: every stored count follows, the value does not
        c["q"] = {d: round(n * k, 4) for d, n in c["q"].items()}
        for e in c.get("ev", []):
            if e.get("n"): e["n"] = round(e["n"] * k, 4)
        if c.get("f"): c["f"] = round(c["f"] * k, 4)
        if c.get("fd"): c["fd"]["n"] = round(c["fd"]["n"] * k, 4)
        held *= k
        note = f"split {k:.4g}"
    else:
        note = ""
    newest = max(c["q"], default="")
    fresh = {d: n for d, n in q.items() if d > newest}
    if abs(now / held - 1) > NEAR and not any(abs(n / now - 1) < SAME for n in fresh.values()):
        c["now"][1] = held
        return None, (note + f" count {held:.6g} M to {now:.6g} M not confirmed, kept the old one").strip()
    for d, n in fresh.items():
        if min(abs(n / now - 1), abs(n / held - 1)) < NEAR:
            c["q"][d] = round(n, 4)
    c["now"] = [today.isoformat(), round(now, 4)]
    return now / held, note


def refresh(C, rows, today, fetch=yahoo):
    """Read each company's count again once a week. Market caps follow a changed count."""
    due = [r for r in rows if r["t"] in C and (today - dt.date.fromisoformat(C[r["t"]].get("read", C[r["t"]]["now"][0]))).days >= EVERY_DAYS]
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
        k, note = apply(c, g[0] / 1e6, {d: v / 1e6 for d, v in g[1].items()}, today)
        c["read"] = today.isoformat()
        if k is not None:
            n += 1
            r["m"] = round(r["m"] * k)
            if r.get("h"):
                r["h"][-1][1] = r["m"]
        if note:
            log.append(f"shares {r['t']}: {note}")
    if due:
        log.append(f"share counts read: {n} of {len(due)} due")
    return log


def page(C, held, start):
    """The part the page needs."""
    out = {}
    for t, c in C.items():
        if t in held:
            q = [[d, n] for d, n in sorted(c["q"].items())]
            out[t] = {k: v for k, v in {"x": factors(c, start), "q": q, "now": c["now"], "f": c.get("f"), "fw": c.get("fw"), "fd": c.get("fd"),
                                        "u": c.get("u"), "ev": c.get("ev")}.items() if v}
    return out
