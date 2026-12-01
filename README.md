# Tech Stock Tracker

[![Tests](https://github.com/JeffBrown003/data-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/JeffBrown003/data-tracker/actions/workflows/tests.yml)
[![Daily run](https://github.com/JeffBrown003/data-tracker/actions/workflows/daily.yml/badge.svg)](https://github.com/JeffBrown003/data-tracker/actions/workflows/daily.yml)
[![Deploy site](https://github.com/JeffBrown003/data-tracker/actions/workflows/pages.yml/badge.svg)](https://github.com/JeffBrown003/data-tracker/actions/workflows/pages.yml)

**Live site:** https://jeffbrown003.github.io/data-tracker/

Every day, on its own, this tool downloads the latest quotes and headlines for **25 tech stocks
and ETFs** from three sources and saves the raw responses. It rebuilds a one-row-per-item-per-day history
from those raw files, writes a status file, and opens a GitHub Issue listing the biggest moves.
It then publishes everything to an installable website that works offline.

| | |
|---|---|
| Items | 21 stocks (Mega-cap, Semiconductors, Software, Internet) + 4 benchmark ETFs |
| Key (`item_id`) | the ticker symbol, e.g. `NVDA` |
| Numeric values | 13 per item (price, previous close, change $, change %, day high/low, volume, 52-week high/low, % below 52-week high, 5-day and 1-month return, headline count) |
| Sources | 3 (Yahoo Finance quotes primary, Nasdaq quotes fallback, Yahoo Finance news), no login or API key |
| Schedule | GitHub Actions, daily at 21:45 UTC (after the 4 pm ET close), with backup runs at 23:30 and 14:15 UTC (GitHub can delay scheduled runs by hours; a later run the same day replaces that day) |

## Items tracked

| Category | Tickers |
|---|---|
| Mega-cap | AAPL, MSFT, NVDA, GOOGL, AMZN, META, TSLA |
| Semiconductors | AVGO, AMD, INTC, QCOM, TSM, MU |
| Software | ORCL, CRM, ADBE, NOW, PLTR |
| Internet | NFLX, UBER, SHOP |
| ETF (benchmarks) | QQQ (Nasdaq-100), SPY (S&P 500), SOXX (semiconductors), XLK (tech sector) |

Names and categories come from `tracker/config.py`, so they are the same every day.

## Sources

| Name | Format | URL | What is kept |
|---|---|---|---|
| `yahoo` | JSON | `https://query1.finance.yahoo.com/v7/finance/spark?symbols=…&range=1mo&interval=1d` | Only the 25 tracked tickers are requested (two requests of ≤ 20 symbols): the latest quote plus about one month of daily closes. The raw file is a JSON array holding the two responses exactly as returned. |
| `nasdaq` | JSON | `https://api.nasdaq.com/api/quote/<TICKER>/info?assetclass=stocks\|etf` | One request per tracked ticker, so only those are downloaded. The raw file is a JSON object `{ticker: response}`. |
| `yahoo_news` | JSON | `https://query1.finance.yahoo.com/v1/finance/search?q=<TICKER>&newsCount=8&quotesCount=0` | One request per tracked ticker for its 8 latest headlines. The raw file is `{ticker: response}`. Related tickers we don't track are dropped. |

**Priority / fallback.** For each item and day, the build uses the first source in priority
order (`yahoo`, then `nasdaq`) that reported the item. If Yahoo fails or misses a ticker, Nasdaq
fills it in, and the `source` column says which source supplied each row. Nasdaq does not report
the day high/low, the 52-week range or the monthly closes, so those columns are empty on rows that
come from Nasdaq. The news source never creates rows. It only fills `news_count` on the rows
the quote sources made, so a news failure leaves `news_count` empty and changes nothing else.

## History file: `data/history.csv`

One row per item per day, sorted by `date`, then `item_id`. A value a source does not report is left empty.

| Column | Meaning | Unit |
|---|---|---|
| `date` | UTC date of the pipeline run that downloaded the data | YYYY-MM-DD |
| `item_id` | Ticker symbol, the key that lines items up across days | text |
| `item` | Company / fund name | text |
| `source` | Source that supplied this row (`yahoo` or `nasdaq`) | text |
| `category` | Mega-cap, Semiconductors, Software, Internet, or ETF | text |
| `price_usd` | Latest regular-session price (the close, after 4 pm ET) | US dollars |
| `prev_close_usd` | Previous session's closing price | US dollars |
| `change_usd` | `price_usd − prev_close_usd` (from the source when given) | US dollars |
| `change_pct` | Session change as reported by the source | percent |
| `day_high_usd` | Session high | US dollars |
| `day_low_usd` | Session low | US dollars |
| `volume_shares` | Shares traded in the session | shares |
| `week52_high_usd` | 52-week high | US dollars |
| `week52_low_usd` | 52-week low | US dollars |
| `pct_below_52w_high` | `(week52_high_usd − price_usd) / week52_high_usd × 100` | percent |
| `return_5d_pct` | `(price_usd − close 5 sessions earlier) / that close × 100`, from the closes in the Yahoo response | percent |
| `return_1mo_pct` | `(price_usd − first close in the one-month window) / that close × 100` (needs ≥ 15 closes) | percent |
| `news_count` | Headlines for the ticker (of the 8 returned) published on the run date or the day before (UTC) | headlines |
| `market_date` | Trading date the price belongs to (US Eastern). On weekends and holidays it stays on the last trading day. | YYYY-MM-DD |

Markets are closed on weekends and holidays, so those days repeat the last close. `market_date`
shows this, and the move rule correctly reports no change.

### Rebuild the history from the raw files

```bash
python -m tracker.build
```

This reads only `data/raw/*/*.gz` (plus the rules in `tracker/config.py`) and rewrites
`data/history.csv`, `data/status.json`, and two derived files for the site: `data/news.json`
(headlines from the latest news raw file, de-duplicated) and `data/sparks.json` (about a month of
daily closes per item from the latest Yahoo raw file). Running it again produces a byte-identical file, and
changing a rule applies to every day. The daily workflow runs this command after each run and
checks that the file comes out the same.

## Status file: `data/status.json`

| Key | Meaning |
|---|---|
| `run_time` | UTC time of the latest run |
| `first_run_date` | Date of the earliest raw file |
| `days_with_success` | Number of different dates with a raw file |
| `items` | Number of items in the latest run |
| `new_today` / `gone_today` | Tickers that appeared / disappeared versus the previous date |
| `sources` | One entry per source: `name`, `ok`, `count` (items it returned), plus `format`, `used_for` (rows it supplied) and `error` when it failed |
| `latest_date`, `previous_date` | The two dates the moves compare |

Every source's result on every run (success or failure) is also appended to `data/run_log.jsonl`.

## Move rule (used by the issue and the Today page)

For every item present on **both** the latest date and the previous date in the history:

> **move = (price_usd today − price_usd previous date) ÷ price_usd previous date × 100**

Items are ranked by the **absolute** move (ties broken alphabetically by ticker), and the
**top 10** nonzero moves are listed with their old and new prices. Items that appeared or
disappeared are listed separately. On a day with no changes (weekends, holidays), the issue is
still opened and says so.

## The daily pipeline

`python -m tracker.run`, run by `.github/workflows/daily.yml`:

1. Calls every source and saves its response, gzipped and in the format it came in, to
   `data/raw/<date>/<source>.json.gz`. A failing source does not stop the run. It writes no raw
   file, and its error is recorded in `status.json` and `run_log.jsonl`.
2. Rebuilds `data/history.csv` from the raw files.
3. Writes `data/status.json`.
4. Opens a GitHub Issue titled with the date (label `daily-report`) listing the biggest moves,
   the top 3 winners and losers, new and gone items, the 5 latest headlines and source status,
   and closes the previous day's issue.
5. The workflow commits `data/` and deploys the site.

**A second run on the same day** overwrites that day's raw file for each source that succeeds,
rebuilds the history (the date appears once), and updates that day's issue instead of opening
another. If a source fails on the second run, the earlier successful file from that day is kept,
so a later failure does not erase good data.

## Website

The site loads `data/history.csv` and `data/status.json` and does all calculations in the browser.

- **Today** (`index.html`): a scrolling ticker tape and a **market mood** hero with a 0–100
  gauge. The score is `50 + 60 × (share of stocks up − 0.5) + 8 × average % move`, clamped, and
  the page's "aura" background shifts blue/teal when the market is bullish and red/orange when
  it is bearish. Below that: **top winners and losers** with one-month sparklines, **best
  trends** (strongest/weakest one-month momentum, up-days, 20-day average, win streaks, distance
  from the 52-week high), the latest **headlines**, the biggest moves (same rule as the issue),
  pipeline status (last run, every source, the counts from the status file), a heat-map by
  category, and a table of the latest values with the change since the previous run.
- **Browse** (`browse.html`): filters for category, source, direction and a price range, a
  search box for names and tickers, sorting up and down by every numeric column (headers or
  menu), and a ☆ star on every item that saves it to a shortlist in `localStorage`, so it is
  still there after a reload.
- **Trends** (`trends.html`): an indexed price chart plus one chart for each of the 13 numeric
  values over the days, with an item picker (up to 8 items, presets, and your shortlist). It
  also has ten findings, each with a heading that states the finding, a paragraph with the
  numbers and how they're computed, a chart, and a table of the numbers:
  best/worst since the first run, the biggest one-day move, intraday range, distance from the
  52-week high, category performance, market breadth, stocks vs. benchmark ETFs, day-to-day
  volatility, one-month momentum (and which items are turning against it), and news coverage
  vs. the size of price moves (Pearson correlation).
- **News** (`news.html`, extra page): every saved headline with its thumbnail, publisher, age
  and the tickers it mentions (with each ticker's last move), plus a chart of headlines per
  ticker. It has search, ticker, tone and shortlist filters. **Tone** is a simple keyword score
  (bullish words such as *beat, surge, upgrade* minus bearish words such as *falls, cut,
  lawsuit*), labelled as such; it is not investment advice.
- **Installable / offline**: `manifest.webmanifest` + `sw.js`. Online, pages and data are
  fetched from the network (and saved). Offline, the app still opens and shows the last data it
  loaded, with a banner saying so. Light and dark themes are available.

## Tests

```bash
pip install -r requirements.txt
python -m pytest -v
```

`tests/test_tracker.py` covers converting each source (real saved responses in `tests/fixtures/`)
to the common columns, the 5-day/1-month returns, the news-count window, headline
de-duplication, news never creating rows, a failed news source, the derived news/sparkline files, the fallback between sources, sorting, empty values, the history being
reproducible, a rule change applying to every day, the status counts, a failed source not
stopping the run, **a second run on the same day**, and the move rule (ranking, ties, top N,
appeared/disappeared, the no-change day). `.github/workflows/tests.yml` runs them on every push.

## Files

| Path | What it does |
|---|---|
| `tracker/config.py` | The items (tickers, names, categories), the sources in priority order, the history columns, and the move-rule size |
| `tracker/sources.py` | Downloads each source (`fetch_*`) and converts its raw response to the common columns (`parse_*`) |
| `tracker/build.py` | Builds `history.csv` from the raw files and computes `status.json` (`python -m tracker.build`) |
| `tracker/moves.py` | The move rule and the text of the daily issue |
| `tracker/issues.py` | Opens or updates today's GitHub Issue and closes the previous one (GitHub REST API) |
| `tracker/run.py` | The daily pipeline: fetch → raw files → history → status → issue (`python -m tracker.run`) |
| `tests/test_tracker.py` | The pytest suite |
| `tests/fixtures/*.json.gz` | Real responses from each source, used by the tests |
| `.github/workflows/daily.yml` | Daily schedule: runs the pipeline, checks the rebuild, commits `data/`, deploys the site |
| `.github/workflows/tests.yml` | Runs the tests on every push |
| `.github/workflows/pages.yml` | Deploys the site to GitHub Pages |
| `data/raw/<date>/<source>.json.gz` | Raw responses, exactly as downloaded, gzipped |
| `data/history.csv` | The history (one row per item per day) |
| `data/status.json` | Status of the latest run |
| `data/run_log.jsonl` | Every source's result on every run |
| `index.html`, `browse.html`, `trends.html` | The three required pages |
| `news.html` | Extra page: headlines, tone, and coverage per ticker |
| `data/news.json` | Latest headlines (derived from the latest news raw file by the build) |
| `data/sparks.json` | One month of daily closes per item (derived from the latest Yahoo raw file by the build) |
| `assets/app.js` | Shared code: navigation, CSV parsing, data loading, the move rule, market mood and aura, sparklines, headline tone, ticker tape, shortlist, theme, install, service-worker registration |
| `assets/style.css` | The shared fonts and colors (light and dark), aura background and glass cards |
| `assets/vendor/chart.umd.min.js` | Chart.js 4.4.1, stored locally so the charts work offline |
| `manifest.webmanifest` | Web app manifest (makes the site installable) |
| `sw.js` | Service worker (offline support) |
| `icons/` | App icons (192, 512, maskable 512) |
| `tools/make_icons.py` | Draws the icons with the Python standard library |
| `requirements.txt` | Test dependency (pytest); the pipeline itself uses only the standard library |
| `pytest.ini` | pytest settings |
| `.nojekyll` | Serves the files as-is on GitHub Pages |

## Run it locally

```bash
python -m tracker.run --no-issue   # fetch today's data and rebuild (no GitHub Issue)
python -m tracker.build            # rebuild history + status from raw files only
python -m http.server              # then open http://localhost:8000
```

*Built with Claude Code for Financial Data Analytics. Market data is for coursework, not investment advice.*
