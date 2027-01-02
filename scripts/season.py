"""The page of the earnings calendar: when each company reports, and how its share price moved after its last results.

pages.py calls build() at the end of each run. It writes into data/site:
  earnings/index.html   sixteen weeks as a board, every coming day by week, and the moves after the results
  earnings/card.png     the picture for links to that page (scripts/cards.py)
own() makes the part on results days of each company page.

The days and the moves come from scripts/earnings.py. The board, the sums and the first table hold the Top 100, and the
other companies that the site follows stand at the end. A day counts as past from the close of that day on. The style and
the script of the page are in data/earnings.html.
"""
import datetime as dt, html, os, re
from types import SimpleNamespace

import agenda as AGENDA
import cards as CARDS
import earnings as EARNINGS
import found as FOUND
import parts as P
from found import HOME

ADDRESS = "earnings"
BEFORE, AFTER = 3, 12      # weeks of the board before and after the week of this day
SHOWN = 4                  # weeks with dates in the list before the rest folds away
LAST = 5                   # moves that a row shows
TOP = 15                   # a move of this many percent or more fills its half of a small bar
LARGE = 12                 # rows in the list of the largest moves
TELL, NEW = 15, 60         # a move of this many percent in this many days asks for a reason (todo.py)
MISSING = "a move after results without a reason: "   # todo.py looks for these lines in the run report
OWN = 6                    # results days that a company page shows before the rest folds away
HABIT = 300                # days. A company without full results that lie this far back is new on the market, and no day of a year before is known
TIME = {"pre": "Before the open", "day": "During trading", "post": "After the close"}
WEEKDAY = "Mon Tue Wed Thu Fri Sat Sun".split()
FULL = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
DAY = dt.timedelta(days=1)
esc, long, short, many, usd, worth = P.esc, P.long, P.short, AGENDA.many, AGENDA.usd, AGENDA.worth


def monday(d): return d - d.weekday() * DAY
def low(s): return s[:1].lower() + s[1:]
def one(v): return f"{P.sign(v)}{P.fix(abs(v), 1)}%"
def tone(v): return P.color(v, 0.05)
def full(xs): return [x for x in xs if not x.kind and x.pct is not None]
def mean(xs): return sum(abs(x.pct) for x in xs) / len(xs)
def total(K, xs): return sum(K.row[t]["m"] for t in {x.t for x in xs})
def share(K, xs): return P.part(100 * total(K, xs) / K.all)
def count(xs): return len({x.t for x in xs})
def some(n): return f"{n} compan{'y' if n == 1 else 'ies'}"
def clock(x): return "On the weekend" if x.d.weekday() > 4 else TIME.get(x.when, "")
def size(K, xs): return sorted(xs, key=lambda x: -K.row[x.t]["m"])


def fresh(K, t):
    """True for a company that has announced no day and has no results of a year before that could tell one."""
    ahead = [x for x in K.ahead if x.t == t and not x.kind and (x.sure or (x.d - K.start).days < EARNINGS.AHEAD)]
    return not ahead and not any(not x.kind and (K.start - x.d).days > HABIT for x in K.past.get(t, []))


def firms(K, xs, n=3):
    """The first companies in words, largest first. `n` is the number of names before the rest becomes a number."""
    who = list(dict.fromkeys(P.called(K.row[x.t]) for x in size(K, xs)))
    return P.join(who) if len(who) <= n else f"{', '.join(who[:n - 1])} and {len(who) - n + 1} others"


def linked(K, xs, n=4):
    """The same, and each name leads to the page of the company."""
    who = list(dict.fromkeys(x.t for x in size(K, xs)))
    names = [f'<a href="/{K.at[t]}/">{P.called(K.row[t])}</a>' for t in who]
    return P.join(names) if len(who) <= n else f"{', '.join(names[:n - 1])} and {len(who) - n + 1} others"


# The board.

def seat(K, x):
    """One company on the board. A day that it has not announced gets a dashed frame. After the results the move stands beside the name."""
    move = f'<em class="{tone(x.pct)}">{one(x.pct)}</em>' if x.d < K.start and x.pct is not None else ""
    label = (f"<small>{x.kind}</small>" if x.kind else "") + ("" if x.sure else '<span class="vh">, expected</span>')
    return f'<a href="/{K.at[x.t]}/"{"" if x.sure else " class=" + chr(34) + "ab" + chr(34)}>{K.tile(K.row[x.t])}<b>{P.called(K.row[x.t])}{label}</b>{move}</a>'


