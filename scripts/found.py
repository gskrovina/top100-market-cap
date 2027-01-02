"""What helps people find the site: the ranking in plain HTML, facts for search engines, and a note to them after each close.

The main page draws its table with a script. Most assistants and some search engines run no scripts, so refresh.py
puts the 100 rows and a short text about them into the page as well. The script then draws its own rows over them.

    python scripts/found.py data/site 2026-12-30     # tells the search engines of IndexNow which pages are new

The workflow does that when the pages of a new close are online. The date is the close that the site showed before, so
each close is told once. The message holds the addresses of the pages that the close has changed, and nothing else. KEY
shows the search engines that it comes from this site. It is no secret: pages.py writes it into a file at the top of the
site, where they look it up.
"""
import datetime as dt, json, re, sys, urllib.request

from parts import called, cap, DASH, esc, fix, join, long, pct, price, words

HOME, NAME = "https://top100marketcap.com/", "Top 100 by market cap"
KEY = "57ac8fbcee8fc4608634e17aa85530a3"
ENGINES = "https://api.indexnow.org/indexnow"   # passes the message on to Bing, Yandex, Naver and the others
MOST = 10000
COUNTER = "top100"   # the name of the account at goatcounter.com. With an empty name the pages count nobody.
SCRIPT = "https://gc.zgo.at/count.v5.js"   # its versions and their fingerprints: https://www.goatcounter.com/help/countjs-versions
PRINT = "sha384-atnOLvQb9t+jTSipvd75X2yginT4PjVbqDdlJAmxMm+wYElFmeR6EmLP5bYeoRVQ"
LAND = {"USA": "the United States", "UK": "the United Kingdom", "UAE": "the United Arab Emirates", "Netherlands": "the Netherlands"}


def land(c): return LAND.get(c, c)


def largest(rows):
    return sorted((r for r in rows if r["k"] == "co"), key=lambda r: -r["m"])


def table(rows, size):
    """The rows of the main table, written the way renderTable() in template.html writes them. The names link to the company pages."""
    def change(v, why=""):
        if v is None:
            return f'<span class="na" title="{esc(why or "No figure available")}">{DASH}</span>'
        return '<span class="chg flat">0.00%</span>' if abs(v) < 0.005 else f'<span class="chg {"up" if v > 0 else "down"}">{pct(v)}</span>'
    co, out = largest(rows), []
    for i, r in enumerate(co[:size]):
        name = f'<a class="nm" href="{HOME}{r["page"]}/">{esc(r["n"])}</a><div class="sub">{esc(r["t"].split(".")[0])} \u00b7 {esc(r.get("sec") or "Company")}</div>'
        born = esc(str(r.get("yl") or r["y"]))
        cells = [("star", ""), ("rank", i + 1), ("name l", f'<div class="nmw"><span class="av"></span><div>{name}</div></div>'),
                 ("cap", f'{cap(r["m"])}<i class="capbar" style="width:{fix(max(2, 100 * r["m"] / co[0]["m"]), 1)}%"></i>'), ("price", price(r["p"])),
                 ("d1", change(r.get("d1"))), ("d7", change(r.get("d7"), r.get("w7"))), ("d30", change(r.get("d30"), r.get("w30"))), ("trend", ""),
                 ("ctry l", esc(r.get("c") or "") or DASH), ("yr", f'<span title="{esc(r["yn"])}">{born} <span class="dag">&dagger;</span></span>' if r.get("yn") else born)]
        out.append("<tr>" + "".join(f'<td class="c-{k}">{v}</td>' for k, v in cells) + "</tr>")
    return "\n".join(out)


def brief(rows, size, order, days, snap, clock=None, log=None):
    """The ranking in a few sentences. `order` is refresh.ranking, `days` the days with a US close, `log` the log of cutline.py."""
    co, name = largest(rows), {r["t"]: called(r) for r in rows}
    if len(co) < max(size, 2):
        return ""
    when = f"at {clock} on {long(snap)}" if clock else f"at the close on {long(snap)}"
    total = sum(r["m"] for r in co[:size])
    a, b, last = co[0], co[1], co[size - 1]
    out = [f'{called(a)} is the largest company in the world by market cap. It was worth {words(a["m"])} {when}, and {called(b)} came second with {words(b["m"])}.']
    start = max((d for d in days if d.year < snap.year), default=None)
    was = sum(v for _, v in order(start)[:size]) if start else 0
    if was:
        v = 100 * (total / was - 1)
        out.append(f"Together the {size} largest companies were worth {words(total)}, " +
                   (f'{fix(abs(v), 1)}% {"more" if v > 0 else "less"} than' if abs(v) >= 0.05 else "as much as") + f" at the end of {start.year}.")
    homes = {}
    for r in co[:size]:
        homes[r.get("c")] = homes.get(r.get("c"), 0) + 1
    homes = sorted(((c, n) for c, n in homes.items() if c), key=lambda h: (-h[1], h[0]))[:2]
    if len(homes) > 1:
        out.append(f"{homes[0][1]} of them have their home in {land(homes[0][0])} and {homes[1][1]} in {land(homes[1][0])}.")
    out.append(f'Number {size} was {called(last)} with {words(last["m"])}, and a company outside the list needs more than that to get in.')
    row = next((x for x in reversed((log or {}).get("days", [])) if x[3] or x[4]), None)
    if row:
        said = [f"{join([name.get(x[0], x[0]) for x in side])} {what}" for side, what in ((row[3], "came in"), (row[4], "dropped out")) if side]
        out.append(f"The list last changed on {long(dt.date.fromisoformat(row[0]))}, when {' and '.join(said)}.")
    return " ".join(out)


