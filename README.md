# Top 100 by market cap

The 100 largest companies and the top assets by market cap, rebuilt every evening after the US close.

- Page: https://top100marketcap.com/
- A page for each company, for example: https://top100marketcap.com/nvidia/
- The year 2026 on one page: https://top100marketcap.com/2026/
- The Top 100 at each US close since December 1, 2025, for example: https://top100marketcap.com/2026-03-31/
- The unlock calendar: https://top100marketcap.com/unlocks/, and for a calendar app: https://top100marketcap.com/unlocks.ics
- The earnings calendar: https://top100marketcap.com/earnings/, and for a calendar app: https://top100marketcap.com/earnings.ics
- How each number is made, with every correction: https://top100marketcap.com/method/
- Files that anyone may reuse: https://top100marketcap.com/data/
- Widget feed: https://top100marketcap.com/widget-data.json
- Backup copy of the same files (works even if Pages is down): https://raw.githubusercontent.com/gskrovina/top100-market-cap/main/data/site/

## How the refresh works

`.github/workflows/refresh.yml` runs `scripts/refresh.py`. `.github/workflows/clock.yml` (see `scripts/clock.py`) starts it on time through `workflow_dispatch`: `mode=close` at 4:31 PM New York time, and `mode=intraday` every 15 minutes in market hours. On a holiday in New York those runs show closes only. If GitHub starts a kick after 4:31 PM and the close has not run, the clock runs it at once. Each kick stays awake for 340 minutes and then starts the next one, so the clock runs around the clock and mornings don't wait on GitHub's schedule. That is 4 to 5 kicks a day. Schedules every 2 hours restart it if the chain ever breaks. Five scheduled evening passes (21:40, 22:30, 00:10, 02:00 and 04:00 UTC) are a backup, because GitHub often starts scheduled runs late. Each pass is safe to repeat.

A merge into `main` starts a close run at once, so the change is on the site about five minutes later. During market hours the next intraday run brings it. A failed test stops the run of a merge, and GitHub emails you. The site then keeps its last version until the next scheduled run.

Each name is read on its own from a chain of sources, and the first source with the latest closed session wins:

1. Yahoo chart API (query1), then the same API on query2
2. yfinance
3. Nasdaq quote API (US listings, ADRs and ETFs)
4. CoinGecko (Bitcoin)
5. ECB rates from Frankfurter for exchange rates. The Saudi riyal and the UAE dirham always use their fixed dollar rate

## How a value is worked out

Market cap is the share count times the close times the exchange rate. Every run works it out again from those three figures (see `scripts/worth.py`), so one bad reading is gone with the next good one. The value at the end of last year comes from the same three figures. Year-end values from before 2025 come from companiesmarketcap.com.

`data/facts.json` holds the facts that a person checks and enters:

- `blocks` splits the share count of a company with two listings that trade at different prices, such as ICBC in Shanghai and in Hong Kong. Each block counts at its own price. The entry with `null` takes the rest of the count. Update the fixed number when the company sells new shares in that market.
- `bars` holds year-end values in billions of dollars that replace wrong ones, for ICBC and TSMC. They were worked out by hand from the closes, the exchange rates and the listed shares of those years.
- `values` holds what a company was worth on a day, in billions of dollars, with the document that says so. International Holding Company needs it, because no free source sends its closes. A value stands until the next one. To renew it, add a line with the day of the close, the dollar value and the page you read it on.
- `home` names the currency of the home exchange, for a company that is followed through its US shares. The next section uses it. `USD` stands for a company that trades mostly in the United States.
- `float` gives the day a float was read, when that was not Dec 23, 2026. Lockups that end after that day are added to the float.
- `fix` corrects a single stored figure once. A newer reading of that figure stays.

## Why a value changed

A value moves with the share price, the number of shares and the exchange rate. `scripts/reasons.py` gives each of the three its part of the change in dollars, over 7 days, over 30 days, since the end of last year and over 12 months. A company that was listed later gets the time since its first close. The parts show on the page of the company, in its details on the main page, and in the Insights tab for all 100 companies together.

Each of the three multiplies the value by a factor, and the logarithms of the factors add up to the logarithm of the whole change. A part has the same share of the dollars as its factor has of that logarithm. That is why the parts add up and their order makes no difference. Amounts are whole steps of $10 million, and the largest part takes up what the rounding leaves over.

