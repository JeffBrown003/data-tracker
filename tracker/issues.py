"""Open (or update) today's GitHub Issue and close the previous ones.

Uses the REST API with the workflow's GITHUB_TOKEN. Without a token (running
locally) it prints the issue instead.
"""
from __future__ import annotations

import json
import os
import urllib.request

LABEL = "daily-report"
API = "https://api.github.com"


def _call(method: str, path: str, token: str, body: dict | None = None):
    req = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "data-tracker"})
    with urllib.request.urlopen(req, timeout=30) as r:
        txt = r.read()
        return json.loads(txt) if txt else None


def publish_issue(title: str, body: str) -> str:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print(f"[no GITHUB_TOKEN] issue '{title}':\n{body}")
        return "skipped"
    try:
        _call("POST", f"/repos/{repo}/labels", token,
              {"name": LABEL, "color": "1f6feb", "description": "Daily tracker report"})
    except Exception:
        pass  # label already exists
    open_issues = _call("GET", f"/repos/{repo}/issues?state=open&labels={LABEL}&per_page=100", token) or []
    today = next((i for i in open_issues if i["title"] == title), None)
    if today is None:  # maybe it was closed by hand; reuse it rather than duplicating
        closed = _call("GET", f"/repos/{repo}/issues?state=closed&labels={LABEL}&per_page=30", token) or []
        today = next((i for i in closed if i["title"] == title), None)
    if today:
        _call("PATCH", f"/repos/{repo}/issues/{today['number']}", token, {"body": body, "state": "open"})
        action = f"updated #{today['number']}"
    else:
        new = _call("POST", f"/repos/{repo}/issues", token, {"title": title, "body": body, "labels": [LABEL]})
        today = new
        action = f"opened #{new['number']}"
    for i in open_issues:
        if i["number"] != today["number"]:
            _call("PATCH", f"/repos/{repo}/issues/{i['number']}", token,
                  {"state": "closed", "state_reason": "completed"})
    return action
