"""Why a market cap changed: the part of the share price, of the number of shares and of the exchange rate.

A value is count x price x exchange rate, for each block of shares (see worth.py). Between two closes each of
the three changes by a factor, and the logarithms of the factors add up to the logarithm of the whole change.
Each factor gets the same part of the change in dollars as it has of that logarithm. So the parts always add
up, and it makes no difference which factor comes first.

A company from abroad that is followed through its US shares has a price in dollars, and the exchange rate
hides in that price. "home" in facts.json names the currency of its home exchange:
  "home": {"SAP": "EUR", "SHOP": "USD"}
Its price is worked out in that currency here, so the euro counts for SAP as it does for Siemens. "USD" stands
for a company that trades mostly in the United States.
"""
import datetime as dt, math

import history as HIST

UNIT = 1e7        # amounts are whole steps of $10 million, the last digit that the pages print for billions
GAP_DAYS = 10     # a start older than this is no start for the period
SAME = 5e-5       # a factor closer to 1 than this is no change: the stored counts are rounded
OFF = 0.005       # a value that differs by more than this from the one on the page is not split
NAMES = {"AED": ["dirham", "dirhams"], "AUD": ["Australian dollar", "Australian dollars"], "CAD": ["Canadian dollar", "Canadian dollars"],
         "CHF": ["Swiss franc", "Swiss francs"], "CNY": ["yuan", "yuan"], "DKK": ["Danish krone", "Danish kroner"], "EUR": ["euro", "euros"],
         "GBP": ["British pound", "British pounds"], "HKD": ["Hong Kong dollar", "Hong Kong dollars"], "INR": ["Indian rupee", "Indian rupees"],
         "JPY": ["yen", "yen"], "KRW": ["won", "won"], "SAR": ["riyal", "riyals"], "TWD": ["Taiwan dollar", "Taiwan dollars"]}   # one, and an amount


def step(v): return math.floor(v / UNIT + 0.5)


def middle(a, b):
    """The logarithmic mean of two values: (b - a) / ln(b / a)."""
    return (b - a) / math.log(b / a) if abs(b / a - 1) > 1e-9 else a


def newest(past, sym):
    """The day of the last stored close of a listing."""
    if ("newest", sym) not in past.memo:
        past.memo["newest", sym] = max(HIST.decode(past.H["px"].get(sym, ""), past.start), default=past.start)
    return past.memo["newest", sym]


def currency(t, sym, past, home):
    return home.get(t, past.cur_of(sym)) if sym == t else past.cur_of(sym)


def split(past, t, a, b, home, worth=None):
    """The change from the close of day a to that of day b, or None when a figure is missing:
      "v"  [value at the start, change from the price, from the count, from the rate], in steps of $10 million
      "p"  [price, count, rate, all], each one's own change in percent. The first three factors multiply to the fourth.
    `worth` is the value on the page when b is the latest close of the company. It takes the place of the one worked
    out here from rounded closes. A second listing can have a newer close by then, and that one counts. The page also
    takes the latest count, which can be a day newer when the run reads it after midnight."""
    v0 = v1 = 0.0
    got = [0.0, 0.0, 0.0]
    counted = max(b, dt.date.fromisoformat(past.C[t]["now"][0])) if worth else b
    for (sym, n0, _, _), (_, n1, _, _) in zip(past.parts(t, a), past.parts(t, counted)):
        z = max(b, newest(past, sym)) if worth and sym != t else b
        c, p0, p1 = currency(t, sym, past, home), past.usd(sym, a), past.usd(sym, z)
        x0, x1 = (1, 1) if c == "USD" else (past.last("fx", c, a), past.last("fx", c, z))
        if not (p0 and p1 and x0 and x1):
            return None
        w0, w1 = n0 * p0 * 1e6, n1 * p1 * 1e6
        for i, f in enumerate((p1 / x1 / (p0 / x0), n1 / n0, x1 / x0)):
            got[i] += middle(w0, w1) * math.log(f) if abs(f - 1) > SAME else 0
        v0, v1 = v0 + w0, v1 + w1
    if worth and abs(v1 / worth - 1) > OFF:
        return None
    k = middle(v0, v1)
    own = [round((math.exp(x / k) - 1) * 100, 2) + 0.0 for x in got + [sum(got)]]
    first, last, parts = step(v0), step(worth or v1), [step(x) if p else 0 for x, p in zip(got, own)]
    big = max(range(3), key=lambda i: abs(got[i]))   # the largest part takes up what the rounding leaves over
    parts[big] += last - first - sum(parts)
    return {"v": [first] + parts, "p": own}


def starts(first, last, snap):
    """[(period, the day it starts from)] for a company with closes from `first` to `last`.
    At the last close of a year the 12 months are the year itself, so they are left out."""
    day, turn = dt.timedelta(days=1), dt.date(snap.year - 1, 12, 31)
    out = [("d7", last - 7 * day), ("d30", last - 30 * day), ("ytd", turn), ("y1", last - 365 * day)]
    if out[3][1] in (turn, turn + day):   # January 1 has no close of its own
        out.pop()
    kept = [(k, d) for k, d in out if first <= d < last]
    if first < last and any(d < first for _, d in out):   # listed since then, so its whole life is one more period
        kept.append(("new", first))
    return kept


def company(r, past, home, snap):
    """The splits of one company, or None when it has fewer than two closes."""
    t, last = r["t"], dt.date.fromisoformat(r["pd"])
    held = [d for d in sorted(HIST.decode(past.H["px"].get(t, ""), past.start)) if d <= last]
    if len(held) < 2:
        return None
    size = {}
    for sym, n, _, _ in past.parts(t, last):
        c = currency(t, sym, past, home)
        size[c] = size.get(c, 0) + n * (past.usd(sym, last) or 0)
    one = {"cur": sorted((c for c in size if c != "USD" and c not in past.pegs), key=lambda c: -size[c]), "from": {}}
    for k, d in starts(held[0], last, snap):
        a = max(x for x in held if x <= d)
        s = split(past, t, a, last, home, r["m"]) if (d - a).days <= GAP_DAYS else None
        if s:
            one[k], one["from"][k] = s, a
    return one


def work(rows, past, home, snap, log=None):
    """{ticker: {"cur": currencies, largest block first, "from": {period: first close}, period: split()}} for every company with stored closes."""
    out, none = {}, []
    for r in rows:
        t = r["t"]
        if r["k"] != "co" or t not in past.C or not r.get("pd"):
            continue
        try:
            one = company(r, past, home, snap)
        except (ArithmeticError, ValueError):     # a close or a count of zero costs this company its reasons, and the run goes on
            one = {"from": {}}
        if one and one["from"]:
            out[t] = one
        elif one:
            none.append(t)
    if none and log is not None:
        log.append("no reasons for the change of " + ", ".join(none) + ": its parts do not give the value on the page, or a price is missing")
    return out


def page(W):
    """The same for the main page: "co" holds {ticker: {"c": currencies, period: [start, price, count, rate, and the four
    changes in percent]}}, and "cur" the names of the currencies."""
    return {"cur": {c: NAMES[c] for c in sorted({c for w in W.values() for c in w["cur"]})},
            "co": {t: {"c": w["cur"], **{k: w[k]["v"] + w[k]["p"] for k in w["from"]}} for t, w in W.items()}}
