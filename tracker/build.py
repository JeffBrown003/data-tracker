"""Build data/history.csv from data/raw/ alone, and write data/status.json.

    python -m tracker.build          # rebuild history + status from raw files

The history depends only on the raw files (plus the rules in config.py), so
running the build again gives a byte-identical file, and a change to a rule
applies to every day of the history.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .config import COLUMNS, ITEMS, SOURCES
from .sources import PARSERS

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def raw_path(data_dir: Path, date: str, source: dict) -> Path:
    return data_dir / "raw" / date / f"{source['name']}.{source['format']}.gz"


def raw_dates(data_dir: Path) -> list[str]:
    raw = data_dir / "raw"
    if not raw.exists():
        return []
    return sorted(p.name for p in raw.iterdir()
                  if p.is_dir() and DATE_RE.match(p.name) and any(p.glob("*.gz")))


def fmt(v) -> str:
    """Stable number formatting so rebuilds are byte-identical."""
    if v is None:
        return ""
    if isinstance(v, float):
        if v.is_integer() and abs(v) >= 1000:
            return str(int(v))
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return "0" if s == "-0" else s
    return str(v)


def rows_for_day(data_dir: Path, date: str) -> list[dict]:
    """Step 1: one row per item for a day, from that day's raw files.
    Sources are tried in priority order; an item takes the first source that
    reported it. A day with no raw file for a source has no rows from it."""
    chosen: dict[str, dict] = {}
    for src in SOURCES:
        path = raw_path(data_dir, date, src)
        if not path.exists():
            continue
        try:
            parsed = PARSERS[src["name"]](gzip.decompress(path.read_bytes()))
        except Exception:
            continue  # an unreadable raw file contributes no rows
        for item_id, vals in parsed.items():
            if item_id in chosen or item_id not in ITEMS:
                continue
            name, category = ITEMS[item_id]
            row = {"date": date, "item_id": item_id, "item": name,
                   "source": src["name"], "category": category}
            row.update(vals)
            chosen[item_id] = row
    return [chosen[k] for k in sorted(chosen)]


def build_history(data_dir: Path = DATA) -> list[dict]:
    """Step 2: all days, sorted by date then item_id."""
    rows = []
    for date in raw_dates(data_dir):
        rows.extend(rows_for_day(data_dir, date))
    rows.sort(key=lambda r: (r["date"], r["item_id"]))
    return rows


def history_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([fmt(r.get(c)) for c in COLUMNS])
    return buf.getvalue()


def write_history(data_dir: Path = DATA) -> list[dict]:
    rows = build_history(data_dir)
    (data_dir / "history.csv").write_text(history_csv(rows), encoding="utf-8")
    return rows


def by_date(rows: list[dict]) -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {}
    for r in rows:
        out.setdefault(r["date"], {})[r["item_id"]] = r
    return out


def make_status(rows: list[dict], data_dir: Path = DATA, fetch_results: dict | None = None,
                run_time: str | None = None) -> dict:
    dates = raw_dates(data_dir)
    days = by_date(rows)
    hist_dates = sorted(days)
    latest = hist_dates[-1] if hist_dates else None
    prev = hist_dates[-2] if len(hist_dates) > 1 else None
    cur_ids = set(days.get(latest, {}))
    prev_ids = set(days.get(prev, {})) if prev else set()
    sources = []
    for src in SOURCES:
        name = src["name"]
        if fetch_results and name in fetch_results:
            fr = fetch_results[name]
            entry = {"name": name, "ok": fr["ok"], "count": fr["count"]}
            if fr.get("error"):
                entry["error"] = fr["error"]
        else:  # rebuild without fetching: judge from the latest raw file
            path = raw_path(data_dir, latest, src) if latest else None
            count = 0
            if path and path.exists():
                try:
                    count = len(PARSERS[name](gzip.decompress(path.read_bytes())))
                except Exception:
                    count = 0
            entry = {"name": name, "ok": count > 0, "count": count}
        entry["format"] = src["format"]
        entry["used_for"] = sum(1 for r in days.get(latest, {}).values() if r["source"] == name)
        sources.append(entry)
    return {
        "run_time": run_time or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_date": latest,
        "previous_date": prev,
        "first_run_date": dates[0] if dates else None,
        "days_with_success": len(dates),
        "items": len(cur_ids),
        "new_today": sorted(cur_ids - prev_ids) if prev else [],
        "gone_today": sorted(prev_ids - cur_ids) if prev else [],
        "sources": sources,
    }


def write_status(status: dict, data_dir: Path = DATA) -> None:
    (data_dir / "status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    rows = write_history(DATA)
    status = make_status(rows, DATA)
    write_status(status, DATA)
    print(f"history.csv: {len(rows)} rows over {len(by_date(rows))} days; "
          f"latest {status['latest_date']} with {status['items']} items")


if __name__ == "__main__":
    main()
