"""Temporary: quarter-end share counts, diluted counts, splits and stock sales."""
import json, time, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ThreadPoolExecutor
import yfinance as yf
D = json.load(open("data/data.json"))
def rows(df, keys):
    o = {}
    for k in keys:
        if df is not None and k in df.index:
            o[k] = {c.date().isoformat(): float(v) for c, v in df.loc[k].items() if v == v}
    return o
def one(t):
    o = {"t": t}
    for a in range(3):
        try:
            k = yf.Ticker(t)
            o["split"] = [[i.date().isoformat(), float(v)] for i, v in k.splits.items() if i.date().isoformat() >= "2025-09-01"]
            for nm, df in (("bq", k.quarterly_balance_sheet), ("ba", k.balance_sheet)): o[nm] = rows(df, ["Ordinary Shares Number", "Share Issued", "Treasury Shares Number"])
            for nm, df in (("iq", k.quarterly_income_stmt), ("ia", k.income_stmt)): o[nm] = rows(df, ["Diluted Average Shares", "Basic Average Shares"])
            o["cq"] = rows(k.quarterly_cashflow, ["Issuance Of Capital Stock", "Common Stock Issuance", "Repurchase Of Capital Stock", "Net Common Stock Issuance"])
            return o
        except Exception as e:
            o["err"] = str(e)[:120]; time.sleep(3 * (a + 1))
    return o
with ThreadPoolExecutor(4) as ex: out = list(ex.map(one, [r["t"] for r in D["rows"] if r["k"] == "co"]))
json.dump(out, open("probe/quarters.json", "w"), separators=(",", ":"))
print("bq", sum(bool(o.get("bq")) for o in out), "iq", sum(bool(o.get("iq")) for o in out), "err", [o["t"] for o in out if o.get("err")])
