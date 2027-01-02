"""What all pages share: the face of the headlines, here and in the pictures of shared links, and the names of the groups."""
import html, os, re

from test_pages import DATA, no_spans   # this import also makes scripts/ known
from test_days import made          # noqa: F401  (a build with a page for every company and every close)
import cards as CARDS

STYLES = {f: open(os.path.join(DATA, f), encoding="utf-8").read() for f in sorted(os.listdir(DATA)) if f.endswith(".html")}


def test_headlines_draw_capitals_as_tall_as_the_h():
    """The browser and the pictures enlarge the same letters by the same amount."""
    main = STYLES["template.html"]
    faces = re.findall(r'@font-face\{font-family:"Anybody Tall";(.*?)\}', main, re.S)
    assert [re.search(r"font-style:(\w+);font-weight:(\d+)", f).groups() for f in faces] == [("italic", "900"), ("normal", "800")]
    assert '--head:"Anybody Tall",var(--display);' in main
    pen = CARDS.Pen(os.path.join(DATA, "fonts"))
    letters = set(pen.wide["Anybody-900-italic"]) | {chr(c) for c in range(32, 127)}
    for f in faces:
        assert f"size-adjust:{round(CARDS.TALL * 100)}%;" in f and "src:url(https://fonts.gstatic.com/s/anybody/" in f
        spans = [x.split("-") for x in re.search(r"unicode-range:([^;]+);", f)[1].replace("U+", "").split(",")]
        large = {chr(c) for a, *b in spans for c in range(int(a, 16), int(b[0] if b else a, 16) + 1)}
        assert {c for c in letters if CARDS.BIG.match(c)} == {c for c in letters if c in large}


def test_every_heading_uses_that_face():
    """Ranks, letters in place of a logo and the year stand alone, so they keep the plain face."""
    plain = [(f, s.strip()) for f, text in STYLES.items() for s in re.findall(r"([^{}]*)\{[^{}]*var\(--display\)[^{}]*\}", text) if ":root" not in s]
    assert plain and [(f, s) for f, s in plain if re.search(r"\bh[1-4]\b", s)] == [("days.html", ".annual h1")]


def test_pictures_keep_their_words():
    pen, head = CARDS.Pen(os.path.join(DATA, "fonts")), "AT&T passed L'Oréal for #7, and the Top 100 lost $1.42 trillion"
    drawn = CARDS.text(60, 300, 50, head, weight=900)
    assert html.unescape(re.sub(r"<[^>]+>", "", drawn)) == head == html.unescape(re.search(r">(.*)</text>", no_spans(drawn))[1])
    large = [html.unescape(x) for x in re.findall(r'<tspan font-size="58.0">(.*?)</tspan>', drawn)]
    assert large == ["AT&T", "L", "O", "#7", "T", "100", "$1", "42"]
    assert "<tspan" not in CARDS.text(60, 300, 50, "2026", weight=900, flat=True) + CARDS.text(60, 300, 50, head, weight=500)
    assert pen.width("T1", 50) == pen.width("T1", 50, flat=True) * CARDS.TALL and pen.width("the", 50) == pen.width("the", 50, flat=True)
    assert pen.width("T1", 50, "Archivo-500") == pen.width("T1", 50, "Archivo-500", flat=True)


def test_the_groups_have_one_name_each(made):   # noqa: F811
    """Top 10, Top 50 and Top 100, on every page that a run makes and in the text of the main page."""
    other = re.compile(r"\b(top|first) (ten|fifty|hundred|10|50|100)\b|\b(Top|First) (ten|fifty|hundred|Ten|Fifty|Hundred)\b")
    words = lambda text: html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S)))
    pages = [str(p) for p in made[0].rglob("*.html")]
    assert len(pages) > 400
    found = {p: m[0] for p in pages if (m := other.search(words(open(p, encoding="utf-8").read())))}
    assert not found, dict(list(found.items())[:5])
    main = STYLES["template.html"]
    script = re.sub(r"(?m)(^|\s)//.*$|/\*.*?\*/", " ", main[main.rindex("<script>"):], flags=re.S)
    assert not other.search(words(main)) and not other.search(script)
