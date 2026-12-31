"""The words, numbers and pieces that all pages beside the main page are made of (pages.py and days.py)."""
import datetime as dt, html, json, math, re

import cards as CARDS

MINUS, DASH = "\u2212", "&ndash;"
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
esc, fix = html.escape, CARDS.fix


# Words and numbers, written as on the main page.
def day(s): return dt.date.fromisoformat(s)
def short(d): return f"{MON[d.month - 1]} {d.day}"
def long(d): return f"{short(d)}, {d.year}"
def sign(v): return "+" if v > 0 else MINUS if v < 0 else ""
def color(v, edge=0.004): return "up" if v > edge else "down" if v < -edge else ""
def pct(v): return f"{sign(v)}{fix(abs(v), 2)}%"
def number(v): return fix(v, 0 if v >= 1000 else 2)
def price(v): return "$" + number(v)
def join(a): return a[0] if len(a) < 2 else ", ".join(a[:-1]) + " and " + a[-1]
def link(u, words): return f'<a href="{esc(u)}" rel="noopener">{words}</a>'


def cap(v, big=" T", mid=" B", low=" M"):
    a = abs(v)
    return (MINUS if v < 0 else "") + "$" + (fix(a / 1e12, 3) + big if a >= 1e12 else fix(a / 1e9, 2) + mid if a >= 1e9 else fix(a / 1e6, 2) + low)


def words(v): return cap(v, " trillion", " billion", " million")


def each(v): return cap(v) if v >= 1e6 else f"${fix(v / 1e3)},000"


def tick(v):
    a, u = (v / 1e12, "T") if v >= 1e12 else (v / 1e9, "B")
    return "$" + f"{a:.2f}".rstrip("0").rstrip(".") + u if v else "$0"


def mil(v):
    """A count of shares in millions."""
    return (fix(v / 1e6, 3) + " T" if v >= 1e6 else fix(v / 1e3, 1 if v >= 1e5 else 2 if v >= 1e4 else 3) + " B" if v >= 1e3
            else fix(v, 0 if v >= 100 else 1) + " M" if v >= 1 else fix(v * 1e3) + " K" if v >= 0.01 else fix(v * 1e6))


def part(v, signed=False):
    a = abs(v)
    return (sign(v) if signed else "") + fix(a, 0 if a >= 100 else 1 if a >= 10 else 2) + "%"


def growth(v):
    a = abs(v)
    return f'<span class="{color(v, 0.04)}">{sign(v)}{fix(a, 0 if a >= 100 else 1)}%</span>'


def called(r):
    """Alphabet for Alphabet (Google), in a sentence."""
    return esc(re.sub(r"\s*\(.*?\)", "", r["n"]))


