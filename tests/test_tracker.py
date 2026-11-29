import csv
import gzip
import io
import json
from pathlib import Path

import pytest

from tracker import build, run, sources
from tracker.config import COLUMNS, ITEMS, SOURCES
from tracker.moves import compute_moves, issue_body

FIX = Path(__file__).parent / "fixtures"
REQUIRED_STATUS_KEYS = {"run_time", "first_run_date", "days_with_success", "items",
                        "new_today", "gone_today", "sources"}


def raw(name):
    return gzip.decompress((FIX / f"{name}.json.gz").read_bytes())


def put(data_dir, date, name, payload: bytes):
    src = next(s for s in SOURCES if s["name"] == name)
    p = build.raw_path(data_dir, date, src)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.compress(payload, mtime=0))


def yahoo_payload(prices: dict) -> bytes:
    """A minimal Yahoo spark response with the given {symbol: price}."""
    res = [{"symbol": s, "response": [{"meta": {"regularMarketPrice": p, "fiftyTwoWeekHigh": p * 1.25,
                                                 "regularMarketTime": 1795802400, "gmtoffset": -18000},
                                        "indicators": {"quote": [{"close": [p - 1, p]}]}}]}
           for s, p in prices.items()]
    return json.dumps([{"spark": {"result": res, "error": None}}]).encode()


def nasdaq_payload(prices: dict) -> bytes:
    return json.dumps({s: {"data": {"primaryData": {"lastSalePrice": f"${p:,.2f}", "netChange": "+1.00",
                                                     "percentageChange": "+1.00%", "volume": "1,000",
                                                     "lastTradeTimestamp": "Nov 27, 2026"}}}
                       for s, p in prices.items()}).encode()


# ------------------------------------------------- source conversion -------
def test_parse_yahoo_fixture_gives_common_columns():
    rows = sources.parse_yahoo(raw("yahoo"))
    assert set(rows) == set(ITEMS)  # all 25 tracked tickers
    for r in rows.values():
        assert set(r) <= set(COLUMNS)
        for col in ("price_usd", "prev_close_usd", "change_usd", "change_pct", "day_high_usd",
                    "day_low_usd", "volume_shares", "week52_high_usd", "pct_below_52w_high"):
            assert isinstance(r[col], float), col
        assert r["day_low_usd"] <= r["price_usd"] <= r["day_high_usd"]
        assert abs(r["prev_close_usd"] + r["change_usd"] - r["price_usd"]) < 1e-6
        assert len(r["market_date"]) == 10


def test_parse_nasdaq_fixture_gives_common_columns():
    rows = sources.parse_nasdaq(raw("nasdaq"))
    assert set(rows) == set(ITEMS)
    for r in rows.values():
        assert set(r) <= set(COLUMNS)
        assert r["price_usd"] > 0
        assert abs(r["prev_close_usd"] + r["change_usd"] - r["price_usd"]) < 1e-6
        assert "day_high_usd" not in r  # Nasdaq does not report it: left empty


def test_sources_agree_on_price():
    y, n = sources.parse_yahoo(raw("yahoo")), sources.parse_nasdaq(raw("nasdaq"))
    for sym in ITEMS:
        assert y[sym]["price_usd"] == pytest.approx(n[sym]["price_usd"], rel=0.02)


def test_parsers_keep_only_tracked_items():
    assert "ZZZZ" not in sources.parse_yahoo(yahoo_payload({"AAPL": 10, "ZZZZ": 5}))
    assert set(sources.parse_nasdaq(nasdaq_payload({"AAPL": 10, "ZZZZ": 5}))) == {"AAPL"}


def test_number_parsing():
    assert sources._num("$1,234.50") == 1234.5
    assert sources._num("+2.30%") == 2.3
    assert sources._num("-0.5") == -0.5
    assert sources._num("N/A") is None
    assert sources._num(None) is None


# ------------------------------------------------------------ history -------
def test_history_sorted_with_fixed_first_columns(tmp_path):
    put(tmp_path, "2026-11-30", "yahoo", yahoo_payload({"MSFT": 2, "AAPL": 1}))
    put(tmp_path, "2026-11-29", "yahoo", yahoo_payload({"NVDA": 3, "AAPL": 1}))
    build.write_history(tmp_path)
    text = (tmp_path / "history.csv").read_text()
    rows = list(csv.DictReader(io.StringIO(text)))
    assert text.splitlines()[0].split(",")[:4] == ["date", "item_id", "item", "source"]
    assert [(r["date"], r["item_id"]) for r in rows] == [
        ("2026-11-29", "AAPL"), ("2026-11-29", "NVDA"), ("2026-11-30", "AAPL"), ("2026-11-30", "MSFT")]
    assert rows[0]["item"] == "Apple" and rows[0]["category"] == "Mega-cap"


