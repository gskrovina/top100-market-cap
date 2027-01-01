"""A page for every US close since December 1, 2025, and a page for every year.

pages.py calls build() at the end of each run. It writes into data/site:
  2026-03-31/index.html   the top 100 at that close, with what changed (scripts/notes.py), who came in and who dropped out
  2026-03-31/card.png     the picture for links to a day of the last weeks, or to one that stood out
  2026/index.html         the year: each close as a lamp, who came in, who dropped out and why, the top ten of every month
  2026/card.png           the picture for links to that year and to its other days (scripts/cards.py)

These pages show closes only. A run while the market is open therefore makes them up to the close before.
Every run works them out again from data/history.json and data/shares.json, so a share count that is corrected
later changes an old page as well. The log in data/log.json stays as it was written.

data/years.json holds a sentence for each company that came in or dropped out in a year, with its source:
  {"2026": {"notes": {"NVO": ["Why its value fell.", "https://..."]}}}
A company without one shows only what its price, its share count and the exchange rate did.
The style and the script of these pages are in data/days.html.
"""
import bisect, datetime as dt, json, math, os, re
from collections import Counter
from types import SimpleNamespace

import cards as CARDS
import cutline as CUT
import found as FOUND
import history as HIST
import parts as P
import reasons as WHY
from found import HOME

FIRST = CUT.START              # the closes before this day only feed the first changes
FULL = 2.0                     # a day that moves the total by this many percent lights its lamp fully
TEN, MOST = 10, 8              # places in the monthly table, and companies in a list before the rest folds away
SHOWN = 30                     # the last closes, each with a picture of its own and a lamp on the pictures
MONTH = "January February March April May June July August September October November December".split()
WEEK = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
QUARTER = "First Second Third Fourth".split()
esc, fix, long, short, pct, cap, words = P.esc, P.fix, P.long, P.short, P.pct, P.cap, P.words
ONE = dt.timedelta(days=1)


def load(folder):
    path = os.path.join(folder, "years.json")
    return {y: x["notes"] for y, x in json.load(open(path, encoding="utf-8")).items()} if os.path.exists(path) else {}


def said(d): return f"{MONTH[d.month - 1]} {d.day}, {d.year}"
def tone(v): return f' class="{P.color(v)}"' if P.color(v) else ""
def move(v): return f"<span{tone(v)}>{pct(v)}</span>"
def money(v): return f"<span{tone(v)}>{P.sign(v)}{cap(abs(v))}</span>"
def many(n, one, more=None): return f"{n} {one if n == 1 else more or one + 's'}"


def read(past, order, days, size):
    """{day: what the page of that close shows} for the `days` with a US close since FIRST. order(day) gives [(ticker, value), ...], largest first.

    "d1" is the change of each share price on the day, or None when its exchange was closed. "dc" is its change since the US close before.
    A closed exchange counts as no change there, and a day on which only New York was closed counts at the next US close. "chg" is the
    change of the 100 companies together, worked out from "dc". The main page does the same in rowAt() and thenOf()."""
    held = {t: tuple(zip(*sorted(HIST.decode(x, past.start).items()))) for t, x in past.H["px"].items() if x}
    move = lambda vs, i, j: round((vs[i] / vs[j] - 1) * 100, 2)
    out = {}
    for before, d in zip([None, *days], days):
        if d < FIRST or len(order(d)) < size:
            continue
        top, d1, dc = order(d)[:size], {}, {}
        for t, _ in top:
            ds, vs = held.get(t, ((), ()))
            i, j = bisect.bisect_right(ds, d) - 1, bisect.bisect_right(ds, before) - 1 if before else -1
            d1[t] = move(vs, i, i - 1) if i > 0 and ds[i] == d else None
            dc[t] = move(vs, i, j) if j >= 0 else None
        now = sum(v for t, v in top if dc[t] is not None)
        then = sum(v / (1 + dc[t] / 100) for t, v in top if dc[t] is not None)
        out[d] = SimpleNamespace(top=top, value=dict(order(d)), rank={t: i + 1 for i, (t, _) in enumerate(order(d))}, d1=d1, dc=dc,
                                 sum=sum(v for _, v in top), chg=(now / then - 1) * 100 if then else 0.0)
    return out


# Lamps: one for each close, green when the 100 companies gained and red when they lost.
def lamp(K, d, text="", on=False, place=""):
    """`text` stands in the lamp. A lamp without one belongs to the board of a year, where a line above the lamps shows `data-r`."""
    c, x = K.close.get(d), K.daily and d in K.close and K.daily.note(K.days.index(d))
    head = esc(K.daily.plain(x.head)) if x else ""
    if not c:
        return f"<i{f' style={chr(34)}{place}{chr(34)}' if place else ''}>{text}</i>"
    p, up = min(1, abs(c.chg) / FULL), c.chg >= 0
    kind = ("g" if up else "r") + (" hot" if p > 0.55 else "") + (" ink" if text and p > (0.45 if up else 0.65) else "")   # dark digits on a bright lamp
    return (f'<a class="{kind}" style="--p:{round(22 + 78 * p)}%{";" + place if place else ""}" href="/{d}/"'
            + (f' title="{pct(c.chg)}{head and ": " + head}"' if text else f' data-r="{WEEK[d.weekday()][:3]}, {long(d)}|{pct(c.chg)}|{words(c.sum)}|{head}"') +
            f' aria-label="{long(d)}, {pct(c.chg)}"{" aria-current=" + chr(34) + "page" + chr(34) if on else ""}>{text}</a>')