def column(K, days, xs):
    """One day of the board. Saturday and Sunday stand under Friday."""
    def part(d):
        today, out = [x for x in xs if x.d == d], ""
        for when, words in [*TIME.items(), (None, "Time open")]:
            here = size(K, [x for x in today if (x.when or None) == when])
            if here:
                out += (f"<h4>{words}</h4>" if d.weekday() < 5 else "") + "".join(seat(K, x) for x in here)
        return out
    first, out = days[0], ""
    for d in days:
        here = part(d)
        if here or d == first:
            out += f'<h3 data-d="{d}"><span>{WEEKDAY[d.weekday()]}</span> {short(d)}</h3>' + (here or '<p class="no">No results</p>')
    return f'<li{"" if any(x.d in days for x in xs) else " class=" + chr(34) + "nil" + chr(34)}>{out}</li>'


def board(K, xs, pick):
    """Sixteen weeks: a bar for each one that opens it, and the five days of the open one."""
    first = monday(K.start - DAY) - BEFORE * 7 * DAY
    weeks = [first + 7 * i * DAY for i in range(BEFORE + AFTER + 1)]
    by = {w: [x for x in xs if monday(x.d) == w] for w in weeks}
    most = max(map(count, by.values())) or 1
    open_ = pick if pick in by else weeks[BEFORE]
    keys = inputs = panes = ""
    for i, w in enumerate(weeks):
        n, old = count(by[w]), w + 7 * DAY <= K.start
        name = P.MON[w.month - 1] if i == 0 or w.day <= 7 else ""
        words = some(n) if n else "No company"
        inputs += f'<input class="vh" type="radio" name="wk" id="w{i}"{" checked" if w == open_ else ""} aria-label="Week of {short(w)}: {words}">'
        keys += f'<label for="w{i}"{" class=" + chr(34) + "old" + chr(34) if old else ""} title="Week of {short(w)}: {words}"><b>{n or ""}</b><i style="--h:{n / most:.3f}"></i><span>{w.day}<small>{name}</small></span></label>'
        gone = [x for x in by[w] if x.d < K.start and x.pct is not None]
        said = f"{words}, {share(K, by[w])} of the Top 100\u2019s total market value" if n else "No company of the Top 100 reports in this week."
        if gone:
            up, down = sum(tone(x.pct) == "up" for x in gone), sum(tone(x.pct) == "down" for x in gone)
            said += f". {up} rose and {down} fell on the first close after the results"
        days = [[w + d * DAY for d in ([k] if k < 4 else [4, 5, 6])] for k in range(5)]
        panes += (f'<div class="wk p{i}" style="--x:{(i + 0.5) / len(weeks):.4f}"><h2><span>Week of {short(w)}</span><small>{said}</small></h2>' +
                  (f'<ol>{"".join(column(K, d, by[w]) for d in days)}</ol>' if n else "") + "</div>")
    hint = '<li><i class="ab"></i>A dashed frame means that the company has not announced its day. The day shown is the one of a year before, moved to the same weekday.</li>' if any(not x.sure for w in by for x in by[w]) else ""
    return (f'<div class="over"><p class="how">Each bar is one week, and its number counts the Top 100 companies that report. Select a week to open it.</p><div class="weeks" role="radiogroup" aria-label="Week">{inputs}<div class="bars16">{keys}</div>{panes}</div>'
            f'<ul class="keys">{hint}</ul></div>'), by


# The lists.

def ticks(K, t):
    """The last moves of a company as small bars, the oldest one first."""
    xs = full(K.past.get(t, []))[-LAST:]
    if not xs:
        return P.DASH
    said = "; ".join(f"{long(x.d)} {one(x.pct)}" for x in xs)
    return (f'<span class="tk" title="{said}">' + "".join(f'<i class="{"pos" if x.pct > 0 else "neg"}" style="--h:{max(3, min(50, 50 * abs(x.pct) / TOP)):.0f}%"></i>' for x in xs) +
            f'</span><span class="vh">{said}</span>')


