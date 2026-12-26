"""What a company is worth: every block of its shares at that block's own price.

A run works out each value again as share count x close x exchange rate. Nothing is carried
over from the value before, so a bad reading is gone with the next good one.

Most companies have one block. Some have shares on two markets that cannot be swapped for each
other and trade at different prices, such as ICBC in Shanghai and in Hong Kong. data/facts.json
splits their count:
  "blocks": {"1398.HK": [["601398.SS", 269612.2125, 1, "Shanghai"], ["1398.HK", null, 1, "Hong Kong"]]}
A block is [ticker, listed shares in millions, ordinary shares in one of them, name on the page].
null stands for the rest of the count in shares.json.

Two more parts of facts.json correct stored figures, once each:
  "bars": {"1398.HK": [[2015, 2019, [269612.2125, 86794.0446]]]}   year-end values to work out
      again from the closes of those years, with the listed shares of each block at the time
  "fix":  [{"t": ticker, "k": field, "old": wrong figure, "new": right figure, "why": "..."}]
"""
import datetime as dt, json, os

import history as HIST
import shares as SHARES

DAY = dt.timedelta(days=1)


def load(path):
    return {"blocks": {}, "bars": {}, "float": {}, "fix": [], **(json.load(open(path)) if os.path.exists(path) else {})}


def fix(rows, F):
    R = {r["t"]: r for r in rows}
    for x in F["fix"]:
        if R.get(x["t"], {}).get(x["k"]) == x["old"]:
            R[x["t"]][x["k"]] = x["new"]


def join(D, C, path):
    """Add the companies in data/watch.json that data.json does not hold yet."""
    if not os.path.exists(path):
        return []
    W, have = json.load(open(path)), {r["t"] for r in D["rows"]}
    new = [r for r in W["rows"] if r["t"] not in have]
    D["rows"] += new
    for r in new:
        C.setdefault(r["t"], W["shares"][r["t"]])
    return new


def others(F):
    """Tickers of the blocks that trade away from the main listing."""
    return sorted({b[0] for t, bs in F["blocks"].items() for b in bs if b[0] != t})


def split(t, n, c, F):
    """[(ticker, listed shares in millions, ordinary shares in one of them, name), ...] for n million ordinary shares."""
    bs = F["blocks"].get(t, [[t, None, c.get("r", 1), ""]])
    fixed = sum(k * per for _, k, per, _ in bs if k is not None)
    return [(sym, k if k is not None else (n - fixed) / per, per, name) for sym, k, per, name in bs]


def old_bars(rows, F, series, cur_of, log):
    """Work out the year-end values listed under "bars" from monthly closes. `series` reads them.
    The stored value of such a year is wrong, so a year without a close loses its bar."""
    for r in rows:
        t, spans = r["t"], F["bars"].get(r["t"])
        if not spans or r.get("hb") == spans:
            continue
        syms = [b[0] for b in F["blocks"][t]]
        curs = {cur_of(s) for s in syms} - {"USD"}
        px, fx = {s: series(s) for s in syms}, {c: series(c + "USD=X") for c in curs}
        if not all(list(px.values()) + list(fx.values())):
            log.append(f"year-end values of {r['n']}: no monthly closes now, the next run tries again")
            continue
        def at(ser, y):
            return next((v for d, v in reversed(ser) if d.year == y), None)
        h, new = dict(map(tuple, r["h"])), {}
        for first, last, counts in spans:
            for y in range(first, last + 1):
                got = [(n, at(px[s], y), 1 if cur_of(s) == "USD" else at(fx[cur_of(s)], y)) for s, n in zip(syms, counts)]
                new[y] = round(sum(n * p * x for n, p, x in got) * 1e6) if all(p and x for _, p, x in got) else None
        log.append(f"year-end values of {r['n']} worked out again, $ B: " + ", ".join(
            f"{y} {h.get(y, 0) / 1e9:.0f} to " + (f"{v / 1e9:.0f}" if v else "none") for y, v in sorted(new.items())))
        r["h"] = [[y, v] for y, v in sorted({**h, **new}.items()) if v]
        r["hb"] = spans


class Past:
    """Values on earlier days, from the stored closes, exchange rates and share counts."""

    def __init__(self, H, C, F, cur_of, pegs):
        self.start = dt.date.fromisoformat(H["start"])
        self.H, self.C, self.F, self.cur_of, self.pegs, self.memo = H, C, F, cur_of, pegs, {}

    def last(self, kind, key, day):
        """The stored figure for `day`, or the last one before it."""
        if kind == "fx" and key in self.pegs:
            return self.pegs[key]
        if (kind, key) not in self.memo:
            days, out, v = HIST.decode(self.H[kind].get(key, ""), self.start), [], None
            for i in range((max(days) - self.start).days + 1 if days else 0):
                v = days.get(self.start + dt.timedelta(days=i), v)
                out.append(v)
            self.memo[kind, key] = out
        out = self.memo[kind, key]
        i = (day - self.start).days
        return None if i < 0 or not out else out[min(i, len(out) - 1)]

    def usd(self, sym, day):
        v, c = self.last("px", sym, day), self.cur_of(sym)
        rate = 1 if c == "USD" else self.last("fx", c, day)
        return v * rate * (0.01 if sym.endswith(".L") else 1) if v and rate else None

    def parts(self, t, day):
        c = self.C[t]
        return split(t, c["now"][1] * SHARES.at(c, day, self.start), c, self.F)

    def value(self, t, day):
        """US dollars, or None when a price is missing."""
        if t not in self.C or day < self.start:
            return None
        got = [(n, self.usd(sym, day)) for sym, n, _, _ in self.parts(t, day)]
        return None if any(p is None for _, p in got) else sum(n * p for n, p in got) * 1e6

    def mix(self, t):
        """{day: value / value of the same shares at the main listing's price}, for each stored close."""
        out = {}
        for day in HIST.decode(self.H["px"].get(t, ""), self.start):
            v, p, n = self.value(t, day), self.usd(t, day), self.C[t]["now"][1] * SHARES.at(self.C[t], day, self.start)
            if v and p:
                out[day] = v / (n / self.C[t].get("r", 1) * p * 1e6)
        return out
