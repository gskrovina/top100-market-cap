"""New reports of US companies, read by the close run from the data that the SEC publishes.

People enter reports in data/results.json (see results.py). For the companies in data/sec.json the close
run finds the next annual or quarterly report by itself, takes the same rows out of the SEC's data files
and stores them in data/filings.json: {"MU": {"p": [...], "first": [...], "u": [...]}, ...}. Of the two
files the one with the later last day counts. On the same day results.json wins, so a person corrects a
wrong reading by entering the report there.

data/sec.json, edited by people:
  "MU": {"cik": [723125], "rev": ["RevenueFromContract..."], "op": ["OperatingIncomeLoss"], "ni": ["NetIncomeLoss"]}
  cik   the company's numbers at the SEC. The first one files the reports, an older one holds past years
  rev   the SEC's names for the line with the sales. A later name fills the periods that the names before
        it have no value for, so all names of a list have to stand for the same line of the report
  op    the same for the operating income, left out for a company that has none on the page
  ni    the same for the net income. "A - B" is one line minus another

A report goes in only when it passes every check in `doubt`. Otherwise the older rows stay, and the
report of the run names the company, so that a person enters that one. The number of shares on the last
day of a report goes to shares.py, which has a check of its own. Every count that the report prints goes to
counts.py with its link.

To see what the SEC has for a company: python scripts/filings.py data MU. It writes nothing.
"""
import datetime as dt, gzip, json, os, random, sys, time, urllib.error, urllib.request

import results as R

HOST = "https://data.sec.gov/"
AGENT = "company-figures-reader/1.0"
YEARLY = ("10-K", "20-F", "40-F")
FORMS = YEARLY + ("10-Q", "6-K")
LAG = 10                # days. No report comes sooner than this after its last day
SOON = 84 + LAG         # days. The shortest quarter has 12 weeks
OVERDUE = 92 + 63       # days. By then the next report is out, also when it covers a full year
PATIENCE = 4            # days that the SEC's data file can take to show a new filing
PAUSE = 0.3             # seconds between two requests. The SEC allows ten requests in one second
LONGEST = 150           # seconds for all requests of one run
SAME = 0.005            # two printings this close show the same figure
SHIFT = 0.02            # a restatement of last year's months above this part of the 12-month figure needs a person
LEAST, MOST = 0.7, 1.6  # sales of 12 months against the sum before. No report since 2023 has moved them further
TURN = 0.35             # a margin that moves by more than this in one quarter needs a person
LONG = 125              # days. The longest quarter has 17 weeks
WORDS = {"rev": "sales", "op": "operating income", "ni": "net income"}
EACH = ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted")
COUNT = ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted")


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def save(X, path):
    with open(path, "w") as f:
        f.write("{\n" + ",\n".join(json.dumps(t) + ": " + json.dumps(X[t], separators=(",", ":")) for t in sorted(X)) + "\n}\n" if X else "{}\n")


def last(b):
    return max(p[1] for p in b["p"])


def merge(B, X):
    """The reports of both files. What a person wrote about a company stays."""
    out = dict(B)
    for t, x in X.items():
        if t in B and last(x) > last(B[t]):
            out[t] = {k: v for k, v in B[t].items() if k not in ("p", "first", "u", "part")} | x
    return out


# From the SEC's data to rows

def near(f, a, b):
    """The figure covers the days from a to b, give or take the odd ends of 52-week years."""
    return abs((R.day(f[0]) - a).days) <= R.NEAR and abs((R.day(f[1]) - b).days) <= R.NEAR and abs(R.length(f) - (b - a).days - 1) <= R.NEAR


