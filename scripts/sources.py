"""Daily close sources for the Top 100 refresh, tried in order with retries.

Each fetcher returns a list of (date, close) pairs, oldest first, in the listing
currency, holding only sessions that have closed. A fetcher returns [] when it has
no data, and raises nothing: one bad source must not stop the run.

Order of sources for a symbol:
  1. Yahoo chart API on query1.finance.yahoo.com
  2. Yahoo chart API on query2.finance.yahoo.com (separate host, same data)
  3. yfinance library (its own cookie and crumb handling)
  4. Nasdaq quote API (independent provider; US listings, ADRs and ETFs)
  5. CoinGecko (crypto only)
  6. Frankfurter ECB rates (exchange rates only)
"""
import csv, datetime as dt, io, json, os, time
from zoneinfo import ZoneInfo

try:  # curl_cffi comes with yfinance and looks like a browser to Yahoo
    from curl_cffi import requests as _http
    _KW = {"impersonate": "chrome"}
except Exception:  # pragma: no cover
    import requests as _http
    _KW = {}

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}

# Exchange time zone and regular close, by ticker suffix. A bar dated today only counts
# once the close plus a settle margin has passed, so a run during market hours never
# stores an intraday price as a close.
EXCH = {
    "": ("America/New_York", (16, 0)), ".SR": ("Asia/Riyadh", (15, 0)),
    ".SS": ("Asia/Shanghai", (15, 0)), ".SZ": ("Asia/Shanghai", (15, 0)),
    ".HK": ("Asia/Hong_Kong", (16, 10)), ".SW": ("Europe/Zurich", (17, 30)),
    ".PA": ("Europe/Paris", (17, 35)), ".DE": ("Europe/Berlin", (17, 35)),
    ".MC": ("Europe/Madrid", (17, 35)), ".AS": ("Europe/Amsterdam", (17, 35)),
    ".MI": ("Europe/Rome", (17, 35)), ".NS": ("Asia/Kolkata", (15, 30)),
    ".AX": ("Australia/Sydney", (16, 10)), ".AE": ("Asia/Dubai", (15, 0)),
    ".KS": ("Asia/Seoul", (15, 30)), ".T": ("Asia/Tokyo", (15, 30)),
    ".L": ("Europe/London", (16, 35)), ".TO": ("America/Toronto", (16, 0)),
    ".TW": ("Asia/Taipei", (13, 30)), ".CO": ("Europe/Copenhagen", (17, 0)),
    ".ST": ("Europe/Stockholm", (17, 30)),
    # futures settle in the afternoon New York time; crypto days end at midnight UTC
    "=F": ("America/New_York", (17, 0)), "-USD": ("UTC", (23, 59)), "=X": ("Europe/London", (23, 0)),
}
SETTLE_MIN = 20


def suffix(sym):
    for s in sorted(EXCH, key=len, reverse=True):
        if s and sym.endswith(s):
            return s
    return ""


# Intraday mode (refresh.py --intraday) keeps today's open-session bar as a live price.
LIVE = False


def closed_only(ser, sym, now=None):
    """Drop a last bar whose session has not closed yet, and any bar dated in the future.
    Currencies trade around the clock, so today's rate so far is used as it is."""
    if not ser or LIVE or sym.endswith("=X"):
        return ser
    now = now or dt.datetime.now(dt.timezone.utc)
    tz, (hh, mm) = EXCH[suffix(sym)]
    local = now.astimezone(ZoneInfo(tz))
    cutoff = local.replace(hour=hh, minute=mm, second=0, microsecond=0) + dt.timedelta(minutes=SETTLE_MIN)
    today = local.date()
    out = [(d, v) for d, v in ser if d < today or (d == today and local >= cutoff)]
    return out


