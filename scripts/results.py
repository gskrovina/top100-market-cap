"""Sales and profit from each company's own reports, and the ratios built on them.

data/results.json holds the figures as the company printed them, in its own currency:
  "NESN.SW": {"cur": "CHF", "names": ["Sales", "Trading operating profit", "Profit attributable to ..."],
              "p": [["2025-01-01", "2025-12-31", 89490, 12675, 9033, 0], ...], "u": ["https://..."]}
A row in "p" is one period: first day, last day, sales, operating income and net income in millions, and
the place of its link in "u". null stands for a figure that the company does not print.
More fields, all optional:
  "first": rows as the company printed them the first time, when a later report shows them restated
  "part":  1 when growth has to be measured on the months of this year, because a purchase or a sale
           made the older periods another company
  "next":  the day of the next results, once the company has announced it
  "why":   [last day, sentence]: what lies behind an odd net income. The page shows it while that day is the
           last one of the 12 months, so it disappears with the next report.
  "note":  a sentence for the person who reads this file

The page shows the last 12 months. Few companies print them, so they are added up here:
  last full year + the months of this year so far - the same months of last year
Growth compares these 12 months with the 12 before them.

People edit data/results.json. The refresh only reads it.
"""
import datetime as dt, json, os

KEYS = ("rev", "op", "ni")
YEAR, QUARTER = 365, 91
NEAR = 10       # days. Fiscal years of 52 or 53 weeks end on another day each year.
LATE = 240      # a company without a report for this many days has one that is missing here


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def day(s):
    return dt.date.fromisoformat(s)


def length(p):
    return (day(p[1]) - day(p[0])).days + 1


def year_before(d):
    return d.replace(year=d.year - 1, day=28) if (d.month, d.day) == (2, 29) else d.replace(year=d.year - 1)


def period(rows, end, days):
    """The row of about `days` days whose last day is about `end`."""
    return next((p for p in rows if abs(length(p) - days) <= NEAR and abs((day(p[1]) - end).days) <= NEAR), None)


def add(*signed):
    """Column by column. One missing figure leaves its column empty."""
    out = []
    for i in range(2, 5):
        v = [(s, p[i]) for s, p in signed]
        out.append(None if any(x is None for _, x in v) else sum(s * x for s, x in v))
    return out


def twelve(b, end):
    """[sales, operating income, net income] of the 12 months up to `end`, or None."""
    then = b.get("first", []) + b["p"]    # a sum over two years needs both on the basis of that time
    full = period(b["p"], end, YEAR)
    if full:
        return add((1, full))
    for part in then:
        if abs((day(part[1]) - end).days) <= NEAR:
            year = period(b["p"], day(part[0]) - dt.timedelta(days=1), YEAR)
            same = period(then, year_before(end), length(part))
            if year and same:
                return add((1, year), (1, part), (-1, same))
    quarters, at = [], end
    while len(quarters) < 4:
        q = period(b["p"], at, QUARTER)
        if not q:
            return None
        quarters.append((1, q))
        at = day(q[0]) - dt.timedelta(days=1)
    return add(*quarters)


def growth(new, old):
    """In percent. A loss on either side has no growth rate that means anything."""
    return round((new / old - 1) * 100, 1) if new is not None and old and new > 0 and old > 0 else None


def last12(b):
    """What the page needs of one company, still in its own currency."""
    last = max(b["p"], key=lambda p: (p[1], length(p)))    # the months of this year so far, or the full year
    end = day(last[1])
    now, out = twelve(b, end) or [None] * 3, {"to": last[1], "u": b["u"][last[5]] if b.get("u") else None}
    if b.get("part"):
        new, old, out["gm"] = last[2:5], (period(b["p"], year_before(end), length(last)) or [None] * 5)[2:5], round(length(last) / 30.44)
    else:
        new, old = now, twelve(b, year_before(end)) or [None] * 3
    out.update(zip(KEYS, now))
    out["rg"], out["ng"] = growth(new[0], old[0]), growth(new[2], old[2])
    return out


def currencies(B):
    return {b["cur"] for b in B.values()}


def put(rows, B, rates, snap):
    """Write sales, profit and the ratios into the rows, in US dollars at today's exchange rate.
    Returns lines for the report of the run."""
    late, none = [], []
    for r in rows:
        if r["k"] != "co":
            continue
        b = B.get(r["t"])
        kept = r.get("bx") if b and r.get("bc") == b["cur"] else None    # the rate of the last run, when no source answers now
        rate = b and (1 if b["cur"] == "USD" else rates.get(b["cur"]) or kept)
        for k in ("rev", "op", "ni", "pe", "rg", "ng", "to", "gm", "src_u", "bc", "bx", "lines", "nx", "why"):
            r.pop(k, None)
        if not rate:
            none.append(r["n"])
            continue
        x = last12(b)
        for k in KEYS:
            if x[k] is not None:
                r[k] = round(x[k] * rate * 1e6)
        for k in ("rg", "ng", "to", "gm"):
            if x.get(k) is not None:
                r[k] = x[k]
        r["src_u"], r["lines"] = x["u"], b.get("names")
        if b["cur"] != "USD":
            r["bc"], r["bx"] = b["cur"], float(f"{rate:.6g}")
        if r.get("ni", 0) > 0:
            r["pe"] = round(r["m"] / r["ni"], 2)
        if (b.get("next") or "") > snap.isoformat():
            r["nx"] = b["next"]
        if (b.get("why") or [None])[0] == x["to"]:
            r["why"] = b["why"][1]
        if (snap - day(x["to"])).days > LATE:
            late.append(f"{r['n']} ({x['to']})")
    out = []
    if none:
        out.append(f"no reported figures: {len(none)}: " + ", ".join(none))
    if late:
        out.append(f"a newer report should be out: {len(late)}: " + ", ".join(late))
    return out
