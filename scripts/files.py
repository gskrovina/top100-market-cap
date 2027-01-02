"""The files that anyone may reuse, and the page that describes them.

pages.py calls build() at the end of each run. It writes into data/site/data:
  <name>.csv, <name>.json   one pair for each table below
  datapackage.json          the same description for programs (https://datapackage.org)
  index.html                the page with a sample of each table, its columns, the licence and how to name the source
and llms.txt next to the main page, which tells an assistant where to look.

A table is described once, in tables(). The files, the page and the facts for search engines all follow from there.

No file holds a price or a value in dollars, because Yahoo does not let others pass its data on. The share counts in
them are the ones that the companies print in their reports (data/counts.json). The style of the page is in data/method.html.
"""
import csv, datetime as dt, html, io, json, os, re
from types import SimpleNamespace

import cards as CARDS
import counts as COUNTS
import found as FOUND
import parts as P
from found import HOME

ADDRESS = "data"
BY, BY_URL = "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"
LAND = {"USA": "United States", "UK": "United Kingdom", "UAE": "United Arab Emirates"}
LINES = ("Revenue", "Operating income", "Net income")
NOT_OURS = "companiesmarketcap.com"     # a fact from there stays out of the files
NEVER = "9999"
SAMPLE = 4
SEC = re.compile(r"sec\.gov/Archives/edgar/data/(\d+)/")
TICKER = "Ticker as on Yahoo Finance. The ending names the exchange of shares outside the United States."
esc, long = P.esc, P.long


def units(n):
    """Millions as a whole number of single units."""
    return None if n is None else round(n * 1e6)


def by_day(names, sessions, order, size):
    rows = [(d.isoformat(), i + 1, t, names.get(t, t)) for d in sessions for i, (t, _) in enumerate(order(d)[:size])]
    return SimpleNamespace(name="top-100-by-day", title=f"The {size} largest companies at every US close", rows=rows, latest=True,
        text="Each row is one company at one close. The ranks follow the market caps of that day, and the page of each day shows them with their values.",
        cols=[("date", "date", "Day of the US close"), ("rank", "integer", "Place by market cap, with 1 for the largest company"), ("ticker", "string", TICKER), ("company", "string", "Name of the company")])


def moves(names, L, size):
    rows = [(x[0], word, t, names.get(t, t), k) for x in (L or {}).get("days", []) for side, word in ((x[3], "in"), (x[4], "out")) for t, k, _ in side]
    return SimpleNamespace(name="entries-and-exits", title=f"Who came into the Top {size} and who dropped out", rows=rows, latest=True,
        text="Each row is a company that crossed the line at that close. A company that dropped out comes with its new rank. Some of them cross it many times, because they stand close to rank 100.",
        cols=[("date", "date", "The first close with the new list"), ("change", "string", "in or out"), ("ticker", "string", TICKER), ("company", "string", "Name of the company"),
              ("rank", "integer", "Its rank at that close")])


def printed(names, N, C):
    rows = []
    for t, x in N.items():
        if t in names and t in C:
            k = COUNTS.splits(x, C[t])
            rows += [(r[0], t, names[t], COUNTS.kind(r), r[2], round(r[2] * k[r[0]]), COUNTS.PLACE[r[1]], x["u"][r[3]]) for r in x["n"]]
    rows.sort(key=lambda r: (r[0], r[1], r[6], r[3]))
    n = len({r[1] for r in rows})
    return SimpleNamespace(name="share-counts", title="Share counts from the reports of the companies", rows=rows, latest=True,
        text=f"Most reports print two counts: one on the balance sheet, and a newer one on the first page. Each row links to its report at the SEC, the regulator of the US stock market. The file has the {n} companies "
             "whose reports there print the count that the ranking uses.",
        cols=[("date", "date", "Day of the count"), ("ticker", "string", TICKER), ("company", "string", "Name of the company"),
              ("kind", "string", "Kind of shares, for a company that has more than one"), ("shares", "integer", "Number of shares, as the report prints it"),
              ("shares_today", "integer", "The same number after the share splits that came later"), ("place", "string", "Where it stands: balance sheet, cover page or prospectus"),
              ("source", "string", "Address of the report")])


