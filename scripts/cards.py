"""The picture that a shared link shows: 1200 x 630, one for each company.

svg() writes the picture as SVG text, and draw() turns many of them into PNG files with resvg_py, which the
workflow installs from scripts/cards.txt. A company whose picture is missing gets og.png on its page.
data/fonts holds the two fonts of the site as TTF files, and the width of each letter in widths.json.
"""
import base64, html, json, math, os, re, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

W, H, EDGE = 1200, 630, 64
TALL = 1.16   # In Anybody the h stands this much taller than a capital or a figure. A headline draws both as tall as the h, like --head in template.html.
BIG = re.compile("[A-Z\u00c0-\u00de0-9#$%&+\u2212]+")
INK, MUTED, UP, DOWN, MARK = "#ffffff", "#97a9bd", "#4ad295", "#ff8d76", "#ffd91a"
HUES = "#5b8df5", "#d28a12", "#9b7bef", "#8a9085"   # --u1 to --u4 of template.html, on black
esc = html.escape


def fix(v, n=0):
    """A number with n decimals. A half goes up, as in browsers, so that 34.25 is 34.3 here and on the main page."""
    s = f"{Decimal(abs(v)).quantize(Decimal(1).scaleb(-n), ROUND_HALF_UP):,f}"
    return ("\u2212" if v < 0 and s.strip("0.") else "") + s


class Pen:
    """Fonts and letter widths."""

    def __init__(self, folder):
        self.files = [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.endswith(".ttf")]
        self.wide = json.load(open(os.path.join(folder, "widths.json"), encoding="utf-8"))

    def width(self, text, size, font="Anybody-900-italic", flat=False):
        w, more = self.wide[font], 1 if flat or not font.startswith("Anybody") else TALL
        return size * sum(w.get(c, 0.7) * (more if BIG.match(c) else 1) for c in text)

    def fit(self, text, room, big, small, font="Anybody-900-italic"):
        """([lines], size): the largest size at which the text fits on one line, or else on two."""
        size = min(big, big * room / max(1, self.width(text, big, font)))
        words = text.split()
        if size >= small or len(words) < 2:
            return [text], size
        two = min(([" ".join(words[:i]), " ".join(words[i:])] for i in range(1, len(words))),
                  key=lambda x: max(self.width(l, big, font) for l in x))
        return two, min(small, small * room / max(self.width(l, small, font) for l in two))


def text(x, y, size, s, fill=INK, weight=500, end=False, flat=False):
    """A line of text. Weight 900 is the face of the headlines. `flat` leaves its figures at their own height, for a number without words."""
    head = weight == 900
    parts = re.split(f"({BIG.pattern})", s) if head and not flat else [s]
    s = "".join(f'<tspan font-size="{size * TALL:.1f}">{esc(x)}</tspan>' if i % 2 else esc(x) for i, x in enumerate(parts))
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{"Anybody" if head else "Archivo"}" font-weight="{weight}"'
            f'{" font-style=" + chr(34) + "italic" + chr(34) if head else ""} font-size="{size:.1f}" fill="{fill}"'
            f'{" text-anchor=" + chr(34) + "end" + chr(34) if end else ""}>{s}</text>')


@lru_cache(None)
def dots():
    """The lit wall behind the top right corner. Dots of a plain color draw three times faster than a pattern under a mask."""
    out = []
    for x in range(7, W, 15):
        for y in range(7, 420, 15):
            a = 0.6 * (1 - math.hypot((x - 1030) / 640, y / 400))
            if a > 0.05:
                out.append(f'<circle cx="{x}.5" cy="{y}.5" r="2.2" fill="#{0:02x}{round(214 * a):02x}{round(138 * a):02x}"/>')
    return "".join(out)


def line(days):
    """The value at each close as a path across the lower part of the picture, and the place of its last point."""
    lo, hi = min(v for _, v in days), max(v for _, v in days)
    first, span = days[0][0], max(1, (days[-1][0] - days[0][0]).days)
    top, low, right = 432, 556, W - EDGE - 6
    at = [(right * (d - first).days / span, low - (low - top) * (v - lo) / ((hi - lo) or 1)) for d, v in days]
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in at), at[-1]


