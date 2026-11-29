"""The move rule and the text of the daily issue.

Move rule: for every item present on both the latest date and the previous
date in the history, move = (price_now - price_before) / price_before * 100,
the percent change in price_usd. Items are ranked by the absolute move
(largest first, ties broken by item_id) and the top TOP_MOVES with a nonzero
move are listed. Items that appeared or disappeared are listed separately.
"""
from __future__ import annotations

from .config import TOP_MOVES


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def compute_moves(prev: dict[str, dict], cur: dict[str, dict], top: int = TOP_MOVES) -> dict:
    moves = []
    for item_id in sorted(set(prev) & set(cur)):
        old, new = _f(prev[item_id].get("price_usd")), _f(cur[item_id].get("price_usd"))
        if old is None or new is None or old == 0:
            continue
        pct = (new - old) / old * 100
        moves.append({"item_id": item_id, "item": cur[item_id].get("item", item_id),
                      "old": old, "new": new, "pct": pct})
    moves.sort(key=lambda m: (-abs(m["pct"]), m["item_id"]))
    nonzero = [m for m in moves if abs(m["pct"]) >= 0.00005]
    return {
        "top": nonzero[:top],
        "winners": sorted([m for m in nonzero if m["pct"] > 0], key=lambda m: (-m["pct"], m["item_id"]))[:3],
        "losers": sorted([m for m in nonzero if m["pct"] < 0], key=lambda m: (m["pct"], m["item_id"]))[:3],
        "compared": len(moves),
        "up": sum(1 for m in moves if m["pct"] > 0),
        "down": sum(1 for m in moves if m["pct"] < 0),
        "appeared": sorted(set(cur) - set(prev)),
        "disappeared": sorted(set(prev) - set(cur)),
    }


def issue_body(date: str, prev_date: str | None, moves: dict, status: dict, site_url: str = "",
               news: list | None = None) -> str:
    lines = [f"## Tech stock tracker — {date}", ""]
    if prev_date is None:
        lines += ["First run: there is no previous run to compare with yet.", ""]
    else:
        lines += [f"Biggest moves in **price_usd** since the previous run (**{prev_date}**), "
                  f"ranked by absolute % change. {moves['up']} up, {moves['down']} down, "
                  f"{moves['compared'] - moves['up'] - moves['down']} unchanged.", ""]
        if moves["top"]:
            lines += ["| # | Ticker | Name | Old | New | Move |", "|---|---|---|---:|---:|---:|"]
            for i, m in enumerate(moves["top"], 1):
                arrow = "🟢" if m["pct"] > 0 else "🔴"
                lines.append(f"| {i} | {m['item_id']} | {m['item']} | ${m['old']:,.2f} | "
                             f"${m['new']:,.2f} | {arrow} {m['pct']:+.2f}% |")
        else:
            lines.append("No price moved since the previous run (the market was likely closed).")
        lines.append("")
        if moves.get("winners") or moves.get("losers"):
            fmt = lambda ms: ", ".join(f"{m['item_id']} {m['pct']:+.2f}%" for m in ms) or "none"
            lines += [f"🏆 **Top winners:** {fmt(moves.get('winners', []))}  ",
                      f"📉 **Top losers:** {fmt(moves.get('losers', []))}", ""]
    lines.append("**Appeared:** " + (", ".join(moves["appeared"]) if prev_date and moves["appeared"] else "none"))
    lines.append("**Disappeared:** " + (", ".join(moves["disappeared"]) if moves["disappeared"] else "none"))
    if news:
        lines += ["", "### Latest headlines"]
        for n in news[:5]:
            lines.append(f"- [{n['title']}]({n['link']}) — {n['publisher']} ({', '.join(n['tickers'])})")
    lines += ["", "### Sources"]
    for s in status["sources"]:
        mark = "✅" if s["ok"] else "❌"
        extra = f" — {s['error']}" if s.get("error") else ""
        lines.append(f"- {mark} **{s['name']}** ({s['format']}): {s['count']} items, "
                     f"used for {s['used_for']}{extra}")
    lines += ["", f"Run time: {status['run_time']} · days with data: {status['days_with_success']}"]
    if site_url:
        lines.append(f"Site: {site_url}")
    return "\n".join(lines) + "\n"