def results(names, B):
    rows = []
    for t in sorted(B):
        if t not in names:
            continue
        label = [n or "" for n in B[t].get("names") or [None] * 3]
        for a, z, rev, op, ni, i in sorted(B[t]["p"], key=lambda p: (p[1], p[0])):
            rows.append((t, names[t], a, z, round(((P.day(z) - P.day(a)).days + 1) / 30.44), B[t]["cur"], units(rev), units(op), units(ni), *(x if x != y else "" for x, y in zip(label, LINES)), B[t]["u"][i]))
    return SimpleNamespace(name="results", title="Sales and profit", rows=rows, latest=False,
        text="The figures stand as each company printed them, in its own currency. A company that reports during the year has up to five rows: the last two full years, the months of this year so far, and the same months of the two years before.",
        cols=[("ticker", "string", TICKER), ("company", "string", "Name of the company"), ("first_day", "date", "First day of the period"), ("last_day", "date", "Last day of the period"),
              ("months", "integer", "Length of the period"), ("currency", "string", "Currency of the three figures"), ("revenue", "integer", "Sales in single units of the currency"),
              ("operating_income", "integer", "Sales less the costs of the business, before interest and tax. Empty when the company prints no such line"), ("net_income", "integer", "Profit that belongs to the holders of the shares"),
              ("revenue_label", "string", "The name that the company gives this line, when it has another one"), ("operating_income_label", "string", "The same for the operating income"),
              ("net_income_label", "string", "The same for the net income"), ("source", "string", "Address of the report")])


def events(names, C):
    rows = []
    for t, c in C.items():
        for e in c.get("ev", []) if t in names else []:
            rows.append(("" if e["d"].startswith(NEVER) else e["d"], bool(e.get("e")), e.get("w") or "", e["k"], t, names[t], units(e.get("n")), e.get("h") or "", e["x"], e["u"]))
    rows.sort(key=lambda r: (not r[0], r[0], r[4], -(r[6] or 0)))
    return SimpleNamespace(name="share-events", title="Lockup releases and share issues", rows=rows, latest=False,
        text="From the day of an unlock, earlier holders may sell their shares. An issue brings new shares, and a buyback takes some away. The same events fill the unlock calendar.",
        cols=[("date", "date", "Day of the event. Empty when nobody has set one"), ("date_is_estimate", "boolean", "true when the day depends on something that has yet to happen, such as an earnings report"),
              ("date_note", "string", "How the source puts the day, when it is no plain date"), ("type", "string", "unlock, issue or buyback"), ("ticker", "string", TICKER), ("company", "string", "Name of the company"),
              ("shares", "integer", "Number of shares. Empty when the source gives none"), ("holder", "string", "The owner, when one person or company has nearly all of them"), ("what", "string", "What happens on that day"),
              ("source", "string", "Address of the source")])


def report_days(names, told, today):
    """`told` is what earnings.work() gives back, and `today` the last day that is over."""
    when = {"pre": "before the open", "day": "during trading", "post": "after the close"}
    rows = [(x.d.isoformat(), "past" if x.d <= today else "announced" if x.sure else "expected", t, names[t], x.kind or "full results", when.get(x.when, "") if x.d.weekday() < 5 else "", x.to, x.u)
            for t, (done, coming) in told.items() if t in names for x in [*done, *coming] if x.sure or x.d > today]
    rows.sort()
    return SimpleNamespace(name="results-days", title="Results days", rows=rows, latest=False,
        text="Each row is one day on which a company reports, from November 2025 to twelve months from now. The status tells how certain a coming day is. The earnings calendar shows the same days.",
        cols=[("date", "date", "Day of the results"), ("status", "string", "past, announced or expected. An expected day is the one of a year before plus 364 days"), ("ticker", "string", TICKER), ("company", "string", "Name of the company"),
              ("brings", "string", "full results, or what the company publishes between two of them, such as sales"), ("time", "string", "Before the open, during trading or after the close of the exchange that this site follows"),
              ("period_end", "date", "Last day of the period that the results cover"), ("source", "string", "Address of the filing, the press release or the calendar that names the day. Empty for an expected day")])


