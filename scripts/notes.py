"""The daily note: what changed at a US close, in a few sentences.

refresh.py works out the notes of all closes with work(). days.py puts each one on the page of its day, and daily.py
makes the page of the newest ones and the feed for news readers, Slack and mail tools.

Every sentence comes from the stored closes and share counts, so nobody has to write one. A close offers far
more facts than a note can hold, and the rarest one becomes the headline. To find it, each fact gets a strength,
such as the size of a loss or the number of closes since the last time. The program then counts on how many
earlier closes the strongest fact of the same kind was at least as strong. A weight says how much a kind of
fact matters to a reader.

A fact has two texts. The page shows the one with all amounts. The feed takes the other one. It holds sums of many
companies and round limits such as $2 trillion, but no price, no value and no change of a single company, because
the terms of the price source forbid handing its data on.

data/news.json holds the reason of a large move with its source, where someone has looked it up. todo.py names
the days that miss one:
  {"2026-11-23": ["What happened, in one sentence.", "https://..."]}
"""
import datetime as dt, html, json, math, os, re
from types import SimpleNamespace

import days as DAYS
import history as HIST
import parts as P

fix, long, short, words = P.fix, P.long, P.short, P.words
SIZE, TEN, NEAR = 100, 10, 25   # the list, its top, and how far down a change of places is worth a sentence
AGAIN = 8                       # what happened fewer closes ago than this happens "again"
LONG = 20                       # a record that is older than this many closes is worth its date
PAST = 60                       # closes that a new one is compared with at least
CROWD = 5                       # companies that make an industry large enough for a sentence
CROWDS = {"Chips": "chip makers", "Banks": "banks", "Medicines": "drug makers", "Software and cloud": "software and cloud companies", "Oil and gas": "oil and gas companies"}
MONTH = "January February March April May June July August September October November December".split()
COUNT = "zero one two three four five six seven eight nine ten eleven twelve".split()
WEIGHT = {"new": 3, "one": 3, "total": 1.3, "move": 1.25, "tier": 1.2, "ten": 1.2, "free": 1.1, "jump": 1.0, "pass": 1.0, "swap": 0.9, "crowd": 0.9, "run": 0.9, "gap": 0.8}
OTHERS = "new one ten tier pass free jump crowd gap".split()   # the kinds that can stand in the middle of a note
MORE, LEAST = 2, 1.0            # how many of them, and the score that one needs
RARE, KIND = 10, 2              # days that stood out, and how many of them may have a headline of the same kind
BIG, ASK, WEEKS = 2.0, 4.5, 15  # a change of the list in percent, or the score of a headline about one company, that needs a reason, and for how many closes


def load(folder):
    path = os.path.join(folder, "news.json")
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def number(n): return COUNT[n] if n < len(COUNT) else str(n)
def rate(v): return f"{fix(abs(v), 2 if abs(v) < 9.995 else 1)}%"
def went(v, up="rose", down="fell"): return f"{up if v > 0 else down} {rate(v)}" if abs(v) >= 0.005 else "did not move"
def dollars(v): return f"${fix(abs(v) / 1e12, 2)} trillion" if abs(v) >= 9.995e11 else f"${fix(abs(v) / 1e9, 0 if abs(v) >= 9.5e9 else 1)} billion"
def shares(n): return f"{fix(n / 1e3, 2)} billion" if n >= 1e3 else f"{fix(n, 0 if n >= 20 or abs(n - round(n)) < 0.05 else 1)} million"


def age(days):
    """A length of time that reaches back to the first stored close, and maybe further."""
    return (f"more than {number(days // 365)} years" if days >= 730 else "more than a year" if days > 365 else
            f"at least {number(int(days / 30.44))} months" if days >= 61 else f"at least {number(days // 7)} weeks" if days >= 14 else "at least a week")


