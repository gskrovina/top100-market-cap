"""The page that shows how each number is made, at /method/.

pages.py calls build() at the end of each run. The top of the page is the calculation of one company, written out as on
paper: share count, price, exchange rate, market cap, each with its source. The file holds the one of the largest company
as plain HTML, and a script puts in the one that a visitor picks. /method/#apple opens with Apple.
Below stand the rules, the sources, the schedule, the corrections and the limits. Their texts are in this file, and the
style and the script are in data/method.html, which the page of the files (files.py) shares.

data/corrections.json lists every correction, the newest first:
  {"d": "2026-12-24", "t": "Bitcoin", "x": "What was wrong, and why.",
   "what": "Price at the close of Dec 23, 2026", "r": [["Bitcoin", "$48,306", "$46,999"]]}
"what" and "r" are optional. A row of "r" holds a ticker or a plain name, the old figure and the right one.
"""
import html, json, os, re

import cards as CARDS
import counts as COUNTS
import found as FOUND
import parts as P
import reasons as WHY
import results as RESULTS
import shares as SHARES
from found import HOME
from parts import called, cap, day, esc, fix, join, link, long, number, price, words

ADDRESS = "method"
SIGN = {"EUR": "\u20ac", "GBP": "\u00a3", "JPY": "\u00a5", "KRW": "\u20a9", "INR": "\u20b9", "HKD": "HK$", "TWD": "NT$", "CNY": "CN\u00a5", "AUD": "A$", "CAD": "C$"}
BARE = ("NYSE", "Nasdaq", "Xetra", "Euronext", "SIX")     # exchanges whose names stand without an article
FAMILY = {"yahoo": "Yahoo Finance", "nasdaq": "Nasdaq"}
SAME = 0.00005     # two counts this close are the same number, rounded in another way
MUCH = 0.005       # a printed count this far from the one in use gets the event that explains it
SHOWN = 6          # corrections before the rest folds away


def load(folder):
    path = os.path.join(folder, "corrections.json")
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []


def look(folder):
    """(the styles for the top of the page, the script for its end)"""
    days, own = (open(os.path.join(folder, f), encoding="utf-8").read() for f in ("days.html", "method.html"))
    part = lambda s, tag: re.search(rf"<{tag}>.*?</{tag}>", s, re.S)[0]
    return part(days, "style") + "\n" + part(own, "style"), part(own, "script")


# The calculation of one company

def whole(n):
    """Millions of shares as a whole number."""
    return f"{round(n * 1e6):,}"


def local(v, cur):
    return SIGN[cur] + number(v) if cur in SIGN else f"{number(v)} {cur}"


def rate(v):
    """With five digits that count, so that the product comes out right."""
    return f"${v:.5g}"


def line(op, big, what, text, css=""):
    return f'<div{f" class={chr(34)}{css}{chr(34)}" if css else ""}><span>{op}</span><b>{big}</b><div><p>{what}</p><p>{text}</p></div></div>'


def printed(x, c):
    """What the newest report in counts.json says about the count, or an empty string."""
    rows = COUNTS.newest(x)
    place, when = rows[-1][1], long(day(rows[-1][0]))
    rows = [r for r in rows if r[1] == place]
    u, where = x["u"][rows[-1][3]], "in the prospectus" if place == "prospectus" else f"on the {COUNTS.PLACE[place]}"
    paper = link(u, "prospectus" if place == "prospectus" else "report")
    if len(rows) > 1:
        each = join([f"{r[2]:,} {esc(COUNTS.kind(r))}" for r in rows])
        return f"Its {paper} names {each} shares{'' if place == 'prospectus' else ' ' + where}, as of {when}." + (f" {esc(x['note'])}" if x.get("note") else "")
    n, now = rows[0][2] * COUNTS.splits(x, c)[rows[0][0]] / x.get("per", {}).get(COUNTS.kind(rows[0]), 1), c["now"][1] * 1e6
    gap = n / now - 1
    said = f"Its {paper} prints the same number {where}, as of {when}." if abs(gap) < SAME else \
        f"Its {paper} prints {rows[0][2]:,} {where}, as of {when}." + (f" That is {fix(100 * abs(gap), 2)}% {'more' if gap > 0 else 'less'}." if 100 * abs(gap) >= 0.005 else "")
    if abs(gap) > MUCH:
        later = [e for e in c.get("ev", []) if e.get("s") and not e.get("e") and rows[0][0] < e["d"] <= c["now"][0] and (gap > 0) == (e["k"] == "buyback")]
        said += "".join(f" {esc(e['x'])} That was after this count, on {long(day(e['d']))}." for e in later)
    return said + (f" {esc(x['note'])}" if x.get("note") else "")