def test_build_is_reproducible(tmp_path):
    put(tmp_path, "2026-11-29", "yahoo", raw("yahoo"))
    put(tmp_path, "2026-11-29", "nasdaq", raw("nasdaq"))
    put(tmp_path, "2026-11-30", "nasdaq", raw("nasdaq"))
    build.write_history(tmp_path)
    first = (tmp_path / "history.csv").read_bytes()
    (tmp_path / "history.csv").unlink()
    build.write_history(tmp_path)
    assert (tmp_path / "history.csv").read_bytes() == first


def test_fallback_source_fills_missing_items(tmp_path):
    put(tmp_path, "2026-11-29", "yahoo", yahoo_payload({"AAPL": 100}))
    put(tmp_path, "2026-11-29", "nasdaq", nasdaq_payload({"AAPL": 999, "MSFT": 200}))
    rows = {r["item_id"]: r for r in build.build_history(tmp_path)}
    assert rows["AAPL"]["source"] == "yahoo" and rows["AAPL"]["price_usd"] == 100
    assert rows["MSFT"]["source"] == "nasdaq" and rows["MSFT"]["price_usd"] == 200


def test_day_without_raw_file_has_no_rows_from_that_source(tmp_path):
    put(tmp_path, "2026-11-29", "yahoo", yahoo_payload({"AAPL": 1}))
    put(tmp_path, "2026-11-30", "nasdaq", nasdaq_payload({"MSFT": 2}))
    rows = build.build_history(tmp_path)
    assert [(r["date"], r["source"]) for r in rows] == [("2026-11-29", "yahoo"), ("2026-11-30", "nasdaq")]


def test_missing_value_is_empty_in_csv(tmp_path):
    put(tmp_path, "2026-11-29", "nasdaq", nasdaq_payload({"AAPL": 5}))
    build.write_history(tmp_path)
    row = next(csv.DictReader(open(tmp_path / "history.csv")))
    assert row["day_high_usd"] == "" and row["price_usd"] == "5"


def test_rule_change_applies_to_every_day(tmp_path, monkeypatch):
    for d in ("2026-11-29", "2026-11-30"):
        put(tmp_path, d, "yahoo", yahoo_payload({"AAPL": 1, "MSFT": 2}))
    monkeypatch.setitem(build.ITEMS, "AAPL", ("Apple Inc.", "Hardware"))
    rows = build.build_history(tmp_path)
    assert {r["item"] for r in rows if r["item_id"] == "AAPL"} == {"Apple Inc."}


def test_status_counts_new_and_gone(tmp_path):
    put(tmp_path, "2026-11-29", "yahoo", yahoo_payload({"AAPL": 1, "MSFT": 2}))
    put(tmp_path, "2026-11-30", "yahoo", yahoo_payload({"AAPL": 1, "NVDA": 3}))
    rows = build.write_history(tmp_path)
    st = build.make_status(rows, tmp_path)
    assert REQUIRED_STATUS_KEYS <= set(st)
    assert st["first_run_date"] == "2026-11-29" and st["days_with_success"] == 2
    assert st["items"] == 2 and st["new_today"] == ["NVDA"] and st["gone_today"] == ["MSFT"]
    yahoo = next(s for s in st["sources"] if s["name"] == "yahoo")
    assert yahoo == {"name": "yahoo", "ok": True, "count": 2, "format": "json", "kind": "quotes", "used_for": 2}


# -------------------------------------------------------- pipeline run -------
def fake_fetchers(monkeypatch, yahoo=None, nasdaq=None, news=RuntimeError("off")):
    def make(payload):
        def f(symbols):
            if isinstance(payload, Exception):
                raise payload
            return payload
        return f
    monkeypatch.setitem(sources.FETCHERS, "yahoo", make(yahoo))
    monkeypatch.setitem(sources.FETCHERS, "nasdaq", make(nasdaq))
    monkeypatch.setitem(sources.FETCHERS, "yahoo_news", make(news))


def test_failed_source_does_not_stop_run(tmp_path, monkeypatch):
    fake_fetchers(monkeypatch, yahoo=RuntimeError("down"), nasdaq=nasdaq_payload({"AAPL": 7}))
    res = run.fetch_all(tmp_path, "2026-11-29")
    assert res["yahoo"]["ok"] is False and "down" in res["yahoo"]["error"]
    assert res["nasdaq"] == {"ok": True, "count": 1}
    assert not (tmp_path / "raw/2026-11-29/yahoo.json.gz").exists()
    rows = build.build_history(tmp_path)
    assert [(r["item_id"], r["source"]) for r in rows] == [("AAPL", "nasdaq")]