def facts(snap, first, size):
    """The site and its data for search engines (schema.org)."""
    g = [{"@type": "WebSite", "@id": HOME + "#site", "name": NAME, "alternateName": ["Top 100 Market Cap", "top100marketcap.com"], "url": HOME, "inLanguage": "en"},
         {"@type": "Dataset", "name": f"Market cap of the {size} largest public companies in the world, day by day", "url": HOME,
          "description": f"The {size} largest public companies in the world by market cap, ranked again after every US close since {long(first)}. Each company comes with its value in US dollars, "
                         "its rank, its price changes, its share count, its sales and profit, and the reasons why its value changed.",
          "creator": {"@type": "Organization", "name": NAME, "url": HOME}, "isAccessibleForFree": True, "temporalCoverage": f"{first}/{snap}", "dateModified": snap.isoformat(),
          "variableMeasured": ["Market cap in US dollars", "Rank by market cap", "Share price change in percent", "Shares outstanding"],
          "measurementTechnique": "Share count times the latest close, in US dollars", "keywords": ["market cap", "largest companies", "stocks", "ranking"]}]
    return script({"@context": "https://schema.org", "@graph": g})


def script(data):
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>"


def counter():
    """Loads the script of goatcounter.com that counts a visit. It runs on the site itself, and copies of a page elsewhere count nobody.
    A browser refuses the script when its text does not match the fingerprint."""
    return ('<script>if (location.hostname === "' + HOME.split("/")[2] + '") { const s = document.createElement("script"); '
            f's.dataset.goatcounter = "https://{COUNTER}.goatcounter.com/count"; s.crossOrigin = "anonymous"; s.integrity = "{PRINT}"; s.src = "{SCRIPT}"; '
            "document.head.append(s); }</script>") if COUNTER else ""


def counted(full=False):
    """What the page says about it. The main page names everything that is kept."""
    if not COUNTER:
        return ""
    name = '<a href="https://www.goatcounter.com/">GoatCounter</a>'
    return (f"{name} counts the visits to top100marketcap.com. It adds up which pages were opened in each hour and which sites led there. "
            "It also counts the browsers, systems, screen widths, languages and locations of the visitors. The counter works without cookies and stores no IP addresses."
            if full else f"{name} counts the visits to this site. It works without cookies and stores no IP addresses.")


NOTHING = dict.fromkeys("TRBJVN", "")


def plain(rows, size, order, days, snap, first, clock=None, log=None):
    """What refresh.py puts into template.html: {"R": the text for @@R@@, ...}."""
    return {"T": f"${fix(sum(r['m'] for r in largest(rows)[:size]) / 1e12, 1)} trillion", "R": table(rows, size), "B": brief(rows, size, order, days, snap, clock, log),
            "J": facts(snap, first, size) + counter(), "V": f'<h2>Visits</h2>\n  <p class="wide">{counted(full=True)}</p>' if COUNTER else ""}


def changed(folder):
    """(day of the newest close, the addresses of the pages that it has changed), from sitemap.xml."""
    pages = re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", open(f"{folder}/sitemap.xml", encoding="utf-8").read())
    newest = max(d for _, d in pages)
    return newest, [u for u, d in pages if d == newest]


def tell(folder, before, send=urllib.request.urlopen):
    """Sends the addresses to IndexNow when the site has a newer close than `before`."""
    day, pages = changed(folder)
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", before) or day <= before:
        return f"IndexNow: no message, because the site had the close of {before or 'an unknown day'} already"
    body = {"host": HOME.split("/")[2], "key": KEY, "keyLocation": f"{HOME}{KEY}.txt", "urlList": pages[:MOST]}
    ask = urllib.request.Request(ENGINES, json.dumps(body).encode(), {"Content-Type": "application/json; charset=utf-8", "User-Agent": "indexnow-client/1.0"})
    with send(ask, timeout=30) as r:   # 200 and 202 both mean that the addresses have arrived
        return f"IndexNow: {len(body['urlList'])} addresses sent, answer {r.status}"


if __name__ == "__main__":
    print(tell(sys.argv[1], (sys.argv[2:] or [""])[0]))