def lines(files, names):
    """{"rev": [a list for each name], "op": ..., "ni": ...} with (first day, last day, value, day it was
    filed, number of the filing, form) for every printing of a figure, oldest first. "eps" and "n" are
    the earnings per share and the number of shares behind them."""
    def line(name, unit="USD"):
        out = []
        for file in files:
            for f in file["facts"].get("us-gaap", {}).get(name, {}).get("units", {}).get(unit, []):
                if f.get("start") and f["form"].split("/")[0] in FORMS:
                    out.append((f["start"], f["end"], f["val"], f["filed"], f["accn"], f["form"].split("/")[0]))
        return sorted(out, key=lambda f: (f[3], f[4]))

    def value(name):
        if " - " not in name:
            return line(name)
        a, b = name.split(" - ")
        less = {(f[0], f[1], f[4]): f[2] for f in line(b)}
        return [(f[0], f[1], f[2] - less[f[0], f[1], f[4]], *f[3:]) for f in line(a) if (f[0], f[1], f[4]) in less]
    return {k: [value(n) for n in names.get(k, [])] for k in R.KEYS} | {"eps": [line(n, "USD/shares") for n in EACH], "n": [line(n, "shares") for n in COUNT]}


def pick(L, a, b, first=False, by=None):
    """The figure for the days from a to b as it was printed last, or first, or in the filing `by` if it is there."""
    for line in L:
        hits = [f for f in line if near(f, a, b)]
        if hits:
            return next((f for f in hits if f[4] == by), hits[0 if first else -1])
    return None


def sheet(files, end):
    """(shares outstanding on the last day of a report, number of the filing): the line of the balance sheet, or the
    shares issued less the ones that the company holds itself. None when the data has neither."""
    def at(name):
        hits = [f for file in files for f in file["facts"].get("us-gaap", {}).get(name, {}).get("units", {}).get("shares", []) if f["end"] == end and not f.get("start")]
        new = max((f["filed"] for f in hits), default=None)
        # One report can print a figure in full and in millions. The one in full has fewer zeros at its end.
        return max(((f["val"], f["accn"]) for f in hits if f["filed"] == new), key=lambda x: len(str(x[0]).rstrip("0")), default=None)
    n, issued, own = map(at, ("CommonStockSharesOutstanding", "CommonStockSharesIssued", "TreasuryStockCommonShares"))
    return n if n and n[0] else (issued[0] - own[0], issued[1]) if issued and issued[0] and own else None


def count(files, end):
    """The same in millions, or None."""
    n = sheet(files, end)
    return n and n[0] / 1e6