def _get(url, tries=3, timeout=20):
    """GET with retries and backoff. Returns the body text, or None."""
    for i in range(tries):
        try:
            r = _http.get(url, headers=UA, timeout=timeout, **_KW)
            if r.status_code == 200 and r.text:
                return r.text
            if r.status_code in (404, 400):
                return None
        except Exception:
            pass
        time.sleep(2 * (i + 1) ** 2)
    return None


def _clean(pairs):
    seen = {}
    for d, v in pairs:
        if v is not None and v == v and v > 0:
            seen[d] = float(v)
    return sorted(seen.items())


# Dividends that came along with the closes: {symbol: [(ex-dividend day, amount for one share), ...]}.
# An empty list stands for a name that paid none, and a missing symbol for one that nobody answered for.
DIVIDENDS = {}


def yahoo_chart(sym, host="query1", days=520):
    url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?range=2y&interval=1d&includePrePost=false&events=div"
    body = _get(url)
    if not body:
        return []
    try:
        res = json.loads(body)["chart"]["result"][0]
        tz = ZoneInfo(res["meta"].get("exchangeTimezoneName") or "UTC")
        ts = res.get("timestamp") or []
        closes = res["indicators"]["quote"][0]["close"]
        pairs = [(dt.datetime.fromtimestamp(t, tz).date(), c) for t, c in zip(ts, closes)]
        # Outside market hours Yahoo often leaves the latest session out of a long daily
        # range, or sends its bar without a close, and reports it only in meta. Add it back
        # from there.
        meta = res["meta"]
        if meta.get("regularMarketTime") and meta.get("regularMarketPrice"):
            md = dt.datetime.fromtimestamp(meta["regularMarketTime"], tz).date()
            if md > max((d for d, c in pairs if c), default=dt.date.min):
                pairs.append((md, meta["regularMarketPrice"]))
        paid = ((res.get("events") or {}).get("dividends") or {}).values()
        DIVIDENDS[sym] = sorted((dt.datetime.fromtimestamp(x["date"], tz).date(), float(x["amount"])) for x in paid)
        return _clean(pairs)[-days:]
    except Exception:
        return []


def yfinance_hist(sym, days=520):
    try:
        import yfinance as yf
        h = yf.Ticker(sym).history(period="2y", interval="1d", auto_adjust=False)
        if h is None or h.empty:
            return []
        if "Dividends" in h:
            DIVIDENDS[sym] = [(i.date(), float(v)) for i, v in h["Dividends"].items() if v]
        return _clean([(i.date(), v) for i, v in h["Close"].items()])[-days:]
    except Exception:
        return []


def nasdaq_symbol(sym):
    """Nasdaq's quote API covers US listings (stocks, ADRs, ETFs). None for anything else."""
    if suffix(sym) != "" or not sym.replace("-", "").isalnum():
        return None
    return sym.replace("-", ".")


def nasdaq_daily(sym, days=400):
    ns = nasdaq_symbol(sym)
    if not ns:
        return []
    start = (dt.date.today() - dt.timedelta(days=days + 40)).isoformat()
    for ac in ("stocks", "etf"):
        body = _get(f"https://api.nasdaq.com/api/quote/{ns}/historical?assetclass={ac}&fromdate={start}&limit=9999", tries=2)
        try:
            rows = json.loads(body)["data"]["tradesTable"]["rows"] if body else None
        except Exception:
            rows = None
        if rows:
            try:
                pairs = [(dt.datetime.strptime(r["date"], "%m/%d/%Y").date(),
                          float(r["close"].replace("$", "").replace(",", ""))) for r in rows]
                return _clean(pairs)[-days:]
            except Exception:
                return []
    return []


# Gulf currencies with a fixed dollar rate. The feeds show swings of up to 4% a day for them that
# never happened, so the fixed rate is always used.
PEGGED = {"SAR": 1 / 3.75, "AED": 1 / 3.6725}