def weekdays(first, last):
    return [d for d in (first + dt.timedelta(days=i) for i in range((last - first).days + 1)) if d.weekday() < 5]


def month_end(y, m): return dt.date(y + m // 12, m % 12 + 1, 1) - ONE


def month_board(K, d):
    """The month around a day, with a lamp for each close."""
    cells = weekdays(d.replace(day=1), month_end(d.year, d.month))
    i = K.days.index(next(x for x in K.days if (x.year, x.month) == (d.year, d.month)))
    j = i + sum((x.year, x.month) == (d.year, d.month) for x in K.days)
    to = lambda x, sign, what: f'<a class="to" href="/{x}/" aria-label="{what}, {MONTH[x.month - 1]} {x.year}">{sign}</a>' if x else '<span class="to"></span>'
    return (f'<nav class="month" aria-label="Closes of {MONTH[d.month - 1]} {d.year}"><p>{to(K.days[i - 1] if i else None, "‹", "Last close of the month before")}<b>{MONTH[d.month - 1]} {d.year}</b>'
            f'{to(K.days[j] if j < len(K.days) else None, "›", "First close of the next month")}</p>'
            '<div class="lamps">' + "".join(f"<span>{w[:3]}</span>" for w in WEEK[:5]) +
            "".join(lamp(K, x, str(x.day), x == d, f"grid-column:{x.weekday() + 1}" if x == cells[0] else "") for x in cells) + "</div></nav>")


def year_board(K, y, first):
    """The whole year in four blocks. A column is a week, and a weekday without a close stays dark."""
    out, before = [], first
    for q in range(4):
        cells = weekdays(dt.date(y, 3 * q + 1, 1), month_end(y, 3 * q + 3))
        week = lambda d: (d - cells[0] + dt.timedelta(days=cells[0].weekday())).days // 7
        names = "".join(f'<b style="grid-column:{week(next(d for d in cells if d.month == m)) + 1}/span 4">{P.MON[m - 1]}</b>' for m in range(3 * q + 1, 3 * q + 4))
        had = [d for d in cells if d in K.close]
        chg = f"<span>{QUARTER[q]} quarter {move(100 * (K.close[had[-1]].sum / K.close[before].sum - 1))}</span>" if had else f"<span>{QUARTER[q]} quarter</span>"
        out.append(f'<div class="quarter" style="--w:{week(cells[-1]) + 1}"><p>{chg}</p><div class="names" aria-hidden="true">{names}</div><div class="lamps">' +
                   lamp(K, cells[0], place=f"grid-row:{cells[0].weekday() + 1}") + "".join(lamp(K, d) for d in cells[1:]) + "</div></div>")
        before = had[-1] if had else before
    return "".join(out)


# The page of a day.
def crossed(K, d, before):
    """(tickers that came in, tickers that dropped out) at the close of d."""
    now, was = {t for t, _ in K.close[d].top}, {t for t, _ in K.close[before].top}
    rank = K.close[d].rank
    return sorted(now - was, key=rank.get), sorted(was - now, key=lambda t: rank.get(t, 1e9))


def line(K, t, right, small=""):
    r = K.row[t]
    return f'<a class="peer" href="/{K.at[t]}/">{K.tile(r)}<b>{esc(r["n"])}{f"<small>{small}</small>" if small else ""}</b><span>{right}</span></a>'


def full_table(K, d, before):
    c, was, out = K.close[d], K.close.get(before), []
    for i, (t, v) in enumerate(c.top):
        r, k, step = K.row[t], was and was.rank.get(t, 1e9), ""
        if was and k > K.size:
            step = '<em>in</em>'
        elif was and k != i + 1:
            up = k > i + 1
            step = f'<small class="{"up" if up else "down"}" title="{many(abs(k - i - 1), "place")} {"up" if up else "down"}">{"▲" if up else "▼"}{abs(k - i - 1)}</small>'
        day = c.d1[t]
        out.append(f'<tr><td>{i + 1}</td><td>{step}</td><td><a href="/{K.at[t]}/">{K.tile(r)}<b>{esc(r["n"])}</b></a></td><td class="hn">{esc(r.get("c") or "")}</td>'
                   f'<td>{cap(v)}</td><td{tone(day or 0)}>{pct(day) if day is not None else P.DASH}</td><td class="hn">{K.now[t] if K.now.get(t, 1e9) <= K.size else "below 100"}</td></tr>')
    return ('<table class="full"><thead><tr><th>#</th><th><span class="vh">Places moved since the close before</span></th><th>Company</th><th class="hn">Country</th><th>Market cap</th><th>1 day</th>'
            f'<th class="hn">Rank now</th></tr></thead><tbody>{"".join(out)}</tbody></table>')


def told(N, x):
    """(headline, paragraphs) of a note as HTML."""
    return N.shown(x.head), "".join(f'<p class="say">{N.linked(p)}</p>' for p in x.text)


def summary(N, x, most=230):
    """The start of a note for search engines and shared links: the headline and as many whole sentences as fit."""
    out = N.plain(x.head) + "."
    for s in re.split(r"(?<=\.) (?=[A-Z{])", " ".join(x.text)):
        s = N.plain(s)
        if s[:-1] in out or len(out) + len(s) >= most:
            break
        out += " " + s
    return out


def share(N, x):
    """A button that copies the note. A phone offers its own list of apps instead."""
    return f'<button type="button" data-copy="{esc(N.plain(" ".join([x.head + "."] + x.text)))}" data-url="{HOME}{x.day}/">Share this note</button>'


def stats(K, d):
    c, end = K.close[d], next((x for x in reversed(K.days) if x.year < d.year), None)
    rows = [("All 100 together", cap(c.sum)), ("On the day", move(c.chg))] + ([(f"Since the end of {end.year}", move(100 * (c.sum / K.close[end].sum - 1)))] if end else []) + [("Rank 100", cap(c.top[-1][1]))]
    return "".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in rows)


