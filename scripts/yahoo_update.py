#!/usr/bin/env python3
"""Rebuild the Top 100 page and the widget feed from Yahoo Finance daily closes.

Runs where Yahoo is reachable (a GitHub Actions runner). Needs: pip install yfinance
Usage: python yahoo_update.py DIR
  DIR holds data.json and template.html. The script rewrites data.json and writes
  DIR/site/index.html, DIR/site/widget-data.json and DIR/site/report.txt.

Rules:
- Each name's own exchange closes are used. Changes (1 day, 7 days, 30 days, YTD) are
  in the listing currency. Price and market cap shown in USD move with the local price
  and the exchange rate.
- 7 days and 30 days compare with the last close on or before that many calendar days back.
- A name with no fresh Yahoo close keeps its older values and date, and the page names it.
"""
import json, os, sys, datetime as dt
from collections import Counter
import yfinance as yf

DIR = sys.argv[1] if len(sys.argv) > 1 else "."
SITE = os.path.join(DIR, "site")
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SYM = {"GOLD": "GC=F", "SILVER": "SI=F", "PLAT": "PL=F", "BTC": "BTC-USD"}
FX = {".SR": "SAR", ".SS": "CNY", ".SZ": "CNY", ".HK": "HKD", ".SW": "CHF", ".PA": "EUR", ".DE": "EUR",
      ".MC": "EUR", ".AS": "EUR", ".MI": "EUR", ".NS": "INR", ".AX": "AUD", ".AE": "AED", ".KS": "KRW",
      ".T": "JPY", ".L": "GBP", ".TO": "CAD", ".TW": "TWD", ".CO": "DKK", ".ST": "SEK"}


def short(d): return f"{MON[d.month-1]} {d.day}"
def long(d): return f"{MON[d.month-1]} {d.day}, {d.year}"
def full(d): return f"{DAYS[d.weekday()]}, {long(d)}"


def cur_of(t):
    for suf, c in FX.items():
        if t.endswith(suf):
            return c
    return "USD"


def series(df, sym):
    try:
        s = df[sym]["Close"] if (sym in df.columns.get_level_values(0)) else df["Close"]
    except Exception:
        return []
    s = s.dropna()
    return [(i.date(), float(v)) for i, v in s.items()]


def at_or_before(ser, d):
    best = None
    for day, v in ser:
        if day <= d:
            best = (day, v)
    return best