The US shares of a company from abroad follow the shares at home. Their price is worked out in the currency of the home exchange, so a weaker euro shows for SAP as it does for Siemens. When you follow a new company of this kind, add its currency to `home` in `data/facts.json`. A test fails when one is missing.

The part of the share count is only as good as the stored counts. A count that is wrong for one quarter end moves dollars between the price and the count. `data/shares.json` holds them, and "Stored data" below says where they come from. To correct one, look it up on the balance sheet of the report.

## The market read

The Insights tab opens with one sentence about the market, and it is made from the closes. The question behind it is always the same: is the Top 10 gaining or losing ground in the Top 50 and the Top 100? The code stands above `readHtml()` in `data/template.html`, and the reader picks 30 days, 3, 6 or 12 months.

The groups are always called Top 10, Top 50 and Top 100. Parts of them go by "ranks 11 to 50", "ranks 51 to 100" and "the rest of the Top 100". Three measures appear, and the page names the one it uses next to each figure:

- **Total market value** adds up the companies that hold the ranks on each day, so new listings such as SpaceX count. In 2026 the Top 10 rose 3.6% by this measure, and the Top 100 rose 13.2%.
- **Percentage of the Top 100** (and of the Top 50) divides the value of the Top 10 by the value of the larger group on the same day. In 2026 it fell from 48.1% to 44.1%.
- **Stock price** follows the companies that held the ranks on the first day of the period, in US dollars and without dividends. A company weighs as much as it was worth on that day. Today's ten largest are there because they rose, so a look back from today's list makes the Top 10 look better than it was. For the 30 days before December 31, 2026 that list gave a loss of 0.1%. The ten companies that led on December 1 lost 3.5%.

How the page decides:

- `headline()` compares the change in total market value of the Top 10 and the Top 50, such as "The Top 50 is growing faster than the Top 10". Less than 1% apart counts as a similar pace (0.5% over 30 days).
- `deck()` adds what happened to the percentage of the Top 100. A group is "expanding" or "contracting" from 0.2 points over 30 days and from 0.5 points over longer periods (`EDGE`), and "holding steady" below that. The words belong to the percentage only, because a group can gain value and contract at the same time.
- `checksOf()` holds the facts for and against the sentence, for example the result without the one company that moved the Top 10 the most. Each fact speaks for the Top 10, for the rest or for neither, and the page counts how many back the sentence. To add one, call `add()` with a name, a side and a text.
- Every month falls into one of four kinds: the Top 100 grows or shrinks, and the Top 10 makes up more or less of it.

The periods reach back to December 1, 2025, because the ranking is complete from that day on. The cards "Total change", "Breadth" and "What moved the total" use the stock price of the same groups for periods of 7 days or more. Over one day they follow today's 100 companies and count from the US close before, like the pages of the days.

## Which companies are followed

The page shows the 100 largest of the companies in `data/data.json`, so a company enters or leaves the list by itself. The run report names the ones that did, and it gives the value at rank 100.

`data/scan.json` names the next largest companies in the world, about 290 of them. Once a week a close run reads what each one is worth (see `scripts/scan.py`). When a company reaches 90% of the value at rank 100, the weekly check asks a person to follow it. A push to a branch also ranks all of these names on every close since December 1, 2025. The run report of that push lists the ones that were in the Top 100 on one of those days, because the past rankings miss them until someone adds them.

To follow one more company:

1. Add its row and its share count to `data/watch.json`, and its reports to `data/results.json`.
2. Write its profile into `data/profiles.json`, with an address for its page.
3. Give a US company a line in `data/sec.json`. For one from abroad that is followed through its US shares, enter its home currency under `home` in `data/facts.json`.
4. Take its name out of `data/scan.json`.

The next close run copies the row and the count into `data/data.json` and `data/shares.json`, and from then on it reads the company like any other.

## Sales, profit and the ratios

`data/results.json` holds the sales, the operating income and the net income of each company, as the company printed them and in its own currency. Every row has a first day, a last day and a link to its report. The top of `scripts/results.py` explains each field.

Every run turns these rows into the figures of the last 12 months: the last full year, plus the months of this year so far, minus the same months of last year. It then works out the P/E ratio, price to sales, the margins and the growth rates. Dividend yield and beta come from the daily closes and the dividends that Yahoo sends with them (see `scripts/ratios.py`).