def nth(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# Pieces of a page.
def fact(label, value, note=""):
    return f'<div class="f"><dt>{label}{f"<small>{note}</small>" if note else ""}</dt><dd>{value}</dd></div>' if value else ""


def section(order, title, body, side="", at=""):
    return f'<section{f" id={chr(34)}{at}{chr(34)}" if at else ""} style="--o:{order}"><h2>{title}{side}</h2>{body}</section>' if body else ""


def table(head, rows):
    return ('<div class="roll"><table><thead><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


def steps(lo, hi, n=4):
    """Round numbers that cover lo to hi."""
    raw = (hi - lo) / n or 1
    p = 10 ** math.floor(math.log10(raw))
    st = (1 if raw / p < 1.5 else 2 if raw / p < 3.5 else 5 if raw / p < 7.5 else 10) * p
    a, b = math.floor(lo / st + 1e-9), math.ceil(hi / st - 1e-9)
    return [i * st for i in range(a, b + 1)]


def lines(ys):
    return "".join(f'<i class="gl" style="top:{100 * (ys[-1] - y) / (ys[-1] - ys[0]):.2f}%"><span>{tick(y)}</span></i>' for y in ys)


def months(first, last):
    """[(day, words, class)] under a chart: the first days of months on a long one, the first and the last day on a short one.
    A label that has no room on a phone gets the class hn, and one that has no room on a computer is left out."""
    span = (last - first).days
    if span < 100:
        return [(first, short(first), "a"), (last, short(last), "z")]
    out, y, m = [(first, f"{MON[first.month - 1]} {first.year}", "a")], first.year, first.month
    while True:
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
        d = dt.date(y, m, 1)
        if d > last:
            break
        if (m - 1) % (1 if span < 150 else 2 if span < 330 else 3) == 0:
            out.append((d, MON[m - 1] + (f" {y}" if m == 1 or len(out) == 1 else ""), "z" if (d - first).days / span > 0.97 else ""))
    def room(width):
        kept = {}   # labels with a year go first, and the start of the line goes last
        for d, w, c in sorted(out, key=lambda o: (o[0] == first, " " not in o[1], o[0])):
            x, wide = width * (d - first).days / span, 6.4 * len(w)
            left = x if c == "a" else x - wide if c == "z" else x - wide / 2
            if all(left + wide + 8 < a or left > b + 8 for a, b in kept.values()):
                kept[d] = (left, left + wide)
        return kept
    wide, narrow = room(590), room(270)
    return [(d, w, c + ("" if d in narrow else " hn")) for d, w, c in out if d in wide]


def side(x): return "a" if x < 14 else "z" if x > 86 else ""


def readout(at, days):
    """The words beside the heading of a line chart. They follow the pointer (company.html)."""
    now = f"{long(days[-1][0])}: {cap(days[-1][1])}"
    return f' <small id="ro-{at}" data-d="{now}">{now}</small>'


def line_chart(at, days, what):
    """[(day, value)] as a line, with its highest point marked. `at` is the id of the chart, and `what` says what the line shows."""
    first, last, vals = days[0][0], days[-1][0], [v for _, v in days]
    span, ys = (last - first).days, steps(min(vals), max(vals))
    X = lambda d: 100 * (d - first).days / span
    Y = lambda v: 100 * (ys[-1] - v) / (ys[-1] - ys[0])
    top = max(days, key=lambda x: x[1])
    path = "M" + "L".join(f"{X(d) * 10:.1f} {Y(v):.2f}" for d, v in days)
    peak = "" if top[0] == last else (f'<b class="dot hi" style="left:{X(top[0]):.2f}%;top:{Y(top[1]):.2f}%"></b>'
                                      f'<span class="tag {side(X(top[0]))}" style="left:{X(top[0]):.2f}%;top:{Y(top[1]):.2f}%">{cap(top[1])}</span>')
    data = json.dumps({"start": first.isoformat(), "v": [[(d - first).days, round(v / 1e6)] for d, v in days]}, separators=(",", ":"))
    return (f'<div class="plot line{" room" if Y(top[1]) < 9 and peak else ""}" id="{at}"><div class="pl">{lines(ys)}<svg viewBox="0 0 1000 100" preserveAspectRatio="none" role="img" '
            f'aria-label="{what} from {long(first)} to {long(last)}, between {cap(min(vals))} and {cap(max(vals))}"><path d="{path}"/></svg>'
            f'<i class="at" hidden></i>{peak}<b class="dot" style="left:100%;top:{Y(days[-1][1]):.2f}%"></b>'
            + "".join(f'<span class="xl {c}" style="left:{X(d):.2f}%">{w}</span>' for d, w, c in months(first, last)) +
            f'</div><script type="application/json">{data}</script></div>')


def meta(title, desc, url, picture):
    tags = [("og:title", title), ("og:description", desc), ("og:type", "website"), ("og:url", url), ("og:image", picture), ("og:image:width", "1200"), ("og:image:height", "630")]
    return f'<link rel="canonical" href="{url}">\n' + "\n".join(f'<meta property="{k}" content="{esc(v)}">' for k, v in tags) + '\n<meta name="twitter:card" content="summary_large_image">'


def fill(tpl, **parts):
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda m: parts[m[1]], tpl)