def source(c, x):
    """Where the share count comes from."""
    out = [f"{esc(c['own']['x'])} {link(c['own']['u'], 'Source')}"] if c.get("own") else []
    if x:
        out.append(printed(x, c))
    if not c.get("own"):
        out.append(f"{'The site reads the count' if x else 'Read'} from Yahoo Finance, last on {long(day(c['now'][0]))}.")
    if c.get("tr"):
        out.append(f"It includes {P.mil(c['tr'])} shares in a trust for the staff, which the company counts and Yahoo leaves out.")
    return " ".join(out)


def sums(r, i, size, c, x, past, at, snap, clock):
    """The calculation as lines of a sum. The last one is the market cap."""
    t, cur = r["t"], past.cur_of(r["t"])
    when = f"{clock}, {long(snap)}" if clock else long(day(r["pd"]))
    place = f'<a href="/{at[t]}/">{called(r)}</a> is ' + (f"number {i + 1} in the world." if i < size else f"number {i + 1} of the companies that this site follows.")
    total = lambda text="": line("" if text else "=", words(r["m"]), "market cap", (text + " " if text else "") + place, "all alone" if text else "all")
    who = FAMILY.get(r.get("src"), "Yahoo Finance")
    if r.get("ls") and c:
        rows = [line("+" if j else "", words(n * p * 1e6), esc(name), f"{whole(n)} shares at {price(p)} each") for j, (_, name, n, p) in enumerate(r["ls"])]
        return "".join(rows) + total() + (f'<p class="tail">The company has {whole(c["now"][1])} shares in all. {source(c, x)} The prices are from {who}, {"at " if clock else "at the close of "}{when}, in US dollars.</p>')
    per = c.get("r", 1) if c else 1
    if not c or not r.get("rnow") or abs(c["now"][1] / per * r["p"] * 1e6 / r["m"] - 1) > 0.001:
        typed = past.F["values"].get(t, [])
        known = typed and typed[-1][0] >= r["pd"]
        return total(f"No free source sends the closes of this company. The value is that of {when}" + (f", from {link(typed[-1][2], esc(typed[-1][3]))}." if known else ", from companiesmarketcap.com." if typed else "."))
    n, unit, more = c["now"][1] / per, "shares", ""
    if per > 1:
        unit, more = "US shares", f" Each one stands for {per} ordinary shares, and the company has {whole(c['now'][1])} of those."
    elif per < 1:
        unit, more = "Class B shares", "" if (x or {}).get("note") else f" Each Class A share counts as {fix(1 / per)} of them."
    one = unit[:-1]
    rows = line("", whole(n), unit, source(c, x) + more)
    what = f"{esc(t)} on {'' if r['ex'].startswith(BARE) else 'the '}{esc(r['ex'])}" if r.get("ex") else esc(t)
    told = f"{what}, {when}, from {who}." if clock else f"Close of {what}, {when}, from {who}."
    if cur == "USD":
        rows += line("\u00d7", price(r["p"]), f"for one {one}", told)
    else:
        name = WHY.NAMES[cur]
        rows += line("\u00d7", local(r["rnow"], cur), f"{name[1]} for one {one}", told)
        rows += line("\u00d7", rate(r["p"] / r["rnow"]), f"for one {name[0]}", "This rate is fixed." if cur in past.pegs else "Exchange rate of the same day.")
    return rows + total()


# The sections