def companies(co, at, B, N):
    rows = []
    for r in sorted(co, key=lambda r: r["t"]):
        t, u = r["t"], r.get("u") or {}
        cik = next((int(m[1]) for x in (N.get(t, {}).get("u") or []) + B.get(t, {}).get("u", []) for m in [SEC.search(x)] if m), None)
        staff = r.get("emp") and NOT_OURS not in u.get("emp", "")
        rows.append((t, r["n"], LAND.get(r["c"], r["c"]), r.get("sec") or "", r.get("ind") or "", r.get("ex") or "", r.get("hq") or "", u.get("hq", ""), r.get("ceo") or "", u.get("ceo", ""),
                     r["emp"] if staff else None, str(r.get("empd") or "") if staff else "", u.get("emp", "") if staff else "", r.get("web") or "", cik, f"{HOME}{at[t]}/"))
    return SimpleNamespace(name="companies", title="Facts about each company", rows=rows, latest=False,
        text=f"All {len(rows)} companies that this site follows, in the Top 100 and below it. Head office, chief executive and staff come with the page that they were read from.",
        cols=[("ticker", "string", TICKER), ("company", "string", "Name of the company"), ("country", "string", "Country that the company counts for on this site"), ("sector", "string", "Sector of its largest business. A label of this site"),
              ("industry", "string", "The same in more detail"), ("exchange", "string", "Exchange of the shares that this site follows"), ("head_office", "string", "City and country or state"), ("head_office_source", "string", "Address of the source"),
              ("chief_executive", "string", "Name"), ("chief_executive_source", "string", "Address of the source"), ("employees", "integer", "Number of employees"), ("employees_date", "string", "Day or year of that number"),
              ("employees_source", "string", "Address of the source"), ("website", "string", "Site of the company"), ("sec_number", "integer", "Number of the company at the SEC (CIK), for the ones that report there"),
              ("page", "string", "Address of its page on this site")])


def tables(co, at, sessions, order, size, L, C, B, N, told, today):
    names = {r["t"]: r["n"] for r in co}
    return [x for x in (by_day(names, sessions, order, size), moves(names, L, size), printed(names, N, C), results(names, B), report_days(names, told, today), events(names, C), companies(co, at, B, N)) if x.rows]


# The files

def plain(v):
    return "" if v is None else ("true" if v else "false") if isinstance(v, bool) else v


def as_csv(x):
    """The mark at the start tells Excel that the names are UTF-8."""
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow([c for c, *_ in x.cols])
    w.writerows([[plain(v) for v in r] for r in x.rows])
    return "\ufeff" + f.getvalue()


def about(x, snap):
    return {"title": x.title, "about": x.text, "updated": snap.isoformat(), "license": BY_URL, "credit": f"{FOUND.NAME}, {HOME}"}


def as_json(x, snap):
    """One object for each row. The ranks of a day are a list of tickers, which makes their file six times smaller."""
    line = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    head = json.dumps(about(x, snap), ensure_ascii=False, indent=1)[:-2]
    if x.name == "top-100-by-day":
        days = {}
        for d, _, t, _ in x.rows:
            days.setdefault(d, []).append(t)
        names = {t: n for _, _, t, n in x.rows}
        return (head + ',\n "columns": ' + line({"days": "The tickers of each US close, the largest company first", "companies": "The name for each ticker"}) +
                ',\n "days": {\n' + ",\n".join(f"{line(d)}:{line(ts)}" for d, ts in days.items()) + '\n },\n "companies": ' + line(names) + "\n}\n")
    keys = [c for c, *_ in x.cols]
    return (head + ',\n "columns": ' + line({c: w for c, _, w in x.cols}) + ',\n "rows": [\n' +
            ",\n".join(line({k: None if v == "" else v for k, v in zip(keys, r)}) for r in x.rows) + "\n ]\n}\n")