def line(K, x, ids):
    """One coming day as a row. An announced day leads to its source. The first row of a day carries its date as an id, where the calendar feed (earnings.py) leads."""
    at = f' id="on-{x.d}"' if ids and x.d not in K.seen else ""
    if ids:
        K.seen.add(x.d)
    r, xs = K.row[x.t], full(K.past.get(x.t, []))[-LAST:]
    day = (f"{WEEKDAY[x.d.weekday()]}, {short(x.d)}" if x.sure else f"About {short(x.d)}").replace(" ", "\u00a0")
    much = usd(r["m"] * mean(xs) / 100) if len(xs) > 1 else ""
    return (f'<tr{at}><td>{P.link(x.u, day) if x.u else day}</td><td><a href="/{K.at[x.t]}/">{K.tile(r)}<b>{esc(r["n"])}</b></a>' + (f"<em>{x.kind}</em>" if x.kind else "") +
            f'<small class="vn">{clock(x)}</small></td><td class="hn">{clock(x) or P.DASH}</td><td class="hn">{usd(r["m"])}</td><td class="hn">{ticks(K, x.t)}</td>'
            f'<td>{P.fix(mean(xs), 1) + "%" if much else P.DASH}<small class="vn">{much}</small></td><td class="hn">{much or P.DASH}</td></tr>')


HEAD = ('<div class="roll"><table class="dates days"><thead><tr><th>Day</th><th>Company</th><th class="hn">Time</th><th class="hn">Market cap</th><th class="hn">Last moves</th><th>Average move</th>'
        '<th class="hn">In dollars</th></tr></thead>')


def agenda(K, xs, late, ids=True):
    """The coming days, week by week. The first weeks stay open."""
    by = {}
    for x in sorted(xs, key=lambda x: (x.d, -K.row[x.t]["m"])):
        by.setdefault(monday(x.d), []).append(x)

    def block(title, here, sums=True):
        return (f'<tbody><tr class="mo"><th colspan="2" scope="rowgroup">{title}</th><td class="hn">{some(count(here))}</td><td class="hn">{usd(total(K, here)) if sums else ""}</td><td class="hn"></td><td></td><td class="hn"></td></tr>' +
                "".join(line(K, x, ids) for x in here) + "</tbody>")
    weeks = sorted(by)
    table = lambda ws, first="": HEAD + first + "".join(block(f"Week of {short(w)}", by[w]) for w in ws) + "</table></div>"
    lead = block("The day has passed, and no source confirms the results yet", sorted(size(K, late), key=lambda x: x.d), False) if late else ""
    out = table(weeks[:SHOWN], lead) if weeks or late else ""
    rest = weeks[SHOWN:]
    if rest:
        out += f'<details><summary>Show the weeks from {short(rest[0])} to {short(rest[-1])}, {sum(len(by[w]) for w in rest)} dates</summary>{table(rest)}</details>'
    return out


def tide(K, xs):
    """The move after the latest results of each company, from the largest fall to the largest rise."""
    xs = sorted(xs, key=lambda x: x.pct)
    ys = P.steps(min(0, xs[0].pct), max(0, xs[-1].pct), 5)
    lo, hi = ys[0], ys[-1]
    y = lambda v: 100 * (hi - v) / (hi - lo)
    grid = "".join(f'<i class="gl{" z" if not v else ""}" style="top:{y(v):.2f}%"><span>{P.sign(v)}{P.fix(abs(v))}%</span></i>' for v in ys)
    bars = ""
    for x in xs:
        r = K.row[x.t]
        said = f"{P.called(r)}, {long(x.d)}: {one(x.pct)}" + (f", {P.sign(x.usd)}{usd(abs(x.usd))} of market value" if x.usd else "")
        bars += f'<a href="/{K.at[x.t]}/" aria-label="{said}" data-r="{said}"><i class="{"pos" if x.pct > 0 else "neg"}" style="top:{y(max(0, x.pct)):.2f}%;height:{100 * abs(x.pct) / (hi - lo):.2f}%"></i></a>'
    ends = "".join(f'<span class="end {c}" style="top:{y(x.pct):.2f}%">{P.called(K.row[x.t])} <b>{one(x.pct)}</b></span>' for x, c in ((xs[0], "lo"), (xs[-1], "hi")))
    rest = "Each bar is one company. Select one to see its name and its day."
    return f'<p id="ro-g" data-d="{rest}">{rest}</p><div class="plot tide"><div class="pl">{grid}{bars}{ends}</div></div>'


