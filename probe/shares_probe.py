"""Temporary: read dated share counts, float and share issuance facts for each name."""
import json, sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import yfinance as yf, requests
D = json.load(open("data/data.json"))
names = [r["t"] for r in D["rows"] if r["k"] == "co"]
UA = {"User-Agent": "top100-bot top100-bot@users.noreply.github.com"}
def sec(u):
    for i in range(3):
        try:
            r = requests.get(u, headers=UA, timeout=40)
            if r.status_code == 200: return r.json()
            err = r.status_code
        except Exception as e: err = str(e)[:80]
        time.sleep(1 + i)
    return {"err": err}
tick = sec("https://www.sec.gov/files/company_tickers.json")
cik = {v["ticker"]: v["cik_str"] for v in tick.values()} if "err" not in tick else {}
print("sec tickers", len(cik), tick.get("err"))
TAGS = ("EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding", "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfSharesOutstandingBasic", "StockRepurchasedDuringPeriodShares", "StockRepurchasedAndRetiredDuringPeriodShares",
        "TreasuryStockSharesAcquired", "SharesOutstanding", "NumberOfSharesOutstanding", "NumberOfSharesIssued", "AdjustedWeightedAverageShares")
def one(t):
    o = {"t": t}
    for a in range(3):
        try:
            k = yf.Ticker(t); s = k.get_shares_full(start="2025-09-01")
            if s is not None and len(s):
                last = {}
                for i, v in s.items(): last[i.date().isoformat()] = int(v)
                o["y"] = sorted(last.items())
            inf = k.info
            o["info"] = {x: inf.get(x) for x in ("sharesOutstanding", "impliedSharesOutstanding", "floatShares", "marketCap", "lastSplitDate", "lastSplitFactor", "heldPercentInsiders")}
            break
        except Exception as e:
            o["yerr"] = str(e)[:120]; time.sleep(3 * (a + 1))
    c = cik.get(t)
    if c:
        f = sec(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json")
        if "err" in f: o["serr"] = f["err"]
        else:
            o["sec"] = {}
            for ns, facts in f.get("facts", {}).items():
                for tag, body in facts.items():
                    if tag in TAGS or tag.startswith("StockIssuedDuringPeriodShares"):
                        for unit, vals in body["units"].items():
                            keep = [[v.get("start"), v["end"], v["val"], v["form"], v["filed"]] for v in vals if v["end"] >= "2025-09-01"]
                            if keep: o["sec"][ns + ":" + tag] = keep
        sub = sec(f"https://data.sec.gov/submissions/CIK{c:010d}.json")
        r = sub.get("filings", {}).get("recent", {})
        o["filings"] = [[r["filingDate"][i], r["form"][i], r["accessionNumber"][i], r["primaryDocument"][i], r["items"][i]] for i in range(len(r.get("form", [])))
                        if r["filingDate"][i] >= "2025-10-01" and (r["form"][i].startswith(("424B", "S-1", "S-3", "S-4", "F-1", "F-3")) or "3.02" in r["items"][i])][:80]
    return o
with ThreadPoolExecutor(3) as ex: out = list(ex.map(one, names))
json.dump(out, open("probe/shares.json", "w"), separators=(",", ":"))
print("yahoo", sum("y" in o for o in out), "float", sum(bool((o.get("info") or {}).get("floatShares")) for o in out), "sec", sum(bool(o.get("sec")) for o in out))