def svg(pen, name, sub, place, value, when, moves, days, since, logo, brand):
    """`moves` is [(change of the share price in percent, words)] and `days` is [(day, value)], with the words under the line in `since`.
    `logo` is SVG text or a data address. `brand` is the mark of the site as SVG."""
    x, out = EDGE, []
    if place:   # the number plate
        wide = pen.width(place, 74, flat=True)
        w = max(96, wide + 44)
        out.append(f'<path d="M{x + 18} {EDGE}H{x + w + 18:.0f}L{x + w:.0f} {EDGE + 96}H{x}Z" fill="{MARK}"/>')
        out.append(text(x + 9 + (w - wide) / 2 - 4, EDGE + 75, 74, place, "#04140c", 900, flat=True))
        x += w + 44
    if logo:
        src = "data:image/svg+xml;base64," + base64.b64encode(logo.encode()).decode() if logo.startswith("<") else logo
        out.append(f'<rect x="{x:.0f}" y="{EDGE}" width="96" height="96" rx="14" fill="#fff"/>'
                   f'<image x="{x + 12:.0f}" y="{EDGE + 12}" width="72" height="72" href="{esc(src)}"/>')
        x += 96 + 28
    lines, size = pen.fit(name, W - 250 - x, 62, 38)
    y = EDGE + (54 if len(lines) == 1 else 34)
    for l in lines:
        out.append(text(x - 2, y, size, l, INK, 900)); y += size * 1.04
    out.append(text(x, EDGE + 95 if len(lines) == 1 else y - size * 1.04 + 38, 27, sub, MUTED))
    out.append(text(EDGE - 5, 312, min(118, 118 * (W - 2 * EDGE) / pen.width(value, 118)), value, INK, 900))
    row = [(when, MUTED, 500, 1.3)] + ([("Share price", MUTED, 500, 0.35)] if moves else [])   # words, color, weight, gap after them
    for v, words in moves:
        row += [(("+" if v > 0 else "\u2212" if v < 0 else "") + fix(abs(v), 1) + "%", UP if v > 0 else DOWN if v < 0 else MUTED, 700, 0.3), (words, MUTED, 500, 0.8)]
    long = sum(pen.width(s, 1, f"Archivo-{weight}") + gap for s, _, weight, gap in row) - row[-1][3]
    x, size = EDGE, min(29, (W - 2 * EDGE) / long)
    for s, fill, weight, gap in row:
        out.append(text(x, 374, size, s, fill, weight)); x += pen.width(s, size, f"Archivo-{weight}") + gap * size
    if len(days) > 2:
        d, (px, py) = line(days)
        out.append(text(EDGE, 602, 21, since, MUTED))
        out.append(f'<path d="{d}" fill="none" stroke="#fff" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>'
                   f'<circle cx="{px:.1f}" cy="{py:.1f}" r="11" fill="{MARK}" stroke="#000" stroke-width="4"/>')
    mark = re.sub(r"^<svg[^>]*>|</svg>$", "", brand)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<rect width="{W}" height="{H}" fill="#000"/>' + dots() +
            f'<g transform="translate({W - EDGE - 178} {EDGE + 4}) scale(.8) translate(-3.2 0)">{mark}</g>' + "".join(out) + "</svg>")


def glow(v):
    """The color of a lamp for a change of the total in percent, and a dark one for None."""
    if v is None:
        return "#10241b"
    a, b, p = "#0a1c14", "#38dd92" if v >= 0 else "#ff6f55", 0.22 + 0.78 * min(1, abs(v) / 2)
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - p) + int(b[i:i + 2], 16) * p):02x}" for i in (1, 3, 5))


def wrap(pen, s, size, room, font="Anybody-900-italic"):
    """Lines of about the same length, as few as fit into `room`. No line is wider, except for a single long word."""
    words, best = s.split(), None
    for n in range(1, len(words) + 1):
        lo, hi = max(pen.width(w, size, font) for w in words), room
        def fill(wide):
            lines = [words[0]]
            for w in words[1:]:
                if pen.width(lines[-1] + " " + w, size, font) <= wide:
                    lines[-1] += " " + w
                else:
                    lines.append(w)
            return lines
        if len(fill(room)) <= n or n == len(words):
            while hi - lo > size / 8:   # the narrowest column that still needs n lines
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if len(fill(mid)) <= n else (mid, hi)
            return fill(hi)