def main():
    D = json.load(open(os.path.join(DIR, "data.json")))
    tpl = open(os.path.join(DIR, "template.html")).read()
    os.makedirs(SITE, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    syms = {r["t"]: SYM.get(r["t"], r["t"]) for r in D["rows"]}
    curs = sorted({cur_of(t) for t in syms} - {"USD"})
    fxsyms = {c: c + "USD=X" for c in curs}
    all_syms = sorted(set(syms.values()) | set(fxsyms.values()))
    import time
    for attempt in range(3):
        df = yf.download(all_syms, period="400d", interval="1d", group_by="ticker", auto_adjust=False,
                         progress=False, threads=True)
        if df is not None and not df.empty:
            break
        time.sleep(60)
    fx = {c: series(df, s) for c, s in fxsyms.items()}
    log, done = [], []

    for r in D["rows"]:
        t = r["t"]; ser = series(df, syms[t])
        if len(ser) < 2:
            log.append(f"no Yahoo data: {t} {r['n']}"); continue
        last_day, close = ser[-1]
        if r.get("pd") and last_day.isoformat() < r["pd"]:
            log.append(f"older than held: {t}"); continue
        prev = ser[-2][1]
        if r.get("pd") == last_day.isoformat() and r.get("pl"):
            old_local = r["pl"]
        else:
            held = at_or_before(ser, dt.date.fromisoformat(r["pd"])) if r.get("pd") else None
            old_local = r.get("pl") or (held[1] if held else prev)
        c = cur_of(t); scale = 0.01 if t.endswith(".L") else 1.0
        rate = 1.0
        if c != "USD":
            fs = fx.get(c) or []
            rate_now = at_or_before(fs, last_day); rate_then = at_or_before(fs, dt.date.fromisoformat(r["pd"])) if r.get("pd") else None
            if not rate_now:
                log.append(f"no FX for {t}"); continue
            rate = (rate_now[1] / rate_then[1]) if rate_then else 1.0
        ratio_usd = (close / old_local) * rate
        if abs(ratio_usd - 1) > 0.6:
            log.append(f"rejected {t}: move {ratio_usd:.2f}x looks wrong"); continue
        r["p"] = round(r["p"] * ratio_usd, 4)
        r["m"] = round(r["m"] * ratio_usd)
        r["pl"] = close
        r["d1"] = round((close / prev - 1) * 100, 2)
        for k, n in (("d7", 7), ("d30", 30)):
            ref = at_or_before(ser, last_day - dt.timedelta(days=n))
            r[k] = round((close / ref[1] - 1) * 100, 2) if ref else None
        ye = at_or_before(ser, dt.date(last_day.year - 1, 12, 31))
        if ye and ye[0].year == last_day.year - 1 and r.get("ytd") is not None:
            r["ytd"] = round((close / ye[1] - 1) * 100, 2)
        yr = [v for d, v in ser if d > last_day - dt.timedelta(days=365)]
        if r.get("rhi") and yr:
            lo, hi = min(yr) * scale, max(yr) * scale
            r["rlo"], r["rhi"], r["rnow"] = round(lo, 2), round(hi, 2), round(close * scale, 2)
            r["rng"] = f"{lo:.2f} to {hi:.2f}"
            r["rp"] = round((close * scale - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0
            r["off"] = round((close * scale / hi - 1) * 100, 1)
        for k in ("pe", "fpe", "pe2"):
            if isinstance(r.get(k), (int, float)): r[k] = round(r[k] * ratio_usd, 2)
        if isinstance(r.get("dy"), (int, float)): r["dy"] = round(r["dy"] / ratio_usd, 2)
        if r.get("h") and r["h"][-1][0] == last_day.year:
            r["h"][-1][1] = r["m"]
        gap = (last_day - dt.date.fromisoformat(r["pd"])).days if r.get("pd") else 0
        for k in ("vg", "pg"):
            if isinstance(r.get(k), (int, float)): r[k] = r[k] + gap
        r["pd"] = last_day.isoformat()
        r["d30ref"] = None
        done.append(t)

    if len(done) < 60:
        print("\n".join(log)); sys.exit(f"Only {len(done)} names had Yahoo data; keeping the last page.")
    D["rows"].sort(key=lambda r: -r["m"])
    dates = Counter(r.get("pd") for r in D["rows"] if r["k"] == "co")
    snap = dt.date.fromisoformat(max(dates)) if dates else now.date()
    # A name whose market did not trade on the snapshot day is current if its last close is within 4 days.
    stale = [r for r in D["rows"] if r["t"] not in done or (snap - dt.date.fromisoformat(r["pd"])).days > 4]
    for r in stale:
        r["d1"] = None
    d30ref = snap - dt.timedelta(days=30)
    D["meta"] = {"snap": snap.isoformat(), "read": now.date().isoformat(), "d30ref": d30ref.isoformat(), "source": "Yahoo Finance"}
    note = title = lst = ""
    if stale:
        names = ", ".join(r["n"] for r in stale)
        note = f" · {len(stale)} {'name' if len(stale) == 1 else 'names'} older"
        title = "Still on an older close: " + names
        lst = f" {len(stale)} {'name keeps' if len(stale) == 1 else 'names keep'} an older close because Yahoo had no new price: " + names + "."
    html = tpl.replace("@@D@@", json.dumps(D, separators=(",", ":"), ensure_ascii=False))
    for k, v in {"SNAPLONG": long(snap), "SNAPSHORT": short(snap), "SNAPFULL": full(snap), "READ": long(now.date()),
                 "D30REF": short(d30ref), "STALENOTE": note, "STALETITLE": title.replace('"', "'"), "STALELIST": lst}.items():
        html = html.replace("{{" + k + "}}", v)
    open(os.path.join(SITE, "index.html"), "w", encoding="utf-8").write(html)

    co = [r for r in D["rows"] if r["k"] == "co"][:100]
    def ch(k):
        rows = [r for r in co if r.get(k) is not None]
        if not rows: return None
        n = sum(r["m"] for r in rows); t0 = sum(r["m"] / (1 + r[k] / 100) for r in rows)
        top = [r for r in co[:10] if r.get(k) is not None]
        n10 = sum(r["m"] for r in top); t10 = sum(r["m"] / (1 + r[k] / 100) for r in top)
        return {"all": round((n / t0 - 1) * 100, 2), "top10": round((n10 / t10 - 1) * 100, 2) if top else None,
                "rest": round(((n - n10) / (t0 - t10) - 1) * 100, 2), "shareThen": round(t10 / t0 * 100, 2),
                "shareNow": round(n10 / n * 100, 2), "up": sum(1 for r in rows if r[k] > 0), "count": len(rows)}
    names = {"Alphabet (Google)": "Alphabet", "Meta Platforms": "Meta", "Berkshire Hathaway": "Berkshire"}
    w = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "close": snap.isoformat(),
         "totalT": round(sum(r["m"] for r in co) / 1e12, 2), "top10T": round(sum(r["m"] for r in co[:10]) / 1e12, 2),
         "d1": ch("d1"), "d7": ch("d7"), "d30": ch("d30"),
         "top": [{"name": names.get(r["n"], r["n"])[:12], "ticker": r["t"][:7], "capT": round(r["m"] / 1e12, 3),
                  "d1": r.get("d1"), "d7": r.get("d7"), "d30": r.get("d30"),
                  "url": "https://finance.yahoo.com/quote/" + syms[r["t"]]} for r in co[:10]],
         "board": D.get("meta", {}).get("home", "")}
    json.dump(w, open(os.path.join(SITE, "widget-data.json"), "w"), indent=1)
    json.dump(D, open(os.path.join(DIR, "data.json"), "w"), separators=(",", ":"))
    rep = [f"close {snap}, read {now.isoformat(timespec='minutes')}", f"updated {len(done)} of {len(D['rows'])}",
           f"older close kept: {len(stale)}" + (": " + ", ".join(r['n'] for r in stale) if stale else ""),
           f"top 100 total ${w['totalT']} T, 1-day {w['d1']['all'] if w['d1'] else None}%"] + log
    open(os.path.join(SITE, "report.txt"), "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))


if __name__ == "__main__":
    main()