To enter a new report, add its rows to the company's `p` list and its link to `u`, then put the place of that link at the end of each row. For a report on the first nine months of a year, add the nine months of this year and the same months of last year. The sum needs last year's months as they were printed at the time. If the new report shows them restated, keep the old rows under `first`. Then set `part` to 1, so that growth compares only the months of this year with the restated ones. The run report names each company whose 12 months ended more than 240 days ago.

`data/profiles.json` holds the head office, the chief executive and the number of employees, each with the page it was read from. The sector and the industry in it are labels of this site. It also holds the facts and the largest holdings of the 7 ETFs.

People edit both files and bot commits never touch them. Do not add data from a site whose terms forbid automated reading or reuse.

## New reports from the SEC

The SEC publishes the figures of each US report as data. The close run looks there for newer reports of the 94 companies in `data/sec.json` (see `scripts/filings.py`). It asks for a company from the 94th day after the end of its last report. It takes the same rows that a person would enter and stores them in `data/filings.json`. The run report lists every report that came in this way.

A report has to pass some checks before it goes in. The lines must hold the figures of the last report, and the quarters must add up. Net income has to agree with the earnings per share. A large jump in sales or in a margin stops a report, and so does a restatement of last year's months. We played back the 1,279 reports that these companies filed between July 2023 and December 2026. The checks took 1,230 of them. When a report fails, the older figures stay on the page and the run report names the company and the reason.

The newer report of the two files counts. If both have the same last day, `data/results.json` wins, so enter a report there to correct a wrong reading. A sentence for `why` goes there too, also for a report that the job has read.

`python scripts/filings.py data MU` prints the newest report that the SEC has for a company, with the result of the checks. It writes nothing.

The job calls itself `company-figures-reader/1.0`. The SEC asks programs to name a contact, and it answers this name without one today. If it stops doing so, add a repository secret with the name `SEC_CONTACT` that holds an email address. The job sends it to the SEC with each request and prints it nowhere.

## The weekly check

The other 74 companies need a person. Most of them report outside the United States, and the SEC's data on Citigroup and NextEra Energy comes months late. `python scripts/todo.py data` prints the work:

- reports that are out, with the ones that failed the checks above
- results days that have passed and that no source here confirms
- Top 100 companies that should report within three weeks, while their day here is only an expected one
- net incomes that need a sentence, which are losses and P/E ratios above 100 after a fall in profit
- unlock days that were estimates and are now less than two weeks away
- share counts that a person entered more than 92 days ago
- the value of International Holding Company, once it is more than two weeks old
- companies with a new report whose printed share count is not in `data/counts.json` yet
- companies that nobody follows yet and that came close to rank 100
- companies that came into the Top 100 this year or dropped out, as long as `data/years.json` has no sentence about them
- large moves of the last three weeks that have no reason in `data/news.json` yet
- large moves after results that have no reason in `data/earnings.json` yet

Work through it in this order:

1. Open each report on the company's own site or on the site of its regulator. Read the lines that `names` in `data/results.json` gives.
2. Add the rows and the link as described under "Sales, profit and the ratios".
3. Enter the day of each of these reports into `data/earnings.json`, and the next day as well once the company has announced it. Past days stay in the file, because the page shows the move after each of them.
4. Write the sentences for `why` from what the report says.
5. Compare each estimated unlock day with the company's own report, then correct it in `data/shares.json`.
6. Look up the newest count of each company on the list of share counts. Put it and its day into `now`, and the source into `own`. For a company without daily closes, add its newest value to `values` in `data/facts.json`.
7. Copy the share count from the first page of each new report on that list into `data/counts.json`, as "How each number is made" describes.
8. Add the companies that came close, as "Which companies are followed" describes.
9. Find out why each of the companies that came in or dropped out moved, and write one sentence with its source into `data/years.json`.
10. Look up the reason of each large move on the last list, and write it with its source into `data/news.json`. Leave out prices and percentages, because the feed shows this sentence too.
11. Do the same for each large move after results. That sentence goes into `why` in `data/earnings.json`, and it names no percentage.
12. If a figure on the site was wrong, add a line to `data/corrections.json`.
13. Run `python -m pytest -q tests`, push a branch and read the figures of these companies in the run report.

## The cut line and its log

The Cut line tab shows the company at rank 100 and the ones near it. Below them it lists every company that entered or left the Top 100. `data/log.json` keeps that record with one row for each US close, and the page draws from it (see `scripts/cutline.py`).

A close run adds the row of the day. It also works the two latest rows out again, because a price that failed or came late is there by the next run. Older rows stay as they are when a share count is corrected later.

