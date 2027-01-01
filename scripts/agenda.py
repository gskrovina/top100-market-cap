"""The page of the unlock calendar: when lockups end and new shares come, company by company.

pages.py calls build() at the end of each run. It writes into data/site:
  unlocks/index.html   every event of data/shares.json by date, with its size, its value and its source
  unlocks/card.png     the picture for links to that page (scripts/cards.py)

The Unlocks tab of the main page shows the same events by the same rules (renderUnl() in data/template.html), and it can
go back to an earlier date. This page holds its text in the file itself, so search engines and assistants can read it.
An unlock counts in a total when it has a number of shares and is still to come. Coming shares count at the latest price,
and past ones at the close of their own day. The style and the script of the page are in data/unlocks.html.
"""
import bisect, datetime as dt, html, math, os, re
from types import SimpleNamespace

import cards as CARDS
import found as FOUND
import history as HIST
import parts as P
import shares as SHARES
from found import HOME

ADDRESS = "unlocks"
OPEN, MOST = 12, 8         # coming events, and rows of the other lists, before the rest folds away
NEAR = 5                   # a close at most this many days before an event gives its value
KIND = {"issue": "Issuance", "unlock": "Unlock", "buyback": "Buyback"}
MONTH = "January February March April May June July August September October November December".split()
esc, long, short = P.esc, P.long, P.short


def sig(v):
    """Three digits: 43.8, 1.52, 303."""
    s = P.fix(v, max(0, 2 - math.floor(math.log10(v))))
    return s.rstrip("0").rstrip(".") if "." in s else s