def day_page(K, d):
    """(title, description, body, title for shared links)"""
    c, i = K.close[d], K.days.index(d)
    before, after = K.days[i - 1] if i else None, K.days[i + 1] if i + 1 < len(K.days) else None
    came, left = crossed(K, d, before) if before else ([], [])
    name, (one, most) = lambda t: P.called(K.row[t]), c.top[0]
    x, title = K.daily and K.daily.note(i), f"The 100 largest companies on {said(d)}, by market cap"
    if x:
        head, text = told(K.daily, x)
        desc, shared = summary(K.daily, x), f"{K.daily.plain(x.head)} ({long(d)})"
    else:   # the first stored close has nothing to compare it with
        head, shared = f"{name(one)} was the largest company in the world", title
        text = f'<p class="say">It had a market cap of {words(most)}.' + (f" {P.join([name(t) for t in came])} came in, and {P.join([name(t) for t in left])} dropped out." if came else "") + "</p>"
        desc = f"{re.sub('&amp;', '&', name(one))} led the ranking at the close of {said(d)} with {words(most)}. See all 100 companies with their value on that day."
    year = f'<a href="/{d.year}/">The year {d.year}</a>' if d.year in K.years else ""
    go = "".join([f'<a rel="prev" href="/{before}/">{short(before)}</a>' if before else "", f'<a rel="next" href="/{after}/">{short(after)}</a>' if after else "", year, '<a href="/daily/">All notes</a>' + share(K.daily, x) if x else ""])
    hero = (f'<div class="hero dated"><div class="wrap"><div><h1><small>The 100 largest companies on</small> {said(d)}</h1><p class="news">{head}</p>{text}'
            f'<dl class="moves four">{stats(K, d)}</dl><nav class="step" aria-label="Other days">{go}</nav></div>{month_board(K, d)}</div></div>')
    who = lambda ts: "".join(line(K, t, f"#{c.rank[t]}", cap(c.value[t])) if t in c.rank else line(K, t, "no price") for t in ts)
    side = [P.section(2, "Came in", who(came)), P.section(3, "Dropped out", who(left))]
    ranked = sorted((t for t in c.d1 if c.d1[t]), key=lambda t: -c.d1[t])
    side.append(P.section(4, "Largest rises", "".join(line(K, t, move(c.d1[t])) for t in ranked[:5] if c.d1[t] > 0)))
    side.append(P.section(5, "Largest falls", "".join(line(K, t, move(c.d1[t])) for t in ranked[:-6:-1] if c.d1[t] < 0)))
    lands = Counter(K.row[t].get("c") for t, _ in c.top if K.row[t].get("c"))
    worth = Counter()
    for t, v in c.top:
        worth[K.row[t].get("c")] += v
    order = sorted(lands, key=lambda x: (-lands[x], -worth[x]))
    lines = [[esc(x), lands[x], f"{fix(100 * worth[x] / c.sum, 1)}%"] for x in order]
    more = lambda rows: P.table(["Country", "Companies", "Share of the value"], rows)
    side.append(P.section(6, "Countries", more(lines[:MOST]) + (f"<details><summary>Show {len(lines) - MOST} more</summary>{more(lines[MOST:])}</details>" if len(lines) > MOST else "")))
    note = (f'<p class="cap">Each value is the closing price of that day times the number of shares on that day, in US dollars. Exchanges in Asia and Europe closed some hours before New York. '
            f'The change on one day is that of the share price in the currency of its exchange, and a dash marks an exchange that was closed. The last column is the rank at the latest reading. The ranks of every close are in <a href="/data/#top-100-by-day">one file</a>.</p>')
    left_col = P.section(1, "The ranking", full_table(K, d, before) + note, f" <small>{long(d)}</small>")
    body = f'{hero}\n<div class="wrap sheet"><div class="col">{left_col}</div>\n<div class="col">{"".join(side)}<section style="--o:7"><a class="go" href="/#{d}">Open this day in the ranking</a></section></div></div>'
    return title, desc, body, shared