def frankfurter_fx(sym, days=400):
    """ECB reference rates via frankfurter.app, for XXXUSD=X symbols."""
    if not sym.endswith("USD=X"):
        return []
    cur = sym[:3]
    start = (dt.date.today() - dt.timedelta(days=days + 40)).isoformat()
    body = _get(f"https://api.frankfurter.app/{start}..?from={cur}&to=USD", tries=2)
    try:
        rates = json.loads(body)["rates"] if body else {}
        out = _clean([(dt.date.fromisoformat(d), v["USD"]) for d, v in rates.items()])
        if out:
            return out[-days:]
    except Exception:
        pass
    return []


COINGECKO = {"BTC-USD": "bitcoin", "ETH-USD": "ethereum"}


def coingecko(sym, days=400):
    cid = COINGECKO.get(sym)
    if not cid:
        return []
    body = _get(f"https://api.coingecko.com/api/v3/coins/{cid}/market_chart?vs_currency=usd&days=365&interval=daily")
    if not body:
        return []
    try:
        pts = json.loads(body)["prices"]
        # each point is the price at 00:00 UTC, which is the close of the day before
        return _clean([(dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).date() - dt.timedelta(days=1), p)
                       for ms, p in pts])[-days:]
    except Exception:
        return []


SOURCES = [
    ("yahoo", lambda s: yahoo_chart(s, "query1")),
    ("yahoo2", lambda s: yahoo_chart(s, "query2")),
    ("yfinance", yfinance_hist),
    ("nasdaq", nasdaq_daily),
    ("coingecko", coingecko),
    ("frankfurter", frankfurter_fx),
]

# REFRESH_SKIP=yahoo,yahoo2 drops sources by name, to rehearse an outage.
_skip = {x.strip() for x in os.environ.get("REFRESH_SKIP", "").split(",") if x.strip()}
SOURCES = [x for x in SOURCES if x[0] not in _skip]

# A source that returns nothing for this many symbols in a row is treated as down for
# the rest of the run, so an outage costs seconds, not an hour of retries.
BREAKER = 8
_misses = {}


def fetch(sym, sources=None, now=None, want=None):
    """Try sources in order. Stop at the first one whose newest closed bar is on or
    after `want` (the newest date already held). Returns (source name, series, tried),
    where tried lists (name, newest date or None) for the report."""
    best, tried = (None, []), []
    for name, fn in (SOURCES if sources is None else sources):
        if _misses.get(name, 0) >= BREAKER:
            tried.append((name, "down"))
            continue
        raw = fn(sym)
        ser = closed_only(raw, sym, now)
        tried.append((name, ser[-1][0] if ser else None))
        if raw:
            _misses[name] = 0
        elif not (name in ("coingecko", "frankfurter") or (name == "nasdaq" and not nasdaq_symbol(sym))):
            _misses[name] = _misses.get(name, 0) + 1
        if len(ser) < 2:
            continue
        if not best[1] or ser[-1][0] > best[1][-1][0]:
            best = (name, ser)
        if want is None or ser[-1][0] >= want:
            # good enough, but keep looking if the bar is older than the market's last session
            if not stale_vs_now(ser[-1][0], sym, now):
                break
    return best[0], best[1], tried


def last_session(sym, now=None):
    """The most recent weekday whose session has closed for this symbol's exchange."""
    now = now or dt.datetime.now(dt.timezone.utc)
    tz, (hh, mm) = EXCH[suffix(sym)]
    local = now.astimezone(ZoneInfo(tz))
    d = local.date()
    if local < local.replace(hour=hh, minute=mm, second=0, microsecond=0) + dt.timedelta(minutes=SETTLE_MIN):
        d -= dt.timedelta(days=1)
    crypto = suffix(sym) == "-USD"
    while not crypto and d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def stale_vs_now(day, sym, now=None):
    """True if `day` is older than the exchange's last closed weekday session.
    Holidays make this a little strict; the caller only uses it to try more sources."""
    return day < last_session(sym, now)
