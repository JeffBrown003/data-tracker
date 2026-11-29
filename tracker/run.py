"""The daily pipeline (run by GitHub Actions):

  1. call every source, save each response gzipped to data/raw/<date>/<source>.<fmt>.gz
  2. rebuild data/history.csv from the raw files
  3. write data/status.json
  4. open today's issue (titled with the date) and close the previous one
  (5. the workflow commits data/)

    python -m tracker.run            # full run
    python -m tracker.run --no-issue # skip the GitHub Issue
"""
from __future__ import annotations

import gzip
import json
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from .build import DATA, by_date, make_status, raw_path, write_extras, write_history, write_status
from .config import ITEMS, SOURCES
from .issues import publish_issue
from .moves import compute_moves, issue_body
from .sources import FETCHERS, PARSERS


def fetch_all(data_dir: Path, date: str) -> dict:
    """Call every source. A failing source does not stop the run: it writes no
    raw file (an earlier successful file from the same day is kept) and its
    failure is recorded. A success replaces that day's file."""
    results = {}
    symbols = list(ITEMS)
    for src in SOURCES:
        name = src["name"]
        try:
            raw = FETCHERS[name](symbols)
            count = len(PARSERS[name](raw, date))
            if count == 0:
                raise RuntimeError("response had none of the tracked items")
            path = raw_path(data_dir, date, src)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(raw, mtime=0))
            results[name] = {"ok": True, "count": count}
        except Exception as e:
            traceback.print_exc()
            results[name] = {"ok": False, "count": 0, "error": f"{type(e).__name__}: {e}"[:300]}
        print(f"source {name}: {results[name]}")
    return results


def append_log(data_dir: Path, run_time: str, date: str, results: dict) -> None:
    """data/run_log.jsonl keeps the result of every source on every run."""
    with open(data_dir / "run_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"run_time": run_time, "date": date, "sources": results}) + "\n")


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    now = datetime.now(timezone.utc)
    date, run_time = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%dT%H:%M:%SZ")
    DATA.mkdir(exist_ok=True)

    results = fetch_all(DATA, date)
    append_log(DATA, run_time, date, results)
    rows = write_history(DATA)
    write_extras(DATA)
    status = make_status(rows, DATA, fetch_results=results, run_time=run_time)
    write_status(status, DATA)

    days = by_date(rows)
    cur = days.get(status["latest_date"], {})
    prev = days.get(status["previous_date"], {}) if status["previous_date"] else {}
    moves = compute_moves(prev, cur)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    site = f"https://{repo.split('/')[0].lower()}.github.io/{repo.split('/')[1]}/" if "/" in repo else ""
    news = json.loads((DATA / "news.json").read_text())["items"]
    body = issue_body(date, status["previous_date"], moves, status, site, news=news)
    if "--no-issue" not in argv:
        try:
            print("issue:", publish_issue(date, body))
        except Exception:
            traceback.print_exc()  # the data still gets committed
    print(json.dumps(status, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