def usd(v, t=" T", b=" B", m=" M"): return "$0" if not v else "$" + (sig(v / 1e12) + t if v >= 999.5e9 else sig(v / 1e9) + b if v >= 999.5e6 else sig(v / 1e6) + m)
def worth(v): return usd(v, " trillion", " billion", " million")
def count(n): return sig(n / 1e3) + " B" if n >= 999.5 else sig(n) + " M"
def shares(n): return sig(n / 1e3) + " billion" if n >= 999.5 else sig(n) + " million"
def many(n, one): return f"{n} {one}{'' if n == 1 else 's'}"
def cap1(s): return s[0].upper() + s[1:]
def low1(s): return s[0].lower() + s[1:]
def month(d): return d.year * 12 + d.month - 1
def name(k): return f"{MONTH[k % 12]} {k // 12}"
def first_of(k): return dt.date(k // 12, k % 12 + 1, 1)
def total(xs): return sum(x.v or 0 for x in xs)
def counted(xs): return [x for x in xs if x.e["k"] == "unlock" and x.n]


def price(past, r, s, d, snap):
    """What one share was worth on the day of an event, in US dollars. With two listings the events are shares of the main one."""
    if d >= snap:
        return r["p"] if r.get("ls") else r["m"] / (s["now"][1] * 1e6)
    closes = sorted(HIST.decode(past.H["px"].get(r["t"], ""), past.start))
    i = bisect.bisect_right(closes, d)
    if not i or (d - closes[i - 1]).days > NEAR:
        return None
    if r.get("ls"):
        return past.usd(r["t"], closes[i - 1])
    v = past.value(r["t"], closes[i - 1])
    return v and v / (s["now"][1] * SHARES.at(past.C[r["t"]], closes[i - 1], past.start) * 1e6)


def events(rows, past, shown, snap):
    """Every stored event in date order: company, day, number of shares in millions, value, and its part of the float and of all shares."""
    out = []
    for r in rows:
        s = shown.get(r["t"]) if r["k"] == "co" else None
        for e in (s or {}).get("ev") or []:
            d, n = P.day(e["d"]), e.get("n")
            one = price(past, r, s, d, snap) if n and not e.get("v") else None
            out.append(SimpleNamespace(t=r["t"], r=r, e=e, d=d, n=n, v=e["v"] * 1e9 if e.get("v") else n * 1e6 * one if one else None,
                                       flo=100 * n / s["f"] if n and s.get("f") else None, all=100 * n / (s.get("fd") or {}).get("n", s["now"][1]) if n else None,
                                       dated=not e.get("o"), late=bool(e.get("e")) and d <= snap, due=d > snap or bool(e.get("e"))))
    return sorted(out, key=lambda x: x.d)


def firms(xs):
    """The companies of some events in a few words, largest value first."""
    who = list(dict.fromkeys(P.called(x.r) for x in sorted(xs, key=lambda x: -(x.v or 0))))
    return P.join(who) if len(who) < 3 else f"{who[0]} and {len(who) - 1} others"


def hues(xs):
    """{ticker: class of its color} for the three companies with the largest lockups. The others share the fourth color."""
    by = {}
    for x in xs:
        if x.e["k"] == "unlock" and x.dated:
            by[x.t] = by.get(x.t, 0) + (x.v or 0)
    return {t: f"g{i + 1}" for i, t in enumerate(sorted(by, key=lambda t: -by[t])[:3])}


def when(x, year=None):
    """The day of an event. Under the heading of a month the year is left out."""
    w = esc(x.e.get("w") or long(x.d))
    return re.sub(r"([A-Z][a-z]{2}) (\d{1,2})(?!\d)", "\\1\u00a0\\2", w.replace(f", {year}", "") if year else w)


def who(K, x, tag):
    e = x.e
    return (f'<a href="/{K.at[x.t]}/">{K.tile(x.r)}<b>{esc(x.r["n"])}</b></a>' + (f'<em class="{e["k"]}">{KIND[e["k"]]}</em>' if tag or e["k"] != "unlock" else "") +
            f'<small>{esc(e["x"])} {P.link(e["u"], "Source")}</small>')


def line(K, x, flo=True, tag=False, year=None):
    """One event as a row. A phone shows the number of shares and the part of the float under the value.
    The first row of a day carries its date as an id. The chart and the calendar feed (unlocks.py) lead there."""
    at = f' id="on-{x.d}"' if x.dated and x.d not in K.seen else ""
    K.seen.add(x.d if x.dated else None)
    f, a = P.part(x.flo) if x.flo and flo else "", P.part(x.all) if x.all else ""
    under = (count(x.n) if x.n else "no number yet") + (f"<br>{f} of float" if f else f"<br>{a} of all" if a else "")
    return (f'<tr{at}><td>{when(x, year)}</td><td>{who(K, x, tag)}</td><td class="hn">{count(x.n) if x.n else P.DASH}</td><td>{usd(x.v) if x.v else P.DASH}<small class="vn">{under}</small></td>'
            + (f'<td class="hn">{f or P.DASH}</td>' if flo else "") + f'<td class="hn">{a or P.DASH}</td></tr>')


def head(day, value, flo=True):
    return (f'<div class="roll"><table class="dates"><thead><tr><th>{day}</th><th>Company</th><th class="hn">Shares</th><th>{value}</th>' +
            ('<th class="hn">% of float</th>' if flo else "") + '<th class="hn">% of all shares</th></tr></thead>')


def folded(xs, row, top, what):
    """The first rows stay open and the others fold away. A list with up to three rows more stays open as a whole."""
    n = len(xs) if len(xs) <= MOST + 3 else MOST
    table = lambda some: top + "<tbody>" + "".join(map(row, some)) + "</tbody></table></div>"
    return table(xs[:n]) + (f"<details><summary>Show {len(xs) - n} {what}</summary>{table(xs[n:])}</details>" if len(xs) > n else "")


def agenda(K, coming, late):
    """The coming events with a day, month by month."""
    by = {}
    for x in coming:
        by.setdefault(month(x.d), []).append(x)

    def block(title, xs, year, sum_):
        return (f'<tbody><tr class="mo"><th colspan="2" scope="rowgroup">{title}</th><td class="hn"></td><td>{usd(sum_) if sum_ else ""}</td><td class="hn"></td><td class="hn"></td></tr>' +
                "".join(line(K, x, year=year) for x in xs) + "</tbody>")
    months = sorted(by)
    cut = n = 0
    while cut < len(months) and (n < OPEN or n + len(by[months[cut]]) <= OPEN + 3):
        n += len(by[months[cut]])
        cut += 1
    table = lambda ks, first="": head("Day", "Value") + first + "".join(block(name(k), by[k], k // 12, total(counted(by[k]))) for k in ks) + "</table></div>"
    out = table(months[:cut], block("The day has passed, and no source confirms the event yet", late, None, 0) if late else "") if cut or late else ""
    rest = months[cut:]
    if rest:
        out += f'<details id="later"><summary>Show {name(rest[0])} to {name(rest[-1])}, {many(len(coming) - n, "event")}</summary>{table(rest)}</details>'
    return out


def locked(coming):
    """[(company row, millions of shares still locked, value, percent of all shares, first release, last release, one without a number)], largest value first."""
    by = {}
    for x in coming:
        if x.e["k"] == "unlock":
            by.setdefault(x.t, []).append(x)
    out = []
    for xs in by.values():
        sized = [x for x in xs if x.n]
        if sized:
            out.append((sized[0].r, sum(x.n for x in sized), total(sized), min(100, sum(x.all for x in sized)), sized[0], sized[-1], len(sized) < len(xs)))
    return sorted(out, key=lambda c: -c[2])


def chart(K, k0, days):
    """Twelve months, with a bar on each day on which a lockup ends. Its height is the value of the shares."""
    first, span = first_of(k0), (first_of(k0 + 12) - first_of(k0)).days
    X, top = lambda d: 100 * (d - first).days / span, max(map(total, days.values())) or 1
    tall = {d: 100 * total(xs) / top for d, xs in days.items()}
    bars, tags = [], []
    for d, xs in days.items():
        said = "; ".join(f"{P.called(x.r)}, {shares(x.n)} shares, {worth(x.v or 0)}" for x in xs)
        said = f"{when(xs[0])}: {said}" + (f". Together {worth(total(xs))}" if len(xs) > 1 else "")
        bars.append(f'<a href="#on-{d}" style="left:{X(d):.2f}%;height:{tall[d]:.2f}%" aria-label="{said}" data-r="{said}">' +
                    "".join(f'<u class="{K.hue.get(x.t, "g4")}" style="height:{100 * (x.v or 0) / (total(xs) or 1):.1f}%"></u>' for x in sorted(xs, key=lambda x: -(x.v or 0))) + "</a>")
    # The largest days carry their value, where no higher bar and no other label is in the way.
    for d in sorted((d for d in days if tall[d] > 10), key=lambda d: -tall[d])[:8]:
        x, words = X(d), f"{firms(days[d])}, {short(d)}"
        w = 0.62 * len(f"{usd(total(days[d]))} {words}")   # percent of the width, for letters of 7 pixels
        for side, a in (("", x - w / 2), ("z", x - w), ("a", x)):
            b = a + w
            if a >= 0 and b <= 100 and all(h <= tall[d] for o, h in tall.items() if a - 1 < X(o) < b + 1) and all(b + 1 < l or a - 1 > r or abs(h - tall[d]) > 14 for l, r, h in tags):
                tags.append((a, b, tall[d]))
                bars.append(f'<span class="tag {side}{" hn" if len(tags) > 2 else ""}" style="left:{x:.2f}%;bottom:{tall[d]:.2f}%"><b>{usd(total(days[d]))}</b><span class="hn"> {words}</span></span>')
                break
    months = "".join(f'<i style="left:{X(first_of(k)):.2f}%"><span>{MONTH[k % 12][:3]}{f" <small>{k // 12}</small>" if k == k0 or k % 12 == 0 else ""}</span></i>' for k in range(k0, k0 + 12))
    return f'<div class="gates"><div>{months}{"".join(bars)}</div></div>'


def hero(K, ups, snap, at_):
    """The top of the page, and what the picture of the page shows."""
    next_ = [x for x in ups if x.d == ups[0].d]
    v, n, flo = total(next_), sum(x.n for x in next_), P.part(next_[0].flo) if len(next_) == 1 and next_[0].flo else ""
    k0 = month(snap) + (month(ups[0].d) > month(snap))
    year, days = [x for x in ups if k0 <= month(x.d) < k0 + 12], {}
    for x in year:
        days.setdefault(x.d, []).append(x)
    most = max(days, key=lambda d: total(days[d]), default=None)
    within = lambda k: [x for x in ups if (x.d - snap).days <= k]
    stats = [(f"Next {k} days", f"{usd(total(within(k)))}<small>{many(len(within(k)), 'unlock')}</small>") for k in (30, 90, 180)]
    text = board = ""
    if year:
        stats.append(("Largest day", f'<a href="#on-{most}">{short(most)}</a><small>{usd(total(days[most]))}</small>'))
        by = {}
        for x in year:
            by.setdefault(month(x.d), []).append(x)
        peak = max(by.values(), key=total)
        big = max(peak, key=lambda x: x.v or 0)
        text = f"{worth(total(year))} of shares leave their lockups from {name(k0).split()[0] if k0 % 12 == 0 else name(k0)} to {name(k0 + 11)}. {MONTH[big.d.month - 1]} is the largest month"
        text += "." if len(peak) < 2 or not big.v else (f", and {esc(big.e['h'])}\u2019s {P.called(big.r)} shares make up {worth(big.v)} of it." if big.e.get("h") else f", and one {P.called(big.r)} release makes up {worth(big.v)} of it.")
        rest = "Each bar stands on the day on which a lockup ends, and its height is the value of the shares at the latest price. Select one to see where it comes from."
        names = {K.hue.get(x.t, "g4"): P.called(x.r) if x.t in K.hue else "Other companies" for x in year}
        keys = "".join(f'<li><i class="{g}"></i>{names[g]}</li>' for g in sorted(names))
        board = f'<div class="over"><p id="ro-g" data-d="{rest}">{rest}</p>{chart(K, k0, days)}<ul class="keys">{keys}</ul></div>'
    who_ = {K.at[x.t]: P.called(x.r) for x in next_}
    said = f"{cap1(shares(n))} {html.unescape(P.join(list(who_.values())))} shares"
    top = (f'<div class="hero annual gate"><div class="wrap"><div><h1><small>Unlock calendar, next {"estimated " if next_[0].e.get("e") else ""}date</small> {short(ups[0].d)}</h1><p class="worth"><b>{worth(v)}</b>'
           f'<span>{cap1(shares(n))} {P.join([f"<a href={chr(34)}/{a}/{chr(34)}>{c}</a>" for a, c in who_.items()])} shares can trade from that day'
           f'{f", {flo} of the shares that trade freely now" if flo else ""}. Values are {at_}.</span></p></div>'
           f'<div><dl class="moves">{"".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in stats)}</dl><p class="say">{text}</p></div>{board}</div></div>')
    first = first_of(k0)
    place, high = lambda d: (d - first).days / (first_of(k0 + 12) - first).days, total(days.get(most, [])) or 1
    shot = (short(ups[0].d), worth(v), f"{said}, at the price of {long(snap)}",
            [(place(d), total(xs) / high, int(K.hue.get(max(xs, key=lambda x: x.v or 0).t, "g4")[1]) - 1) for d, xs in days.items()],
            [(place(first_of(k)), MONTH[k % 12][:3]) for k in range(k0, k0 + 12)],
            (worth(high), html.unescape(f"{firms(days[most])}, {short(most)}")) if most else None)
    day = next_[0].e.get("w")
    return top, shot, f"{said} worth {worth(v)} unlock {low1(day) if day else 'on ' + long(ups[0].d)}. "


def page(K, snap, clock):
    """(title, description, body, what the picture shows)"""
    coming = [x for x in K.events if x.dated and x.d > snap]
    ups, held = counted(coming), locked(coming)
    late, open_ = [x for x in K.events if x.dated and x.late], [x for x in K.events if not x.dated and x.due]
    done = [x for x in K.events if not x.due][::-1]
    plain = [re.sub(r"\s*\(.*?\)", "", r["n"]) for r, *_ in held[:2]]
    title = "Unlock calendar: when " + (f"{plain[0]}, {plain[1]} and other lockups end" if len(plain) > 1 else "the lockups of the largest companies end")
    desc = "See every lockup release and share issue of the largest companies in the world by date, with the number of shares and a link to the source."
    shot = None
    if ups:
        top, shot, next_ = hero(K, ups, snap, f"at {clock} on {long(snap)}" if clock else f"at the close of {long(snap)}")
        desc = next_ + desc
    else:
        top = f'<div class="hero annual gate"><div class="wrap"><div><h1><small>Unlock calendar</small> No date</h1><p class="worth"><span>No unlock with a number and a day is stored after {long(snap)}.</span></p></div></div></div>'
    out = [P.section(1, "Coming up", '<p class="lead">The number next to a month adds up its unlocks.</p>' + agenda(K, coming, late) +
                     '<p class="cap">\u201cAbout\u201d and \u201cafter\u201d mark a day that depends on an earnings report, so it can move. Float means the shares that trade freely today. '
                     "All shares means the fully diluted count where one is stored, and the shares outstanding for the rest.</p>" if coming or late else "", at="coming")]
    bar = lambda r, p: f'<span class="mt"><i class="{K.hue.get(r["t"], "g4")}" style="width:{p:.1f}%"></i></span>'
    row = lambda r, n, v, p, a, z, more: (
        f'<tr><td><a href="/{K.at[r["t"]]}/">{K.tile(r)}<b>{esc(r["n"])}</b></a>{"<small>plus a release that has no number yet</small>" if more else ""}<small class="vn">{bar(r, p)}</small></td><td class="hn">{bar(r, p)}</td>'
        f'<td>{P.part(p)}</td><td class="hn">{count(n)}</td><td>{usd(v)}</td><td class="hn">{when(a)}</td><td class="hn">{when(z)}</td></tr>')
    out.append(P.section(2, "Still locked, by company", f'<p class="lead">{P.called(held[0][0])} has {shares(held[0][1])} shares left to release, {P.part(held[0][3])} of all its shares.</p>'
                         '<div class="roll"><table class="held"><thead><tr><th>Company</th><th class="hn"></th><th>% of all shares</th><th class="hn">Shares</th><th>Value</th><th class="hn">Next release</th><th class="hn">Last release</th></tr></thead><tbody>' +
                         "".join(row(*c) for c in held) + "</tbody></table></div>" if held else "", at="locked"))
    feed = HOME + "unlocks.ics"
    out.append('<div class="pair">' + P.section(3, "Follow these dates in your calendar",
        "<p>Your calendar app can show every unlock and share issue that has a day. When a day moves or a new one comes in, your calendar changes with it.</p>"
        f'<p><a class="go" href="{feed.replace("https:", "webcal:")}">Open in Apple Calendar</a></p><p>For Google Calendar, use a computer: next to Other calendars select +, then From URL, and paste this address.</p><p><code>{feed}</code></p>'
        '<p class="cap">The calendar holds dates, share counts and sources, and no prices. The same events are in <a href="/data/#share-events">a file for Excel and other programs</a>.</p>', at="calendar") + P.section(4, "How an unlock works",
        "<p>Before a company goes public, the people who already own its shares often agree to keep them for a set time. That agreement is the lockup, and the day on which it ends is the unlock. From then on the holders may sell. "
        "The amounts on this page are the most that can be sold.</p>"
        "<p>Many lockups end in steps. A step can have a fixed day, or it can follow an earnings report. In the second case the day on this page is an estimate until the company names the day of its report.</p>"
        "<p>On the day of an unlock the number of shares stays as it is, and the float grows. An issuance creates new shares, for example to pay for a purchase, and each older share then owns a smaller part of the company.</p>", at="how") + "</div>")
    row = lambda x: line(K, x, flo=False, tag=True)
    if open_:
        out.append(P.section(5, "No day yet", '<p class="lead">Purchases paid in shares, planned share sales, warrants and awards. Their terms are public and their day is open.</p>' +
                             folded(open_, row, head("When", "Value", False), "more"), at="open"))
    if done:
        out.append(P.section(6, "Already happened", '<p class="lead">Every stored unlock, share issue and large buyback offer since October 2025, valued at the close of its own day.</p>' +
                             folded(done, row, head("Day", "Value then", False), "earlier events") + '<p class="cap">H shares that were sold apart from the main listing count at their sale price. A dash means that no close or no number is stored for the day.</p>', at="done"))
    return title, desc, f'{top}\n<div class="wrap annals">{"".join(out)}<p><a class="go" href="/#unlocks">Open the Unlocks tab to pick an earlier date</a></p></div>', shot


def soon(s, snap):
    """The next lockup release of one company as a sentence for the description of its page. `s` is its entry in shares.page."""
    e = min((e for e in (s or {}).get("ev") or [] if e["k"] == "unlock" and e.get("n") and not e.get("o") and P.day(e["d"]) > snap), key=lambda e: e["d"], default=None)
    return f" Its next lockup release comes {low1(e['w']) if e.get('w') else 'on ' + long(P.day(e['d']))} with {shares(e['n'])} shares." if e else ""


def known(K, title, url, snap):
    """The page and the calendar feed for search engines (schema.org)."""
    days = [x.d for x in K.events if x.dated]
    who_ = {"@type": "Organization", "name": FOUND.NAME, "url": HOME}
    trail = [(FOUND.NAME, HOME), ("Unlock calendar", url)]
    return FOUND.script({"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "url": url, "name": title, "dateModified": snap.isoformat()},
        {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]},
        {"@type": "Dataset", "name": "Lockup releases and share issues of the largest public companies, by date", "url": url, "creator": who_, "isAccessibleForFree": True, "dateModified": snap.isoformat(),
         "description": "Every lockup release, share issue and large buyback offer of the largest public companies in the world that this site follows, with its day, its number of shares and a link to its source.",
         "variableMeasured": ["Day of the event", "Number of shares"], "distribution": [{"@type": "DataDownload", "encodingFormat": "text/calendar", "contentUrl": HOME + "unlocks.ics"}],
         **({"temporalCoverage": f"{min(days)}/{max(days)}"} if days else {})}]})


def build(site, tpl, foot, tile, at, rows, past, shown, snap, looks, brand, pen, clock=None):
    """Write the page. Returns (its web address or None, [(file, picture)], a line for the run report).
    `looks` holds the texts of data/days.html and data/unlocks.html."""
    K = SimpleNamespace(events=events(rows, past, shown, snap), at=at, tile=tile, seen=set())
    if not K.events:
        return None, [], "unlock page: none, because no event is stored"
    K.hue = hues(K.events)
    title, desc, body, shot = page(K, snap, clock)
    url, here = f"{HOME}{ADDRESS}/", os.path.join(site, ADDRESS)
    os.makedirs(here, exist_ok=True)
    style = "\n".join(re.search(r"<style>.*?</style>", x, re.S)[0] for x in looks)
    meta = P.meta(title, desc, url, f"{url}card.png?{snap}" if shot else HOME + "og.png") + "\n" + known(K, title, url, snap)
    with open(os.path.join(here, "index.html"), "w", encoding="utf-8") as f:
        f.write(P.fill(tpl, TITLE=esc(title), DESC=esc(desc), META=meta, STYLE=style + "\n", MAIN=body, FOOT=foot + re.search(r"<script>.*?</script>", looks[-1], re.S)[0]))
    return url, [(os.path.join(here, "card.png"), CARDS.gates(pen, *shot, brand))] if shot else [], f"unlock page: {many(len(K.events), 'event')}, {len([x for x in K.events if x.due])} still to come"
