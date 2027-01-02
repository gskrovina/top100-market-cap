"""A page and a picture for every company the site follows.

refresh.py calls build() at the end of each run. It writes into data/site:
  <address>/index.html   the page, from data/company.html
  <address>/card.png     the picture that a shared link shows (scripts/cards.py)
  <address>/logo.svg     the logo, or logo.webp
  names.json             [name, address, ticker] of each company, for the search field and the 404 page
  2026-03-31/, 2026/     the page of each US close and of each year (scripts/days.py)
  daily/, feed.xml       the daily note and its feed (scripts/daily.py)
  unlocks/               the page of the unlock calendar (scripts/agenda.py)
  earnings/              the page of the earnings calendar (scripts/season.py)
  method/                the page that shows how each number is made (scripts/method.py)
  data/, llms.txt        the files that anyone may reuse, and the page that describes them (scripts/files.py)
  404.html               sends /NVDA to /nvidia/ and a day without a close to the one before it, and helps out at any other wrong address
  sitemap.xml, robots.txt, and a file named after the key for the search engines of IndexNow (scripts/found.py)
The folders stay out of the repository (.gitignore), because each run makes them again.

The address of a page is "page" in data/profiles.json. Leave it as it is when a company changes its name,
because other sites link to it. A company without one gets it from its name.
"""
import base64, datetime as dt, json, math, os, re, unicodedata

import agenda as AGENDA
import cards as CARDS
import counts as COUNTS
import daily as DAILY
import days as DAYS
import files as FILES
import filings as FILINGS
import found as FOUND
import history as HIST
import method as METHOD
import reasons as WHY
import scan as SCAN
import season as SEASON
import shares as SHARES
from found import HOME
from parts import called, cap, color, DASH, day, each, esc, fact, fill, fix, growth, join, line_chart, lines, link, long, meta, mil, MINUS, months, \
    nth, number, part, pct, price, readout, section, short, sign, steps, table, words

SIZE = 100
CROSSED = 6      # crossings of the cut line that a page shows before the rest folds away
SHOWN = 8          # events in a table before the rest folds away
OLD = 240          # days after which a newer report should be out, as in template.html
EVENT = {"issue": "Issuance", "unlock": "Unlock", "buyback": "Buyback"}
NUMBER = {1: "One", 2: "Two", 3: "Three"}
TAKEN = {"assets", "companies", "compare", "cutline", "insights", "unlocks", "404", "index", "about", "method", "data", "daily", "earnings"}