def twice(co, C, at, tile):
    """The companies with shares at two prices: the value here, and the one with a single price for all shares."""
    rows = []
    for r in co:
        if not r.get("ls") or r["t"] not in C:
            continue
        c = C[r["t"]]
        one = c["now"][1] / c.get("r", 1) * r["p"] * 1e6
        main = next((name for sym, name, *_ in r["ls"] if sym == r["t"]), "")
        rows.append((r, one, re.sub(r"\s*\(.*?\)", "", main), 100 * (one / r["m"] - 1)))
    if not rows:
        return ""
    rows.sort(key=lambda x: -abs(x[3]))
    far = abs(rows[0][3])
    kind = lambda name: f"at the {'price in ' + name if name in ('Shanghai', 'Hong Kong', 'Shenzhen', 'New York', 'Taipei') else 'price of the ' + name.lower() if name else 'one price'}"
    row = lambda r, one, name, g: (f'<tr><td><a href="/{at[r["t"]]}/">{tile(r)}<b>{esc(r["n"])}</b></a></td><td>{cap(r["m"])}</td><td>{cap(one)}<small>{kind(name)}</small></td>'
                                   f'<td><div><span class="gap" aria-hidden="true"><i style="{"left" if g > 0 else "right"}:50%;width:{max(1, 50 * abs(g) / far):.1f}%"></i></span><b>{P.sign(g)}{fix(abs(g), 1)}%</b></div></td></tr>')
    return ('<div class="roll"><table class="twice"><thead><tr><th>Company</th><th>Value here</th><th>With one price</th><th>Difference</th></tr></thead><tbody>' +
            "".join(row(*x) for x in rows) + "</tbody></table></div>")


def year(co, B):
    """Sales and profit of the last 12 months, worked out for the largest company that reports during the year."""
    for r in co:
        b = B.get(r["t"])
        if not b or b.get("part"):
            continue
        part = max(b["p"], key=lambda p: (p[1], RESULTS.length(p)))
        if RESULTS.length(part) > 300:
            continue
        full, same = RESULTS.period(b["p"], day(part[0]) - RESULTS.dt.timedelta(days=1), RESULTS.YEAR), RESULTS.period(b.get("first", []) + b["p"], RESULTS.year_before(day(part[1])), RESULTS.length(part))
        got = RESULTS.last12(b)
        if not full or not same or got["rev"] is None or got["ni"] is None or got["rev"] != full[2] + part[2] - same[2]:
            continue
        n, of = round(RESULTS.length(part) / 30.44), lambda v: cap(v * 1e6).replace("$", "" if b["cur"] != "USD" else "$")
        rows = [(f"Year to {long(day(full[1]))}", "", full), (f"{n} months to {long(day(part[1]))}", "+", part), (f"{n} months to {long(day(same[1]))}", "\u2212", same)]
        body = "".join(f"<tr><td>{name}</td><td>{op} {of(p[2])}</td><td>{op} {of(p[4])}</td></tr>" for name, op, p in rows)
        return (r, f'<div class="roll"><table class="adds"><thead><tr><th>{called(r)}{"" if b["cur"] == "USD" else ", " + b["cur"]}</th><th>Revenue</th><th>Net income</th></tr></thead><tbody>{body}'
                   f'<tr class="all"><td>12 months to {long(day(part[1]))}</td><td>= {of(got["rev"])}</td><td>= {of(got["ni"])}</td></tr></tbody></table></div>')
    return None, ""


def log(fixes, names, at):
    """The corrections, newest first."""
    def one(x):
        who = lambda k: f'<a href="/{at[k]}/">{esc(names[k])}</a>' if k in names else esc(k)
        rows = "".join(f"<li><span>{who(k)}</span><s>{esc(a)}</s><b>{esc(b)}</b></li>" for k, a, b in x.get("r", []))
        return (f'<article><time datetime="{x["d"]}">{long(day(x["d"]))}</time><div><h3>{esc(x["t"])}</h3><p>{esc(x["x"])}</p>' +
                (f"<p class=\"cap\">{esc(x['what'])}, before and after</p><ul>{rows}</ul>" if rows else "") + "</div></article>")
    body = "".join(map(one, fixes[:SHOWN]))
    if len(fixes) > SHOWN:
        body += f'<details><summary>Show {len(fixes) - SHOWN} earlier corrections</summary>{"".join(map(one, fixes[SHOWN:]))}</details>'
    return f'<div class="fixes">{body}</div>'


def defs(*pairs):
    return '<dl class="cols">' + "".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in pairs) + "</dl>"


