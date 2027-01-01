"""The calendar feed: the dated share events of every followed company, for a phone or desktop calendar.

Every run writes data/site/unlocks.ics from the events in data/shares.json. A calendar app subscribes to
https://top100marketcap.com/unlocks.ics and reads it again by itself, so a new event or a moved day
reaches it without any action. The feed holds dates, share counts and source links. It holds no
market price, because the licence of the price source does not cover a download.

An event goes into the feed when its number of shares and its day are known (see shares.day_known).
"""
import datetime as dt, hashlib, re

import shares as SHARES

HOME = "https://top100marketcap.com/"
WHAT = {"unlock": "{} shares unlock", "issue": "{} new shares", "buyback": "{} shares bought back"}


def count(n):
    """A share count in millions as words, with three digits: 303 million, 1.52 billion."""
    v, word = (n / 1000, "billion") if n >= 999.5 else (n, "million")
    return f"{float(f'{v:.3g}'):g} {word}"


def text(s):
    return re.sub(r"([\\;,])", r"\\\1", s).replace("\n", "\\n")


def fold(line):
    """Lines of at most 75 bytes. A longer one goes on in the next line after a space."""
    out, size = "", 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 75:
            out, size = out + "\r\n ", 1
        out, size = out + ch, size + n
    return out


def events(C, names):
    """[(ticker, name, event), ...] in date order."""
    out = [(t, names[t], e) for t, c in C.items() if t in names for e in c.get("ev", []) if e.get("n") and SHARES.day_known(e)]
    return sorted(out, key=lambda x: (x[2]["d"], x[0], x[2]["x"]))


def feed(C, names, day):
    """The calendar file. `day` is the date of the snapshot it was built with."""
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//top100marketcap.com//Unlocks//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           "X-WR-CALNAME:Top 100 unlocks", "X-WR-CALDESC:" + text("Lockup releases and share issues of the largest public companies, from top100marketcap.com"),
           "REFRESH-INTERVAL;VALUE=DURATION:P1D", "X-PUBLISHED-TTL:P1D"]
    for t, name, e in events(C, names):
        d, w = dt.date.fromisoformat(e["d"]), e.get("w")
        note = [e["x"]]
        if e.get("e"):
            note.append("This day is an estimate and can move.")
        if e["k"] == "unlock":
            note.append("An unlock is the most that can be sold from this day.")
        page = f"{HOME}unlocks/#on-{d}"   # the row of this day on the page of the calendar (agenda.py)
        note += ["Size and value: " + page, "Source: " + e["u"]]
        # The same event keeps its id when its day moves, so the calendar moves it too.
        uid = re.sub(r"[^a-z0-9]+", "-", f"{t}-{e['k']}".lower()) + "-" + hashlib.sha1(e["x"].encode()).hexdigest()[:10]
        out += ["BEGIN:VEVENT", f"UID:{uid}@top100marketcap.com", f"DTSTAMP:{day:%Y%m%d}T000000Z", f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                f"DTEND;VALUE=DATE:{d + dt.timedelta(days=1):%Y%m%d}",
                "SUMMARY:" + text(f"{name}: {WHAT[e['k']].format(count(e['n']))}" + (f" ({w[0].lower() + w[1:]})" if w else "")),
                "DESCRIPTION:" + text("\n".join(note)), "URL:" + page,
                "STATUS:" + ("TENTATIVE" if e.get("e") else "CONFIRMED"), "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "\r\n".join(map(fold, out + ["END:VCALENDAR"])) + "\r\n"
