"""The page of the daily note, and the feed of it.

pages.py calls build() at the end of each run. It writes into data/site:
  daily/index.html   the newest note, the ways to follow it, the notes of the last weeks and the days that stood out
  feed.xml           the notes of the last 20 closes as RSS 2.0, for news readers, Slack and mail tools
notes.py works out what the notes say. The style of the page is in data/daily.html and data/days.html.
"""
import datetime as dt, os, re, zoneinfo
from email.utils import format_datetime

import days as DAYS
import found as FOUND
import parts as P
from found import HOME

ADDRESS, FEED = "daily", "feed.xml"
ITEMS, EARLIER = 20, 20          # notes in the feed, and notes under the newest one
TITLE = "The Top 100 after each US close"
MISSING = "a large move has no reason yet, "   # todo.py looks for it in the report
esc, long, short = P.esc, P.long, P.short


def weekday(d): return DAYS.WEEK[d.weekday()]


def teaser(N):
    """The newest headline for the top of the main page. The address is complete, because a copy of that page stands on another site."""
    x = N and N.note(len(N.days) - 1)
    if not x:
        return ""
    return (f'<a class="news" id="h-news" href="{HOME}{ADDRESS}/"><small><i style="background:{DAYS.CARDS.glow(x.chg)}"></i>{short(x.day)} close</small>'
            f'<strong>{N.shown(x.head)}</strong></a>')


def feed(N):
    """RSS 2.0. A note keeps its address and its time for good, so a reader never shows it twice."""
    def item(i):
        x, url = N.note(i), f"{HOME}{N.days[i]}/"
        text = "".join(f"<p>{N.linked(p, HOME)}</p>" for p in x.bare) + f'<p><a href="{url}">All 100 companies at this close</a></p>'
        at = dt.datetime.combine(x.day, dt.time(16, 31), zoneinfo.ZoneInfo("America/New_York"))   # when the run of the close begins
        return (at, f"<item><title>{esc(N.plain(x.bare_head), quote=False)}</title><link>{url}</link><guid isPermaLink=\"true\">{url}</guid><pubDate>{format_datetime(at)}</pubDate>"
                    f"<description>{esc(text, quote=False)}</description></item>")
    items = [item(i) for i in range(len(N.days) - 1, max(0, len(N.days) - 1 - ITEMS), -1)]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
            f"<title>{TITLE}</title><link>{HOME}{ADDRESS}/</link><description>What changed among the 100 largest companies in the world, in a few sentences after every US close.</description>"
            f'<language>en-us</language><lastBuildDate>{format_datetime(items[0][0])}</lastBuildDate><ttl>60</ttl>'
            f'<atom:link href="{HOME}{FEED}" rel="self" type="application/rss+xml"/>\n' + "\n".join(x for _, x in items) + "\n</channel></rss>\n")


def address(text, label):
    return f'<p class="addr"><code>{esc(text)}</code><button type="button" data-copy="{esc(text)}" aria-label="Copy {label}">Copy</button></p>'


def follow():
    url = HOME + FEED
    return ('<aside class="follow" aria-labelledby="follow"><h2 id="follow">Follow the daily note</h2><p>A new one comes after every US close, at about 4:50 PM in New York.</p>'
            f'<h3>News reader</h3><p>Add this address to Feedly, NetNewsWire or any other reader.</p>{address(url, "the address of the feed")}'
            f'<h3>Slack</h3><p>Add the <a href="https://slack.com/help/articles/218688467-Add-RSS-feeds-to-Slack" rel="noopener">RSS app</a>, then type this in a channel.</p>{address("/feed subscribe " + url, "the command for Slack")}'
            '<h3>Mail</h3><p><a href="https://feedrabbit.com/" rel="noopener">Feedrabbit</a> and <a href="https://blogtrottr.com/" rel="noopener">Blogtrottr</a> send each note to your inbox once you paste the address of the feed there.</p></aside>')


