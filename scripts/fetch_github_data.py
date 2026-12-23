#!/usr/bin/env python3
"""Fetch GitHub profile, repository, language, and contribution data into data/github_stats.json.

Supports authenticated GitHub GraphQL API when GITHUB_TOKEN is available,
with automatic fallback to GitHub's public REST API and contribution calendar HTML.
Handles API failures gracefully and avoids rewriting the JSON file when data is unchanged.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "profile.json"
DATA_PATH = ROOT / "data" / "github_stats.json"

LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}


def _http_get(url: str, headers: dict[str, str] | None = None) -> str:
    req_headers = {
        "User-Agent": "Number789Alpha-Profile-Generator/1.0",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _http_post_graphql(query: str, variables: dict, token: str) -> dict:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "User-Agent": "Number789Alpha-Profile-Generator/1.0",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_user_and_repos(username: str, token: str | None) -> tuple[dict, list[dict]]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    user = json.loads(_http_get(f"https://api.github.com/users/{username}", headers))
    repos = json.loads(
        _http_get(f"https://api.github.com/users/{username}/repos?per_page=100&sort=updated", headers)
    )
    return user, repos


def fetch_contributions_graphql(username: str, token: str) -> list[dict] | None:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    try:
        res = _http_post_graphql(query, {"login": username}, token)
        cal = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        days = []
        for week in cal["weeks"]:
            for day in week["contributionDays"]:
                days.append(
                    {
                        "date": day["date"],
                        "count": int(day["contributionCount"]),
                        "level": LEVEL_MAP.get(day["contributionLevel"], 0),
                    }
                )
        return sorted(days, key=lambda d: d["date"])
    except Exception as exc:
        print(f"[warn] GraphQL contribution fetch failed: {exc}", file=sys.stderr)
        return None


def fetch_contributions_public(username: str) -> list[dict] | None:
    try:
        html = _http_get(
            f"https://github.com/users/{username}/contributions",
            headers={"Accept": "text/html"},
        )
    except Exception as exc:
        print(f"[warn] Public contribution fetch failed: {exc}", file=sys.stderr)
        return None

    # Map element id -> (date, level)
    td_pattern = re.compile(
        r'<td[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="([^"]+)"[^>]*data-level="(\d)"',
        re.S,
    )
    td_alt_pattern = re.compile(
        r'<td[^>]*id="([^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"',
        re.S,
    )
    id_to_day: dict[str, dict] = {}
    for dt, elem_id, lvl in td_pattern.findall(html):
        id_to_day[elem_id] = {"date": dt, "level": int(lvl), "count": 0}
    if not id_to_day:
        for elem_id, dt, lvl in td_alt_pattern.findall(html):
            id_to_day[elem_id] = {"date": dt, "level": int(lvl), "count": 0}

    # Fallback if id attribute order differs
    if not id_to_day:
        raw_days = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html)
        if not raw_days:
            return None
        level_estimate = {0: 0, 1: 1, 2: 3, 3: 6, 4: 10}
        return sorted(
            [{"date": dt, "level": int(lvl), "count": level_estimate.get(int(lvl), 0)} for dt, lvl in raw_days],
            key=lambda d: d["date"],
        )

    # Parse <tool-tip for="contribution-day-component-...">N contributions on ...</tool-tip>
    tip_pattern = re.compile(r'<tool-tip[^>]*for="([^"]+)"[^>]*>\s*(.*?)\s*</tool-tip>', re.S)
    for target_id, text in tip_pattern.findall(html):
        if target_id in id_to_day:
            m = re.match(r"(\d+)\s+contribution", text.strip())
            id_to_day[target_id]["count"] = int(m.group(1)) if m else 0

    return sorted(id_to_day.values(), key=lambda d: d["date"])


def compute_contribution_metrics(days: list[dict]) -> dict:
    if not days:
        return {
            "total": 0,
            "active_days": 0,
            "current_streak": 0,
            "longest_streak": 0,
            "busiest_day": {"date": "", "count": 0, "label": "N/A"},
            "monthly": [],
        }

    total = sum(d["count"] for d in days)
    active_days = sum(1 for d in days if d["count"] > 0)

    # Busiest day
    busiest = max(days, key=lambda d: (d["count"], d["date"]))
    busiest_label = (
        datetime.strptime(busiest["date"], "%Y-%m-%d").strftime("%b %d, %Y")
        if busiest["count"] > 0
        else "N/A"
    )

    # Longest streak
    longest = 0
    run = 0
    prev_dt: date | None = None
    for d in days:
        cur_dt = datetime.strptime(d["date"], "%Y-%m-%d").date()
        if d["count"] > 0:
            if prev_dt and (cur_dt - prev_dt).days == 1:
                run += 1
            else:
                run = 1
            longest = max(longest, run)
        else:
            run = 0
        prev_dt = cur_dt

    # Current streak (ending at latest day or yesterday)
    day_map = {d["date"]: d["count"] for d in days}
    latest_dt = datetime.strptime(days[-1]["date"], "%Y-%m-%d").date()
    check_dt = latest_dt
    if day_map.get(check_dt.isoformat(), 0) == 0:
        check_dt = latest_dt - timedelta(days=1)
    current = 0
    while day_map.get(check_dt.isoformat(), 0) > 0:
        current += 1
        check_dt -= timedelta(days=1)

    # Monthly aggregation (last 12 months present)
    month_totals: dict[str, int] = defaultdict(int)
    for d in days:
        month_totals[d["date"][:7]] += d["count"]
    sorted_months = sorted(month_totals.keys())[-12:]
    monthly = []
    for ym in sorted_months:
        dt = datetime.strptime(ym + "-01", "%Y-%m-%d")
        monthly.append({"month": ym, "label": dt.strftime("%b"), "count": month_totals[ym]})

    return {
        "total": total,
        "active_days": active_days,
        "current_streak": current,
        "longest_streak": longest,
        "busiest_day": {
            "date": busiest["date"],
            "count": busiest["count"],
            "label": busiest_label,
        },
        "monthly": monthly,
    }


def main() -> int:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    username = config["username"]
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")

    existing = {}
    if DATA_PATH.exists():
        try:
            existing = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    try:
        user, repos = fetch_user_and_repos(username, token)
    except Exception as exc:
        print(f"[warn] GitHub REST API failed ({exc}); keeping existing data if available.", file=sys.stderr)
        return 0 if existing else 1

    owned_repos = [r for r in repos if not r.get("fork")]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in owned_repos)
    total_forks = sum(int(r.get("forks_count", 0)) for r in owned_repos)

    lang_counts = Counter(r["language"] for r in owned_repos if r.get("language"))
    lang_total = sum(lang_counts.values()) or 1
    languages = [
        {
            "name": lang,
            "repos": count,
            "pct": round((count / lang_total) * 100, 1),
        }
        for lang, count in lang_counts.most_common(6)
    ]

    repo_lookup = {}
    for r in owned_repos:
        repo_lookup[r["name"]] = {
            "name": r["name"],
            "description": r.get("description") or "",
            "stars": int(r.get("stargazers_count", 0)),
            "forks": int(r.get("forks_count", 0)),
            "language": r.get("language") or "Data",
            "homepage": r.get("homepage") or "",
            "html_url": r.get("html_url") or f"https://github.com/{username}/{r['name']}",
            "updated_at": (r.get("updated_at") or "")[:10],
        }

    days = None
    if token:
        days = fetch_contributions_graphql(username, token)
    if days is None:
        days = fetch_contributions_public(username)
    if days is None and existing.get("contributions", {}).get("days"):
        days = existing["contributions"]["days"]
    days = days or []

    metrics = compute_contribution_metrics(days)

    payload = {
        "username": username,
        "profile": {
            "name": user.get("name") or config["name"],
            "public_repos": int(user.get("public_repos", len(owned_repos))),
            "followers": int(user.get("followers", 0)),
            "following": int(user.get("following", 0)),
            "total_stars": total_stars,
            "total_forks": total_forks,
            "avatar_url": user.get("avatar_url") or "",
        },
        "languages": languages,
        "repos": repo_lookup,
        "contributions": {
            **metrics,
            "days": days,
        },
    }

    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    new_json = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    old_json = DATA_PATH.read_text(encoding="utf-8") if DATA_PATH.exists() else ""

    if new_json != old_json:
        DATA_PATH.write_text(new_json, encoding="utf-8")
        print(f"Updated {DATA_PATH} ({len(owned_repos)} repos, {metrics['total']} contributions)")
    else:
        print("No changes in GitHub stats; skipped writing data/github_stats.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