The log starts at the Dec 1, 2025 close, and every company that was in the Top 100 on a day since then is followed here. The site began to write the log on Dec 29, 2026. Every close run works the rows before that day out again from the stored closes and share counts, so a correction reaches them. To start the log over, delete the file, and the next close run builds it again.

## The unlock calendar

The Unlocks tab puts the share issues and lockup releases of `data/shares.json` in date order and works out what each one is worth. Every run also writes them to `data/site/unlocks.ics` (see `scripts/unlocks.py`), and a calendar app can subscribe to that address. An event goes into the calendar when its day and its number of shares are known. The file holds no market prices, because the price source does not allow a download of them.

The same events have a page of their own at https://top100marketcap.com/unlocks/ (see `scripts/agenda.py`). Every run makes it again, and its text is in the file itself, so that a search engine can read it and a person can share it. The tab can go back to an earlier date, and the page always shows the latest one. Both follow the same rules, so a change to a rule in `renderUnl()` of `data/template.html` belongs into `scripts/agenda.py` as well. Each day has an address, such as `/unlocks/#on-2027-01-05`, and the events in the calendar file link to it.

To add an event, write it into the `ev` list of the company in `data/shares.json`. The top of `scripts/shares.py` explains each field. A day that depends on an earnings report gets `"e": 1` and a label such as "About Feb 18, 2027". When the report is out, enter the true day and take the label and the mark away. Until then the event stays on top of the Unlocks list, and its shares count in the float from the estimated day on.

## The earnings calendar

https://top100marketcap.com/earnings/ shows when each company reports next and how its share price moved after its last results (see `scripts/season.py`). Each company page has a part with the same days, and so do the panels of the main page. Every run also writes `data/site/earnings.ics` with the days of the Top 100, and a calendar app can subscribe to it. That file holds no price and no percentage, because the price source does not allow a download of them.

The days come from two files, and the top of `scripts/earnings.py` explains each field.

- People edit `data/earnings.json`. It holds every day that a company has announced and the past days of the companies that do not file with the SEC. Each day has a link to its source. Bot commits never touch this file.
- The close run writes `data/releases.json`. A US company sends its results to the SEC on the same day, with form 8-K and item 2.02. The run looks for this form around the day on which the results are due. Its time stamp tells if the results came before, during or after the trading hours.

A company that has not announced its next day gets an expected one, and the pages write "About" in front of it. The rule takes the day of a year before and adds 364 days, which gives the same weekday. We tried it on 341 reports of 2026. It found the exact day in 57% of the cases, and 94% came within a week of it. A company that is new on the market has no day of a year before, so the page lists its name without a day.

The move after the results compares the first close that knows them with the close before it, in the currency of the share. When results come after the close of trading, that is the close of the next day.

To correct a day that the job has read, change its row in `data/releases.json`. The job leaves a stored row alone, apart from a row that ends with a 1. Such a row waits for the quarterly or annual report that confirms it.

## A page for each company

Every run also makes a page for each company that is followed, such as https://top100marketcap.com/nvidia/ (see `scripts/pages.py`). Its text and its charts are in the file itself, so a search engine can read them without running a script. `data/company.html` is the template. It takes its colors, its fonts and the logo of the site from `data/template.html`, so a change there reaches both.

The address is `page` in `data/profiles.json`. Leave it as it is once the page is online, because other sites link to it. An address with a ticker, such as top100marketcap.com/NVDA, ends at `404.html`. That page looks the ticker up in `names.json` and opens the right address.

`scripts/cards.py` draws the picture that a shared link shows. It needs the package in `scripts/cards.txt` and the fonts in `data/fonts`. If either one fails, the pages still go online and their links show `og.png`. To update the package, change its version and both hashes. PyPI shows the hash of each file.

The folders of the pages stay out of the repository, because every run makes them again. `sitemap.xml` lists the pages for search engines.

## A page for each close and each year

Every run also makes a page for each US close since December 1, 2025 (see `scripts/days.py`). It lists the 100 largest companies of that day with their values, and it names the ones that came in or dropped out. The page of a year has a light for each close, green when the 100 companies gained and red when they lost. Below the lights stand the companies that came into the Top 100 since the end of the year before, the ones that dropped out, and the ten largest at the end of every month. The page of 2027 starts by itself with the first close in January.

These pages come from the stored closes and share counts, and every run works them out again. A share count that is corrected later therefore changes an old page too, while the log on the Cut line tab keeps what was known on the day.

