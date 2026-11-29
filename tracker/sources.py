"""Download and parse each source.

Every source has two functions:
  fetch_<name>(symbols) -> bytes   the raw response, saved as-is (gzipped)
  parse_<name>(raw: bytes, date) -> {item_id: {column: value}}
(date is the UTC run date of the raw file; only the news parser uses it.)

Parsers keep only the tracked tickers and convert values to the common
columns. A value a source does not report is left out (empty in the CSV).
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from datetime import datetime, timezone

from .config import ITEMS, NEWS_PER_TICKER, NEWS_WINDOW_DAYS

UA = "Mozilla/5.0 (compatible; data-tracker/1.0; student project)"
NY_OFFSET_FALLBACK = -5 * 3600


def _get(url: str, timeout: int = 30, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return resp.read()


def _num(x):
    """Parse numbers like '$1,234.50', '+2.3%', '1,000', 3.2 -> float, else None."""
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = re.sub(r"[$,%+\s]", "", str(x))
    if s in ("", "N/A", "NA", "-", "--"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _derive(row: dict) -> dict:
    """Fill change/prev close/52w distance from whatever the source gave."""
    p, prev, chg = row.get("price_usd"), row.get("prev_close_usd"), row.get("change_usd")
    if p is not None and prev is None and chg is not None:
        prev = row["prev_close_usd"] = p - chg
    if p is not None and prev is not None:
        if chg is None:
            row["change_usd"] = p - prev
        if row.get("change_pct") is None and prev:
            row["change_pct"] = (p - prev) / prev * 100
    hi = row.get("week52_high_usd")
    if p is not None and hi:
        row["pct_below_52w_high"] = (hi - p) / hi * 100
    return row


# ---------------------------------------------------------------- Yahoo ----
YAHOO_URL = "https://query1.finance.yahoo.com/v7/finance/spark?symbols={}&range=1mo&interval=1d"


def fetch_yahoo(symbols: list[str]) -> bytes:
    """Yahoo allows 20 symbols per request; the raw file is a JSON list of the
    responses, one per request, exactly as returned."""
    parts = []
    for i in range(0, len(symbols), 20):
        chunk = ",".join(symbols[i:i + 20])
        parts.append(json.loads(_get(YAHOO_URL.format(chunk))))
    return json.dumps(parts).encode()


def _yahoo_results(raw: bytes):
    for part in json.loads(raw):
        for res in (part.get("spark") or {}).get("result") or []:
            if res.get("symbol") in ITEMS and res.get("response"):
                yield res["symbol"], res["response"][0]


def yahoo_closes(raw: bytes) -> dict:
    """{item_id: [[YYYY-MM-DD, close], ...]} - the daily closes in the response
    (about one month), for sparklines."""
    out = {}
    for sym, r in _yahoo_results(raw):
        meta = r.get("meta") or {}
        off = meta.get("gmtoffset", NY_OFFSET_FALLBACK)
        closes = (((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
        pts = [[datetime.fromtimestamp(t + off, timezone.utc).strftime("%Y-%m-%d"), round(c, 4)]
               for t, c in zip(r.get("timestamp") or [], closes) if c is not None]
        if pts:
            out[sym] = pts
    return out


def parse_yahoo(raw: bytes, date: str | None = None) -> dict:
    out = {}
    for part in json.loads(raw):
        for res in (part.get("spark") or {}).get("result") or []:
            sym = res.get("symbol")
            if sym not in ITEMS or not res.get("response"):
                continue
            r = res["response"][0]
            meta = r.get("meta") or {}
            closes = [c for c in (((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
                      if c is not None]
            row = {
                "price_usd": _num(meta.get("regularMarketPrice")),
                "day_high_usd": _num(meta.get("regularMarketDayHigh")),
                "day_low_usd": _num(meta.get("regularMarketDayLow")),
                "volume_shares": _num(meta.get("regularMarketVolume")),
                "week52_high_usd": _num(meta.get("fiftyTwoWeekHigh")),
                "week52_low_usd": _num(meta.get("fiftyTwoWeekLow")),
                "change_pct": _num(meta.get("regularMarketChangePercent")),
            }
            if len(closes) >= 2:
                row["prev_close_usd"] = float(closes[-2])
            price = row["price_usd"]
            if price is not None and len(closes) >= 6 and closes[-6]:
                row["return_5d_pct"] = (price - closes[-6]) / closes[-6] * 100
            if price is not None and len(closes) >= 15 and closes[0]:
                row["return_1mo_pct"] = (price - closes[0]) / closes[0] * 100
            t = meta.get("regularMarketTime")
            if t:
                off = meta.get("gmtoffset", NY_OFFSET_FALLBACK)
                row["market_date"] = datetime.fromtimestamp(t + off, timezone.utc).strftime("%Y-%m-%d")
            if row["price_usd"] is None:
                continue
            out[sym] = _derive({k: v for k, v in row.items() if v is not None})
    return out


# --------------------------------------------------------------- Nasdaq ----
NASDAQ_URL = "https://api.nasdaq.com/api/quote/{}/info?assetclass={}"


def fetch_nasdaq(symbols: list[str]) -> bytes:
    """One request per tracked symbol (so only what we track is requested);
    the raw file is a JSON object {symbol: response}."""
    parts = {}
    errors = 0
    for sym in symbols:
        cls = "etf" if ITEMS[sym][1] == "ETF" else "stocks"
        try:
            parts[sym] = json.loads(_get(NASDAQ_URL.format(sym, cls), timeout=20))
        except Exception as e:  # keep going; one bad symbol is not a failed source
            errors += 1
            parts[sym] = {"error": str(e)}
        time.sleep(0.3)
    if errors == len(symbols):
        raise RuntimeError("every Nasdaq request failed")
    return json.dumps(parts).encode()


def parse_nasdaq(raw: bytes, date: str | None = None) -> dict:
    out = {}
    for sym, resp in json.loads(raw).items():
        if sym not in ITEMS:
            continue
        pd_ = ((resp or {}).get("data") or {}).get("primaryData") or {}
        price = _num(pd_.get("lastSalePrice"))
        if price is None:
            continue
        row = {
            "price_usd": price,
            "change_usd": _num(pd_.get("netChange")),
            "change_pct": _num(pd_.get("percentageChange")),
            "volume_shares": _num(pd_.get("volume")),
        }
        ts = pd_.get("lastTradeTimestamp") or ""
        m = re.search(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4})", ts)
        if m:
            try:
                row["market_date"] = datetime.strptime(" ".join(m.groups()), "%b %d %Y").strftime("%Y-%m-%d")
            except ValueError:
                pass
        if row["volume_shares"] is not None:
            row["volume_shares"] = round(row["volume_shares"])
        out[sym] = _derive({k: v for k, v in row.items() if v is not None})
    return out


# ----------------------------------------------------------- Yahoo news ----
NEWS_URL = ("https://query1.finance.yahoo.com/v1/finance/search?q={}&newsCount={}"
            "&quotesCount=0&enableFuzzyQuery=false")


def fetch_yahoo_news(symbols: list[str]) -> bytes:
    """One news search per tracked ticker; the raw file is {symbol: response}."""
    parts, errors = {}, 0
    for sym in symbols:
        try:
            parts[sym] = json.loads(_get(NEWS_URL.format(sym, NEWS_PER_TICKER), timeout=20))
        except Exception as e:
            errors += 1
            parts[sym] = {"error": str(e)}
        time.sleep(0.2)
    if errors == len(symbols):
        raise RuntimeError("every news request failed")
    return json.dumps(parts).encode()


def _in_window(ts: int, date: str | None) -> bool:
    if date is None:
        return True
    end = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() + 86400
    return end - NEWS_WINDOW_DAYS * 86400 <= ts < end


def parse_yahoo_news(raw: bytes, date: str | None = None) -> dict:
    """news_count = headlines for the ticker published in the window ending on
    the run date (0 when there were none). Tickers whose request failed are left out."""
    out = {}
    for sym, resp in json.loads(raw).items():
        if sym not in ITEMS or not isinstance(resp, dict) or "news" not in resp:
            continue
        seen = {n.get("uuid") for n in resp["news"] or []
                if isinstance(n.get("providerPublishTime"), int) and _in_window(n["providerPublishTime"], date)}
        out[sym] = {"news_count": float(len(seen))}
    return out


def news_items(raw: bytes) -> list[dict]:
    """All headlines in a news raw file, de-duplicated, newest first."""
    by_id = {}
    for sym, resp in json.loads(raw).items():
        if sym not in ITEMS or not isinstance(resp, dict):
            continue
        for n in resp.get("news") or []:
            uid, title = n.get("uuid"), n.get("title")
            if not uid or not title or not isinstance(n.get("providerPublishTime"), int):
                continue
            item = by_id.setdefault(uid, {
                "id": uid, "title": title, "publisher": n.get("publisher", ""), "link": n.get("link", ""),
                "time": datetime.fromtimestamp(n["providerPublishTime"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "tickers": [], "thumbnail": None})
            related = [t for t in (n.get("relatedTickers") or []) if t in ITEMS]
            for t in [sym] + related:
                if t not in item["tickers"]:
                    item["tickers"].append(t)
            res = ((n.get("thumbnail") or {}).get("resolutions") or [])
            small = next((r["url"] for r in res if r.get("tag") == "140x140"), None)
            if small and not item["thumbnail"]:
                item["thumbnail"] = small
    for item in by_id.values():
        item["tickers"].sort()
    return sorted(by_id.values(), key=lambda x: (x["time"], x["id"]), reverse=True)


FETCHERS = {"yahoo": fetch_yahoo, "nasdaq": fetch_nasdaq, "yahoo_news": fetch_yahoo_news}
PARSERS = {"yahoo": parse_yahoo, "nasdaq": parse_nasdaq, "yahoo_news": parse_yahoo_news}
