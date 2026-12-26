# Top 100 by market cap

The 100 largest companies and the top assets by market cap, rebuilt every evening after the US close.

- Page: https://gskrovina.github.io/top100-market-cap/
- Widget feed: https://gskrovina.github.io/top100-market-cap/widget-data.json
- Backup copy of the same files (works even if Pages is down): https://raw.githubusercontent.com/gskrovina/top100-market-cap/main/data/site/

## How the refresh works

`.github/workflows/refresh.yml` runs `scripts/refresh.py`. `.github/workflows/clock.yml` (see `scripts/clock.py`) starts it on time through `workflow_dispatch`: `mode=close` at 4:31 PM New York time, and `mode=intraday` every 15 minutes in market hours. If GitHub starts a kick after 4:31 PM and the close has not run, the clock runs it at once. Each kick stays awake for 340 minutes and then starts the next one, so the clock runs around the clock and mornings don't wait on GitHub's schedule. That is 4 to 5 kicks a day. Schedules every 2 hours restart it if the chain ever breaks. Five scheduled evening passes (21:40, 22:30, 00:10, 02:00 and 04:00 UTC) are a backup, because GitHub often starts scheduled runs late. Each pass is safe to repeat.

Each name is read on its own from a chain of sources, and the first source with the latest closed session wins:

1. Yahoo chart API (query1), then the same API on query2
2. yfinance
3. Nasdaq quote API (US listings, ADRs and ETFs)
4. CoinGecko (Bitcoin)
5. ECB rates from Frankfurter for exchange rates; fixed rates for SAR and AED

Past closes: `data/history.json` keeps every daily close since Oct 31, 2025 (see `scripts/history.py`). The page reads it for the date picker and for the dates in Compare. A close run fills any missing days by itself. A past market cap is that day's close times the share count on that day.

Share counts: `data/shares.json` holds quarter-end counts, the latest count, the float, the fully diluted count and the list of issues and unlocks for each company (see `scripts/shares.py`). The close run reads the counts again once a week. A new count more than 3% away from the stored one is used only when the latest quarter-end report confirms it, and the run report says so. Issues and unlocks are added by hand, each with a source link.

Checks:

- A bar from a session that has not closed is ignored, so a run in market hours never stores an intraday price.
- When a source skips a session, the stored close fills the gap, so a 1-day move never covers two days.
- A move is measured inside one source, so two providers' price levels never mix.
- A move above 25% needs a second source to agree within 2%.
- `data/site/coverage.json` records how many of the top 100 are current. The run fails, and GitHub emails you, when fewer than 95 are.

Tests: `python -m pytest tests` (offline, no network). A push to any branch other than `main` runs a dry run against the live sources. `REFRESH_SKIP=yahoo,yahoo2` rehearses an outage.