def peers(K, title, xs):
    row = lambda x: (f'<a class="peer" href="/{K.at[x.t]}/">{K.tile(K.row[x.t])}<b>{P.called(K.row[x.t])}<small>{long(x.d)}' + (f", {P.sign(x.usd)}{usd(abs(x.usd))}" if x.usd else "") + f'</small></b><span class="{tone(x.pct)}">{one(x.pct)}</span></a>')
    return f"<div><h3>{title}</h3>{''.join(map(row, xs))}</div>"


def jumps(K):
    return sorted((x for xs in K.past.values() for x in full(xs)), key=lambda x: -abs(x.pct))[:LARGE]


def largest(K, xs):
    """The largest moves of all followed companies, with what lay behind them."""
    rows = ""
    for x in xs:
        why = f"{esc(x.why[0])} {P.link(x.why[1], 'Source')}" if x.why else ""
        rows += (f'<tr><td><a href="/{K.at[x.t]}/">{K.tile(K.row[x.t])}<b>{P.called(K.row[x.t])}</b></a><small>{why}</small></td><td>{long(x.d).replace(" ", chr(160))}</td>'
                 f'<td class="{tone(x.pct)}">{one(x.pct)}<small>{P.sign(x.usd) + usd(abs(x.usd)) if x.usd else ""}</small></td></tr>')
    return f'<div class="roll"><table class="jumps"><thead><tr><th>Company and reason</th><th>Results on</th><th>Share price</th></tr></thead><tbody>{rows}</tbody></table></div>'


# The part on the page of a company.

def soon(next_, today):
    """One sentence for the description of a company page, or nothing."""
    x = EARNINGS.coming(next_, today)
    return f" {'Next results on' if x.sure else 'Next results about'} {long(x.d)}." if x and (x.sure or (x.d - today).days <= EARNINGS.AHEAD) else ""


def own(r, done, next_, today):
    """When the company reports next, and how its share price moved after each of its last results. `today` is the last day that is over."""
    who, x, past = P.called(r), EARNINGS.coming(next_, today), [x for x in done if x.sure][::-1]
    if not x and not past:
        return ""
    if not x:
        text = f"No coming day is known for {who}."
    elif x.sure:
        text = f"{who} reports next on {P.link(x.u, f'<b>{FULL[x.d.weekday()]}, {long(x.d)}</b>')}{', ' + low(clock(x)) if clock(x) else ''}."
    else:
        text = f"{who} has not announced its next results day. The results should come <b>about {long(x.d)}</b>, on the same weekday as a year before."
    later_ = [y for y in next_ if y.sure and y is not x and y.d > today]
    if later_:
        text += f" It has also announced {P.join([(P.link(y.u, long(y.d)) if y.u != (x and x.u) else long(y.d)) + (f' ({y.kind})' if y.kind else '') for y in later_])}."
    usual = full(past)
    rows = [[(P.link(y.u, f"<b>{long(y.d)}</b>") if y.u else f"<b>{long(y.d)}</b>") + (f"<em>{y.kind}</em>" if y.kind else "") + (f"<small>{esc(y.why[0])} {P.link(y.why[1], 'Source')}</small>" if y.why else ""),
             long(EARNINGS.day(y.to)), f'<span class="{tone(y.pct)}">{one(y.pct)}</span>' if y.pct is not None else P.DASH, f"{P.sign(y.usd)}{usd(abs(y.usd))}" if y.usd else P.DASH] for y in past]
    head = ["Results on", "Period to", "Share price", "Market cap"]
    body = P.table(head, rows[:OWN]) if rows else ""
    if len(rows) > OWN:
        body += f"<details><summary>Show {len(rows) - OWN} earlier days</summary>{P.table(head, rows[OWN:])}</details>"
    note = ([f"The share price moved {P.fix(mean(usual), 1)}% on average after the last {len(usual)} full results, up or down."] if len(usual) > 2 else []) + \
        (["A move compares the first close that knows the results with the close before it, in the currency of the share."] if any(y.pct is not None for y in past) else [])
    return P.section(4, "Results days", f'<p class="lead">{text}</p>{body}<p class="cap">{" ".join(note)} <a href="/{ADDRESS}/">See the results days of all companies</a></p>')