def test_second_run_same_day_replaces_that_day(tmp_path, monkeypatch):
    fake_fetchers(monkeypatch, yahoo=yahoo_payload({"AAPL": 1}), nasdaq=nasdaq_payload({"AAPL": 1}))
    run.fetch_all(tmp_path, "2026-11-28")
    run.fetch_all(tmp_path, "2026-11-29")
    first = build.write_history(tmp_path)
    fake_fetchers(monkeypatch, yahoo=yahoo_payload({"AAPL": 2, "MSFT": 3}), nasdaq=nasdaq_payload({"AAPL": 2}))
    run.fetch_all(tmp_path, "2026-11-29")
    rows = build.write_history(tmp_path)
    assert len(first) == 2 and len(rows) == 3  # no duplicate day; 11-28 untouched
    assert [(r["date"], r["item_id"], r["price_usd"]) for r in rows] == [
        ("2026-11-28", "AAPL", 1.0), ("2026-11-29", "AAPL", 2.0), ("2026-11-29", "MSFT", 3.0)]
    st = build.make_status(rows, tmp_path)
    assert st["days_with_success"] == 2


def test_rerun_with_failed_source_keeps_earlier_file(tmp_path, monkeypatch):
    fake_fetchers(monkeypatch, yahoo=yahoo_payload({"AAPL": 1}), nasdaq=nasdaq_payload({"AAPL": 1}))
    run.fetch_all(tmp_path, "2026-11-29")
    fake_fetchers(monkeypatch, yahoo=RuntimeError("x"), nasdaq=nasdaq_payload({"AAPL": 1}))
    run.fetch_all(tmp_path, "2026-11-29")
    assert build.build_history(tmp_path)[0]["source"] == "yahoo"


def test_raw_files_are_gzipped_as_received(tmp_path, monkeypatch):
    payload = yahoo_payload({"AAPL": 1})
    fake_fetchers(monkeypatch, yahoo=payload, nasdaq=RuntimeError("x"))
    run.fetch_all(tmp_path, "2026-11-29")
    assert gzip.decompress((tmp_path / "raw/2026-11-29/yahoo.json.gz").read_bytes()) == payload


# ----------------------------------------------------------- move rule -------
def day(prices):
    return {k: {"item_id": k, "item": k, "price_usd": str(v)} for k, v in prices.items()}


def test_move_rule_ranks_by_absolute_percent():
    m = compute_moves(day({"A": 100, "B": 50, "C": 10, "D": 20}),
                      day({"A": 101, "B": 45, "C": 10.5, "D": 20}), top=10)
    assert [x["item_id"] for x in m["top"]] == ["B", "C", "A"]  # -10%, +5%, +1%; D unchanged
    assert m["top"][0]["old"] == 50 and m["top"][0]["new"] == 45
    assert m["top"][0]["pct"] == pytest.approx(-10)
    assert (m["up"], m["down"], m["compared"]) == (2, 1, 4)


def test_move_rule_top_n_and_ties():
    m = compute_moves(day({"B": 10, "A": 10, "C": 10}), day({"B": 11, "A": 9, "C": 10.1}), top=2)
    assert [x["item_id"] for x in m["top"]] == ["A", "B"]  # tie at 10% broken by item_id


def test_move_rule_appeared_disappeared():
    m = compute_moves(day({"A": 1, "B": 1}), day({"B": 1, "C": 1}))
    assert m["appeared"] == ["C"] and m["disappeared"] == ["A"] and m["top"] == []


def test_issue_body_on_day_with_no_changes():
    st = {"sources": [{"name": "yahoo", "ok": True, "count": 1, "format": "json", "used_for": 1}],
          "run_time": "t", "days_with_success": 2}
    body = issue_body("2026-11-29", "2026-11-28", compute_moves(day({"A": 1}), day({"A": 1})), st)
    assert "No price moved" in body and "Disappeared:** none" in body


# ------------------------------------------------------ returns & news -------
def test_yahoo_one_month_returns():
    rows = sources.parse_yahoo(raw("yahoo"))
    closes = sources.yahoo_closes(raw("yahoo"))
    for sym, r in rows.items():
        c = [x[1] for x in closes[sym]]
        assert len(c) >= 15
        assert r["return_1mo_pct"] == pytest.approx((r["price_usd"] - c[0]) / c[0] * 100, abs=1e-3)
        assert r["return_5d_pct"] == pytest.approx((r["price_usd"] - c[-6]) / c[-6] * 100, abs=1e-3)
        assert closes[sym][-1][0] == r["market_date"]