def shut(d):
    """True for a weekday on which New York does not trade, by the rules of its exchanges."""
    a, b, c = d.year % 19, d.year // 100, d.year % 100   # Easter
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    k = h + l - 7 * ((a + 11 * h + 22 * l) // 451) + 114
    fixed = lambda x: (x.month, x.day) in ((1, 1), (6, 19), (7, 4), (12, 25))
    m, n, w, one = d.month, d.day, d.weekday(), dt.timedelta(days=1)
    return (fixed(d) or w == 4 and fixed(d + one) and (m, n) != (12, 31) or w == 0 and fixed(d - one) or d == dt.date(d.year, k // 31, k % 31 + 1) - 2 * one
            or w == 0 and (m in (1, 2) and 15 <= n <= 21 or m == 5 and n >= 25 or m == 9 and n <= 7) or w == 3 and m == 11 and 22 <= n <= 28)


def tied(s): return re.sub(rf"(?<=Top) (?=100?\b)|(?<=\d) (?=[tb]illion)|(?<={'|'.join(P.MON)}) (?=\d)", "\u00a0", s)   # "Top 100", "$5 trillion" and "Dec 14" stay on one line


def turn(ago): return min(1, math.log(2 + ago) / math.log(2 + LONG))   # two companies that change places every few days are no news


def fact(kind, raw, who, head, full, more="", bare=None, part=1):
    """One thing that happened. `head` is the headline, `more` what follows the headline, and `full` the sentence when something else
    is the headline. `bare` is (head, full, more) for the feed, and `part` lowers the score of something that happened a few closes ago too."""
    return SimpleNamespace(kind=kind, raw=raw, who=list(who), text=(head, full, more), bare=bare or (head, full, more), part=part, score=0.0)


class Notes:
    """Works out the notes of all closes in K (see days.build). Close number i is self.days[i]."""

    def __init__(self, K, news=None):
        self.K, self.days, self.news, self.made = K, K.days, news or {}, {}
        self.open = {t: set(HIST.decode(K.past.H["px"].get(t, ""), K.past.start)) for t in K.row}
        self.born = {t: min(x) for t, x in self.open.items() if x and min(x) > self.days[0]}   # companies that were listed since then
        self.size = [self.gains(d) for d in K.days]
        self.top = [self.largest(i) for i in range(len(K.days))]
        self.every = [[]] + [[f for make in (self.first, self.fresh, self.tiers, self.ten, self.passed, self.moves, self.jumps, self.total, self.spans, self.gap, self.crowds, self.runs, self.free, self.swap)
                              for f in make(i)] for i in range(1, len(K.days))]
        best = {k: [max((f.raw for f in fs if f.kind == k), default=0) for fs in self.every] for k in WEIGHT}
        for i, fs in enumerate(self.every):
            for f in fs:
                if f.kind == "span":
                    f.score = f.raw
                    continue
                old = best[f.kind][1:i] if i > PAST else best[f.kind][1:i] + best[f.kind][i + 1:PAST + 1]
                f.score = f.part * WEIGHT[f.kind] * (math.log(1 + f.raw) if f.kind == "free" else math.log((len(old) + 1) / (1 + sum(x >= f.raw for x in old))))

    def name(self, t): return "{" + t + "}"   # plain() and linked() put the name in
    def names(self, ts): return P.join([self.name(t) for t in ts])
    def close(self, i): return self.K.close[self.days[i]]
    def old(self, i): return age((self.days[i] - self.days[0]).days)
    def when(self, d, i): return short(d) if d.year == self.days[i].year or (self.days[i] - d).days < 60 else long(d)

    def gains(self, d):
        """{ticker: what its share price did to its value, in dollars} of the companies that traded on the day."""
        c = self.K.close[d]
        return {t: v - v / (1 + c.d1[t] / 100) for t, v in c.top if c.d1[t] is not None}

    def grew(self, i, ts):
        """The change of these companies together since the close before, in percent."""
        c = self.close(i)
        ts = [t for t in ts if c.dc[t] is not None]
        then = sum(c.value[t] / (1 + c.dc[t] / 100) for t in ts)
        return 100 * (sum(c.value[t] for t in ts) / then - 1) if then else 0.0

    def largest(self, i):
        """The extremes of a day, for the comparison with other days."""
        c, g, by = self.close(i), self.size[i], {}
        ts = [t for t, _ in c.top]
        for t in ts:
            if t in g:
                by.setdefault(self.K.row[t].get("ind"), []).append(t)
        pc = [c.d1[t] for t in g]
        return SimpleNamespace(up=max(g.values(), default=0), down=min(g.values(), default=0), pup=max(pc, default=0), pdown=min(pc, default=0), all=c.chg,
                               ten=self.grew(i, ts[:TEN]), rest=self.grew(i, ts[TEN:]), crowd={k: (self.grew(i, v), v) for k, v in by.items() if k in CROWDS and len(v) >= CROWD})

    def held(self, i, test):
        """(closes since test() was false last, the first close since then or None when it was true at every close).
        test(j) says whether something was so at close j. Looks back from the close before i."""
        for j in range(i - 1, -1, -1):
            if not test(j):
                return i - j, self.days[j + 1]
        return i + 1, None

    def stood(self, i, day, *ts):
        """ "since Dec 10" for a state that began on that day. Without a day it goes back to the first day of trading of one of `ts`, or beyond the first close."""
        if day:
            return f"since {self.when(day, i)}"
        new = max((t for t in ts if t in self.born), key=self.born.get, default=None)
        return f"since {'it' if new == ts[0] else self.name(new)} began to trade on {self.when(self.born[new], i)}" if new else f"for {self.old(i)}" if i >= LONG else ""

    def was(self, i, words, day, *ts):
        """A sentence about the state before this close, or nothing in the first weeks, when nobody knows how long it had lasted."""
        since = self.stood(i, day, *ts)
        return f"{words} {since}." if since else ""

    def record(self, i, test, word="in"):
        """(closes since test() was true last, "since Oct 3" or "in at least 11 months")."""
        ago, day = self.held(i, lambda j: not test(j))
        return ago, f"since {self.when(self.days[i - ago], i)}" if day else f"{word} {self.old(i)}"

    def change(self, i, t):
        """What the value of a company did since the close before, in percent: its price, its share count and the exchange rate together."""
        a, b = self.close(i - 1).value.get(t), self.close(i).value.get(t)
        return 100 * (b / a - 1) if a and b else None

    def both(self, i, a, b):
        """What the values of two companies did, when both are known. A change of places always agrees with them."""
        g, h = self.change(i, a), self.change(i, b)
        return f"Its value {went(g)}, and that of {self.name(b)} {went(h)}. " if g is not None and h is not None else ""

    def ahead(self, a, b):
        """A test for held(): b was ahead of a at close j."""
        def test(j):
            r = self.close(j).rank
            return r.get(b, 1e9) < r.get(a, 1e9)
        return test

    # The facts of a close.
    def first(self, i):
        a, b = self.close(i).top[0][0], self.close(i - 1).top[0][0]
        if a == b:
            return []
        _, day = self.held(i, lambda j: self.close(j).top[0][0] == b)
        head, last = f"{self.name(a)} passed {self.name(b)} and is the largest company in the world", self.was(i, f"{self.name(b)} had held first place", day, b)
        return [fact("one", 1, (a, b), head, head + ".", self.both(i, a, b) + last, (head, head + ".", last))]

    def fresh(self, i):
        """Companies on their first day of trading."""
        c, out = self.close(i), []
        for t, v in c.top:
            if self.born.get(t) == self.days[i]:
                head = f"{self.name(t)} traded for the first time and came in at #{c.rank[t]}"
                out.append(fact("new", 1, (t,), head, head + ".", f"It was worth {dollars(v)} at the close.", (head, head + ".", "")))
        return out

    def tiers(self, i):
        """Companies that crossed a whole trillion."""
        now, was, out = self.close(i).value, self.close(i - 1).value, []
        for t, v in now.items():
            a, b = int(was.get(t, 0) // 1e12), int(v // 1e12)
            if a == b or t not in was:
                continue
            up, line = b > a, max(a, b)
            ago, day = self.held(i, lambda j: (self.close(j).value.get(t, 0) < line * 1e12) == up)
            A, p, limit, side, other = self.name(t), self.change(i, t), f"${line} trillion", *(("above", "below") if up else ("below", "above"))
            head = f"{A} {'climbed' if up else 'fell'} {side} {limit}"
            full = ((f"{A} is back above {limit}." if up else f"{A} fell below {limit} again.") if ago < AGAIN and day else
                    f"{A} closed {side} {limit} for the first time" + (f" since {self.when(self.days[i - ago], i)}." if day else "." if t in self.born or i < LONG else f" in {self.old(i)}."))
            last = self.was(i, f"It had been {other} that line", day, t)
            out.append(fact("tier", (1 + 0.25 * line) * math.log(2 + ago), (t,), head, full, f"Its value {went(p)}. {last}".strip(), (head, full, last), turn(ago)))
        return out

    def ten(self, i):
        now, was = [[t for t, _ in self.close(x).top[:TEN]] for x in (i, i - 1)]
        came, left = [t for t in now if t not in was], [t for t in was if t not in now]
        if not came:
            return []
        ago, day = self.held(i, lambda j: came[0] not in [t for t, _ in self.close(j).top[:TEN]])
        head, last = f"{self.names(came)} replaced {self.names(left)} in the Top 10", self.was(i, f"{self.name(came[0])} had been outside", day, came[0])
        return [fact("ten", math.log(2 + ago), came + left, head, head + ".", (self.both(i, came[0], left[0]) if len(came) == 1 else "") + last, (head, head + ".", last), turn(ago))]

    def passed(self, i):
        """Companies near the top that are ahead of another one since this close."""
        c, was, out = self.close(i), self.close(i - 1), []
        for t, _ in c.top[:NEAR]:
            k = c.rank[t]
            over = sorted((y for y, r in was.rank.items() if r < was.rank.get(t, 0) and c.rank.get(y, 1e9) > k), key=was.rank.get)
            if not over:
                continue
            ago, day = self.held(i, self.ahead(t, over[0]))
            A, B = self.name(t), self.names(over)
            head, last = f"{A} passed {B} for #{k}", self.was(i, f"{self.name(over[0])} had been ahead", day, over[0], t)
            full = (f"{A} is back at #{k}, ahead of {B}." if ago < AGAIN and day else self.was(i, f"{A} moved up to #{k} and passed {B}, which had been ahead", day, over[0], t) if len(over) == 1 else
                    "") or f"{A} passed {B} and is now #{k}."
            out.append(fact("pass", (1.9 if k <= 3 else 1.5 if k <= TEN else 1.0) * math.log(2 + ago), [t] + over, head, full, self.both(i, t, over[0]) + last, (head, full, last), turn(ago)))
        return out

    def moves(self, i):
        """The company that gained the most value, and the one that lost the most."""
        g, out = self.size[i], []
        for up in (True, False):
            t = (max if up else min)(g, key=g.get, default=None)
            if t is None or (g[t] > 0) != up:
                continue
            ago, last = self.record(i, lambda j: self.top[j].up >= g[t] if up else self.top[j].down <= g[t], "for")
            A, amount, verb, past = self.name(t), dollars(g[t]), *(("added", "gained") if up else ("lost", "lost"))
            rare, best = f"No company has {past} as much in one day {last}." if ago >= LONG else "", f"{A} {past} more value than any other company"
            out.append(fact("move", abs(g[t]) / self.close(i).sum, (t,), f"{A} {verb} {amount} in one day", f"{A} alone {verb} {amount}." if up == (self.close(i).chg >= 0) else f"{A} {verb} {amount}, more than any other company.",
                            f"Its shares {went(self.close(i).d1[t])}. {rare}".strip(), (best, best + ".", rare)))
        return out

    def jumps(self, i):
        """The share that rose the most, and the one that fell the most."""
        g, c, out = self.size[i], self.close(i), []
        for up in (True, False):
            t = (max if up else min)(g, key=lambda t: c.d1[t], default=None)
            if t is None or (c.d1[t] > 0) != up:
                continue
            ago, last = self.record(i, lambda j: self.top[j].pup >= c.d1[t] if up else self.top[j].pdown <= c.d1[t], "for")
            A, verb, past, what = self.name(t), *(("rose", "risen", "rise") if up else ("fell", "fallen", "fall"))
            rare = f"No share on the list has {past} as much in one day {last}." if ago >= LONG else f"The company is #{c.rank[t]} in the Top 100."
            out.append(fact("jump", abs(c.d1[t]), (t,), f"{A} {verb} {rate(c.d1[t])} in one day", f"The share price of {A} {verb} {rate(c.d1[t])}, the largest {what} on the list.", rare,
                            (f"{A} had the largest {what} in the Top 100", f"{A} had the largest {what} of all shares on the list.", rare)))
        return out

    def total(self, i):
        c, up = self.close(i), self.close(i).chg >= 0
        ago, last = self.record(i, lambda j: self.top[j].all >= c.chg if up else self.top[j].all <= c.chg)
        by = sum(v - v / (1 + c.dc[t] / 100) for t, v in c.top if c.dc[t] is not None)
        n = sum((v or 0) > 0 if up else (v or 0) < 0 for v in c.dc.values())
        if abs(c.chg) < 0.005:
            return [fact("total", 0, (), "The Top 100 did not move", f"The 100 companies together did not move, and {n} of them rose.", f"Of the 100 companies, {n} rose.")]
        verb, word, best = ("gained", "rose", "best") if up else ("lost", "fell", "worst")
        say = f"The 100 companies together {verb} {dollars(by)} ({rate(c.chg)}), " + (f"and {n} of them {word}." if n > 44 else f"although only {n} of them {word}.")
        rare = f" That makes it the {best} day {last}." if ago >= LONG else ""
        head = f"The Top 100 had its {best} day {last}" if rare else f"The Top 100 {verb} {dollars(by)}"
        more = say if rare else f"That is a {'gain' if up else 'loss'} of {rate(c.chg)}, and {n} of the 100 companies {word}."
        return [fact("total", abs(c.chg), (), head, say + rare, more)]

    def spans(self, i):
        """What the value of the list did over the week, the month or the year that ends with this close."""
        d = self.days[i]
        left = lambda end: any(x.weekday() < 5 and not shut(x) for x in (d + dt.timedelta(days=k) for k in range(1, (end - d).days + 1)))   # does another close come before the end?
        for name, first, end in (("year", d.replace(month=1, day=1), d.replace(month=12, day=31)), ("month", d.replace(day=1), (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)),
                                 ("week", d - dt.timedelta(days=d.weekday()), d + dt.timedelta(days=4 - d.weekday()))):
            j = max((j for j in range(i) if self.days[j] < first), default=None)
            if j is None or left(end):
                continue
            a, b = self.close(j), self.close(i)
            v = 100 * (b.sum / a.sum - 1)
            if name == "week":
                return [fact("span", 0, (), "", f"Over the week the value of the list {went(v)}.")]
            when = str(d.year) if name == "year" else MONTH[d.month - 1]
            n, say = len({t for t, _ in b.top} - {t for t, _ in a.top}), f"from {words(a.sum)} to {words(b.sum)}"
            came = "No company came in over that time." if not n else f"Since the start of the {name}, {number(n)} {'company' if n == 1 else 'companies'} came in and as many dropped out."
            out = fact("span", 9 if name == "year" else 0, (), f"The Top 100 {went(v, 'gained', 'lost')} in {when}", f"In {when} the value of the list {went(v)}, {say}.", f"The value of the list went {say}. {came}")
            out.chg = v
            return [out]
        return []

    def gap(self, i):
        """The ten largest companies against the other 90."""
        a, b = self.top[i].ten, self.top[i].rest
        up = a > b
        ago, last = self.record(i, lambda j: self.top[j].ten - self.top[j].rest >= a - b if up else self.top[j].ten - self.top[j].rest <= a - b)
        if ago < LONG:
            return []
        head = f"The Top 10 {'pulled ahead of' if up else 'fell behind'} the rest of the Top 100"
        full = f"The Top 10 {went(a, 'gained', 'lost')}, and the rest of the Top 100 {went(b, 'gained', 'lost')}."
        return [fact("gap", abs(a - b), (), head, full, f"{full} {'They have not been as far apart ' + last}.")]

    def crowds(self, i):
        """Industries with an unusual day."""
        out = []
        for k, (v, ts) in self.top[i].crowd.items():
            up, past = v > 0, [self.top[j].crowd[k][0] for j in range(len(self.days)) if j != i and k in self.top[j].crowd]
            ago, last = self.record(i, lambda j: k in self.top[j].crowd and (self.top[j].crowd[k][0] >= v if up else self.top[j].crowd[k][0] <= v))
            if ago < LONG or len(past) < 2:
                continue
            best, who = f"{'best' if up else 'worst'} day {last}", CROWDS[k]
            full = f"The {number(len(ts))} {who} on the list together {went(v, 'gained', 'lost')}, their {best}."
            head = f"The {who} had their {best}"
            out.append(fact("crowd", abs(v) / (math.sqrt(sum(x * x for x in past) / len(past)) or 1), (), head, full, f"Together the {number(len(ts))} {who} on the list {went(v, 'gained', 'lost')}."))
        return out

    def runs(self, i):
        """Gains or losses of the whole list in a row."""
        up, n = self.close(i).chg > 0, 0
        while n <= i and (self.close(i - n).chg > 0) == up:
            n += 1
        head = f"The Top 100 {'rose' if up else 'fell'} at {number(n)} closes in a row"
        return [fact("run", n, (), head, f"The list has now {'risen' if up else 'fallen'} at {number(n)} closes in a row.")] if n >= 5 else []

    def free(self, i):
        """Locked shares that became free since the close before, and new shares."""
        out, a, b = [], self.days[i - 1], self.days[i]
        for t, _ in self.close(i).top:
            for e in self.K.past.C.get(t, {}).get("ev") or []:
                if not e.get("n") or e["k"] not in ("unlock", "issue") or e.get("e") or not a < dt.date.fromisoformat(e["d"]) <= b:
                    continue
                part = 100 * e["n"] / sum(n for _, n, _, _ in self.K.past.parts(t, b))
                if part < 0.5:
                    continue
                A, n = self.name(t), shares(e["n"])
                head = f"{n} shares of {A} left their lockup" if e["k"] == "unlock" else f"{A} issued {n} new shares"
                out.append(fact("free", part, (t,), head, f"{head}, {fix(part, 1)}% of all its shares.", f"They are {fix(part, 1)}% of all its shares."))
        return out

    def swap(self, i):
        """Companies that came into the Top 100, and the ones that made room."""
        now, was = [{t for t, _ in self.close(x).top} for x in (i, i - 1)]
        rank = self.close(i).rank
        came, left = sorted(now - was, key=rank.get), sorted(was - now, key=lambda t: rank.get(t, 1e9))
        if not came:
            return []
        past = {t: self.held(i, lambda j, t=t: self.close(j).rank.get(t, 1e9) > SIZE) for t in came}
        star = max(came, key=lambda t: past[t][0])
        (ago, day), A, B = past[star], self.names(came), self.names(left)
        last = self.was(i, "had been outside", day, star)
        if len(came) == 1:
            head = f"{A} took the place of {B} in the Top 100"
            full = f"{A} is back in the Top 100 in the place of {B}." if ago < AGAIN and day else head + "."
            return [fact("swap", math.log(2 + ago), came + left, head, full, f"It {last}" if last else "", part=turn(ago))]
        head = f"{A} came into the Top 100" if len(came) == 2 else f"{number(len(came)).capitalize()} companies came into the Top 100"
        full = f"{A} came into the Top 100, and {B} dropped out."
        return [fact("swap", math.log(2 + ago), came + left, head, full, (f"{B} dropped out." if len(came) == 2 else full) + (f" {self.name(star)} {last}" if last else ""), part=turn(ago))]

    def edge(self, i):
        """(company, how close in numbers, how close in a word) for the one right below the list, when it missed it by little."""
        c = self.close(i)
        last, out = (sorted(c.rank, key=c.rank.get)[SIZE - 1:SIZE + 1] + [None])[:2]
        lack = 100 * (c.value[last] / c.value[out] - 1) if out else 9
        return (out, f"by {fix(lack, 2)}%" if lack >= 0.005 else "by less than 0.01%", "narrowly") if lack < 0.5 else None

    def listed(self, i, lead):
        """What happened at the end of the list: [(text, bare text)] about the companies that came and went, and about the one that missed it by little."""
        f, near = next((f for f in self.every[i] if f.kind == "swap"), None), self.edge(i)
        out = [(f.text[1], f.bare[1])] if f and lead.kind != "swap" else []
        if out and lead.kind == "new" and f.who[:1] == lead.who and len(f.who) == 2:   # the headline names the company that came in
            out = [(f"{self.name(f.who[1])} dropped out of the Top 100.",) * 2]
        if near and len(f.who if f else ()) < 6:
            t, *much = near
            if out and out[0][0].endswith(f" of {self.name(t)}."):
                return [tuple(f"{x[:-1]}, which missed it {m}." for x, m in zip(out[0], much))]
            out.append(tuple(f"{self.name(t)} missed {'it' if f and t in f.who else 'the Top 100'} {m}." for m in much))
        return out

    def note(self, i):
        """What the page and the feed say about close i, or None for the first one. The text is a list of paragraphs, and the companies in it stand in braces."""
        if i < 1 or i in self.made:
            return self.made.get(i)
        every = sorted(self.every[i], key=lambda f: -f.score)
        lead, get = every[0], lambda k: next((f for f in every if f.kind == k), None)
        used, kinds, mid = set(lead.who), {lead.kind}, []
        part = next((f for f in every if f.kind == "move" and (self.size[i][f.who[0]] > 0) == (self.close(i).chg >= 0)), None)   # the company behind the total
        top = [f for k in ("total", "run", "span") if k != lead.kind and (f := get(k))]
        if part and not used & set(part.who):
            top.append(part); used |= set(part.who); kinds.add("move")
        for f in every:
            if f.kind in OTHERS and f.kind not in kinds and f.score >= LEAST and not used & set(f.who) and len(mid) < MORE:
                mid.append(f); used |= set(f.who); kinds.add(f.kind)
        body = [(f.text[1], f.bare[1]) for f in top], [(f.text[1], f.bare[1]) for f in sorted(mid, key=lambda f: OTHERS.index(f.kind))] + self.listed(i, lead)
        if lead.kind == "span":   # the sentences about the whole year stand alone
            body = [], [tuple("On the last day the" + x[3:] for x in body[0][0])] + body[0][1:] + body[1]
        why = ["{" + str(self.days[i]) + "}"] * (str(self.days[i]) in self.news)
        paras = lambda n, more: [" ".join(x) for x in ([more] * bool(more) + why + [x[n] for x in body[0]], [x[n] for x in body[1]]) if x]
        self.made[i] = SimpleNamespace(day=self.days[i], head=lead.text[0], text=paras(0, lead.text[2]), bare_head=lead.bare[0], bare=paras(1, lead.bare[2]),
                                       who=lead.who, kinds=[lead.kind] + [f.kind for f in top + mid], score=lead.score, chg=lead.chg if lead.kind == "span" else self.close(i).chg)
        return self.made[i]

    def rare(self):
        """The notes with the rarest headlines, newest first."""
        out, had = [], {}
        for x in sorted((self.note(i) for i in range(1, len(self.days))), key=lambda x: -x.score):
            had[x.kinds[0]] = had.get(x.kinds[0], 0) + 1
            if had[x.kinds[0]] <= KIND and len(out) < RARE:
                out.append(x)
        return sorted(out, key=lambda x: x.day, reverse=True)

    def asks(self):
        """The notes of the last weeks about a large move that has no reason in data/news.json yet."""
        xs = [(self.note(i), self.close(i).chg) for i in range(max(1, len(self.days) - WEEKS), len(self.days))]
        return [x for x, v in xs if str(x.day) not in self.news and (abs(v) >= BIG or x.score >= ASK and x.kinds[0] in ("new", "one", "move", "jump"))]

    # The text with the names of the companies, and with the reason of the day.
    def put(self, text, name, why):
        return re.sub(r"\{(.+?)\}", lambda m: why(*self.news[m[1]]) if m[1] in self.news else name(m[1], P.called(self.K.row[m[1]])), text)

    def plain(self, text): return self.put(text, lambda t, n: html.unescape(n), lambda said, url: said)
    def shown(self, text): return self.put(tied(text), lambda t, n: n, lambda said, url: P.esc(said))
    def linked(self, text, home="/"): return self.put(tied(text), lambda t, n: f'<a href="{home}{self.K.at[t]}/">{n}</a>', lambda said, url: f"{P.esc(said)} ({P.link(url, 'source')})")


def work(rows, at, past, closes, snap, news=None):
    """The notes of all closes up to `snap`, or None before the second one. `closes` is (days with a US close, order), and `at` the address of each company."""
    close = DAYS.read(past, closes[1], [d for d in closes[0] if d <= snap], SIZE)
    return Notes(SimpleNamespace(close=close, days=sorted(close), row={r["t"]: r for r in rows if r["k"] == "co"}, at=at, past=past), news) if len(close) > 1 else None