def entry(N, K, i):
    x, c = N.note(i), N.close(i)
    return (f'<li><span class="lamps">{DAYS.lamp(K, x.day, str(x.day.day))}</span><div><p class="on">{weekday(x.day)[:3]}, {short(x.day)} {DAYS.move(c.chg)}</p>'
            f'<h3><a href="/{x.day}/">{N.shown(x.head)}</a></h3><p>{N.linked(x.text[0])}</p></div></li>')


def page(N, K, tile):
    """(title for search engines, title for shared links, description, body)"""
    last = len(N.days) - 1
    x, c, d = N.note(last), N.close(last), N.days[last]
    head, text = DAYS.told(N, x)
    hero = (f'<div class="hero"><div class="wrap"><div><h1 class="news"><small>{weekday(d)}, {DAYS.said(d)}</small> {head}</h1>{text}'
            f'<dl class="moves four">{DAYS.stats(K, d)}</dl><p class="step"><a href="/{d}/">All 100 at this close</a>{DAYS.share(N, x)}</p></div>{follow()}</div></div>')
    before = "".join(entry(N, K, i) for i in range(last - 1, max(0, last - 1 - EARLIER), -1))
    row = lambda y: (f'<a class="peer" href="/{y.day}/">' + (tile(K.row[y.who[0]]) if y.who else f'<i class="bead" style="background:{DAYS.CARDS.glow(y.chg)}"></i>') +
                     f"<b>{N.shown(y.head)}<small>{long(y.day)}</small></b></a>")
    years = "".join(f'<a class="go" href="/{y}/">Every close of {y}</a>' for y in reversed(K.years))
    left = P.section(1, "Earlier notes", f'<ol class="notes">{before}</ol><p class="all">{years}</p>' if before else "")
    right = (P.section(2, "Days that stood out", "".join(row(y) for y in N.rare()), f" <small>since {long(N.days[0])}</small>") if last > EARLIER else "") + P.section(3, "How a note is made",
        f'<p>A program compares the close with every earlier one since {long(N.days[0])}. It looks at the ranks, the values, the trillion lines, the industries, the lockups and the end of the list. '
        'The rarest change becomes the headline. Large moves also get a reason from the news, with a link to its source.</p><p>All figures come from the closing prices and the <a href="/method/">share counts on this site</a>. The feed has the same notes with fewer amounts: '
        "Yahoo Finance, the source of the prices, allows no one to pass its data on, so the value of a single company stays on the page.</p>")
    title = f"What changed in the Top 100 on {DAYS.said(d)}"
    return title, f"{N.plain(x.head)} ({short(d)})", DAYS.summary(N, x), f'{hero}\n<div class="wrap sheet">\n<div class="col">{left}</div>\n<div class="col">{right}</div></div>'


def build(site, tpl, foot, tile, N, K, looks):
    """Write the page and the feed. Returns (web address of the page, lines for the run report). `K` is what days.py knows, and `looks` holds the texts of data/days.html and data/daily.html."""
    title, shared, desc, body = page(N, K, tile)
    url, here, day = f"{HOME}{ADDRESS}/", os.path.join(site, ADDRESS), N.days[-1]
    os.makedirs(here, exist_ok=True)
    trail = [(FOUND.NAME, HOME), ("Daily note", url)]
    known = FOUND.script({"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "url": url, "name": title, "description": desc, "dateModified": day.isoformat()},
        {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(trail)]}]})
    style = "\n".join(re.search(r"<style>.*?</style>", x, re.S)[0] for x in looks)
    with open(os.path.join(here, "index.html"), "w", encoding="utf-8") as f:
        f.write(P.fill(tpl, TITLE=esc(title), DESC=esc(desc), META=P.meta(shared, desc, url, f"{HOME}{day}/card.png?{day}") + "\n" + known, STYLE=style + "\n", MAIN=body,
                       FOOT=foot + re.search(r"<script>.*?</script>", looks[0], re.S)[0]))
    with open(os.path.join(site, FEED), "w", encoding="utf-8") as f:
        f.write(feed(N))
    return url, [f"daily note: {len(N.days) - 1}, newest {day}: {N.plain(N.note(len(N.days) - 1).bare_head)}"] + [f"{MISSING}{x.day}: {N.plain(x.bare_head)}" for x in N.asks()]