def sections(co, names, at, C, N, B, fixes, tile, snap, size, asked, run, sec):
    """[(address on the page, short name, heading, body)]"""
    lands = sorted({r["c"] for r in co if r.get("c")})
    p = lambda *s: "".join(f"<p>{x}</p>" for x in s)
    who, example = year(co, B)
    rule = p("Every run of this site takes the share count, the price and the exchange rate of each company and multiplies them. The value of the day before plays no part in it, so a wrong price is gone with the next good one.") + defs(
        ("Share count", "All the shares that owners hold, whether they trade on an exchange or not. Shares that the company has bought back and keeps are left out."),
        ("Price", "The last close. While New York is open, the pages show the price of that moment."),
        ("Exchange rate", "The rate of the same day turns a price in another currency into US dollars. The riyal and the dirham have a fixed rate."),
        ("US shares of companies from abroad", "One of them can stand for several ordinary shares, such as five at TSMC. The share count is then divided by that number."),
        ("Classes of shares", "Some companies have a class that no exchange trades. It counts at the price of the class that it can turn into." +
         (" Two classes of Alphabet trade at almost the same price, and all its shares count at that of GOOG." if "GOOG" in names else "")),
        ("Options and convertible bonds", "The fully diluted count on the page of a company includes them. The market cap counts them once they are shares."))
    sources = p("The page of each company links to the documents behind its own figures.") + P.table(("Figure", "Source", "Read"), [
        ("<b>Prices, dividends</b>", '<a href="https://finance.yahoo.com/">Yahoo Finance</a>. When it misses a US share, Nasdaq steps in.', "Every 15 minutes while New York is open, and after the close"),
        ("<b>Exchange rates</b>", "Yahoo Finance, with the European Central Bank in reserve", "Together with the prices"),
        ("<b>Share counts</b>", f'Yahoo Finance, held against the balance sheets and cover pages at the <a href="https://www.sec.gov/search-filings">SEC</a>. An old count gives way to the one that the company announces.', "Once a week, and when a report comes out"),
        ("<b>Sales and profit</b>", "The reports of the companies", f"After each close for {sec} companies that report to the SEC, and once a week for the other {len(co) - sec}"),
        ("<b>Results days</b>", 'The time stamps of the reports at the SEC, and for other companies their own calendars and press releases. Each announced day on <a href="/earnings/">the earnings calendar</a> has its own link.', "After each close, and once a week"),
        ("<b>Lockups, share issues</b>", 'Filings, exchange notices and announcements. Each event on <a href="/unlocks/">the calendar</a> has its own link.', "December 2026"),
        ("<b>Head office, chief executive, staff</b>", "The sites and the annual reports of the companies", "December 2026"),
        ("<b>Values at the end of each year before 2025</b>", '<a href="https://companiesmarketcap.com/">companiesmarketcap.com</a>. Those of ICBC and TSMC are worked out here.', "December 2026")])
    both = twice(co, C, at, tile)
    prices = p("ICBC sells one kind of share in Shanghai and another one in Hong Kong. Nobody can swap one for the other, and they trade at different prices. This site counts each kind at its own price. Lists that take one price for all shares come to another value, and the table shows how far apart the two are today.") + both
    members = p(f"The site follows {len(co)} companies from {len(lands)} countries and shows the {size} largest. A company counts when its shares trade on an exchange, wherever that is. It belongs to the country of its head office. Airbus and Seagate are the exceptions, because they count for the country in which they are registered. Pinduoduo counts for China, where it began." if {"AIR.PA", "STX", "PDD"} <= set(names) else
                f"The site follows {len(co)} companies from {len(lands)} countries and shows the {size} largest. A company counts when its shares trade on an exchange, wherever that is.",
                f"Once a week the job also reads what the next {asked} companies are worth. One that reaches 90% of the value at rank {size} is added, with its reports and its share counts. Funds, metals and Bitcoin have <a href=\"/#assets\">a list of their own</a>.")
    past = p(f"Every US close since {long(P.day('2025-12-01'))} has a page, such as <a href=\"/2026-03-31/\">Mar 31, 2026</a>. It multiplies the prices of that day by the share counts of that day. A company reports its count two or four times a year. Between two reports the count moves in a straight line, and on the day of a known share issue it takes a step.",
             "The change of a day is that of the share prices since the US close before. An exchange that was closed adds no change, and a move on a day on which only New York was closed counts at the next US close. The value of the list also follows the exchange rates, the share counts and the companies that come in, so it can move a little more or less than that.",
             'Two outside lists show how close this comes. <a href="https://www.pwc.co.uk/audit/assets/pdf/global-100/companies/global-top-100-companies-2026.pdf" rel="noopener">PwC printed the 100 largest companies</a> of Mar 31, 2026, and 97 of its names are on the list of that day here. For the end of 2025, half of the values here lie within 1.5% of those at companiesmarketcap.com.',
             "A count that is corrected later changes the pages of past days too. The log on the <a href=\"/#cutline\">Cut line</a> tab keeps what was known on the day, from Dec 29, 2026 on.")
    profit = p("Most companies print a full year, or the first months of one. The last 12 months are the last full year, plus the months of this year, minus the same months of last year.") + example + defs(
        ("P/E ratio", "Market cap divided by the net income of the last 12 months" + (f". For {called(who)} that is {cap(who['m'])} divided by {cap(who['ni'])}, or {fix(who['pe'], 1)}" if who and who.get("pe") else "") + "."),
        ("Price to sales", "Market cap divided by the revenue of the last 12 months."),
        ("Growth", "The last 12 months against the 12 months before them."),
        ("Dividend yield", "All dividends of the last year, special ones included, divided by the price."),
        ("Beta", "The weekly moves of the share over up to two years, compared with those of a fund that follows the S&amp;P 500."),
        ("Normal day", "The average size of the daily price moves over the last 60 closes."),
        ("Move after the results", "The first close of the share that knows the results, against the close before it.")) + \
        p("The job reads the reports at the SEC by itself and checks each one before it goes online. The quarters have to add up, and the profit has to agree with the earnings per share. We tried this on the 1,279 reports that these companies filed between July 2023 and December 2026. It took 1,230 of them and put the other 49 aside for a closer look.")
    times = P.table(("New York time", "What happens"), [
        ("<b>9:45 AM to 4:15 PM</b><small>every 15 minutes on trading days</small>", "New prices and rates come in, and every page is made again."),
        ("<b>4:31 PM</b><small>every day</small>", "The close run stores the closes, looks for new reports and the days on which they came out, writes down who entered or left the Top 100, and makes the files. It also writes the note of the day. Its pages are online at about 4:50 PM."),
        ("<b>In the evening</b><small>five times</small>", "Spare runs fill in closes that came late."),
        ("<b>Saturday</b>", "New reports from outside the United States go in, together with new share counts and results days.")])
    last = ""
    if run:
        late = run["total"] - run["fresh"]
        last = p(f"The newest run read {run['updated']} of {run['rows']} names. " + (f"All {run['total']} companies on the list have their latest close." if not late else f"{run['fresh']} of the {run['total']} companies on the list have their latest close, and {join([esc(n) for n in run['stale']][:4])}{' and others' if late > 4 else ''} still {'has' if late == 1 else 'have'} an older one."))
    fixed = p("A wrong figure is corrected as soon as we know about it, and then it goes on this list.") + log(fixes, names, at)
    limits = defs(
        ("Hours", "Tokyo closes about 14 hours before New York. The list of a day takes the last close of every exchange on that day, so its prices are some hours apart."),
        ("Share counts from abroad", "Many companies outside the United States report their count twice a year. Yahoo can be some weeks behind them."),
        *([("International Holding Company", "No free source sends the closes of this company in Abu Dhabi. Its value comes from single documents and stands until the next one.")] if "IHC.AE" in names else []),
        ("Float", "The part of the shares that trades freely is an estimate of Yahoo, corrected for lockups. Where that estimate cannot be right, the page says that there is no reliable figure."),
        ("Results days", "A day with the word About is not announced. It is the day of a year before, moved to the same weekday, and the company can choose another one."),
        ("Lockups and share issues", "An event can be missing here until someone finds its document. A day with the word About depends on an earnings report and can still move."))
    cite = p(f"For a figure of today, name the company and its page: <code>{FOUND.NAME}, {called(co[0])}, {HOME}{at[co[0]['t']]}/, data of {long(snap)}.</code>",
             f'An article that should stay right links to the page of a day, because its prices no longer change. The newest one is <a href="/{snap}/">{HOME.split("/")[2]}/{snap}</a>.' if run and run.get("mode") == "close" else "An article that should stay right links to the page of a day, because its prices no longer change.",
             'The ranks of every day, the share counts, the sales, the results days and the unlocks are also <a href="/data/">files that anyone may reuse</a>.')
    return [("rule", "The rule", "One rule for every company", rule), ("sources", "Sources", "Where each figure comes from", sources)] + \
        ([("prices", "Two prices", "Companies with two prices", prices)] if both else []) + \
        [("members", "The list", "Who is on the list", members), ("past", "Past days", "Rankings of past days", past), ("profit", "Sales and profit", "Sales, profit and the ratios", profit),
         ("schedule", "Schedule", "When the numbers change", times + last), ("corrections", "Corrections", "Corrections", fixed), ("limits", "Limits", "What to keep in mind", limits), ("cite", "Name the source", "How to name the source", cite)]