def test_short_window_leaves_returns_empty():
    r = sources.parse_yahoo(yahoo_payload({"AAPL": 10}))["AAPL"]
    assert "return_1mo_pct" not in r and "return_5d_pct" not in r


def news_payload(entries):
    """{symbol: [(uuid, unix_time, related_tickers)]}"""
    return json.dumps({s: {"news": [{"uuid": u, "title": f"t-{u}", "publisher": "P", "link": "L",
                                     "providerPublishTime": t, "relatedTickers": rel} for u, t, rel in items]}
                       for s, items in entries.items()}).encode()


NOV29 = 1795910400  # 2026-11-29 00:00 UTC


def test_news_count_uses_two_day_window():
    payload = news_payload({"AAPL": [("a", NOV29 + 100, []), ("b", NOV29 - 3600, []), ("c", NOV29 - 3 * 86400, [])],
                            "MSFT": [("old", NOV29 - 5 * 86400, [])]})
    parsed = sources.parse_yahoo_news(payload, "2026-11-29")
    assert parsed["AAPL"]["news_count"] == 2  # a (Nov 29) and b (Nov 28); c is too old
    assert parsed["MSFT"]["news_count"] == 0  # reported, but nothing recent -> 0, not empty


def test_news_items_deduplicated_newest_first():
    payload = news_payload({"AAPL": [("x", NOV29, ["MSFT", "ZZZ"])], "MSFT": [("x", NOV29, []), ("y", NOV29 + 5, [])]})
    items = sources.news_items(payload)
    assert [i["id"] for i in items] == ["y", "x"]
    assert items[1]["tickers"] == ["AAPL", "MSFT"]  # untracked ZZZ dropped


def test_news_fixture_parses():
    parsed = sources.parse_yahoo_news(raw("yahoo_news"), "2026-11-29")
    assert set(parsed) == set(ITEMS)
    assert all(0 <= v["news_count"] <= 8 for v in parsed.values())
    assert len(sources.news_items(raw("yahoo_news"))) > 25


def test_news_adds_column_but_never_creates_rows(tmp_path):
    put(tmp_path, "2026-11-29", "yahoo", yahoo_payload({"AAPL": 1}))
    put(tmp_path, "2026-11-29", "yahoo_news", news_payload({"AAPL": [("a", NOV29, [])], "MSFT": [("b", NOV29, [])]}))
    rows = build.build_history(tmp_path)
    assert [(r["item_id"], r["news_count"]) for r in rows] == [("AAPL", 1.0)]


def test_failed_news_source_leaves_count_empty(tmp_path, monkeypatch):
    fake_fetchers(monkeypatch, yahoo=yahoo_payload({"AAPL": 1}), nasdaq=RuntimeError("x"), news=RuntimeError("down"))
    res = run.fetch_all(tmp_path, "2026-11-29")
    assert res["yahoo_news"]["ok"] is False
    build.write_history(tmp_path)
    row = next(csv.DictReader(open(tmp_path / "history.csv")))
    assert row["news_count"] == "" and row["price_usd"] == "1"


def test_extras_written_from_raw(tmp_path):
    put(tmp_path, "2026-11-29", "yahoo", raw("yahoo"))
    put(tmp_path, "2026-11-29", "yahoo_news", raw("yahoo_news"))
    build.write_extras(tmp_path)
    news = json.loads((tmp_path / "news.json").read_text())
    sparks = json.loads((tmp_path / "sparks.json").read_text())
    assert news["date"] == "2026-11-29" and news["items"][0]["time"] >= news["items"][-1]["time"]
    assert set(sparks["closes"]) == set(ITEMS)


def test_issue_lists_winners_losers_and_headlines():
    m = compute_moves(day({"A": 100, "B": 100, "C": 100}), day({"A": 110, "B": 95, "C": 101}))
    assert [x["item_id"] for x in m["winners"]] == ["A", "C"] and [x["item_id"] for x in m["losers"]] == ["B"]
    st = {"sources": [], "run_time": "t", "days_with_success": 2}
    body = issue_body("2026-11-30", "2026-11-29", m, st,
                      news=[{"title": "Hello", "link": "u", "publisher": "P", "tickers": ["A"]}])
    assert "Top winners:** A +10.00%, C +1.00%" in body and "Top losers:** B -5.00%" in body
    assert "[Hello](u)" in body