# The page.

def hero(K, ahead, latest, lamps, when):
    """The top of the page, and what the picture of the page shows."""
    day = next((x for x in ahead if not x.kind), ahead[0]).d
    next_, soon = [x for x in ahead if x.d == day], [x for x in ahead if (x.d - K.start).days < 30]
    weeks = {}
    for x in [x for x in ahead if (x.d - K.start).days < 7 * AFTER] or ahead:
        weeks.setdefault(monday(x.d), []).append(x)
    most = max(weeks, key=lambda w: (count(weeks[w]), -w.toordinal()))
    peak, n = weeks[most], count(weeks[most])
    sure = any(x.sure for x in next_)
    stats = [("Next 30 days", f"{count(soon)}<small>{some(count(soon)).split()[1]}</small>"), ("Busiest week", f"{short(most)}<small>{some(n)}</small>")]
    if latest:
        up, down = sum(tone(x.pct) == "up" for x in latest), sum(tone(x.pct) == "down" for x in latest)
        stats += [("Average move", f"{P.fix(mean(latest), 1)}%<small>after the latest results</small>"), ("Rose and fell", f"{up} and {down}<small>after the latest results</small>")]
    text = (f"{some(n)} report in the week of {short(most)}, among them {linked(K, size(K, peak)[:3], 3)}. " if n > 3 else f"{firms(K, peak, 3)} report{'s' * (n == 1)} in the week of {short(most)}. ") + \
        f"{'Together they are' if n > 1 else 'It is'} worth {worth(total(K, peak))}, {share(K, peak)} of the Top 100\u2019s total market value."
    lone = count(next_) == 1
    said = f"{linked(K, next_)} {'report' + 's' * lone if sure else 'should report'} on that day. {'It makes' if lone else 'They make'} up {share(K, next_)} of the Top 100\u2019s total market value {when}."
    today = day < K.start + DAY and K.clock
    top = (f'<div class="hero annual gate season"><div class="wrap"><div><h1><small>Earnings calendar, {"today" if today else "next date"}</small> {short(day)}</h1><p class="worth"><b>{worth(total(K, next_))}</b><span>{said}</span></p></div>'
           f'<div><dl class="moves">{"".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in stats)}</dl><p class="say">{text}</p></div>{lamps}</div></div>')
    return top, day, next_


