"""What a company is worth: every block of its shares at that block's own price.

A run works out each value again as share count x close x exchange rate. Nothing is carried
over from the value before, so a bad reading is gone with the next good one.

Most companies have one block. Some have shares on two markets that cannot be swapped for each
other and trade at different prices, such as ICBC in Shanghai and in Hong Kong. data/facts.json
splits their count:
  "blocks": {"1398.HK": [["601398.SS", 269612.2125, 1, "Shanghai"], ["1398.HK", null, 1, "Hong Kong"]]}
A block is [ticker, listed shares in millions, ordinary shares in one of them, name on the page].
null stands for the rest of the count in shares.json.

"dividends": {"TM": "7203.T"} names the listing to read the dividends from, for a name whose own listing
has none or wrong ones on Yahoo.

"home": {"SAP": "EUR"} names the currency of the home exchange, for a company that is followed through its
US shares (see reasons.py).

"values": {"IHC.AE": [["2026-06-30", 229, "https://...", "Report on the first half of 2026"], ...]} holds what a company
without daily closes was worth, in billions of dollars, oldest first, each with its source. A value stands until the next one.

Two more parts of facts.json correct stored figures:
  "bars": {"1398.HK": {"2019": 294.6}}   year-end values in billions of dollars
  "fix":  [{"t": ticker, "k": field, "old": wrong figure, "new": right figure, "why": "..."}]
"""
import bisect, datetime as dt, json, os

import history as HIST
import shares as SHARES

DAY = dt.timedelta(days=1)


def load(path):
    return {"blocks": {}, "bars": {}, "float": {}, "dividends": {}, "home": {}, "values": {}, "fix": [], **(json.load(open(path)) if os.path.exists(path) else {})}


def fix(rows, F):
    """Put the corrections of facts.json in place. A second time changes nothing."""
    R = {r["t"]: r for r in rows}
    for t, years in F["bars"].items():
        if t in R:
            h = {**dict(R[t]["h"]), **{int(y): round(v * 1e9) for y, v in years.items()}}
            R[t]["h"] = [[y, v] for y, v in sorted(h.items())]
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


def typed(F, t, day):
    """The value in dollars that a person entered for a company without closes: the last one up to `day`, or None."""
    got = [v for d, v, *_ in F["values"].get(t, []) if d <= day.isoformat()]
    return got[-1] * 1e9 if got else None


def renew(r, F, log):
    """Put the newest of these values on the page, once it is newer than the one there."""
    new = F["values"].get(r["t"])
    if not new or new[-1][0] <= (r.get("pd") or ""):
        return
    (day, v, *_), end = new[-1], dt.date(int(new[-1][0][:4]) - 1, 12, 31)
    k, base = v * 1e9 / r["m"], typed(F, r["t"], end)
    r.update(m=round(v * 1e9), p=round(r["p"] * k, 4), pd=day, d1=None, d7=None, d30=None, ytd=round((v * 1e9 / base - 1) * 100, 2) if base else None)
    if r.get("rnow"):
        now = round(r["rnow"] * k, 2)
        lo, hi = min(r["rlo"], now), max(r["rhi"], now)
        r.update(rlo=lo, rhi=hi, rnow=now, rng=f"{lo:.2f} to {hi:.2f}", rp=round((now - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0, off=round((now / hi - 1) * 100, 1))
    log.append(f"value {r['t']}: ${v:.1f} B entered for {day}")


def others(F):
    """Tickers of the blocks that trade away from the main listing."""
    return sorted({b[0] for t, bs in F["blocks"].items() for b in bs if b[0] != t})


def split(t, n, c, F):
    """[(ticker, listed shares in millions, ordinary shares in one of them, name), ...] for n million ordinary shares."""
    bs = F["blocks"].get(t, [[t, None, c.get("r", 1), ""]])
    fixed = sum(k * per for _, k, per, _ in bs if k is not None)
    return [(sym, k if k is not None else (n - fixed) / per, per, name) for sym, k, per, name in bs]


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

    def at_close(self, t, day):
        """The value at the company's last close up to `day`, like the date picker on the page."""
        if ("days", t) not in self.memo:
            self.memo["days", t] = sorted(HIST.decode(self.H["px"].get(t, ""), self.start))
        days = self.memo["days", t]
        i = bisect.bisect_right(days, day)
        return self.value(t, days[i - 1]) if i else None

    def mix(self, t):
        """{day: value / value of the same shares at the main listing's price}, for each stored close."""
        out = {}
        for day in HIST.decode(self.H["px"].get(t, ""), self.start):
            v, p, n = self.value(t, day), self.usd(t, day), self.C[t]["now"][1] * SHARES.at(self.C[t], day, self.start)
            if v and p:
                out[day] = v / (n / self.C[t].get("r", 1) * p * 1e6)
        return out
