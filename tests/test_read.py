"""The market read on top of the Insights tab (data/template.html): who counts as the top 10, and what its share is made of."""
import json, os, re, shutil, subprocess

import pytest

PAGE = os.path.join(os.path.dirname(__file__), "..", "data", "template.html")

# 101 companies on two days. In between #1 halves, #11 grows tenfold into the top 10, and a new company comes in at the top.
SETUP = """
const TOP = 100, SESS = [100, 130], SNAP = 200, H0 = 0, state = {day:null}, D = {meta:{snap:"d200"}, rows:[]}, HX = {px:{}}, R = {companies:[]};
const dn = s => +String(s).slice(1), dt = n => new Date(n * 864e5), iso = n => dt(n).toISOString().slice(0, 10), yearOn = () => 1970;
const wsum = (l, f) => l.reduce((a, r) => a + f(r), 0), median = a => a.slice().sort((x, y) => x - y)[a.length >> 1];
const was = {}, LATEST = {rows:[{k:"co", t:"NEW", n:"New", m:5000, pd:"d200"}]};
for (let i = 1; i <= 101; i++){ const t = "C" + i; was[t] = 1200 - 10 * i; LATEST.rows.push({k:"co", t:t, n:t, m:was[t] * (i === 1 ? 0.5 : i === 11 ? 10 : i === 20 ? 2 : 1), pd:"d200"}); }
const worthAt = (r, n) => was[r.t] ? {m:was[r.t], pd:"d" + n} : null, shareAt = (t, n) => t === "C20" && n < 200 ? 0.5 : 1;
"""
ASK = """
const top = heldFrom(130, null, 0, 10), rest = heldFrom(130, null, 10, 100), s0 = sharesAt(130), s1 = sharesAt(null);
console.log(JSON.stringify({who:top.rows.map(r => r.t), chg:top.chg, rest:rest.rows.map(r => [r.t, r.c]), n:rest.rows.length, s0:s0, s1:s1, early:fromDay("y1"), fine:fromDay("d30")}));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run the script of the page")
def test_groups_are_the_companies_that_held_the_ranks_at_the_start():
    text = open(PAGE, encoding="utf-8").read()
    part = text[text.index("/* The market read:"):text.index("// The same for the cards below.")]
    r = subprocess.run(["node", "-e", SETUP + part + ASK], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    x = json.loads(r.stdout)
    old = [1200 - 10 * i for i in range(1, 102)]
    assert x["who"] == [f"C{i}" for i in range(1, 11)]                       # neither the newcomer nor the later winner
    assert x["chg"] == pytest.approx(100 * (-old[0] / 2) / sum(old[:10]))
    rest = dict(x["rest"])
    assert x["n"] == 90 and rest["C11"] == pytest.approx(900)
    assert rest["C20"] == pytest.approx(0)                                   # twice the shares at the same price is no gain
    assert x["s0"]["of100"] == pytest.approx(sum(old[:10]) / sum(old[:100]))
    now = sorted([5000, old[0] / 2, old[10] * 10, old[19] * 2] + [v for i, v in enumerate(old) if i not in (0, 10, 19)], reverse=True)
    assert x["s1"]["of100"] == pytest.approx(sum(now[:10]) / sum(now[:100]))  # the share counts the ten largest of each day
    assert x["s0"]["t10"] == pytest.approx(sum(old[:10])) and x["s1"]["t10"] == pytest.approx(sum(now[:10]))
    assert x["s1"]["t50"] == pytest.approx(sum(now[:50])) and x["s1"]["t100"] == pytest.approx(sum(now[:100]))  # total market value, newcomer included
    assert x["early"] is None and x["fine"] == 170                           # no period from before the ranking starts


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run the script of the page")
def test_over_one_day_a_closed_exchange_adds_no_change():
    """The cards then agree with the calendar and the pages of the days, which count from the US close before."""
    text = open(PAGE, encoding="utf-8").read()
    of = lambda name: re.search(rf"^function {name}\(.*?^}}$|^function {name}\(.*}}$", text, re.M | re.S)[0]
    rows = [{"t": "A", "m": 110, "d1": 10, "dc": 10}, {"t": "B", "m": 50, "d1": None, "dc": 0}, {"t": "C", "m": 90, "d1": -10, "dc": -10}, {"t": "NEW", "m": 70, "d1": None, "dc": None}]
    ask = f"const R = {{companies:{json.dumps(rows)}}}, D = {{rows:[]}}, state = {{day:null}};" + "".join(map(of, ("chgOf", "thenOf", "aggOf", "groupOf")))
    r = subprocess.run(["node", "-e", ask + "const g = groupOf('d1', 0, 100); console.log(JSON.stringify([g.rows.map(x => [x.r.t, x.c]), g.chg, g.miss]))"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    each, chg, miss = json.loads(r.stdout)
    assert each == [["A", 10], ["B", 0], ["C", -10]] and chg == pytest.approx(0) and miss == 1


def test_every_period_button_has_words():
    text = open(PAGE, encoding="utf-8").read()
    words = re.search(r"RD = (\{[^}]*\})", text)[1]
    assert re.findall(r"(\w+):\"", words) == ["d30", "m3", "m6", "y1"]
    assert re.search(r'read:"(\w+)"', text)[1] == "y1"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run the script of the page")
def test_the_headline_compares_the_top_10_with_the_top_50():
    text = open(PAGE, encoding="utf-8").read()
    part = text[text.index("/* The market read:"):text.index("// The same for the cards below.")] + text[text.index("function headline(x){"):text.index("// Facts that can speak for the read")]
    cases = {(3.6, 15.3, "y1"): "The Top 50 is growing faster than the Top 10", (-10.2, -5.5, "m3"): "The Top 10 is losing value faster than the Top 50",
             (-3.4, -2.9, "m6"): "The Top 10 and the Top 50 are losing value at a similar pace", (4.0, -2.0, "m6"): "The Top 10 is growing while the Top 50 is losing value",
             (0.3, 2.0, "d30"): "The Top 50 is growing while the Top 10 stands still", (-3.0, -0.2, "d30"): "The Top 10 is losing value while the Top 50 stands still"}
    ask = "console.log(JSON.stringify(" + json.dumps([dict(v10=a, v50=b, k=k) for a, b, k in cases]) + ".map(headline)));"
    r = subprocess.run(["node", "-e", SETUP + part + ask], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == list(cases.values())


def test_the_groups_keep_their_names():
    text = open(PAGE, encoding="utf-8").read()
    read = text[text.index("/* The market read:"):text.index("/* Why the total changed.")]
    assert not re.search(r"giant|the next 40|the last 50|the 90\b|top 10\b", read)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node to run the script of the page")
def test_the_script_of_the_page_can_be_read(tmp_path):
    text = open(PAGE, encoding="utf-8").read()
    file = tmp_path / "page.js"
    file.write_text(re.sub(r"\{\{[A-Z_0-9]+\}\}|@@[A-Z]+@@", "0", text[text.rindex("<script>") + 8:text.rindex("</script>")]), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(file)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