def printed(files, listing, end, link):
    """The counts of shares in the report to the day `end`, for counts.py: [(day, place, shares, link), ...]"""
    f, n = listing["filings"]["recent"], sheet(files, end)
    a = next((a for form, day, a in zip(f["form"], f["reportDate"], f["accessionNumber"]) if form in FORMS and day == end), None)
    cover = {(x["end"], x["val"]) for file in files for x in file["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []) if x["accn"] == a}
    return ([(end, "sheet", n[0], link(n[1]))] if n else []) + [(day, "cover", v, link(a)) for day, v in sorted(cover)]


def millions(f):
    if f is None:
        return None
    v = round(f[2] / 1e6, 3)
    return int(v) if v == int(v) else v


def differ(p, q):
    """Sales, operating income or net income changed from one printing to the other."""
    return any(x is not None and y is not None and abs(x - y) > SAME * max(abs(x), abs(y)) for x, y in zip(p[2:5], q[2:5]))


def block(L, end, link):
    """The rows of results.py for the report whose last day is `end`, or None. `link` turns the number of
    a filing into its address."""
    def row(a, b, first=False, by=None):
        v = [pick(L[k], a, b, first, by) for k in R.KEYS]
        return v[2] and [v[2][0], v[2][1], *map(millions, v), v[2][4]]
    years = sorted({f[:2] for line in L["ni"] for f in line if f[5] in YEARLY and abs(R.length(f) - R.YEAR) <= R.NEAR and R.day(f[1]) <= end}, key=lambda y: y[1])
    if not years:
        return None
    a, b = map(R.day, years[-1])
    before = next((y for y in years if abs((R.day(y[1]) - a).days) <= R.NEAR), None)
    if not before:
        return None
    a1, b1 = map(R.day, before)
    # Growth compares two sums of 12 months, so the older year comes as it was printed last, and its months
    # as they stood beside the months of last year.
    p, first, out = [row(a1, b1), row(a, b, first=True)], None, {}
    if (end - b).days > R.NEAR:
        one = dt.timedelta(days=1)
        n, first = end - b - one, row(a, a + (end - b - one), first=True)
        p = [row(a1, a1 + n, by=first and first[5]), p[0], row(a, a + n), p[1], row(b + one, end)]
    if not all(p):
        return None
    if first and differ(p[1], row(a1, b1, first=True)) and not differ(p[0], row(a1, a1 + n, first=True)):
        # The company changed its figures between last year's quarterly report and the annual report. The full
        # year is on the new basis, so the months to take off have to be on it too. The year before mixes both,
        # so growth compares the months of this year only.
        first, out["part"] = None, 1
    if first and first[2:5] != p[2][2:5]:
        out["first"] = [first]
    u = []
    for r in p + out.get("first", []):
        at = link(r[5])
        if at not in u:
            u.append(at)
        r[5] = u.index(at)
    return {"p": p, "u": u} | out


def quarter(p, L):
    """Sales, operating income and net income of the last quarter in a row: the row itself, or the row less
    the months before, which the report before it printed."""
    if R.length(p) <= LONG:
        return p[2:5]
    out = []
    for i, k in enumerate(R.KEYS, 2):
        rest = next((f for line in L[k] for f in reversed(line) if abs((R.day(f[0]) - R.day(p[0])).days) <= R.NEAR and 70 <= (R.day(p[1]) - R.day(f[1])).days <= LONG), None)
        out.append(p[i] - rest[2] / 1e6 if rest and p[i] is not None else None)
    return out


def shares(p, L):
    """The number of shares, in millions, that the net income of a row and the earnings per share stand for,
    and the number that the report prints. Either is None when the SEC's data does not have it."""
    each, n = (pick(L[k], R.day(p[0]), R.day(p[1])) for k in ("eps", "n"))
    return (p[4] / each[2] if each and abs(each[2]) > 0.05 else None), (n[2] / 1e6 if n and each and n[4] == each[4] else None)


def fits(p, others, L):
    """Net income agrees with the earnings per share. None when the SEC's data cannot tell. A report without
    the number of shares is held against the rows before it."""
    got, n = shares(p, L)
    n = n or next((x for x, _ in (shares(o, L) for o in others) if x), None)
    return abs(got / n - 1) < 0.15 if got and n else None


def doubt(old, new, L):
    """The first reason why a person has to look at the new rows, or None."""
    used = [(i, k) for i, k in enumerate(R.KEYS, 2) if any(p[i] is not None for p in old["p"])]
    for i, k in used:
        if any(p[i] is None for p in new["p"] + new.get("first", [])):
            return f"no figure for the {WORDS[k]}"
        # The line has to hold the figures that the page shows now. Otherwise it is another line.
        for p in old["p"] + old.get("first", []):
            if p[i] is not None and not any(abs(f[2] / 1e6 - p[i]) <= SAME * abs(p[i]) for line in L[k] for f in line if near(f, R.day(p[0]), R.day(p[1]))):
                return f"the {WORDS[k]} of the last report cannot be found"
    was, now = R.last12(old), R.last12(new)
    if None in (was["rev"], now["rev"], now["ni"]):
        return "the rows do not add up to 12 months"
    if not LEAST < now["rev"] / was["rev"] < MOST:
        return f"sales of 12 months went from {was['rev']:,.0f} to {now['rev']:,.0f} million"
    if len(new["p"]) == 5:
        # Taking off last year's months is right on one basis only. When it matters, a person finds out which.
        a, b = R.day(new["p"][2][0]), R.day(new["p"][2][1])
        for i, k in used:
            x, y = pick(L[k], a, b, first=True), pick(L[k], a, b)
            if abs(x[2] - y[2]) / 1e6 > SHIFT * abs(now[k]):
                return f"last year's months are restated, {WORDS[k]} from {x[2] / 1e6:,.0f} to {y[2] / 1e6:,.0f} million"
    p, rows = new["p"][-1], new["p"][:-1] + old["p"]
    q, sure = quarter(p, L), fits(p, rows, L)
    if sure is False and all(fits(o, rows, L) is not False for o in old["p"]):
        return "the net income does not agree with the earnings per share"
    if R.QUARTER + R.NEAR < R.length(p) < R.YEAR - R.NEAR:      # the report prints its quarter next to the longer time
        for i, k in used:
            f = next((f for line in L[k] for f in reversed(line) if R.length(f) <= LONG and abs((R.day(f[1]) - R.day(p[1])).days) <= R.NEAR), None)
            if f and q[i - 2] is not None and abs(f[2] / 1e6 - q[i - 2]) > 0.01 * abs(p[i]):
                return f"the {WORDS[k]} of the quarters do not add up"
    elif q[0]:
        if not 0.5 < q[0] / (was["rev"] / 4) < 2:
            return f"sales of the newest quarter are {q[0]:,.0f} million after {was['rev'] / 4:,.0f} million in an average one"
        for i, k in used[1:]:
            if q[i - 2] is not None and was[k] is not None and not (k == "ni" and sure) and abs(q[i - 2] / q[0] - was[k] / was["rev"]) > TURN:
                return f"{WORDS[k]} went from {was[k] / was['rev']:.0%} of sales to {q[i - 2] / q[0]:.0%} in the newest quarter"
    return None


# Reading

class Busy(Exception):
    """The SEC does not let the job in for now."""


def once():
    """ask() with a memory for the lists of filings, because the reader of the reports and the one of the results days need the same ones."""
    seen = {}

    def get(path):
        if not path.startswith("submissions/"):
            return ask(path)
        if path not in seen:
            seen[path] = ask(path)
        return seen[path]
    return get


def ask(path):
    """One file of the SEC. The contact is added when the repository has one (see README)."""
    contact = os.environ.get("SEC_CONTACT", "").strip()
    head = {"User-Agent": AGENT + (f" ({contact})" if contact else ""), "Accept-Encoding": "gzip"}
    for wait in (5, 20, None):
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(urllib.request.Request(HOST + path, headers=head), timeout=60) as r:
                body = r.read()
            return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
        except urllib.error.HTTPError as e:
            if wait is None or e.code == 403:
                raise Busy(f"answer {e.code}")
        except (OSError, ValueError) as e:
            if wait is None:
                raise Busy(type(e).__name__)
        time.sleep(wait)


def newest(listing, after):
    """(last day, day it was filed) of the newest report that ends after the day `after`, or None."""
    f = listing["filings"]["recent"]
    found = [(end, filed) for form, end, filed, data in zip(f["form"], f["reportDate"], f["filingDate"], f["isXBRL"])
             if form in FORMS and data and end and (R.day(end) - after).days > R.NEAR and (R.day(filed) - R.day(end)).days >= LAG]
    return max(found, default=None)    # a 6-K on some news has the day of the news as its last day, so it falls out


def linker(ciks, listings, old):
    """Turns the number of a filing into its address: the report itself, or the page of the filing when the list no longer names it."""
    at = {a: f"{c}/{a.replace('-', '')}/{d}" for c, s in listings.items() for a, d in zip(s["filings"]["recent"]["accessionNumber"], s["filings"]["recent"]["primaryDocument"]) if d}

    def link(a):
        n = a.replace("-", "")
        known = next((u for u in old["u"] if f"/{n}/" in u), None)
        c = next((c for c in reversed(ciks) if a.startswith(f"{c:010d}")), ciks[0])
        return f"https://www.sec.gov/Archives/edgar/data/{at[a]}" if a in at else known or f"https://www.sec.gov/Archives/edgar/data/{c}/{n}/{a}-index.htm"
    return link


def refresh(X, B, S, names, today, get=None, counts=None, prints=None):
    """Look for newer reports of the companies in S and put them into X. Returns lines for the report of the run.
    `counts` takes the number of shares on the last day of the report before and of the new one, and `prints` takes
    every count that the new report prints, with its link."""
    get, log, came, person = get or ask, [], [], []
    for t in [t for t, x in X.items() if t not in B or last(x) <= last(B[t])]:
        del X[t]       # a person has entered this report or a newer one
    now = merge(B, X)
    ends = {t: R.day(last(now[t])) for t in S if t in now}
    due = [t for t, d in ends.items() if (today - d).days >= SOON]
    random.shuffle(due)       # when the SEC cuts a run short, the next one starts with other companies
    start = time.monotonic()
    for i, t in enumerate(due):
        who = names.get(t, t)
        try:
            if time.monotonic() - start > LONGEST:
                raise Busy("too slow")
            c = S[t]["cik"]
            listings = {c[0]: get(f"submissions/CIK{c[0]:010d}.json")}
            found = newest(listings[c[0]], ends[t])
            if not found:
                continue
            files = [get(f"api/xbrl/companyfacts/CIK{x:010d}.json") for x in c]
            if counts is not None:
                counts[t] = [(d, count(files, d)) for d in (ends[t].isoformat(), found[0])]
            L, link = lines(files, S[t]), linker(c, listings, now[t])
            if prints is not None:
                prints[t] = printed(files, listings[c[0]], found[0], link)
            new = block(L, R.day(found[0]), link)
            why = doubt(now[t], new, L) if new else "its figures are not in the SEC's data"
        except Busy as e:
            log.append(f"the SEC did not answer ({e}), {len(due) - i} of {len(due)} companies wait for the next run")
            break
        except Exception as e:       # an odd file must not stop the run
            person.append(f"{who} (odd file, {type(e).__name__} {e})")
            continue
        if not why:
            X[t] = new
            ends[t] = R.day(last(new))
            came.append(f"{who} (to {last(new)})")
        elif new or (today - R.day(found[1])).days > PATIENCE:
            person.append(f"{who} (to {found[0]}, {why})")
    late = [f"{names.get(t, t)} ({d})" for t, d in sorted(ends.items()) if (today - d).days > OVERDUE]
    if came:
        log.append(f"new reports from the SEC: {len(came)}: " + ", ".join(sorted(came)))
    if person:
        log.append(f"a person has to enter these reports: {len(person)}: " + ", ".join(sorted(person)))
    if late:
        log.append(f"the SEC should have a newer report: {len(late)}: " + ", ".join(late))
    return log


def show(d, tickers):
    """Print the rows of the newest report in the SEC's data next to the ones on the page."""
    B, S = load(os.path.join(d, "results.json")), load(os.path.join(d, "sec.json"))
    now = merge(B, load(os.path.join(d, "filings.json")))
    for t in tickers:
        c, old = S[t]["cik"], now[t]
        listings = {c[0]: ask(f"submissions/CIK{c[0]:010d}.json")}
        end, filed = newest(listings[c[0]], R.day("2000-01-01"))
        files = [ask(f"api/xbrl/companyfacts/CIK{x:010d}.json") for x in c]
        L = lines(files, S[t])
        new = block(L, R.day(end), linker(c, listings, old))
        print(f"{t}: newest report to {end}, filed {filed}. On the page: to {last(old)}. Checks: {(doubt(old, new, L) or 'passed') if new else 'no rows'}")
        print(f"Million shares outstanding: {count(files, last(old))} on {last(old)}, {count(files, end)} on {end}")
        print(json.dumps(new, indent=1))


if __name__ == "__main__":
    show(sys.argv[1], sys.argv[2:])
