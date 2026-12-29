"""Dividend yield and beta, worked out from the daily closes and the dividends that come with them."""
import datetime as dt

YEAR = 350      # one round of dividends. The dates move by a week or two from year to year.
MOVED = 280     # a company that pays once or twice a year can move a date by two months
STOPPED = 420   # no dividend for this long means that the company pays none now
WEEKS, LEAST = 104, 50


def paid(divs, today):
    """[(ex-dividend day, dividend for one share), ...] of the last round of a year, oldest first.
    The round is counted back from the last payment, so a date that moved never adds a fifth quarter.
    ICBC moved its half-year dividend from December to October. Then the oldest of three payments is the
    one of the year before, and it does not count again."""
    past = sorted((d, v) for d, v in divs if d <= today)
    if not past or (today - past[-1][0]).days > STOPPED:
        return []
    last = past[-1][0]
    round_ = [(d, v) for d, v in past if (last - d).days < YEAR]
    return round_[1:] if len(round_) in (2, 3) and (last - round_[0][0]).days >= MOVED else round_


def week_ends(ser):
    """{Monday of a week: last close of that week}, without the week that is not over yet."""
    out = {d - dt.timedelta(days=d.weekday()): v for d, v in ser}
    if ser and ser[-1][0].weekday() < 4:
        out.pop(ser[-1][0] - dt.timedelta(days=ser[-1][0].weekday()))
    return out


def beta(ser, market):
    """How much a name moves when the market moves by one percent: the slope of its weekly moves against
    those of an S&P 500 fund over up to two years. None with less than about one year of weeks."""
    a, m = week_ends(ser), week_ends(market)
    weeks = sorted(set(a) & set(m))[-WEEKS - 1:]
    moves = [(a[y] / a[x] - 1, m[y] / m[x] - 1) for x, y in zip(weeks, weeks[1:]) if (y - x).days == 7]
    if len(moves) < LEAST:
        return None
    ma, mm = (sum(v[i] for v in moves) / len(moves) for i in (0, 1))
    var = sum((y - mm) ** 2 for _, y in moves)
    return round(sum((x - ma) * (y - mm) for x, y in moves) / var, 2) if var else None


def put(rows, closes, dividends, market, today, away=None):
    """Write the dividends of a year, the yield and beta into the rows. A name that no source answered for keeps
    its last reading: "dv" is the sum for one share, and the yield follows the price in every run. "dn" is the number
    of payments, "xd" the last ex-dividend day, and "dx" the day and the part of one payment that outweighs the others.
    `away` is {ticker: (close, dividends)} of another listing, for a name whose own listing has none."""
    for r in rows:
        t = r["t"]
        l = dividends.get(t)
        if t in (away or {}):
            close, there = away[t]
            l = [(d, v * r["pl"] / close) for d, v in there or []] if close and r.get("pl") else None
        if l or l == [] and t not in (away or {}):
            l = paid(l, today)
            n, big = sum(v for _, v in l), max(l, key=lambda x: x[1], default=None)
            r["dv"], r["dn"], r["xd"] = round(n, 6), len(l), l[-1][0].isoformat() if l else None
            r["dx"] = [big[0].isoformat(), round(big[1] / n * 100)] if len(l) > 2 and big[1] > n / 2 else None
        if r.get("dv") is not None and r.get("pl"):
            # A company with two listings counts at its average share price, like its P/E ratio.
            r["dy"] = round(r["dv"] / r["pl"] * r["p"] / (r.get("v") or r["p"]) * 100, 2)
        if t in closes and closes.get(market) and r["k"] in ("co", "etf"):
            b = beta(closes[t], closes[market])
            if b is not None:
                r["beta"] = b