def span(x):
    """The first and the last day that a table covers, or None."""
    at = [i for i, (c, kind, _) in enumerate(x.cols) if kind == "date"]
    days = [r[i] for r in x.rows for i in at if r[i]]
    return (min(days), max(days)) if days else None


def package(xs, snap):
    return {"profile": "tabular-data-package", "name": "top-100-by-market-cap", "title": "The largest public companies in the world", "homepage": f"{HOME}{ADDRESS}/", "version": snap.isoformat(),
            "licenses": [{"name": "CC-BY-4.0", "title": "Creative Commons Attribution 4.0 International", "path": BY_URL}], "contributors": [{"title": FOUND.NAME, "path": HOME, "role": "author"}],
            "resources": [{"profile": "tabular-data-resource", "name": x.name, "path": x.name + ".csv", "title": x.title, "description": x.text, "format": "csv", "mediatype": "text/csv", "encoding": "utf-8",
                           "schema": {"fields": [{"name": c, "type": kind, "description": words} for c, kind, words in x.cols], "missingValues": [""]}} for x in xs]}


# The page

def size_of(path):
    n = os.path.getsize(path)
    return f"{n / 1e6:.1f} MB" if n >= 999500 else f"{max(1, round(n / 1e3))} KB"


def cell(v, kind):
    if isinstance(v, bool):
        return "true" if v else "false"
    if kind == "integer":
        return "" if v is None else str(v)
    if str(v).startswith("http"):
        return f'<a href="{esc(v)}" rel="noopener">{esc(re.sub(r"^https?://(www[.])?", "", v)[:22])}\u2026</a>'
    return esc(str(v))


def sample(x, snap):
    """A few rows as they stand in the file: the newest ones, or the next events."""
    rows = x.rows[-SAMPLE:] if x.latest else x.rows[:SAMPLE]
    if x.name == "top-100-by-day":
        last = x.rows[-1][0]
        rows = [r for r in x.rows if r[0] == last][:SAMPLE]
    elif x.name in ("share-events", "results-days"):
        rows = [r for r in x.rows if r[0] > snap.isoformat()][:SAMPLE] or x.rows[-SAMPLE:]
    return ('<div class="roll peek"><table><thead><tr>' + "".join(f'<th{" class=" + chr(34) + "r" + chr(34) if k == "integer" else ""}>{c}</th>' for c, k, _ in x.cols) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f'<td{" class=" + chr(34) + "r" + chr(34) if k == "integer" else ""}>{cell(v, k)}</td>' for v, (_, k, _) in zip(r, x.cols)) + "</tr>" for r in rows) + "</tbody></table></div>")


def part(i, x, here, snap):
    days, many = span(x), f"{len(x.rows):,} rows"
    side = f" <small>{many}{f', {long(P.day(days[0]))} to {long(P.day(days[1]))}' if days and x.name in ('top-100-by-day', 'entries-and-exits', 'share-counts') else ''}</small>"
    get = lambda kind, css: f'<a class="go{css}" href="{x.name}.{kind}" download>{kind.upper()} <small>{size_of(os.path.join(here, f"{x.name}.{kind}"))}</small></a>'
    return P.section(i, x.title, f'<p class="lead">{x.text}</p>{sample(x, snap)}<div class="take">{get("csv", "")}{get("json", " alt")}'
                     f'<details><summary>What each column means</summary><dl class="cols">{"".join(f"<div><dt>{c}</dt><dd>{esc(w)}</dd></div>" for c, _, w in x.cols)}</dl></details></div>', side, at=x.name)