# The page of a year.
def split(K, t, a, b):
    """What the share price, the share count and the exchange rate did between two closes, in words. Empty when a figure is missing."""
    if t not in K.past.C:
        return ""
    s = WHY.split(K.past, t, a, b, K.past.F["home"])
    if not s:
        return ""
    cur = sorted({WHY.currency(t, x[0], K.past, K.past.F["home"]) for x in K.past.parts(t, b)} - {"USD", *K.past.pegs})
    parts = [("share price", s["p"][0]), ("number of shares", s["p"][1]), (P.join([WHY.NAMES[x][0] for x in cur]) if cur else "exchange rate", s["p"][2])]
    say = ", ".join(f"{w} {P.sign(v)}{fix(abs(v), 1 if abs(v) < 99.95 else 0)}%" for w, v in parts if abs(v) >= 0.05)
    return say[:1].upper() + say[1:]


def closes_of(K, t):
    """The days with a stored close."""
    if t not in K.held:
        K.held[t] = sorted(HIST.decode(K.past.H["px"].get(t, ""), K.past.start))
    return K.held[t]


def span(K, t, first, last):
    """(first day, last day, True when the company was listed in between) of its stored closes from `first` to `last`, or None."""
    held = [d for d in closes_of(K, t) if d <= last]
    if not held:
        return None
    a = max((d for d in held if d <= first), default=held[0])
    return a, held[-1], a > first


def mover(K, t, first, last, note):
    """One company that came in or dropped out."""
    r, a, b, at = K.row[t], K.close[first], K.close[last], span(K, t, first, last)
    v0, v1 = a.value.get(t), b.value.get(t)
    fresh = at and at[2]
    # A rank below 100 counts only the followed companies, so the value stands alone there.
    spot = lambda c: f"#{c.rank[t]}<small>{cap(c.value[t])}</small>" if c.rank[t] <= K.size else cap(c.value[t])
    was = spot(a) if t in a.rank else f"Listed<small>{short(at[0])}</small>" if fresh else P.DASH
    now = spot(b) if t in b.rank else P.DASH
    base = v0 or (K.past.value(t, at[0]) if fresh else None)
    chg = P.growth(100 * (v1 / base - 1)) + ("<small>since then</small>" if fresh and not v0 else "") if v1 and base else P.DASH
    how = split(K, t, at[0], at[1]) if at else ""
    text = (f"<p>{esc(note[0])} {P.link(note[1], 'Source')}</p>" if note else "") + (f"<small>{how}</small>" if how else "")
    return (f'<tr><th scope="row"><a href="/{K.at[t]}/">{K.tile(r)}<b>{esc(r["n"])}</b></a></th><td>{was}</td><td>{now}</td><td>{chg}</td></tr>'
            f'<tr class="why"><td colspan="4">{text}</td></tr>')


def movers(K, ts, first, last, notes):
    head = f'<thead><tr><th>Company</th><th>End of {first.year}</th><th>{short(last)}</th><th>Change</th></tr></thead>'
    rows = [mover(K, t, first, last, notes.get(t)) for t in ts]
    shown = lambda a: f'<table class="movers">{head}<tbody>{"".join(a)}</tbody></table>'
    return shown(rows[:MOST]) + (f'<details><summary>Show {len(rows) - MOST} more</summary>{shown(rows[MOST:])}</details>' if len(rows) > MOST else "")


def visitors(K, days, first, last):
    """Companies that were in the top 100 during the year, and neither at its start nor at its end."""
    ends = {t for d in (first, last) for t, _ in K.close[d].top}
    seen = {}
    for d in days:
        for i, (t, _) in enumerate(K.close[d].top):
            if t not in ends:
                seen.setdefault(t, []).append((d, i + 1))
    rows = []
    for t, at in sorted(seen.items(), key=lambda x: -len(x[1])):
        d, best = min(at, key=lambda x: (x[1], x[0]))
        rows.append([f'<a href="/{K.at[t]}/">{K.tile(K.row[t])}<b>{esc(K.row[t]["n"])}</b></a>', len(at), f'#{best}<small><a href="/{d}/">{short(d)}</a></small>',
                     f"{short(at[0][0])} to {short(at[-1][0])}" if len(at) > 1 else short(d)])
    return rows