def address(name):
    """at-and-t for AT&T, loreal for L'Oréal."""
    s = unicodedata.normalize("NFKD", re.sub(r"\(.*?\)|['\u2019]", "", name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("&", " and ")).strip("-")


def addresses(co):
    """{ticker: address}. Two companies never share one."""
    out, used = {}, set(TAKEN)
    for r in sorted(co, key=lambda r: (not r.get("page"), r["t"])):
        a = r.get("page") or address(r["n"]) or address(r["t"])
        if a in used:
            a += "-" + address(r["t"])
        used.add(a)
        out[r["t"]] = a
    return out


def listed(rows):
    """The links to all pages for the end of the main page. Search engines find the pages through them."""
    co = sorted((r for r in rows if r.get("page")), key=lambda r: r["n"].lower())
    return f'<details class="all"><summary>Show all {len(co)} pages</summary><ul>' + "".join(f'<li><a href="{HOME}{r["page"]}/">{esc(r["n"])}</a></li>' for r in co) + "</ul></details>"


def series(r, past):
    """[(day, value in US dollars)] at each stored close. The last one is the value on the page."""
    last, held = day(r["pd"]), sorted(HIST.decode(past.H["px"].get(r["t"], ""), past.start))
    got = [(d, past.value(r["t"], d)) for d in held if d < last]
    return [(d, v) for d, v in got if v] + [(last, r["m"])]


def day_chart(r, days, start, typed=()):
    if len(days) < 5:
        rows = [(long(day(d)), cap(v * 1e9), link(u, esc(name))) for d, v, u, name in reversed(typed) if d < r["pd"]]
        return section(1, "Value day by day", '<p class="cap">' + ("The chart starts after five closes." if len(days) > 1 else
                       f"No free source gives the daily closes of this company. The latest one here is that of {long(days[-1][0])}.") +
                       (" Each earlier value comes from a published document and stands until the next one." if rows else "") + "</p>" +
                       (table(("Date", "Market cap", "Source"), rows) if rows else ""))
    first, last, top = days[0][0], days[-1][0], max(days, key=lambda x: x[1])
    note = (f"The line starts on {long(first)}{', the first day of trading' if new(first, start) else ''}. " +
            ("The latest value is the highest one so far." if top[0] == last else f"Its highest point is {words(top[1])}, on {long(top[0])}."))
    return section(1, "Value day by day", line_chart("days", days, f"Market cap of {esc(r['n'])}") +
                   f'<p class="cap">{note} Each point is a closing price times the number of shares on that day, in US dollars.</p>', readout("days", days))


def rate(v, cur):
    """An exchange rate, written the way round that has whole numbers in it."""
    return f"{number(1 / v)} {cur} for $1" if v < 0.05 else f"${fix(v, 4)} for 1 {cur}"


def bridge(first, last, start, parts, worth):
    """The change as a table: the value at the start, one row for each reason, and the value at the end.
    `parts` holds (name, note, change in dollars). The bars share one scale and each one starts where the one before it ends."""
    at = [start]
    for *_, v in parts:
        at.append(at[-1] + v)
    lo, hi = min(at), max(at)
    X = lambda v: 100 * (v - lo) / (hi - lo) if hi > lo else 50
    row = lambda name, marks, amount, tone="": f'<tr><th scope="row">{name}</th><td class="run" aria-hidden="true"><span>{marks}</span></td><td{tone}>{amount}</td></tr>'
    dot = lambda v, k: f'<s class="{k}" style="left:{X(v):.2f}%"></s><b class="dot" style="left:{X(v):.2f}%"></b>'
    rows = [row(f'<span class="hn">Value on </span>{long(first)}', dot(start, "z"), cap(start))]
    for (name, note, v), a, b in zip(parts, at, at[1:]):
        bar = f'<i class="{"pos" if v > 0 else "neg"}" style="left:{X(min(a, b)):.2f}%;width:{X(max(a, b)) - X(min(a, b)):.2f}%"></i>' if v else ""
        rows.append(row(f"{name}<small>{note}</small>", f'<s style="left:{X(a):.2f}%"></s><s class="z" style="left:{X(b):.2f}%"></s>{bar}',
                        sign(v) + cap(abs(v)) if v else "No change", f' class="{color(v)}"' if v else ""))
    rows.append(row(f'<span class="hn">Value on </span>{long(last)}', dot(at[-1], "a"), cap(worth)))
    return f'<table class="bridge"><tbody>{"".join(rows)}</tbody></table>'


def reasons(r, w, past, c, snap):
    """How much of a change comes from the share price, from the number of shares and from the exchange rate (scripts/reasons.py)."""
    if not w:
        return ""
    t, last, cur, unit = r["t"], day(r["pd"]), w["cur"], WHY.UNIT
    blocks, home = past.parts(t, last), past.F["home"].get(t)
    names = [WHY.NAMES[x] for x in cur]
    label = {"d7": "7 days", "d30": "30 days", "ytd": f"{snap.year} so far", "y1": "12 months"}
    keys = list(w["from"])
    pick = next(k for k in (*(("ytd", "new", "y1") if snap.month > 3 else ("y1", "new", "ytd")), *reversed(keys)) if k in keys)
    tabs, panes = "", ""
    for k in keys:
        first, (start, *parts), moves = w["from"][k], w[k]["v"], w[k]["p"]
        own = [f'<span class="{color(m)}">{pct(m)}</span>' if m or v else "no change" for m, v in zip(moves, parts)]
        if len(blocks) > 1:
            kinds = [b[3].split(" (")[0] for b in blocks]
            says = join([kinds[0]] + [x if x[:4] in ("Hong", "Taip") else x[0].lower() + x[1:] for x in kinds[1:]]) + (f", in {names[0][1]}, " if len(cur) == 1 else ", ")
        elif home and cur:
            says = f"in {names[0][1]}, "
        else:
            of = past.cur_of(t)
            a, b = (past.last("px", t, x) * (0.01 if t.endswith(".L") else 1) for x in (first, last))
            says = f"{price(a)} to {price(b)}, " if of == "USD" else f"{number(a)} to {number(b)} {of}, "
        n = [mil(c["now"][1] * SHARES.at(c, first, past.start)), mil(c["now"][1])]
        rows = [("Share price" if len(blocks) == 1 else "Share prices", says + own[0], parts[0] * unit),
                ("Number of shares", f"{n[0] + ' to ' if n[0] != n[1] else ''}{n[1]}, {own[1]}", parts[1] * unit)]
        if cur:
            x = [past.last("fx", cur[0], d) for d in (first, last)]
            who = join([a[0] for a in names])
            rows.append((f"{who[0].upper()}{who[1:]} against the {'US ' if 'dollar' in who else ''}dollar",
                         (f"{rate(x[0], cur[0])}, now {rate(x[1], cur[0]).split(' ')[0]}, " if len(cur) == 1 else "") + own[2], parts[2] * unit))
        by, much = sum(parts) * unit, abs(moves[3])
        said = (f"{called(r)} is worth {words(abs(by))} {'more' if by > 0 else 'less'} than on {long(first)}" + (f", {'a rise' if by > 0 else 'a fall'} of {fix(much, 1 if much >= 1 else 2)}%." if much else ".")
                if by else f"{called(r)} is worth as much as on {long(first)}.")
        # An event moved the count of this period when it is a dated jump, or a span of sales that fits into the period.
        ev = sorted((e for e in c.get("ev", []) if e["k"] != "unlock" and first < day(e["d"]) <= last and (e.get("s") or (e.get("w") and k not in ("d7", "d30")))
                     and (e.get("n") or 0) > 0.003 * c["now"][1]), key=lambda e: -e["n"])[:2]
        more = "".join(f"<li><b>{esc(e.get('w') or long(day(e['d'])))}: {MINUS if e['k'] == 'buyback' else '+'}{mil(e['n'])} shares.</b> {esc(e['x'])}</li>" for e in sorted(ev, key=lambda e: e["d"]))
        name = label.get(k) or f"Since {short(first)}"
        tabs += f'<label for="w-{k}">{name}</label>'
        panes += f'<div class="w-{k}"><p class="said">{said}</p>{bridge(first, last, start * unit, rows, r["m"])}{f"<ul>{more}</ul>" if more else ""}</div>'
    note = ["The market cap is the share price times the number of shares, in US dollars."]
    if cur and home:
        note.append(f"The US shares follow the shares on the home exchange, so their price is worked out in {names[0][1]} here.")
    elif past.cur_of(t) in past.pegs:
        note.append(f"The {WHY.NAMES[past.cur_of(t)][0]} has a fixed rate to the dollar.")
    note.append("Each reason gets its part of the whole change, and the parts add up. Between two reports the number of shares moves in a straight line.")
    return section(1, "Why the value changed", '<div class="why">' + "".join(f'<input class="vh" type="radio" name="why" id="w-{k}"{" checked" if k == pick else ""}>' for k in keys) +
                   f'<div class="pick">{tabs}</div>{panes}</div><p class="cap">{" ".join(note)}</p>', at="why")


def year_chart(r, snap, abroad):
    h = r.get("h") or []
    if len(h) < 2:
        return ""
    ys, last = steps(0, max(v for _, v in h)), h[-1]
    say = lambda y, v: f"{y}: {cap(v)}"
    bars = "".join(f'<span class="b{" now" if y == last[0] else ""}" data-r="{say(y, v)}"><i style="height:{100 * v / ys[-1]:.2f}%"></i>' +
                   (f'<span class="xl{"" if y == last[0] or len(h) <= 8 or y % 10 == 0 else " hn"}">{y}</span>'
                    if y == last[0] or len(h) <= 8 or (y % 5 == 0 and last[0] - y > 1) else "") + "</span>" for y, v in h)
    at, then = dict(h), next((y for y in (snap.year - 10, snap.year - 5) if dict(h).get(y)), None)
    note = f"Each bar is the value at the end of a year, from {h[0][0]} on. The yellow one is the latest value."
    if then:
        x, years = r["m"] / at[then], (snap - dt.date(then, 12, 31)).days / 365.25
        rate = (x ** (1 / years) - 1) * 100
        note += (f" The company is worth {fix(x, 1)} times what it was at the end of {then}" if x >= 2 else
                 f" The value is {fix(abs(x - 1) * 100)}% {'above' if x >= 1 else 'below'} the end of {then}") + \
                f", {'a rise' if rate >= 0 else 'a fall'} of about {fix(abs(rate), 1 if abs(rate) < 10 else 0)}% a year."
    rows = [[f"{y}{' so far' if (y, v) == tuple(last) else ''}", cap(v),
             growth(100 * (v / h[i - 1][1] - 1)) if i and h[i - 1][1] and h[i - 1][0] == y - 1 else DASH]
            for i, (y, v) in enumerate(h)][::-1]
    return section(3, "Value at the end of each year",
        f'<div class="plot bars"><div class="pl" role="img" aria-label="Market cap of {esc(r["n"])} at the end of each year. The table below holds the numbers.">{lines(ys)}{bars}</div></div><p class="cap">{note}</p>'
        f'<details><summary>Show every year as a table</summary>{table(["Year", "Market cap", "Change"], rows)}'
        f'<p class="cap">Each change is that of the market cap in US dollars. The number of shares {"and the exchange rate play" if abroad else "plays"} a part in it.</p></details>',
        f' <small id="ro-y" data-d="{say(*last)}">{say(*last)}</small>')


def figures(r, snap):
    """The ratios, with one line on what stands behind them."""
    old = r.get("to") and (snap - day(r["to"])).days > OLD
    ratio = lambda v: fix(v, 1) + (" \u00a7" if old else "")
    rng = ""
    if r.get("rp") is not None and r.get("rhi"):
        off = f"{fix(abs(r['off']), 1)}% below the high" if r["off"] < -0.05 else "at the high"
        same = abs(r["rnow"] / r["p"] - 1) < 0.02
        rng = fact("52-week range", f'<span class="rng"><i style="left:{r["rp"]:.1f}%"></i></span><small>{number(r["rlo"])} to {number(r["rhi"])}' +
                   ("" if same else f"<br>now {number(r['rnow'])}, in the listing currency") + "</small>", off)
    ps = r["m"] / r["rev"] if (r.get("rev") or 0) > 0 else None
    pe = ratio(r["pe"]) if r.get("pe") is not None else "None" if (r.get("ni") or 0) < 0 else ""
    rows = [fact("Price", price(r["p"])),
            fact("P/E ratio", pe, "the last 12 months brought a loss" if pe == "None" else "net income is small next to the value" if (r.get("pe") or 0) > 100 else ""),
            fact("Price to sales", ratio(ps) if ps else ""),
            fact("Dividend yield", "" if r.get("dy") is None else fix(r["dy"], 2) + "%" if r["dy"] else "No dividend"),
            fact("Last ex-dividend day", long(day(r["xd"])) if r.get("xd") else ""),
            fact("Beta", fix(r["beta"], 2) if r.get("beta") is not None else ""), rng,
            fact("Next results", ("About " if r.get("nxe") else "") + long(day(r["nx"])) if r.get("nx") else "", "the company has not announced the day" if r.get("nxe") else SEASON.low(SEASON.TIME.get(r.get("nxw"), "")))]
    note = []
    if ps or r.get("pe") is not None:
        note.append(f"{'The P/E ratio and price to sales use' if ps and r.get('pe') is not None else 'Price to sales uses' if ps else 'The P/E ratio uses'} the 12 months to {long(day(r['to']))}.")
    if r.get("dy"):
        n = r.get("dn")
        note.append("The yield counts " + (f"the {n} dividends" if (n or 0) > 1 else "the one dividend" if n else "all dividends") + " of the last year." +
                    (f" The one of {long(day(r['dx'][0]))} makes up {r['dx'][1]}% of the sum." if r.get("dx") else ""))
    if r.get("beta") is not None:
        note.append("Beta compares its weekly moves of up to two years with those of the S&amp;P 500.")
    if old:
        note.append("\u00a7 A newer report should be out by now.")
    return section(2, "Figures", "<dl>" + "".join(rows) + "</dl>" + (f'<p class="cap">{" ".join(note)}</p>' if note else ""))


def books(r, b, snap):
    """Sales and profit of the last 12 months, and the periods as the company printed them."""
    if not r.get("to") or not b:
        return ""
    names, rev = r.get("lines") or [None] * 3, r.get("rev")
    what = f"in the first {r['gm']} months, against the same months last year" if r.get("gm") else "against the 12 months before"
    own = lambda v: f"<small>{r['bc']} {cap(v / r['bx']).replace('$', '')}</small>" if r.get("bc") else ""
    cells = []
    for i, (k, label, g, margin) in enumerate((("rev", "Revenue", "rg", ""), ("op", "Operating income", None, "Operating margin"), ("ni", "Net income", "ng", "Net margin"))):
        v = r.get(k)
        if v is None:
            continue
        m = 100 * v / rev if margin and (rev or 0) > 0 else None
        more = ([f"{growth(r[g])} {what}"] if g and r.get(g) is not None else []) + ([f"{margin} {fix(m, 1)}%"] if m is not None and -200 < m < 100 else [])
        name = names[i] if names[i] and names[i] != label else ""
        cells.append(f"<div><dt>{label}{f'<small>{esc(name)}</small>' if name else ''}</dt><dd><b>{cap(v)}</b>{own(v)}" + "".join(f"<small>{x}</small>" for x in more) + "</dd></div>")
    note = [esc(r["why"])] if r.get("why") else []
    note.append("The 12 months add up what the company printed: its last full year, plus the months of this year, minus the same months of last year."
                if b["p"] and round((day(b["p"][-1][1]) - day(b["p"][-1][0])).days / 30.44) < 12 else "These are the figures of its last full year.")
    if r.get("bc"):
        note.append("US dollars at today\u2019s rate, " + (f"$1 for {number(1 / r['bx'])} {r['bc']}." if r["bx"] < 0.05 else f"1 {r['bc']} = ${fix(r['bx'], 4)}."))
    if r.get("emp"):
        note.append(f"Revenue for each employee is {each(rev / r['emp'])}." if rev else "")
    ops, rows = any(p[3] is not None for p in b["p"]), []
    own = lambda v: DASH if v is None else cap(v * 1e6).replace("$", "")
    for a, z, s, o, n, i in sorted(b["p"], key=lambda p: (p[1], p[0]), reverse=True):
        m = round(((day(z) - day(a)).days + 1) / 30.44)
        rows.append([("Year" if m >= 12 else f"{m} months") + f" to {long(day(z))}", own(s)] + ([own(o)] if ops else []) + [own(n), link(b["u"][i], "Report")])
    cur = b["cur"]
    return section(4, "Sales and profit", f'<dl class="trio">{"".join(cells)}</dl><p class="cap">{" ".join(x for x in note if x)}</p>' +
                   table([f"As reported, in {cur}", "Revenue"] + (["Operating income"] if ops else []) + ["Net income", "Source"], rows),
                   f" <small>12 months to {long(day(r['to']))}</small>")


def worked(r, c, past, x, at):
    """Count times price, for each kind of share. `x` holds the counts that its reports print, and `at` is its address."""
    if not c:
        return section(5, "How the value is worked out", '<p class="cap">No source gives a dated count of the shares of this company, so the value follows its price.</p>')
    per = c.get("r", 1)
    if r.get("ls"):
        rows = [[f"<b>{esc(name)}</b><small>{esc(sym)}</small>", mil(n), price(p), cap(n * p * 1e6)] for sym, name, n, p in r["ls"]]
    else:
        kind = ("All shares", "") if per == 1 else ("US listed shares", f"each one stands for {per} ordinary shares") if per > 1 else \
               ("Class B shares", f"each Class A share counts as {fix(1 / per)} of them")
        rows = [[f"<b>{kind[0]}</b>" + (f"<small>{kind[1]}</small>" if kind[1] else ""), mil(c["now"][1] / per), price(r["p"]), cap(r["m"])]]
    if len(rows) > 1:
        rows.append(["<b>Together</b>", "", "", f"<b>{cap(r['m'])}</b>"])
    note, cur, rate = "Prices are in US dollars.", past.cur_of(r["t"]), r["p"] / r["rnow"] if r.get("rnow") else 1
    if cur != "USD" and r.get("rnow"):
        note += f" The last price of {esc(r['t'])} was {number(r['rnow'])} {cur}, " + (f"at {number(1 / rate)} {cur} for $1." if rate < 0.05 else f"and 1 {cur} is ${fix(rate, 4)}.")
    if r.get("ls"):
        note += " These shares trade at different prices, so each kind counts at its own price."
    return section(5, "How the value is worked out", table(["Shares", "Count", "Price", "Value"], rows) +
                   f'<p class="cap">{note} {METHOD.source(c, x)} <a href="/method/#{at}">See how each number is made</a></p>')


def shares(r, s, snap):
    """The float, the issues and unlocks, and how the count moved."""
    if not s:
        return ""
    now, full, flo = s["now"][1], (s.get("fd") or {}).get("n"), s.get("f")
    of = lambda v, b: part(100 * v / b) if v and b else DASH
    notes = [esc(s["u"][0].upper() + s["u"][1:])] if s.get("u") else []
    if s.get("tr"):
        notes.append(f"Includes {mil(s['tr'])} shares in a trust for the company's staff")
    if s.get("own"):
        notes.append(f"{esc(s['own'][0])} {link(s['own'][1], 'Source')}")
    body = "<dl>" + fact("Shares outstanding", mil(now), ". ".join(notes)) + fact("Float, the part that trades freely", mil(flo) if flo else "No reliable figure", esc(s.get("fw") or "")) + \
        (fact("Fully diluted, the basis of FDV", mil(full), esc(s["fd"]["how"])) if full else "") + "</dl>"
    ev = sorted(s.get("ev") or [], key=lambda e: e["d"])
    due = [e for e in ev if e.get("e") or day(e["d"]) > snap]
    row = lambda e: [f"<b>{esc(e.get('w') or long(day(e['d'])))}</b><em class=\"{e['k']}\">{EVENT[e['k']]}</em><small>{esc(e['x'])} {link(e['u'], 'Source')}</small>",
                     mil(e["n"]) if e.get("n") else "Not set", of(e.get("n"), flo), of(e.get("n"), full)]
    for head, rows in (("Coming up", due), ("Done", [e for e in ev if e not in due][::-1])):
        cols = [head, "Shares", "% of float", "% of FDV"]
        if rows:
            body += table(cols, [row(e) for e in rows[:SHOWN]])
        if len(rows) > SHOWN:
            body += f"<details><summary>Show {len(rows) - SHOWN} more</summary>{table(cols, [row(e) for e in rows[SHOWN:]])}</details>"
    if not ev:
        body += '<p class="cap">No large share issue or lockup release was found for this company since October 2025.</p>'
    q = [x for x in s["q"] if x[0] < s["now"][0]] + [s["now"]]
    moved, note = [(a[0], b[0], b[1] - a[1] if abs(b[1] / a[1] - 1) >= 5e-5 else 0) for a, b in zip(q, q[1:])][::-1], []
    if any(n for _, _, n in moved):
        body += table(["Net change in the count", "Shares", "% of float", "% of FDV" if full else "% of all"],
                      [[f"<b>{short(day(a))} to {long(day(z))}</b>"] + ([sign(n) + mil(abs(n)), part(100 * n / flo, True) if flo else DASH, part(100 * n / (full or now), True)] if n else ["No change", "", ""])
                       for a, z, n in moved])
        if any(n < 0 for _, _, n in moved):
            note.append("A minus means that buybacks were larger than new shares.")
    elif moved:
        note.append(f"The count has not changed since {long(day(q[0][0]))}.")
    if full:
        note.append("FDV is the value at the fully diluted count.")
    if any(e["k"] == "unlock" for e in ev):
        note.append("An unlock is the most that can be sold from that day on.")
    return section(6, "Shares, issues and unlocks", body + f'<p class="cap">{" ".join(note)} <a href="/unlocks/">See the unlocks of every company by date</a></p>')


def place(r, i, co, H, log, start, ranks, sessions):
    """Its ranks at the closes since December 1, 2025. A company near rank 100 also gets its distance to the cut line and its crossings.
    `ranks` holds [(day, rank)] of the company, and `sessions` all the days that have a page."""
    facts, near, body = "", "", ""
    there = [(k, d) for d, k in ranks if k <= SIZE]
    if sessions:
        facts = fact("Closes in the Top 100", f"{len(there)} of {len(sessions)}", f"since {long(sessions[0])}")
        if there:
            best, on = min(there)
            facts += fact("Best rank", f'<a href="/{on}/">#{best}</a>', f"first on {long(on)}" if sum(k == best for k, _ in there) > 1 else f"on {long(on)}")
        end = max((d for d in sessions if d.year < sessions[-1].year), default=None)
        if end:
            facts += fact(f"Rank at the end of {end.year}", next((f"#{k}" for d, k in ranks if d == end and k <= SIZE), "below 100" if ranks and ranks[0][0] <= end else "not listed yet"))
    if len(co) > SIZE:
        to = co[SIZE] if i < SIZE else co[SIZE - 1]
        gap = 100 * (to["m"] / r["m"] - 1)
        ev = [(d[0], k == 3, x) for d in (log or {}).get("days", []) for k in (3, 4) for x in d[k] if x[0] == r["t"]][::-1]
        if ev or abs(gap) <= 10:
            px = [v for _, v in sorted(HIST.decode(H["px"].get(r["t"], ""), start).items())][-61:]
            usual = 100 * sum(abs(b / a - 1) for a, b in zip(px, px[1:])) / (len(px) - 1) if len(px) > 20 else None
            facts += fact(f"Change that takes it {'off' if i < SIZE else 'onto'} the list", pct(gap), f"level with {esc(to['n'])}, number {SIZE + 1 if i < SIZE else SIZE}") + \
                fact("Normal day", f"\u00b1{fix(usual, 1)}%" if usual else "", "average daily price move, last 60 closes")
            near = '<p class="cap"><a href="/#cutline">See every company near the cut line</a></p>'
        if ev:
            when = lambda d: f'<a href="/{d}/">{long(day(d))}</a>' if day(d) in sessions else long(day(d))
            rows = [[f"<b>{when(d)}</b><em>{'Came in' if came else 'Dropped out'}</em>",
                     f"#{x[1]}" if len(x) > 1 and x[1] else DASH, f"${fix(x[2], 1)} B" if len(x) > 2 and x[2] else DASH] for d, came, x in ev]
            head = ["At the close of", "Rank", "Value"]
            body = table(head, rows[:CROSSED]) + (f"<details><summary>Show {len(rows) - CROSSED} earlier crossings</summary>{table(head, rows[CROSSED:])}</details>" if len(rows) > CROSSED else "")
    return section(7, "Place in the Top 100", (f"<dl>{facts}</dl>" if facts else "") + body + near)


def profile(r):
    emp = r.get("empd") or ""
    on = f"in {emp}" if len(emp) == 4 else ("" if (r.get("empn") or "").endswith(" to") else "on ") + long(day(emp)) if emp else ""
    dl = fact("Website", link(f"https://{r['web']}", esc(r["web"])) if r.get("web") else "") + fact("Head office", esc(r.get("hq") or r.get("c") or "")) + \
        fact("Founded", esc(str(r.get("yl") or r["y"])), esc(r.get("yn") or "")) + fact("First day of trading", long(day(r["on"])) if r.get("on") else "") + \
        fact("Chief executive", esc(r.get("ceo") or "")) + fact("Employees", f"{r['emp']:,}" if r.get("emp") else "", esc(" ".join(x for x in (r.get("empn"), on) if x))) + \
        fact("Market cap per employee", each(r["m"] / r["emp"]) if r.get("emp") else "") + fact("Sector", esc(r.get("sec") or "")) + fact("Industry", esc(r.get("ind") or ""))
    by = {}
    for k, w in (("hq", "head office"), ("ceo", "chief executive"), ("emp", "employees"), ("on", "first day of trading")):
        if (r.get("u") or {}).get(k):
            by.setdefault(r["u"][k], []).append(w)
    note = ("Sources: " + ", ".join(link(u, join(w)) for u, w in by.items()) + ". " if by else "") + ("Sector and industry are labels of this site." if r.get("sec") else "")
    return section(8, "Profile", f"<dl>{dl}</dl>" + (f'<p class="cap">{note}</p>' if note else ""))


def peers(r, co, tile, at):
    """Up to five members of the same industry, or else of the same sector, nearest in size."""
    top, label = co[:SIZE], "Same industry"
    same = [x for x in top if x is not r and r.get("ind") and x.get("ind") == r["ind"]]
    if len(same) < 3:
        same, label = [x for x in top if x is not r and r.get("sec") and x.get("sec") == r["sec"]], "Same sector"
    same = sorted(sorted(same, key=lambda x: abs(math.log(x["m"] / r["m"])))[:5], key=lambda x: -x["m"])
    return section(9, label, "".join(f'<a class="peer" href="/{at[x["t"]]}/">{tile(x)}<b>{esc(x["n"])}</b><span>{cap(x["m"])}</span></a>' for x in same),
                   " <small>in the Top 100</small>" if same else "")


def say(r, i, co):
    """Who the company is and where it stands, in two or three sentences."""
    out = [esc(r["desc"])] if r.get("desc") else []
    n, above, below = called(r), co[i - 1] if i else None, co[i + 1] if i + 1 < len(co) else None
    if i == 0:
        out.append("No public company in the world is worth more." + (f" {called(below)} comes next, {words(r['m'] - below['m'])} behind." if below else ""))
        return " ".join(out)
    if i <= 3:
        out.append(f"{NUMBER[i]} public {'company is' if i == 1 else 'companies are'} worth more: {join([called(x) for x in co[:i]])}.")
    elif i < SIZE:
        out.append(f"{n} ranks {nth(i + 1)} among the public companies of the world.")
    else:
        out.append(f"{n} is outside the Top 100. It gets in with a rise of {fix(100 * (co[SIZE - 1]['m'] / r['m'] - 1), 1)}%, if the value of {called(co[SIZE - 1])} at rank 100 stays where it is.")
        return " ".join(out)
    rise = 100 * (above["m"] / r["m"] - 1)
    out.append(f"A rise of {fix(rise, 2 if rise < 1 else 1)}% would take it past {called(above)}" + (f", while {called(below)} is {words(r['m'] - below['m'])} behind." if below else "."))
    return " ".join(out)


def tower(r, i, co, tile, at):
    lo = max(0, min(i - 2, len(co) - 5))
    row = lambda j, x: (f'<a href="/{at[x["t"]]}/"' + (' class="on" aria-current="page"' if j == i else ' class="in"' if j == SIZE - 1 and lo + 5 > SIZE else "") +
                        f'><i>{j + 1}</i>{tile(x)}<b>{esc(x["n"])}</b><span>{cap(x["m"]) if j == i else sign(x["m"] - r["m"]) + cap(abs(x["m"] - r["m"]))}</span></a>')
    return '<nav class="tower" aria-label="Neighbors in the ranking"><p><span>Around it in the ranking</span><span>Distance</span></p>' + "".join(row(j, co[j]) for j in range(lo, min(len(co), lo + 5))) + "</nav>"


def new(first, start):
    """True when the stored closes of a company begin with its first day of trading."""
    return (first - start).days > 20


def known(r, url, snap, logo):
    """The same facts for search engines (schema.org)."""
    who = {"@type": "Corporation", "name": r["n"], "tickerSymbol": r["t"], "foundingDate": str(r["y"]), "description": r.get("desc"),
           "url": f"https://{r['web']}" if r.get("web") else None, "address": r.get("hq"), "logo": url + logo if logo else None,
           "numberOfEmployees": {"@type": "QuantitativeValue", "value": r["emp"]} if r.get("emp") else None}
    trail = [(FOUND.NAME, HOME), (r["n"], url)]
    g = [{"@type": "WebPage", "url": url, "name": f"{r['n']} market cap", "dateModified": snap.isoformat(), "about": {k: v for k, v in who.items() if v}},
         {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]}]
    return FOUND.script({"@context": "https://schema.org", "@graph": g})