`data/years.json` holds the sentences about the moves:

```json
{"2026": {"notes": {"NVO": ["One sentence that says why.", "https://address-of-the-source"]}}}
```

A company without a sentence shows only what its price, its share count and the exchange rate did. In a running year the weekly check waits until a company has been on its side of the line for 20 closes. In January it asks for the ones that are left.

The change of a day counts from the US close before. An exchange that was closed adds no change, and a move on a day on which only New York was closed counts at the next US close. Three places follow this rule together: `read()` in `scripts/days.py`, `chgOf()` in `data/template.html` and `since_close()` in `scripts/refresh.py`.

The style and the script of these pages are in `data/days.html`. A page of a company shows its past ranks and links to the days, and the date picker on the main page leads to them as well.

## The daily note

After each US close the site says in a few sentences what changed that day (see `scripts/notes.py`). The newest headline stands at the top of the main page. https://top100marketcap.com/daily/ shows the whole note and the ones of the weeks before, and the page of each day carries its own.

A program writes the notes from the stored closes and share counts, and every run works all of them out again. A close offers many facts: a change of ranks, a trillion line that a company crossed, a large loss, an industry with an unusual day. The program counts how rare each fact was on the closes before, and the rarest one becomes the headline. `WEIGHT` says how much each kind of fact matters to a reader.

`data/news.json` holds the reasons of large moves:

```json
{"2026-11-23": ["What happened, in one sentence.", "https://address-of-the-source"]}
```

https://top100marketcap.com/feed.xml has the notes of the last 20 closes for news readers, Slack and mail services (see `scripts/daily.py`). Each one keeps its address and its time, so nobody gets it twice. The value and the change of a single company stay out of the feed, because Yahoo does not let others pass its data on. Sums of many companies and round limits such as $2 trillion are in it. A new kind of fact therefore needs a second text for the feed, and `tests/test_daily.py` looks for such figures in every note.

The run draws a picture for each of the last 30 closes and for the ten days that stood out most. A shared link to any other day shows the picture of its year. The style of the page is in `data/daily.html`.

## How each number is made

https://top100marketcap.com/method/ writes out the calculation of every company that is followed: share count, price, exchange rate and market cap, each with its source (see `scripts/method.py`). `/method/#nvidia` opens with NVIDIA. Below it stand the rules, the sources, the schedule, the corrections and the limits. Their texts are in `scripts/method.py`, so a change to a rule of the site belongs there too. The style and the script are in `data/method.html`.

`data/corrections.json` lists every correction, the newest one first. Add one when a figure on the site was wrong and is now right:

```json
{"d": "2026-12-24", "t": "Bitcoin", "x": "What was wrong, and why.",
 "what": "Price at the close of Dec 23, 2026", "r": [["Bitcoin", "$48,306", "$46,999"]]}
```

`d` is the day on which the right figure went online. `what` and `r` can stay out. A row of `r` holds a ticker or a plain name, the old figure and the right one.

`data/counts.json` holds the share counts as the companies print them, with the day, the place in the report and the link (see `scripts/counts.py`). The ranking does not use them. The page of a company puts the newest one next to the count that the ranking uses, so a reader can compare the two. The close run adds the counts of every new report that it reads at the SEC, and it leaves out a count that does not fit the stored one. A person enters the rest, for example those of a company with several kinds of shares.

## Files to reuse

https://top100marketcap.com/data/ offers seven tables as CSV and as JSON (see `scripts/files.py`): the ranks of every US close, the entries and exits, the printed share counts, sales and profit, the results days, the share events, and facts about each company. Every run writes them again under the same addresses. `tables()` describes each table once, and the files, the page, `datapackage.json` and the facts for search engines all follow from there. Keep the names of the files and of the columns, because other people build on them. A new column goes to the end.

The files are under the licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Anyone may copy, change and sell them when they name top100marketcap.com, link to it and say what they changed. The licence holds for these files only. It does not cover the code, the logos or the prices on the pages.

No file holds a price or a value in dollars, because Yahoo does not let others pass its data on. For the same reason the share counts in the files come from `data/counts.json`, and the float stays out. Before you add a column, check where its figures come from.

The same run writes `llms.txt`, a short map of the site for AI assistants.

## Search engines and assistants

