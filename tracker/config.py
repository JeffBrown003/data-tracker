"""What the tracker follows: the items (tickers) and the sources, in priority order."""

# item_id -> (display name, category). The ticker symbol is the key that lines
# up an item from one day to the next.
ITEMS = {
    # Mega-cap platforms
    "AAPL": ("Apple", "Mega-cap"),
    "MSFT": ("Microsoft", "Mega-cap"),
    "NVDA": ("NVIDIA", "Mega-cap"),
    "GOOGL": ("Alphabet (Class A)", "Mega-cap"),
    "AMZN": ("Amazon", "Mega-cap"),
    "META": ("Meta Platforms", "Mega-cap"),
    "TSLA": ("Tesla", "Mega-cap"),
    # Semiconductors
    "AVGO": ("Broadcom", "Semiconductors"),
    "AMD": ("Advanced Micro Devices", "Semiconductors"),
    "INTC": ("Intel", "Semiconductors"),
    "QCOM": ("Qualcomm", "Semiconductors"),
    "TSM": ("Taiwan Semiconductor (ADR)", "Semiconductors"),
    "MU": ("Micron Technology", "Semiconductors"),
    # Software
    "ORCL": ("Oracle", "Software"),
    "CRM": ("Salesforce", "Software"),
    "ADBE": ("Adobe", "Software"),
    "NOW": ("ServiceNow", "Software"),
    "PLTR": ("Palantir", "Software"),
    # Internet
    "NFLX": ("Netflix", "Internet"),
    "UBER": ("Uber", "Internet"),
    "SHOP": ("Shopify", "Internet"),
    # Benchmarks (ETFs)
    "QQQ": ("Invesco QQQ (Nasdaq-100)", "ETF"),
    "SPY": ("SPDR S&P 500", "ETF"),
    "SOXX": ("iShares Semiconductor", "ETF"),
    "XLK": ("Technology Select Sector SPDR", "ETF"),
}

# Sources. "quotes" sources are in priority order: for each item and day the
# build uses the first one that reported it; later ones are fallbacks.
# "news" sources add the news_count column to the rows the quotes made.
SOURCES = [
    {"name": "yahoo", "format": "json", "kind": "quotes"},
    {"name": "nasdaq", "format": "json", "kind": "quotes"},
    {"name": "yahoo_news", "format": "json", "kind": "news"},
]

# Columns of data/history.csv, in order. The first four are fixed by the spec.
COLUMNS = [
    "date",
    "item_id",
    "item",
    "source",
    "category",
    "price_usd",
    "prev_close_usd",
    "change_usd",
    "change_pct",
    "day_high_usd",
    "day_low_usd",
    "volume_shares",
    "week52_high_usd",
    "week52_low_usd",
    "pct_below_52w_high",
    "return_5d_pct",
    "return_1mo_pct",
    "news_count",
    "market_date",
]

NUMERIC_COLUMNS = [
    "price_usd",
    "prev_close_usd",
    "change_usd",
    "change_pct",
    "day_high_usd",
    "day_low_usd",
    "volume_shares",
    "week52_high_usd",
    "week52_low_usd",
    "pct_below_52w_high",
    "return_5d_pct",
    "return_1mo_pct",
    "news_count",
]

# Move rule: the issue lists this many items, ranked by absolute % change in
# price_usd since the previous date in the history.
TOP_MOVES = 10

# A headline counts toward news_count on a date if it was published on that
# UTC date or the day before (a 2-day window ending on the run date).
NEWS_WINDOW_DAYS = 2
# Headlines requested per ticker from the news source.
NEWS_PER_TICKER = 8