def ladder(K, first, days):
    """The top ten at the end of each month, with a line that follows each company from month to month."""
    at = [first] + [max(d for d in days if d.month == m) for m in sorted({d.month for d in days})]
    tens = [[t for t, _ in K.close[d].top[:TEN]] for d in at]
    rows = []
    for k in range(len(tens[0])):
        cells = "".join(f'<td><a href="/{K.at[x[k]]}/" data-t="{esc(x[k])}" title="{esc(K.row[x[k]]["n"])}, #{k + 1} on {long(d)}">{K.tile(K.row[x[k]])}<span class="vh">{esc(K.row[x[k]]["n"])}</span></a></td>' for d, x in zip(at, tens))
        rows.append(f'<tr><th scope="row">{k + 1}</th>{cells}</tr>')
    paths = {}
    for i, (a, b) in enumerate(zip(tens, tens[1:])):
        for t in a:
            if t in b:
                y0, y1 = a.index(t) + 0.5, b.index(t) + 0.5
                paths.setdefault(t, []).append(f"M{i + 0.5} {y0}C{i + 1} {y0} {i + 1} {y1} {i + 1.5} {y1}")
    svg = f'<svg viewBox="0 0 {len(at)} {len(tens[0])}" preserveAspectRatio="none" aria-hidden="true">' + "".join(f'<path data-t="{esc(t)}" d="{"".join(p)}"/>' for t, p in paths.items()) + "</svg>"
    name = lambda i, d: f'<th scope="col"><a href="/{d}/">{P.MON[d.month - 1]}{f"<small>{d.year}</small>" if not i else ""}</a></th>'
    return (f'<div class="ladder">{svg}<table><thead><tr><th><span class="vh">Rank</span></th>{"".join(name(i, d) for i, d in enumerate(at))}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def firsts(K, days):
    """Who was number one, close by close: [(ticker, first day, last day, closes)]."""
    runs = []
    for d in days:
        t = K.close[d].top[0][0]
        if runs and runs[-1][0] == t:
            runs[-1][2:] = [d, runs[-1][3] + 1]
        else:
            runs.append([t, d, d, 1])
    return runs


def strip(K, days):
    runs = firsts(K, days)
    won = Counter()
    for t, _, _, n in runs:
        won[t] += n
    now, shade = runs[-1][0], {}
    for i, t in enumerate(x for x, _ in won.most_common() if x != now):
        shade[t] = "abc"[min(i, 2)]
    name = lambda t: P.called(K.row[t])
    bars = "".join(f'<a class="{shade.get(t, "now")}" style="flex-grow:{n}" href="/{a}/" title="{name(t)}, {short(a)} to {short(b)}, {many(n, "close")}">{K.tile(K.row[t]) if n / len(days) > 0.06 else ""}</a>' for t, a, b, n in runs)
    keys = "".join(f'<li><i class="{shade.get(t, "now")}"></i>{name(t)}, {many(n, "close")}</li>' for t, n in won.most_common())
    return f'<div class="strip">{bars}</div><ul class="keys">{keys}</ul>'


def gains(K, first, last):
    """[(ticker, value then, value now)] of the companies that were in the top 100 on one of the two days and had a price on both."""
    a, b = K.close[first], K.close[last]
    ts = {t for t, _ in a.top} | {t for t, _ in b.top}
    return sorted(((t, a.value[t], b.value[t]) for t in ts if t in a.value and t in b.value), key=lambda x: x[1] - x[2])


def gain_table(K, rows, first, last):
    big = max(abs(b - a) for _, a, b in rows)
    out = []
    for t, a, b in rows:
        at = span(K, t, first, last)
        how = split(K, t, at[0], at[1]) if at else ""
        out.append(f'<tr><th scope="row"><a href="/{K.at[t]}/">{K.tile(K.row[t])}<b>{esc(K.row[t]["n"])}</b></a></th><td>{money(b - a)}<i class="{"pos" if b > a else "neg"}" style="width:{100 * abs(b - a) / big:.0f}%"></i></td><td>{P.growth(100 * (b / a - 1))}</td></tr>'
                   f'<tr class="why"><td colspan="3"><small>{how}</small></td></tr>')
    return f'<table class="movers gains"><thead><tr><th>Company</th><th>Market cap</th><th>In percent</th></tr></thead><tbody>{"".join(out)}</tbody></table>'


def groups(K, key, word, first, last):
    """How many of the 100 a country or a sector had at both ends of the year, and what they were worth."""
    a, b, n, v = Counter(), Counter(), Counter(), Counter()
    for t, x in K.close[first].top:
        a[K.row[t].get(key)] += 1; v[K.row[t].get(key)] += x
    for t, x in K.close[last].top:
        b[K.row[t].get(key)] += 1; n[K.row[t].get(key)] += x
    rows = [[esc(k or "Not classified"), a[k], b[k], cap(n[k]) if n[k] else P.DASH, P.growth(100 * (n[k] / v[k] - 1)) if n[k] and v[k] else P.DASH] for k in sorted(set(a) | set(b), key=lambda k: (-n[k], -v[k]))]
    head = [word, f"End of {first.year}", short(last), "Value", "Change"]
    return P.table(head, rows[:MOST]) + (f"<details><summary>Show {len(rows) - MOST} more</summary>{P.table(head, rows[MOST:])}</details>" if len(rows) > MOST else "")


def big_days(K, days):
    """The days with the largest changes, and the company that moved the total most on each."""
    def row(d):
        c = K.close[d]
        by = {t: v - v / (1 + c.dc[t] / 100) for t, v in c.top if c.dc[t]}
        t = max(by, key=lambda t: by[t] * (1 if c.chg > 0 else -1), default=None)
        return [f'<a href="/{d}/">{short(d)}</a>', move(c.chg), f"{P.called(K.row[t])} {P.sign(by[t])}{cap(abs(by[t]))}" if t else P.DASH]
    order = sorted(days, key=lambda d: K.close[d].chg)
    head = lambda w: [w, "Change", "Largest part"]
    return P.table(head("Best days"), [row(d) for d in order[:-6:-1]]) + P.table(head("Worst days"), [row(d) for d in order[:5]])


def year_page(K, y):
    days, first = [d for d in K.days if d.year == y], max(d for d in K.days if d.year < y)
    last, name = days[-1], lambda t: P.called(K.row[t])
    a, b = K.close[first], K.close[last]
    done = K.over(y)
    came, left = crossed(K, last, first)
    came.sort(key=b.rank.get); left.sort(key=a.rank.get)
    low, high = min(days, key=lambda d: K.close[d].sum), max(days, key=lambda d: K.close[d].sum)
    best, worst = max(days, key=lambda d: K.close[d].chg), min(days, key=lambda d: K.close[d].chg)
    by, runs = b.sum - a.sum, firsts(K, days)
    won = Counter()
    for t, _, _, n in runs:
        won[t] += n
    top, n = won.most_common(1)[0]
    text = [f"{many(len(came), 'company', 'companies')} came in, and the same number dropped out." if came else "The same 100 companies are on the list as at the start."]
    text.append(f"{name(top)} was number one at {'each' if n == len(days) else n} of the {len(days)} closes" + (f", and {name(runs[-1][0])} has held that place since {short(runs[-1][1])}." if runs[-1][0] != top else "."))
    if len(days) > 20:
        text.append(f'The best day was <a href="/{best}/">{short(best)}</a> with {pct(K.close[best].chg)}. On <a href="/{worst}/">{short(worst)}</a>, the worst one, the companies lost {fix(abs(K.close[worst].chg), 2)}%.')
    stats = [("Lowest", f"{cap(K.close[low].sum)}<small>{short(low)}</small>"), ("Highest", f"{cap(K.close[high].sum)}<small>{short(high)}</small>"),
             ("Rank 100 then", f"{cap(a.top[-1][1])}<small>end of {first.year}</small>"), ("Rank 100 now" if not done else "Rank 100 at the end", f"{cap(b.top[-1][1])}<small>{short(last)}</small>")]
    rest = "Each lamp is one US close. A green one marks a gain of the 100 companies on that day, a red one a loss."
    hero = (f'<div class="hero annual"><div class="wrap"><div><h1><small>The top 100 in</small> {y}</h1><p class="worth"><b>{P.sign(by)}{words(abs(by))}</b>'
            f"<span>{'a rise' if by > 0 else 'a fall'} of {fix(100 * abs(by) / a.sum, 1 if abs(by) >= a.sum / 100 else 2)}%, from {words(a.sum)} at the end of {first.year} to {words(b.sum)} at the close of {long(last)}</span></p></div>"
            f'<div><dl class="moves">{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in stats)}</dl><p class="say">{" ".join(text)}</p></div>'
            f'<div class="board"><p id="ro-b" data-d="{rest}">{rest}</p>{year_board(K, y, first)}</div></div></div>')
    notes = K.notes.get(str(y), {})
    pair = lambda *s: f'<div class="pair">{"".join(s)}</div>'
    so_far = "" if done else " so far"
    out = [pair(P.section(1, "Came in", movers(K, came, first, last, notes), f" <small>{many(len(came), 'company', 'companies')}</small>", at="in"),
                P.section(2, "Dropped out", movers(K, left, first, last, notes), f" <small>{many(len(left), 'company', 'companies')}</small>", at="out"))] if came else []
    guests = visitors(K, days, first, last)
    if guests:
        head, much = ["Company", "Closes in the top 100", "Best rank", "From and to"], lambda r: P.table(head, r)
        out.append(P.section(3, "In the top 100 for a while", f'<p class="lead">{many(len(guests), "company was", "companies were")} on the list during the year, and neither at its start nor {"at its end" if done else "now"}.</p><div class="guests">' + much(guests[:MOST]) +
                             (f"<details><summary>Show {len(guests) - MOST} more</summary>{much(guests[MOST:])}</details>" if len(guests) > MOST else "") + "</div>"))
    out.append(P.section(4, "Number one", strip(K, days), f" <small>{many(len(days), 'close')}</small>"))
    if len({d.month for d in days}) > 1:
        out.append(P.section(5, "The top ten, month by month", ladder(K, first, days) + '<p class="cap">Each column is the last close of a month. Select a month to open its full ranking.</p>', at="ten"))
    if len(days) > 4:
        line_of = lambda f: [(d, f(K.close[d])) for d in [first] + days]
        total, cut = line_of(lambda c: c.sum), line_of(lambda c: c.top[-1][1])
        out.append(pair(P.section(6, "Value of all 100", P.line_chart("all", total, "Total market cap of the 100 largest companies") + '<p class="cap">The 100 largest companies of each day, added up.</p>', P.readout("all", total)),
                        P.section(7, "Value at rank 100", P.line_chart("cut", cut, "Market cap of the company at rank 100") + '<p class="cap">A company had to be worth this much to be on the list.</p>', P.readout("cut", cut))))
    g = gains(K, first, last)
    up, down = [x for x in g[:MOST] if x[2] > x[1]], [x for x in g[:-MOST - 1:-1] if x[2] < x[1]]
    out.append(pair(P.section(8, "Gained most", gain_table(K, up, first, last) if up else "", f" <small>in {y}{so_far}</small>"),
                    P.section(9, "Lost most", gain_table(K, down, first, last) if down else "", f" <small>in {y}{so_far}</small>")))
    out.append(pair(P.section(10, "Countries", groups(K, "c", "Country", first, last)), P.section(11, "Sectors", groups(K, "sec", "Sector", first, last))))
    out.append(pair(P.section(12, "Best and worst days", big_days(K, days) if len(days) > 9 else ""), P.section(13, "How this page counts", method(K, y, first, last, done))))
    body = f'{hero}\n<div class="wrap annals">{"".join(out)}</div>'
    title = f"The 100 largest companies in {y}: who came in, who dropped out and why"
    desc = f"The top 100 by market cap {'gained' if by > 0 else 'lost'} {words(abs(by))} in {y}{so_far}. {many(len(came), 'company', 'companies')} came in and {len(left)} dropped out. See the reasons, the top ten of every month and the ranking of each day."
    return title, desc, body


def method(K, y, first, last, done):
    n, days = len(K.row), K.days
    p = [f"Each value is a closing price times the number of shares on that day, in US dollars. The list of a day holds the 100 largest of the {n} companies that this site follows.",
         f"Large companies that are not followed were checked against every close since {long(FIRST)}, and each one that had been in the top 100 was added.",
         "The change of the total compares the 100 largest companies of two dates, so it includes the companies that came in. The color of a lamp shows the change of the share prices on that day.",
         f'The days of {MONTH[days[0].month - 1]} {days[0].year} have pages as well: <a href="/{days[0]}/">open the first one</a>.' if y == 2026 else "",
         "" if done else f"The year is still going on. This page changes after every US close, and it now shows {long(last)}."]
    return "".join(f"<p>{x}</p>" for x in p if x)


def build(site, tpl, foot, tile, at, rows, now, past, closes, snap, size, notes, look, brand, pen, daily=None, logos=None):
    """Write the pages. Returns ([(address, day of its last close)], the days, [(file, picture)], lines for the run report, K).

    `closes` is (days with a US close, order), `now` the present rank of each company, `look` the text of data/days.html, and
    `daily` what notes.work() gives back. K is what these pages know, for the page of the daily note."""
    days, order = closes
    close = daily.K.close if daily else read(past, order, [d for d in days if d <= snap], size)
    if not close:
        return [], [], [], [], None
    style, script = re.fullmatch(r"\s*(<style>.*?</style>)\s*(<script>.*?</script>)\s*", look, re.S).groups()
    K = SimpleNamespace(close=close, days=sorted(close), row={r["t"]: r for r in rows if r["k"] == "co"}, at=at, tile=tile, now=now, past=past, size=size, notes=notes, held={}, daily=daily)
    K.years = sorted({d.year for d in K.days if any(x.year < d.year for x in K.days)})
    # A year is over once a later close is stored, or on its last day. The last US session of a year can fall on Dec 29 at the earliest.
    K.over = lambda y: K.days[-1].year > y or not weekdays(K.days[-1] + ONE, dt.date(y, 12, 31))
    out, jobs, said_ = [], [], []

    def put(address, picture, day, title, desc, body, shared=""):
        url = f"{HOME}{address}/"
        os.makedirs(os.path.join(site, address), exist_ok=True)
        trail = [(FOUND.NAME, HOME)] + ([(f"The year {day.year}", f"{HOME}{day.year}/")] if day.year in K.years and address != str(day.year) else []) + [(title.split(",")[0].split(":")[0], url)]
        crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]}
        head = P.meta(shared or title, desc, url, picture) + "\n" + FOUND.script(crumbs)
        with open(os.path.join(site, address, "index.html"), "w", encoding="utf-8") as f:
            f.write(P.fill(tpl, TITLE=esc(title), DESC=esc(desc), META=head, STYLE=style + "\n", MAIN=body, FOOT=foot + script))
        out.append((url, day))

    for y in K.years:
        jobs.append((os.path.join(site, str(y), "card.png"), CARDS.annual(pen, y, *card(K, y), brand)))
    pic = lambda y: f"{HOME}{y}/card.png?{K.days[-1]}" if y in K.years else HOME + "og.png"
    for y in K.years:
        put(str(y), pic(y), max(d for d in K.days if d.year == y), *year_page(K, y))
    own = {*K.days[1:][-SHOWN:], *(x.day for x in daily.rare())} if daily else ()
    for i, d in enumerate(K.days):
        put(str(d), f"{HOME}{d}/card.png?{d}" if d in own else pic(d.year), d, *day_page(K, d))
        if d in own:
            x = daily.note(i)
            jobs.append((os.path.join(site, str(d), "card.png"), CARDS.news(pen, f"{WEEK[d.weekday()]}, {long(d)}", daily.plain(x.head), [(logos or {}).get(t) or K.row[t]["n"][0] for t in x.who],
                                                                            words(K.close[d].sum), K.close[d].chg, [K.close[y].chg for y in K.days[max(0, i + 1 - SHOWN):i + 1]], brand)))
    said_.append(f"pages of days: {len(K.days)}, from {K.days[0]} to {K.days[-1]}, and of years: {', '.join(map(str, K.years)) or 'none'}")
    if K.years and os.environ.get("GITHUB_EVENT_NAME") == "push":   # the run of a branch has no page to look at
        said_ += report(K, K.years[-1])
    return out, K.days, jobs, said_, K