def shell(folder):
    """The page template with the icon, the fonts, the colors and the mark of template.html in place, and the mark alone."""
    main = open(os.path.join(folder, "template.html"), encoding="utf-8").read()
    tpl = open(os.path.join(folder, "company.html"), encoding="utf-8").read()
    head = re.search(r'<link rel="icon".*?>', main)[0] + "\n" + "\n".join(re.findall(r'<link [^>]*https://fonts\.[^>]*>', main)) + "\n" + re.search(r"<style>.*?</style>", main, re.S)[0]
    mark = re.search(r'<h1 class="brand">.*?(<svg.*?</svg>)', main, re.S)[1]
    theme = '<script>try{const t=localStorage.getItem("mc100-theme");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}</script>'
    return tpl.replace("{{HEAD}}", head + "\n" + theme + FOUND.counter()).replace("{{MARK}}", mark), mark


def build(folder, site, rows, past, C, B, shown, log, logos, snap, clock=None, why=None, closes=None, run=None, daily=None, told=None):
    """Write everything into `site`. Returns (number of company pages, lines for the run report).

    `shown` is the part of shares.json that the page gets (shares.page), `log` is data/log.json, and `clock`
    is the time of a run while the market is open, such as "2:15 PM ET". `why` is what reasons.work gives back.
    `closes` is (days with a US close, a function from a day to [(ticker, value), ...]) for the pages of days and years.
    `run` is what coverage.json says about this run, `daily` what notes.work() gives back, and `told` what earnings.work() does."""
    co = sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"])
    at, (tpl, mark), notes, jobs, made = addresses(co), shell(folder), [], [], []
    pic = {t: ("logo.svg" if l.startswith("<") else "logo." + re.match(r"data:image/(\w+)", l)[1]) for t, l in logos.items()}
    tile = lambda r: (f'<span class="av"><img src="/{at[r["t"]]}/{pic[r["t"]]}" alt="" width="28" height="28" loading="lazy"></span>' if r["t"] in pic
                      else f'<span class="av" data-l="{esc(r["n"][0])}" aria-hidden="true"></span>')
    pen = CARDS.Pen(os.path.join(folder, "fonts"))
    mark = mark.replace('class="t"', 'fill="#fff"').replace('class="p"', f'fill="{CARDS.MARK}"').replace('class="n"', 'fill="#04140c"')
    sessions, ranks, N = [], {}, COUNTS.load(os.path.join(folder, "counts.json"))
    told, over = told or {}, snap - dt.timedelta(days=1) if clock else snap   # the results days, and the last day that is over
    if closes:
        sessions = [d for d in closes[0] if DAYS.FIRST <= d <= snap and len(closes[1](d)) >= SIZE]
        for d in sessions:
            for i, (t, _) in enumerate(closes[1](d)):
                ranks.setdefault(t, []).append((d, i + 1))
    foot = ("<p>This page is made again after every US close, and every 15 minutes while the US market is open. Prices, dividends and exchange rates come from "
            '<a href="https://finance.yahoo.com/">Yahoo Finance</a>. Sales and profit come from the reports of the companies. The value at the end of each year before '
            f'{past.start.year} comes from <a href="https://companiesmarketcap.com/">companiesmarketcap.com</a>.</p>'
            '<p><a href="/method/">How each number is made</a> names the sources, the rules and every correction. The ranks, the share counts and the sales are <a href="/data/">files that anyone may reuse</a>. ' + ('The <a href="/daily/">daily note</a> says what changed at each close. ' if daily else "") +
            "Nothing here is advice to buy or sell.</p>" +
            (f"<p>{FOUND.counted()}</p>" if FOUND.COUNTER else ""))
    for i, r in enumerate(co):
        t, url = r["t"], f"{HOME}{at[r['t']]}/"
        try:
            here = os.path.join(site, at[t])
            os.makedirs(here, exist_ok=True)
            if t in pic:
                raw = logos[t].encode() if logos[t].startswith("<") else base64.b64decode(logos[t].split(",", 1)[1])
                open(os.path.join(here, pic[t]), "wb").write(raw)
            days = series(r, past)
            when = f"read at {clock} on {long(snap)}" if clock else f"at the close of {long(day(r['pd']))}"
            rank = f", number {i + 1} in the world" if i < SIZE else ""
            title = f"{r['n']}{'' if '(' in r['n'] else f' ({t})'} market cap: {words(r['m'])}{rank}"
            desc = f"{r['n']} is worth {words(r['m'])}{',' if clock else ''} {when}.{SEASON.soon(told.get(t, ((), ()))[1], over)}{AGENDA.soon(shown.get(t), snap)} See the value day by day, why it changed, sales and profit, share count, unlocks, and the source of each figure."
            cur, abroad = past.cur_of(t), any(past.cur_of(s) not in ("USD", *past.pegs) for s in [t] + [x[0] for x in r.get("ls") or []])
            now = price(r["p"]) if cur == "USD" or not r.get("rnow") else f"{number(r['rnow'])} {cur}"
            moves = f"<div><dt>Share price</dt><dd>{now}</dd></div>" + "".join(f"<div><dt>{w}</dt><dd" + (f' class="{color(v)}">{pct(v)}' if v is not None else f' title="{esc(gone or "No earlier price")}">{DASH}') + "</dd></div>" for w, v, gone in
                            (("Today", r.get("d1"), ""), ("7 days", r.get("d7"), r.get("w7")), ("30 days", r.get("d30"), r.get("w30")), (f"{snap.year} so far", r.get("ytd"), "")))
            logo = f'<span class="tile"><img src="/{at[t]}/{pic[t]}" alt="" width="46" height="46"></span>' if t in pic else ""
            hero = (f'<div class="hero"><div class="wrap"><div><div class="who"><span class="plate"><span class="vh">Rank </span>{i + 1}</span>{logo}<div><h1>{esc(r["n"])}</h1><p>{esc(t)}{" on " + esc(r["ex"]) if r.get("ex") else ""}</p></div></div>'
                    f'<p class="worth"><b>{words(r["m"])}</b><span>market cap {when}</span></p><dl class="moves">{moves}</dl><p class="say">{say(r, i, co)}</p></div>{tower(r, i, co, tile, at)}</div></div>')
            left = day_chart(r, days, past.start, past.F["values"].get(t, ())) + reasons(r, (why or {}).get(t), past, C.get(t), snap) + year_chart(r, snap, abroad) + books(r, B.get(t), snap) + SEASON.own(r, *told.get(t, ((), ())), over) + shares(r, shown.get(t), snap)
            right = figures(r, snap) + worked(r, C.get(t), past, N.get(t), at[t]) + place(r, i, co, past.H, log, past.start, ranks.get(t, []), sessions) + profile(r) + peers(r, co, tile, at)
            body = f'{hero}\n<div class="wrap sheet"><div class="col">{left}</div>\n<div class="col">{right}<section style="--o:10"><a class="go" href="/#d-{address(t.replace(".", "-"))}">Open in the ranking</a></section></div></div>'
            page = fill(tpl, TITLE=esc(title), DESC=esc(desc), META=meta(title, desc, url, "@@CARD@@") + "\n" + known(r, url, snap, pic.get(t)), STYLE="", MAIN=body, FOOT=foot)
            line, under = (days, f"Value since {long(days[0][0])}{', its first day of trading' if new(days[0][0], past.start) else ''}") if len(days) > 4 else \
                ([(dt.date(y, 12, 31), v) for y, v in (r.get("h") or [])[:-1]] + days[-1:], f"Value since the end of {(r.get('h') or [[0]])[0][0]}")
            picture = CARDS.svg(pen, r["n"], f"{t} on {r['ex']}" if r.get("ex") else t, str(i + 1) if i < SIZE else "", words(r["m"]),
                                f"Market cap, {clock}, {long(snap)}" if clock else f"Market cap, {long(day(r['pd']))} close",
                                [(v, w) for v, w in ((r.get("d1"), "today"), (r.get("ytd"), f"in {snap.year}")) if v is not None], line, under, logos.get(t), mark)
            jobs.append((os.path.join(here, "card.png"), picture))
            made.append((here, url, page, r))
        except Exception as e:   # one bad row must not cost the other pages
            notes.append(f"company pages: {r['n']} failed: {type(e).__name__}: {e}")
    dated, dates, apart = [], [], []
    if closes:
        try:
            looks = [open(os.path.join(folder, f), encoding="utf-8").read() for f in ("days.html", "daily.html")]
            dated, dates, more, said, K = DAYS.build(site, tpl, foot, tile, at, rows, {r["t"]: i + 1 for i, r in enumerate(co)}, past, closes, snap, SIZE,
                                                     DAYS.load(folder), looks[0], mark, pen, daily, logos)
            apart += more
            notes += said
            if daily:
                there, said = DAILY.build(site, tpl, foot, tile, daily, K, looks)
                dated.append((there, daily.days[-1]))
                notes += said
        except Exception as e:   # the pages of the companies are done, so they go online without these
            notes.append(f"{'daily note' if dated else 'pages of days'}: none, {type(e).__name__}: {e}")
    try:
        there, more, said = AGENDA.build(site, tpl, foot, tile, at, rows, past, shown, snap, [open(os.path.join(folder, f), encoding="utf-8").read() for f in ("days.html", "unlocks.html")], mark, pen, clock)
        dated += [(there, snap)] if there else []
        apart += more
        notes.append(said)
    except Exception as e:
        notes.append(f"unlock page: none, {type(e).__name__}: {e}")
    try:
        there, more, said = SEASON.build(site, tpl, foot, tile, at, rows, told, snap, [open(os.path.join(folder, f), encoding="utf-8").read() for f in ("days.html", "unlocks.html", "earnings.html")], mark, pen, clock, logos)
        dated += [(there, snap)] if there else []
        apart += more
        notes += said
    except Exception as e:
        notes.append(f"earnings page: none, {type(e).__name__}: {e}")
    try:
        there, said = FILES.build(site, tpl, foot, FILES.tables(co, at, sessions, closes[1] if closes else None, SIZE, log, C, B, N, told, over), snap, METHOD.look(folder), len(co),
                                  [u[len(HOME):-1] for u, _ in dated if re.fullmatch(r"\d{4}/", u[len(HOME):])][::-1])
        dated.append((there, snap))
        notes.append(said)
    except Exception as e:
        notes.append(f"data files: none, {type(e).__name__}: {e}")
    try:
        there, more, said = METHOD.build(site, tpl, foot, co, at, past, C, N, B, tile, snap, clock, METHOD.look(folder), METHOD.load(folder), SIZE, mark, pen,
                                         len(SCAN.load(os.path.join(folder, "scan.json"))["names"]), len(FILINGS.load(os.path.join(folder, "sec.json"))), run)
        dated.append((there, snap))
        apart += more
        notes.append(said)
    except Exception as e:
        notes.append(f"method page: none, {type(e).__name__}: {e}")
    jobs += apart
    for path, _ in jobs:
        if os.path.exists(path):
            os.remove(path)
    trouble = CARDS.draw(pen, jobs) if jobs else ""
    drawn = 0
    for here, url, page, _ in made:
        got = os.path.exists(os.path.join(here, "card.png"))
        drawn += got
        open(os.path.join(here, "index.html"), "w", encoding="utf-8").write(page.replace("@@CARD@@", f"{url}card.png?{snap.isoformat()}" if got else HOME + "og.png"))
    if drawn < len(made):
        notes.append(f"company pages: {len(made) - drawn} without a picture ({trouble or 'no reason given'}), so their links show og.png")
    gone = [HOME + os.path.relpath(path, site).replace(os.sep, "/") for path, _ in apart if not os.path.exists(path)]
    for u, _ in dated if gone else ():   # another page without its picture shows that of the site as well
        file = os.path.join(site, u[len(HOME):], "index.html")
        page = open(file, encoding="utf-8").read()
        open(file, "w", encoding="utf-8").write(re.sub("(" + "|".join(map(re.escape, gone)) + r")\?[\d-]+", HOME + "og.png", page))
    lost = ('<div class="wrap gone" id="lost"><h1>There is no page at this address</h1><p>Look for a company by name or ticker in the field at the top, '
            'or <a href="/">open the ranking</a>.' + (f' The pages of past days start on {long(dates[0])}.' if dates else "") +
            f'</p><script type="application/json" id="dates">{json.dumps([str(d) for d in dates], separators=(",", ":"))}</script></div>')
    open(os.path.join(site, "404.html"), "w", encoding="utf-8").write(
        fill(tpl, TITLE="No page at this address", DESC=FOUND.NAME, META='<meta name="robots" content="noindex">', STYLE="", MAIN=lost, FOOT=foot))
    json.dump([[r["n"], at[r["t"]], r["t"]] for *_, r in made], open(os.path.join(site, "names.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    open(os.path.join(site, "sitemap.xml"), "w", encoding="utf-8").write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
        "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in [(u, snap) for u in [HOME] + [url for _, url, *_ in made]] + dated) + "</urlset>\n")
    open(os.path.join(site, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\n\nSitemap: {HOME}sitemap.xml\n")
    open(os.path.join(site, FOUND.KEY + ".txt"), "w").write(FOUND.KEY)   # the key alone, because a search engine may compare the whole file
    return len(made), [f"company pages: {len(made)} of {len(co)}, pictures {drawn}"] + notes
