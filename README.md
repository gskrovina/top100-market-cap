# Top 100 by market cap

The 100 largest companies and the top assets by market cap, rebuilt every evening after the US close.

- Page: https://gskrovina.github.io/top100-market-cap/
- Widget feed: https://gskrovina.github.io/top100-market-cap/widget-data.json

`.github/workflows/refresh.yml` runs `scripts/yahoo_update.py` at 21:31 and 23:31 UTC each day. The script reads daily closes from Yahoo Finance, updates `data/data.json`, and renders `data/template.html` into the site. Names with no new close keep their older figures, and the page lists them.