def page(K, clock, snap):
    """(title, description, body, the week for the picture)"""
    big = {r["t"] for r in K.co[:K.size]}
    ahead = sorted((x for x in K.ahead if x.t in big), key=lambda x: (x.d, -K.row[x.t]["m"]))
    near = [x for x in ahead if (x.d - K.start).days < EARNINGS.AHEAD]
    latest = [full(K.past[r["t"]])[-1] for r in K.co[:K.size] if full(K.past.get(r["t"], []))]
    year = (ahead[0].d if ahead else snap).year
    title = f"Earnings calendar {year}: when the {K.size} largest companies report"
    desc = f"See the day on which each of the {K.size} largest companies in the world reports its results, and how its share price moved after the last ones. With a calendar for your phone."
    shot = None
    lamps, by = board(K, [x for r in K.co[:K.size] for x in K.past.get(r["t"], [])] + near, monday(next((x for x in ahead if not x.kind), ahead[0]).d) if ahead else None)
    if ahead:
        top, day, next_ = hero(K, ahead, latest, lamps, f"at {clock}" if clock else f"at the close of {long(snap)}")
        desc = f"Next date: {html.unescape(firms(K, next_))} on {long(day)}. {desc}"
        shot = (monday(day), by[monday(day)]) if by.get(monday(day)) else None
    else:
        top = f'<div class="hero annual gate season"><div class="wrap"><div><h1><small>Earnings calendar</small> No date</h1><p class="worth"><span>No coming day is stored after {long(snap)}.</span></p></div>{lamps}</div></div>'
    late = [x for x in K.late if x.t in big]
    none = [r for r in K.co[:K.size] if fresh(K, r["t"])]
    lead = '<p class="lead">A day with a link is announced, and the link leads to the page that names it. The time refers to the trading hours of the exchange on which the share trades.</p>'
    out = [P.section(1, "Every date", lead + agenda(K, near, late) +
                     (f'<p class="open"><b>No day yet:</b> {P.join([f"<a href={chr(34)}/{K.at[r["t"]]}/{chr(34)}>{P.called(r)}</a>" for r in none])}. {"They are" if len(none) > 1 else "It is"} new on the market, so no day of a year before is known.</p>' if none else "") +
                     '<p class="cap">\u201cAbout\u201d marks a day that the company has not announced. The rule takes the day of a year before and adds 364 days, which gives the same weekday. For 341 reports of 2026 it found the exact day in 57% of the cases, and 94% came within a week of it. '
                     "The average move is that of the share price after the last full results, up or down, with the same move in market value next to it.<span class=\"hn\"> Each small bar is one of these moves, the oldest one first.</span></p>" if near or late else "", at="dates")]
    if latest:
        rank = sorted(latest, key=lambda x: x.pct)
        up, down = sum(tone(x.pct) == "up" for x in latest), sum(tone(x.pct) == "down" for x in latest)
        out.append(P.section(2, "How share prices moved after the latest results", f'<p class="lead">{up} of {len(latest)} share prices rose on the first close after the results, and {down} fell. The average move was {P.fix(mean(latest), 1)}%.</p>' + tide(K, latest) +
                             f'<div class="pair">{peers(K, "Largest falls", rank[:5])}{peers(K, "Largest rises", rank[::-1][:5])}</div>'
                             '<p class="cap">A move compares the first close that knows the results with the close before it, in the currency of the share. News of the same day on other matters is part of it.</p>', at="moves"))
    if jumps(K):
        out.append(P.section(3, f"The largest moves since {AGENDA.MONTH[EARNINGS.day(EARNINGS.START).month - 1]} {EARNINGS.START[:4]}", f'<p class="lead">This list covers all {len(K.co)} companies that the site follows.</p>' + largest(K, jumps(K)), at="largest"))
    feed = HOME + "earnings.ics"
    out.append('<div class="pair">' + P.section(4, "Follow these dates in your calendar",
        "<p>Your calendar app can show one entry for each day on which a Top 100 company reports. When a company announces or moves its day, your calendar changes with it.</p>"
        f'<p><a class="go" href="{feed.replace("https:", "webcal:")}">Open in Apple Calendar</a></p><p>For Google Calendar, use a computer: next to Other calendars select +, then From URL, and paste this address.</p><p><code>{feed}</code></p>'
        '<p class="cap">The calendar holds names, days and times, and no prices. The same days are in <a href="/data/#results-days">a file for Excel and other programs</a>.</p>', at="calendar") + P.section(5, "Where the days come from",
        "<p>A US company sends its results to the SEC on the same day, and this site reads those filings every evening. The time of the filing tells if the results came before, during or after the trading hours.</p>"
        "<p>For all other companies the day comes from their own calendar or press release. Each announced day above links to the page that names it.</p>"
        "<p>Some companies publish only sales, a trading update or production numbers between two full reports. Those days carry a label, and the average move leaves them out.</p>", at="how") + "</div>")
    small = [x for x in K.ahead if x.t not in big and (x.d - K.start).days < EARNINGS.AHEAD]
    if small:
        out.append(P.section(6, f"Ranks {K.size + 1} to {len(K.co)}", f'<p class="lead">The site follows {len(K.co) - K.size} more companies that are close to the Top 100 or were in it.</p><details><summary>Show their {len(small)} dates</summary>' +
                             agenda(K, small, [x for x in K.late if x.t not in big], False) + "</details>", at="more"))
    return title, desc, f'{top}\n<div class="wrap annals">{"".join(out)}</div>', shot


def picture(K, first, xs, logos, brand, pen):
    """The week of the next date, as the board shows it, for the picture of a shared link."""
    days = []
    for i in range(5):
        here = [x for x in size(K, xs) if x.d.weekday() == i or i == 4 and x.d.weekday() > 4]
        days.append((f"{WEEKDAY[i]} {(first + i * DAY).day}", [(logos.get(x.t) or K.row[x.t]["n"][0], x.sure) for x in here]))
    n = count(xs)
    under = f"{some(n)} of the Top 100 report{'s' * (n == 1)}. Together they are worth {worth(total(K, xs))}." if n > 1 else f"{html.unescape(firms(K, xs))} reports. It is worth {worth(total(K, xs))}."
    return CARDS.week(pen, f"Week of {short(first)}", under, days, "" if all(x.sure for x in xs) else "A dashed frame marks a day that the company has not announced yet.", brand)


