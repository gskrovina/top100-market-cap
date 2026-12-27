"""Daily close history behind the page's date picker and the Compare tab.

data/history.json holds one string per name: closes in the listing currency, one slot
per calendar day from START, separated by commas and blank where the name had no close.
  {"start": "2025-10-31", "px": {"AAPL": "270.4,,,269.1,..."}, "fx": {"KRW": "..."}}

A stored close stays as it is, with two exceptions:
- The last few days are taken from the newest read, because a close read minutes after
  the bell can still settle.
- After a share split the sources restate every earlier close. The stored closes are
  then scaled by the same factor, so the series never shows a false jump.
"""
import datetime as dt, json, os
from statistics import median

START = dt.date(2025, 10, 31)
SETTLE_DAYS = 5
RESTATED = 0.02


def decode(text, start=START):
    return {start + dt.timedelta(days=i): float(x) for i, x in enumerate(text.split(",")) if x}


def encode(days, start=START):
    if not days:
        return ""
    n = (max(days) - start).days
    return ",".join(f"{days[d]:.6g}" if d in days else "" for d in (start + dt.timedelta(days=i) for i in range(n + 1)))


def restated(old, ser):
    """The factor a source has put on its own earlier closes: 0.25 after a 4-for-1 split.
    1 when the stored closes and the source agree."""
    if not ser:
        return 1
    settle = ser[-1][0] - dt.timedelta(days=SETTLE_DAYS)
    common = [v / old[d] for d, v in ser if d in old and d < settle]
    k = median(common) if common else 1
    return k if abs(k - 1) > RESTATED else 1


def merge(old, ser, start=START):
    """Add the closes in `ser` (date, close pairs, oldest first) to the stored ones."""
    new = {d: v for d, v in ser if d >= start}
    if not new:
        return old
    settle = max(new) - dt.timedelta(days=SETTLE_DAYS)
    k = restated(old, sorted(new.items()))
    return {**new, **{d: v * k for d, v in old.items() if d < settle or d not in new}}


def load(path):
    if not os.path.exists(path):
        return {"start": START.isoformat(), "px": {}, "fx": {}}
    return json.load(open(path))


def update(H, closes, rates):
    start = dt.date.fromisoformat(H["start"])
    for key, fresh in (("px", closes), ("fx", rates)):
        for name, ser in fresh.items():
            H[key][name] = encode(merge(decode(H[key].get(name, ""), start), ser, start), start)
    return H


def sessions(H, us_names):
    """Day numbers, counted from the start, on which most US listings have a close."""
    got = {}
    names = [t for t in us_names if H["px"].get(t)]
    for t in names:
        for i, x in enumerate(H["px"][t].split(",")):
            if x:
                got[i] = got.get(i, 0) + 1
    # Newer listings have no early closes, so half of the names is enough.
    return sorted(i for i, n in got.items() if n * 2 >= len(names))


def save(H, path):
    with open(path, "w") as f:
        json.dump(H, f, indent=0, sort_keys=True)
        f.write("\n")