def card(K, y):
    """What the picture of a year shows: the change, the words under it, and [(week, weekday, percent or None)]."""
    days, first = [d for d in K.days if d.year == y], max(d for d in K.days if d.year < y)
    by = K.close[days[-1]].sum - K.close[first].sum
    cells = weekdays(dt.date(y, 1, 1), dt.date(y, 12, 31))
    week = lambda d: (d - cells[0] + dt.timedelta(days=cells[0].weekday())).days // 7
    return (f"{P.sign(by)}{words(abs(by))}", f"From {cap(K.close[first].sum)} to {cap(K.close[days[-1]].sum)}, {long(days[-1])} close",
            [(week(d), d.weekday(), K.close[d].chg if d in K.close else None) for d in cells])


def report(K, y):
    """The lists of a year for the run report: ranks and names, without prices. The countries at the end of each
    quarter are there to compare them with the lists that PwC and EY print."""
    if y not in K.years:
        return []
    days, first = [d for d in K.days if d.year == y], max(d for d in K.days if d.year < y)
    last, a, b = days[-1], K.close[first], K.close[days[-1]]
    came, left = crossed(K, last, first)
    n = lambda t: K.row[t]["n"]
    ends = {t for d in (first, last) for t, _ in K.close[d].top}
    had = Counter(t for d in days for t, _ in K.close[d].top if t not in ends)
    g = gains(K, first, last)
    quarters = [first] + [max(d for d in days if (d.month - 1) // 3 == q) for q in sorted({(d.month - 1) // 3 for d in days})]
    return [f"{y}, {first} to {last}: total {pct(100 * (b.sum / a.sum - 1))}",
            "came in: " + ", ".join(f"{n(t)} (#{a.rank.get(t, 'not listed')} to #{b.rank[t]})" for t in sorted(came, key=b.rank.get)),
            "dropped out: " + ", ".join(f"{n(t)} (#{a.rank[t]} to #{b.rank.get(t, 'no price')})" for t in sorted(left, key=a.rank.get)),
            "for a while: " + ", ".join(f"{n(t)} ({k} closes, best #{min(K.close[d].rank[t] for d in days if t in K.close[d].rank)})" for t, k in had.most_common()),
            "number one: " + ", ".join(f"{n(t)} {k} from {x}" for t, x, _, k in firsts(K, days)),
            "gained most: " + ", ".join(f"{n(t)} {pct(100 * (v1 / v0 - 1))}" for t, v0, v1 in g[:MOST]),
            "lost most: " + ", ".join(f"{n(t)} {pct(100 * (v1 / v0 - 1))}" for t, v0, v1 in g[:-MOST - 1:-1]),
            *(f"countries on {d}: " + ", ".join(f"{c} {k}" for c, k in Counter(K.row[t]["c"] for t, _ in K.close[d].top).most_common()) for d in quarters)]