def known(K, title, url, snap):
    """The page and the calendar feed for search engines (schema.org)."""
    days = [x.d for t in K.past for x in K.past[t]] + [x.d for x in K.ahead]
    trail = [(FOUND.NAME, HOME), ("Earnings calendar", url)]
    return FOUND.script({"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "url": url, "name": title, "dateModified": snap.isoformat()},
        {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]},
        {"@type": "Dataset", "name": "Results days of the largest public companies", "url": url, "creator": {"@type": "Organization", "name": FOUND.NAME, "url": HOME}, "isAccessibleForFree": True, "dateModified": snap.isoformat(),
         "description": "The days on which the largest public companies in the world report their results, past and coming, with the time of day, the end of the period and a link to the source.",
         "variableMeasured": ["Day of the results", "Time of the results", "End of the period"], "distribution": [{"@type": "DataDownload", "encodingFormat": "text/calendar", "contentUrl": HOME + "earnings.ics"}],
         **({"temporalCoverage": f"{min(days)}/{max(days)}"} if days else {})}]})


def build(site, tpl, foot, tile, at, rows, K, snap, looks, brand, pen, clock=None, logos=None, size_=100):
    """Write the page. Returns (its web address or None, [(file, picture)], lines for the run report).
    `K` is what earnings.work() gives back, and `looks` holds the texts of data/days.html, data/unlocks.html and data/earnings.html."""
    co = sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"])
    if not any(done or coming for done, coming in K.values()):
        return None, [], ["earnings page: none, because no day is stored"]
    start = snap if clock else snap + DAY
    B = SimpleNamespace(days=K, co=co, row={r["t"]: r for r in co}, at=at, tile=tile, size=min(size_, len(co)), seen=set(), clock=clock, start=start, all=sum(r["m"] for r in co[:size_]))
    every = {t: done + coming for t, (done, coming) in K.items()}
    B.past = {t: [x for x in xs if x.sure and x.d < start] for t, xs in every.items()}
    B.ahead = [x for xs in every.values() for x in xs if x.d >= start]
    B.late = [x for xs in every.values() for x in xs if x.d < start and not x.sure and not x.kind]
    title, desc, body, shot = page(B, clock, snap)
    url, here = f"{HOME}{ADDRESS}/", os.path.join(site, ADDRESS)
    os.makedirs(here, exist_ok=True)
    style = "\n".join(re.search(r"<style>.*?</style>", x, re.S)[0] for x in looks)
    meta = P.meta(title, desc, url, f"{url}card.png?{snap}" if shot else HOME + "og.png") + "\n" + known(B, title, url, snap)
    tpl = tpl.replace('class="more"', 'class="more" aria-current="page"')     # the tray at the top marks this page
    with open(os.path.join(here, "index.html"), "w", encoding="utf-8") as f:
        f.write(P.fill(tpl, TITLE=esc(title), DESC=esc(desc), META=meta, STYLE=style + "\n", MAIN=body, FOOT=foot + re.search(r"<script>.*?</script>", looks[-1], re.S)[0]))
    said = [f"earnings page: {sum(map(len, B.past.values()))} past days, {len({(x.t, x.d) for x in B.ahead if x.sure})} announced and {len({(x.t, x.d) for x in B.ahead if not x.sure})} expected"]
    told = [x for xs in B.past.values() for x in full(xs) if not x.why]
    top = {id(x) for x in jumps(B)}
    said += [f"{MISSING}{B.row[x.t]['n']} ({x.t}), results on {x.d}, {one(x.pct)}" for x in sorted(told, key=lambda x: -abs(x.pct)) if id(x) in top or abs(x.pct) >= TELL and (snap - x.d).days <= NEW]
    return url, [(os.path.join(here, "card.png"), picture(B, *shot, logos or {}, brand, pen))] if shot else [], said