def page(xs, here, snap, followed):
    first = next(x for x in xs)
    tape = "\n".join([",".join(c for c, *_ in first.cols)] + [",".join(map(str, r)) for r in first.rows if r[0] == first.rows[-1][0]][:9])
    top = (f'<div class="hero annual give"><div class="wrap"><div><h1>{["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"][len(xs)]} data files, free to reuse</h1>'
           f'<p class="say">They hold the ranks of every US close, the share counts that companies print, their sales and profit, the days on which they report, and the days on which more shares come to the market. Excel and Google Sheets open them, and so does any program. '
           "Every US close brings a new version at the same address.</p>"
           f'<p class="say">Copy the files, change them and publish them, also in a product that you sell. In return, name {HOME.split("/")[2]}, link to it and say what you changed. The licence is <a href="{BY_URL}" rel="license noopener">{BY}</a>.</p></div>'
           f'<figure class="tape"><figcaption>{first.name}.csv</figcaption><pre>{esc(tape)}</pre></figure></div></div>')
    out = [part(i, x, here, snap) for i, x in enumerate(xs, 1)]
    url, one = f"{HOME}{ADDRESS}/", "share-counts" if any(x.name == "share-counts" for x in xs) else first.name
    title = next(x.title for x in xs if x.name == one)
    out.append('<div class="pair">' + P.section(len(xs) + 1, "Open a file",
        f"<h3>Excel</h3><p>Download the CSV file and open it.</p><h3>Google Sheets</h3><p>Put this formula into an empty cell. The sheet looks for a new version every hour while it is open.</p><p><code>=IMPORTDATA(\"{url}{one}.csv\")</code></p>"
        f"<h3>Python</h3><p><code>pandas.read_csv(\"{url}{one}.csv\")</code></p><h3>Other programs</h3><p>Each JSON file holds its title, its licence and the meaning of its columns next to the rows. <a href=\"datapackage.json\">datapackage.json</a> describes all CSV files in the format of "
        '<a href="https://datapackage.org/" rel="noopener">Data Package</a>.</p>', at="open") +
        P.section(len(xs) + 2, "Name the source",
        f"<p>A line such as this one is enough:</p><p><code>{FOUND.NAME}: {title}. {url}, data of {long(snap)}, {BY}.</code></p>"
        f"<h3>What the files leave out</h3><p>Prices and market values are on the pages of this site only. They build on Yahoo Finance, which does not let others pass its data on. That is also why the share counts here come from the reports of the companies. "
        f"{followed - len({r[1] for x in xs if x.name == 'share-counts' for r in x.rows})} of the {followed} companies have none in the file, because they do not report to the SEC or their report counts other shares.</p>"
        '<h3>Errors</h3><p>When a figure turns out to be wrong, its correction goes on <a href="/method/#corrections">the list of corrections</a>, and the next version of the file has the right one.</p>', at="source") + "</div>")
    return top + f'\n<div class="wrap annals files">{"".join(out)}<p><a class="go" href="/method/">See how each number is made</a></p></div>'


def known(xs, title, desc, snap):
    """Each file as a data set for search engines (schema.org)."""
    url, who = f"{HOME}{ADDRESS}/", {"@type": "Organization", "name": FOUND.NAME, "url": HOME}
    trail = [(FOUND.NAME, HOME), ("Data files", url)]
    def one(x):
        days = span(x)
        return {"@type": "Dataset", "@id": f"{url}#{x.name}", "name": x.title, "url": f"{url}#{x.name}", "description": x.text, "license": BY_URL, "creator": who, "isAccessibleForFree": True, "dateModified": snap.isoformat(),
                "includedInDataCatalog": {"@id": url + "#all"}, "variableMeasured": [c.replace("_", " ") for c, *_ in x.cols], "keywords": ["market cap", "largest companies", x.name.replace("-", " ")],
                "distribution": [{"@type": "DataDownload", "encodingFormat": kind, "contentUrl": f"{url}{x.name}.{ext}"} for ext, kind in (("csv", "text/csv"), ("json", "application/json"))],
                **({"temporalCoverage": "/".join(days)} if days and x.name not in ("share-events", "results-days") else {})}
    return FOUND.script({"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "url": url, "name": title, "description": desc, "dateModified": snap.isoformat()},
        {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]},
        {"@type": "DataCatalog", "@id": url + "#all", "name": f"Data files of {FOUND.NAME}", "url": url, "license": BY_URL, "creator": who}] + [one(x) for x in xs]})