def annual(pen, year, value, under, cells, brand):
    """The picture of a year. `cells` is [(week, weekday, change of the total in percent)], with None for a day without a close."""
    step, top, out = (W - 2 * EDGE) / (cells[-1][0] + 1), 452, []
    for week, row, v in cells:
        out.append(f'<circle cx="{EDGE + step * (week + 0.5):.1f}" cy="{top + step * (row + 0.5):.1f}" r="{step * 0.41:.1f}" fill="{glow(v)}"/>')
    size = min(84, 84 * (W - 2 * EDGE) / pen.width(value, 84))
    out += [text(EDGE, EDGE + 26, 32, "The Top 100 in", MUTED), text(EDGE - 6, EDGE + 154, 156, str(year), INK, 900, flat=True),
            text(EDGE - 3, 336, size, value, INK, 900), text(EDGE, 392, 30, under, MUTED)]
    mark = re.sub(r"^<svg[^>]*>|</svg>$", "", brand)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#000"/>' + dots() +
            f'<g transform="translate({W - EDGE - 178} {EDGE + 4}) scale(.8) translate(-3.2 0)">{mark}</g>' + "".join(out) + "</svg>")


def news(pen, when, head, logos, total, chg, lamps, brand):
    """The picture of one close: the headline of its note, the logos of up to four companies in it, the total, and a lamp for each of
    the last closes. A company without a logo has its first letter in `logos`. `chg` and `lamps` are changes of the total in percent,
    and the last lamp is the one of this day."""
    out, x, room = [text(EDGE, EDGE + 30, 32, when, MUTED)], EDGE, W - 2 * EDGE
    for logo in logos[:4]:
        src = "data:image/svg+xml;base64," + base64.b64encode(logo.encode()).decode() if logo.startswith("<") else logo
        out.append(f'<rect x="{x}" y="{EDGE + 62}" width="88" height="88" rx="13" fill="#fff"/>' + (f'<image x="{x + 11}" y="{EDGE + 73}" width="66" height="66" href="{esc(src)}"/>' if len(logo) > 1 else
                   text(x + 42 - pen.width(logo, 54, flat=True) / 2, EDGE + 125, 54, logo, "#06170e", 900, flat=True)))
        x += 104
    top, low = (238, 430) if logos else (150, 430)
    size = next(z for z in range(96, 30, -2) if len(wrap(pen, head, z, room)) * z * 1.06 <= low - top)
    lines = wrap(pen, head, size, room)
    y = top + (low - top - len(lines) * size * 1.06) / 2 + size * 0.8
    for i, l in enumerate(lines):
        out.append(text(EDGE - 4, y + i * size * 1.06, size, l, INK, 900))
    x = EDGE
    for s, fill, weight in (("All 100 together", MUTED, 500), (total, INK, 700), (("+" if chg > 0 else "\u2212" if chg < 0 else "") + fix(abs(chg), 2) + "%", UP if chg > 0 else DOWN if chg < 0 else MUTED, 700), ("on the day", MUTED, 500)):
        out.append(text(x, 490, 30, s, fill, weight)); x += pen.width(s, 30, f"Archivo-{weight}") + 16
    out.append(text(W - EDGE, 490, 24, f"The last {len(lamps)} closes", MUTED, end=True))
    step = room / len(lamps)
    for i, v in enumerate(lamps):
        cx, r = EDGE + step * (i + 0.5), min(15, step * 0.4)
        out.append(f'<circle cx="{cx:.1f}" cy="548" r="{r:.1f}" fill="{glow(v)}"/>' + (f'<circle cx="{cx:.1f}" cy="548" r="{r + 5.5:.1f}" fill="none" stroke="{MARK}" stroke-width="4"/>' if i == len(lamps) - 1 else ""))
    mark = re.sub(r"^<svg[^>]*>|</svg>$", "", brand)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#000"/>' + dots() +
            f'<g transform="translate({W - EDGE - 178} {EDGE + 4}) scale(.8) translate(-3.2 0)">{mark}</g>' + "".join(out) + "</svg>")