def build(site, tpl, foot, co, at, past, C, N, B, tile, snap, clock, look, fixes, size, brand, pen, asked=0, sec=0, run=None):
    """Write the page. Returns (its web address, [(file, picture for shared links)], a line for the run report)."""
    here, url = os.path.join(site, ADDRESS), f"{HOME}{ADDRESS}/"
    os.makedirs(here, exist_ok=True)
    names, got, failed = {r["t"]: r["n"] for r in co}, {}, []
    for i, r in enumerate(co):
        try:
            got[r["t"]] = sums(r, i, size, C.get(r["t"]), N.get(r["t"]), past, at, snap, clock)
        except Exception as e:   # one bad row must not cost the page
            failed.append(f"{r['n']} ({type(e).__name__}: {e})")
    first = next(r["t"] for r in co if r["t"] in got)
    alphabet = sorted(got, key=lambda t: names[t].lower())
    options = "".join(f'<option value="{at[t]}"{" selected" if t == first else ""}>{esc(names[t])}</option>' for t in alphabet)
    data = json.dumps({at[t]: got[t] for t in alphabet}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    top = (f'<div class="hero paper"><div class="wrap"><div class="ask"><h1>How each number is made</h1><p class="say">A market cap is a share count times a price. This is the calculation of '
           f'<span id="whose">{esc(names[first])}</span> with the source of each figure.</p><label class="choose" hidden>Pick a company<select id="choose">{options}</select></label></div>'
           f'<div class="sum" id="sum" aria-live="polite">{got[first]}</div></div></div><script type="application/json" id="sums">{data}</script>')
    parts = sections(co, names, at, C, N, B, fixes, tile, snap, size, asked, run, sec)
    nav = '<nav class="rail" aria-label="On this page">' + "".join(f'<a href="#{a}">{short}</a>' for a, short, *_ in parts) + "</nav>"
    body = "".join(P.section(i, head, text, at=a) for i, (a, _, head, text) in enumerate(parts))
    main = f'{top}\n<div class="wrap guide">{nav}<div class="annals">{body}</div></div>'
    title = "How the Top 100 by market cap is worked out: sources, rules and corrections"
    desc = "See the share count, the price and the exchange rate behind the market cap of each company, with the source of each figure. With the rules, the daily schedule and a list of every correction."
    trail = [(FOUND.NAME, HOME), ("How each number is made", url)]
    facts = FOUND.script({"@context": "https://schema.org", "@graph": [{"@type": "WebPage", "url": url, "name": title, "description": desc, "dateModified": snap.isoformat()},
        {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]}]})
    shot = [(op, html.unescape(big), html.unescape(what)) for op, big, what in re.findall(r"<span>(.*?)</span><b>(.*?)</b><div><p>(.*?)</p>", got[first])]
    with open(os.path.join(here, "index.html"), "w", encoding="utf-8") as f:
        f.write(P.fill(tpl, TITLE=esc(title), DESC=esc(desc), META=P.meta(title, desc, url, f"{url}card.png?{snap}") + "\n" + facts, STYLE=look[0] + "\n", MAIN=main, FOOT=foot + look[1]))
    return url, [(os.path.join(here, "card.png"), CARDS.equation(pen, names[first], shot, brand))], f"method page: {len(got)} of {len(co)} calculations, {len(fixes)} corrections" + (", failed: " + "; ".join(failed[:5]) if failed else "")