def guide(xs, years, snap):
    """llms.txt, a short map of the site for assistants (https://llmstxt.org)."""
    url = f"{HOME}{ADDRESS}/"
    return "\n".join([f"# {FOUND.NAME}", "", "> The 100 largest public companies in the world by market cap. The ranking is worked out again after every US close from share counts, prices and exchange rates.", "",
        f"The newest close here is {long(snap)}. Market caps are in US dollars. The pages are plain HTML, so a reader without scripts sees everything.", "", "## Pages", "",
        f"- [The ranking]({HOME}): the 100 companies with their values, and definitions of every figure", f"- [How each number is made]({HOME}method/): sources, rules, checks and corrections",
        f"- [Unlock calendar]({HOME}unlocks/): lockup releases and share issues by date. Also as [a calendar feed]({HOME}unlocks.ics)",
        f"- [Earnings calendar]({HOME}earnings/): the days on which the companies report, and how their share prices moved after the last results. Also as [a calendar feed]({HOME}earnings.ics)",
        f"- [The daily note]({HOME}daily/): what changed at each of the last closes, in a few sentences. Also as [RSS]({HOME}feed.xml)",
        *[f"- [The year {y}]({HOME}{y}/): gains and losses, companies that came in or dropped out" for y in years],
        f"- One page for each company, such as {HOME}nvidia/. [The list of addresses]({HOME}names.json) gives name, address and ticker", f"- One page for each US close since Dec 1, 2025, such as {HOME}2026-03-31/", "",
        f"## Files, licence {BY}", "", *[f"- [{x.title}]({url}{x.name}.csv): {x.text} Also as [JSON]({url}{x.name}.json)" for x in xs], ""])


def build(site, tpl, foot, xs, snap, look, followed, years=()):
    """Write the files and their page. Returns (web address of the page, line for the run report)."""
    here = os.path.join(site, ADDRESS)
    os.makedirs(here, exist_ok=True)
    for x in xs:
        for ext, text in (("csv", as_csv(x)), ("json", as_json(x, snap))):
            with open(os.path.join(here, f"{x.name}.{ext}"), "w", encoding="utf-8", newline="") as f:
                f.write(text)
    json.dump(package(xs, snap), open(os.path.join(here, "datapackage.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(site, "llms.txt"), "w", encoding="utf-8").write(guide(xs, years, snap))
    url = f"{HOME}{ADDRESS}/"
    title = "Free data files on the 100 largest companies in the world (CSV, JSON)"
    desc = "Download the Top 100 of every US close since Dec 1, 2025, share counts from company reports, sales and profit, results days, lockup releases and company facts. Free to reuse with a link."
    meta = P.meta(title, desc, url, HOME + "og.png") + "\n" + known(xs, title, desc, snap)
    with open(os.path.join(here, "index.html"), "w", encoding="utf-8") as f:
        f.write(P.fill(tpl, TITLE=esc(title), DESC=esc(desc), META=meta, STYLE=look[0] + "\n", MAIN=page(xs, here, snap, followed), FOOT=foot))
    return url, f"data files: {len(xs)}, " + ", ".join(f"{x.name} {len(x.rows)}" for x in xs)
