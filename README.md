# Top 100 by market cap

The 100 largest companies and the top assets by market cap, rebuilt every evening after the US close.

- Page: https://gskrovina.github.io/top100-market-cap/
- Widget feed: https://gskrovina.github.io/top100-market-cap/widget-data.json
- Backup copy of the same files (works even if Pages is down): https://raw.githubusercontent.com/gskrovina/top100-market-cap/main/data/site/

## How the refresh works

`.github/workflows/refresh.yml` runs `scripts/refresh.py` four times each evening (21:40, 22:40, 00:10 and 02:10 UTC). GitHub often starts scheduled runs late, so the extra passes cover a late or skipped one. Each pass is safe to repeat.

Each name is read on its own from a chain of sources, and the first source with the latest closed session wins:

1. Yahoo chart API (query1), then the same API on query2
2. yfinance
3. Nasdaq quote API (US listings, ADRs and ETFs)
4. CoinGecko (Bitcoin)
5. ECB rates from Frankfurter for exchange rates; fixed rates for SAR and AED

Checks:

- A bar from a session that has not closed is ignored, so a run in market hours never stores an intraday price.
- A move is measured inside one source, so two providers' price levels never mix.
- A move above 25% needs a second source to agree within 2%.
- `data/site/coverage.json` records how many of the top 100 are current. The run fails, and GitHub emails you, when fewer than 95 are.

Tests: `python -m pytest tests` (offline, no network). A push to any branch other than `main` runs a dry run against the live sources. `REFRESH_SKIP=yahoo,yahoo2` rehearses an outage.
