"""Who a company is: head office, chief executive, sector, exchange and staff, from data/profiles.json.

  "NESN.SW": {"page": "nestle", "hq": "Vevey, Switzerland", "ceo": "Philipp Navratil", "sec": "Consumer Staples", "ind": "Food",
              "ex": "SIX Swiss Exchange", "emp": 271000, "empd": "2025-12-31", "u": {"ceo": "https://...", ...}}
"page" is the address of the company's own page (scripts/pages.py), and it stays as it is for good. "empd" is the
day (or the year) the count of employees stands for, and "empn" says how a report counts them when it is no plain
number of employees, such as "full-time equivalents". "on" is the first day of trading, and "u" holds the page that
each fact was read from. Sector and industry are labels of this site. A company gets the sector of its largest
business, by its own report. An ETF has "facts" and "top" (its largest holdings on the day "topd").

People edit data/profiles.json. The refresh only reads it.
"""
import json, os

KEYS = ("page", "hq", "ceo", "sec", "ind", "ex", "emp", "empd", "empn", "on", "facts", "top", "topd", "u")
# Fields of older versions of data.json, which were read from another site, and the notes about the age of its
# pages. Every run takes them out.
GONE = ("ipo", "ed", "edn", "ede", "fpe", "pe2", "pe2s", "pes", "ped", "pg", "vq", "vg", "vok", "vpre",
        "earn", "earnp", "revp", "topn")


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def put(D, P):
    """Write the profiles into the rows. The first run also drops the yields and betas of the old source."""
    first = not D.setdefault("meta", {}).get("own")
    for r in D["rows"]:
        for k in KEYS + GONE + (("pe", "dy", "beta", "xd") if first else ()):
            r.pop(k, None)
        r.update(P.get(r["t"], {}))
    D["meta"]["own"] = 1
    D.pop("xchk", None)
    missing = [r["n"] for r in D["rows"] if r["k"] in ("co", "etf") and r["t"] not in P]
    return [f"no profile: {len(missing)}: " + ", ".join(missing)] if missing else []