def gates(pen, day, value, under, bars, months, top, brand):
    """The picture of the unlock calendar: the next day, its value, and twelve months with a bar on each day on which a lockup ends.
    `bars` is [(place in the year from 0 to 1, height from 0 to 1, number of the color)], `months` [(place, name)], and `top` holds
    the value and the name of the tallest bar."""
    foot, tall, X, out = H - 74, 170, lambda p: EDGE + p * (W - 2 * EDGE), []
    for p, name in months:
        out.append(f'<rect x="{X(p):.1f}" y="{foot - tall}" width="1.5" height="{tall}" fill="#17382a"/>' + text(X(p) + 1, foot + 30, 21, name, MUTED))
    out.append(f'<rect x="{EDGE}" y="{foot}" width="{W - 2 * EDGE}" height="2" fill="{MUTED}"/>')
    for p, v, c in bars:
        h = max(5, tall * v)
        out.append(f'<rect x="{X(p) - 6:.1f}" y="{foot - h:.1f}" width="12" height="{h:.1f}" rx="3" fill="{HUES[c]}" stroke="#000" stroke-width="1.5"/>')
    if top:   # its words stand beside it, where no other tall bar is in the way
        at, wide = X(max(bars, key=lambda b: b[1])[0]), max(pen.width(top[0], 27, "Archivo-700"), pen.width(top[1], 22, "Archivo-500"))
        for a in (at + 16, at - 16 - wide):
            if EDGE <= a and a + wide <= W - EDGE and not any(v > 0.55 and a - 10 < X(p) < a + wide + 10 for p, v, _ in bars):
                out += [f'<rect x="{a - 4:.1f}" y="{foot - tall}" width="{wide + 8:.1f}" height="62" fill="#000"/>', text(a, foot - tall + 24, 27, top[0], INK, 700), text(a, foot - tall + 53, 22, top[1], MUTED)]
                break
    size = min(80, 80 * (W - 2 * EDGE) / pen.width(value, 80), 80 * (W - 2 * EDGE) / pen.width(day, 80))
    out += [text(EDGE, EDGE + 22, 32, "The next shares unlock on", MUTED), text(EDGE - 6, EDGE + 136, 124, day, INK, 900),
            text(EDGE - 3, 292, size, value, INK, 900), text(EDGE, 341, 30, under, MUTED)]
    mark = re.sub(r"^<svg[^>]*>|</svg>$", "", brand)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#000"/>' + dots() +
            f'<g transform="translate({W - EDGE - 178} {EDGE + 4}) scale(.8) translate(-3.2 0)">{mark}</g>' + "".join(out) + "</svg>")


def week(pen, head, under, days, note, brand):
    """The picture of the earnings calendar: one week with the logos of the companies that report on each of its five days.
    `days` is [(words, [(logo, True for an announced day), ...])]. A company without a logo has its first letter there."""
    top, room, wide, out = 282, 288, (W - 2 * EDGE) / 5, []
    across = next(n for n in (2, 3, 4) if n == 4 or max(len(l) for _, l in days) <= n * n)   # logos side by side
    gap = 24 / across
    size, inner = (wide - 24 - gap * (across - 1)) / across, 0.76
    out.append(f'<rect x="{EDGE}" y="{top}" width="{W - 2 * EDGE}" height="{room}" rx="14" fill="#00301f" stroke="#0b6b48" stroke-width="2"/>')
    for i, (words, logos) in enumerate(days):
        x0 = EDGE + i * wide
        if i:
            out.append(f'<rect x="{x0:.1f}" y="{top}" width="1.5" height="{room}" fill="#0b5038"/>')
        out.append(text(x0 + 14, top + 39, 25, words, INK if logos else "#7f9c8d", 700 if logos else 500))
        for k, (logo, sure) in enumerate(logos[:across * across]):
            x, y = x0 + 12 + k % across * (size + gap), top + 60 + k // across * (size + gap)
            left = len(logos) - across * across
            if left > 0 and k == across * across - 1:
                more = f"+{left + 1}"
                out.append(text(x + (size - pen.width(more, size * 0.5, "Archivo-700")) / 2, y + size * 0.68, size * 0.5, more, INK, 700))
                break
            small = 1 if sure else 0.78     # a dashed frame marks a day that the company has not announced
            if not sure:
                out.append(f'<rect x="{x + 1.5:.1f}" y="{y + 1.5:.1f}" width="{size - 3:.1f}" height="{size - 3:.1f}" rx="{size * 0.15:.1f}" fill="none" stroke="#8fb3a1" stroke-width="2.5" stroke-dasharray="7 5"/>')
            s, at = size * small, size * (1 - small) / 2
            out.append(f'<rect x="{x + at:.1f}" y="{y + at:.1f}" width="{s:.1f}" height="{s:.1f}" rx="{s * 0.15:.1f}" fill="#fff"/>')
            if len(logo) > 1:
                src = "data:image/svg+xml;base64," + base64.b64encode(logo.encode()).decode() if logo.startswith("<") else logo
                out.append(f'<image x="{x + size / 2 - s * inner / 2:.1f}" y="{y + size / 2 - s * inner / 2:.1f}" width="{s * inner:.1f}" height="{s * inner:.1f}" href="{esc(src)}"/>')
            else:
                out.append(text(x + size / 2 - pen.width(logo, s * 0.62, flat=True) / 2 - s * 0.03, y + size / 2 + s * 0.23, s * 0.62, logo, "#06170e", 900, flat=True))
    big = min(104, 104 * (W - 2 * EDGE) / pen.width(head, 104))
    out += [text(EDGE, EDGE + 22, 32, "Earnings calendar", MUTED), text(EDGE - 5, EDGE + 128, big, head, INK, 900), text(EDGE, EDGE + 180, 30, under, MUTED)]
    if note:
        out.append(text(EDGE, H - 25, 22, note, MUTED))
    mark = re.sub(r"^<svg[^>]*>|</svg>$", "", brand)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#000"/>' + dots() +
            f'<g transform="translate({W - EDGE - 178} {EDGE + 4}) scale(.8) translate(-3.2 0)">{mark}</g>' + "".join(out) + "</svg>")