The main page draws its table with a script. Most assistants and some search engines run no scripts, so every run also writes the 100 rows, a short text about them and a few facts for search engines into the page (see `scripts/found.py`). The script then draws over those rows. When you change a column in `renderTable()` of `data/template.html`, change `table()` in `scripts/found.py` too.

When a new close is online, the close run sends the addresses of the pages that it changed to IndexNow. That service passes them on to Bing, Yandex, Naver and others, so they read the new pages soon. The message holds no other data. It carries a key, and the search engines compare it with the file of the same name at the top of the site. Google takes no part in IndexNow and reads `sitemap.xml`.

GoatCounter counts the visits. `COUNTER` in `scripts/found.py` is the name of the account, and the numbers are at https://top100.goatcounter.com. Every page says at its end that it counts. With an empty name the pages count nobody.

The script of the counter is pinned to one version by its fingerprint (`SCRIPT` and `PRINT`), and a browser refuses the file when somebody has changed it. It runs on top100marketcap.com only, so a copy of a page elsewhere counts nobody. Each tab and each company that a visitor opens on the main page counts under an address such as `/#unlocks`.

## Design

The look lives in the style block of `data/template.html`. Headlines use Anybody, all other text uses Archivo. Yellow marks the logo and whatever is selected. Green and red always mean up and down.

In Anybody the letter h stands 16% taller than a capital or a figure, and a word like "The" looked broken at large sizes. Headlines therefore use `--head`. It is the same font with larger capitals and figures, and `size-adjust` in the style block sets by how much. `scripts/cards.py` does the same for the pictures of shared links (`TALL`). Ranks, the year and the letters in place of a logo stand alone, so they keep `--display`. Leave the letter-spacing of words in a headline at zero or above, otherwise the T runs into the h.

Logos: `data/logos.json` holds one SVG per ticker under `svg`, and where it came from under `from`. To add or change one, put the SVG text or a `data:image/webp;base64,` address under the ticker. A name without a logo shows its first letter. `data/site/og.png` is the picture for a link to the main page.

## Stored data

Past closes: `data/history.json` keeps every daily close since Oct 31, 2025 (see `scripts/history.py`). The page reads it for the date picker and for the dates in Compare. A close run fills any missing days by itself. A past market cap is that day's close times the share count on that day.

Share counts: `data/shares.json` holds quarter-end counts, the latest count, the float, the fully diluted count and the list of issues and unlocks for each company (see `scripts/shares.py`). The close run reads the counts again once a week. A new count more than 3% away from the stored one is used only when the latest quarter-end report confirms it, and the run report says so. A share split shows up in the closes first: when a source divides its earlier closes by 4, the stored counts are multiplied by 4 in the same run. Issues and unlocks are added by hand, each with a source link.

Yahoo now and then gives a new quarter the count of the report before. So when the close run reads a new US report at the SEC, it also takes the number of shares on the last day of that report from the balance sheet, and this count replaces Yahoo's. The same line has to agree with the stored count one report earlier. Companies with several share classes fail that check and keep Yahoo's count.

`tr` holds the shares that a trust of the company keeps for its staff, such as 50 million at Eli Lilly and 86 million at Tencent. The company counts them in its reports and announcements. Yahoo leaves them out, and the run adds them to each reading.

`own` marks a count that a person has entered because Yahoo's was old. It names the count it replaces, says where the new one comes from and links to the source, and both pages show that next to the count. The run keeps such a count while Yahoo's reading is closer to the old number, for at most 120 days.

Checks:

- A bar from a session that has not closed is ignored, so a run in market hours never stores an intraday price.
- When a source skips a session, the stored close fills the gap, so a 1-day move never covers two days.
- A move is measured inside one source, so two providers' price levels never mix.
- A move above 25% needs a second source to agree within 2%. An exchange rate that moves more than 3% needs one too. A jump that lasts for a second session is used without one. The price of a second listing, such as ICBC in Shanghai, always waits for that second session.
- `data/site/coverage.json` records how many of the Top 100 are current. A close run fails, and GitHub emails you, when fewer than 95 are or when pages of companies or of days, the earnings page, the files or the method page are missing.

Tests: `python -m pytest tests` (offline, no network). A push to any branch other than `main` runs the tests and then a dry run against the live sources. A failed test stops that run. The dry run publishes nothing, so its annotations list the P/E ratio, the yield and the beta of every name. In a daily run a failed test only warns, because some tests read the stored data, which changes every day. `REFRESH_SKIP=yahoo,yahoo2` rehearses an outage.