def equation(pen, name, rows, brand):
    """The picture of the page with the calculations: how the market cap of one company is made, written out as on paper.
    `rows` is [(sign, number, words)], and the last one is the market cap."""
    lines, size = pen.fit(name, W - 2 * EDGE - 220, 62, 44)
    out, edge, step = [text(EDGE, EDGE + 26, 32, "How each number is made", MUTED)], 742, 78 if len(rows) > 3 else 96
    out += [text(EDGE - 3, EDGE + 92 + i * size, size, l, INK, 900) for i, l in enumerate(lines)]
    (sign, total, words), top, last = rows[-1], H - 222 - step * (len(rows) - 2), min(104, 104 * (edge - EDGE - 70) / pen.width(rows[-1][1], 104))
    for i, (op, n, what) in enumerate(rows[:-1]):
        y, big = top + i * step, min(64, 64 * (edge - EDGE - 60) / pen.width(n, 64, "Archivo-700"))
        out += [text(EDGE, y, 56, op, MARK, 700)] * bool(op) + [text(edge, y, big, n, INK, 700, end=True), text(edge + 28, y, 30, what, MUTED)]
    out += [f'<rect x="{EDGE}" y="{H - 192}" width="{W - 2 * EDGE}" height="5" fill="#fff"/>', text(EDGE, H - 84, 64, sign, MARK, 700),
            text(edge, H - 84, last, total, INK, 900, end=True), text(edge + 28, H - 84, 30, words, MUTED)]
    mark = re.sub(r"^<svg[^>]*>|</svg>$", "", brand)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#000"/>' + dots() +
            f'<g transform="translate({W - EDGE - 178} {EDGE + 4}) scale(.8) translate(-3.2 0)">{mark}</g>' + "".join(out) + "</svg>")


def png(job):
    """Write one file. Returns what went wrong, or None."""
    path, picture, fonts = job
    try:
        import resvg_py
        data = bytes(resvg_py.svg_to_bytes(svg_string=picture, font_files=fonts, skip_system_fonts=True))
        open(path, "wb").write(data)   # only now, because an empty file would count as a picture
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def draw(pen, jobs, wait=240):
    """Draw [(path, SVG text)] in a program of its own, so that a crash or a hang there cannot stop the refresh.
    Returns the first reason why pictures are missing, or an empty string."""
    try:
        done = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps([(p, s, pen.files) for p, s in jobs]),
                              capture_output=True, text=True, encoding="utf-8", timeout=wait)
        return done.stdout.strip() or (f"stopped with code {done.returncode}" if done.returncode else "")
    except (OSError, subprocess.SubprocessError) as e:
        return f"{type(e).__name__}"


if __name__ == "__main__":
    with ProcessPoolExecutor() as pool:   # one picture takes 0.1 seconds, and each core draws its own
        print(next((x for x in pool.map(png, json.load(sys.stdin), chunksize=4) if x), ""))
