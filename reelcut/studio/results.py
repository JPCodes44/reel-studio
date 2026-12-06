"""Results: numbers per platform and per reel, a verdict per post against the median, top hooks."""

from __future__ import annotations

import statistics
from pathlib import Path
from typing import Any

from .performance import LogEntry, latest, load_log, suggest_slots

MIN_POSTS = 3  # verdicts need a median worth comparing against


def verdict(views: int, median: float | None) -> str | None:
    if median is None:
        return None
    if median <= 0:
        return "winner" if views > 0 else "solid"
    ratio = views / median
    if ratio >= 2:
        return "winner"
    if ratio >= 0.8:
        return "solid"
    if ratio >= 0.4:
        return "below par"
    return "flop"


def median_views(posts: list[LogEntry]) -> float | None:
    return statistics.median(p.views for p in posts) if len(posts) >= MIN_POSTS else None


def per_post(posts: list[LogEntry]) -> list[dict[str, Any]]:
    med = median_views(posts)
    rows = [{**p.model_dump(), "verdict": verdict(p.views, med), "ratio": round(p.views / med, 2) if med else None}
            for p in posts]
    return sorted(rows, key=lambda r: r["posted_at"] or r["date"], reverse=True)


def per_platform(posts: list[LogEntry]) -> list[dict[str, Any]]:
    out = []
    for platform in sorted({p.platform for p in posts}):
        mine = [p for p in posts if p.platform == platform]
        views = sum(p.views for p in mine)
        out.append({"platform": platform, "posts": len(mine), "views": views, "avg_views": round(views / len(mine)),
                    "likes": sum(p.likes for p in mine), "best": max(mine, key=lambda p: p.views).slug})
    return sorted(out, key=lambda r: -r["views"])


def per_reel(posts: list[LogEntry]) -> list[dict[str, Any]]:
    by_slug: dict[str, dict[str, Any]] = {}
    for p in posts:
        r = by_slug.setdefault(p.slug, {"slug": p.slug, "title": p.title, "hook": p.hook, "platforms": [],
                                        "views": 0, "likes": 0, "comments": 0, "shares": 0})
        r["platforms"].append(p.platform)
        for key in ("views", "likes", "comments", "shares"):
            r[key] += getattr(p, key)
    for r in by_slug.values():
        r["platforms"].sort()
    return sorted(by_slug.values(), key=lambda r: (-r["views"], r["slug"]))


def top_hooks(posts: list[LogEntry], n: int = 5) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out = []
    for p in sorted(posts, key=lambda p: -p.views):
        if not p.hook or p.hook in seen:
            continue
        seen.add(p.hook)
        out.append({"hook": p.hook, "slug": p.slug, "platform": p.platform, "views": p.views})
        if len(out) == n:
            break
    return out


def summary(root: Path) -> dict[str, Any]:
    posts = latest(load_log(root))
    times, source = suggest_slots(root)
    return {"posts": per_post(posts), "platforms": per_platform(posts), "reels": per_reel(posts),
            "hooks": top_hooks(posts), "median": median_views(posts), "best_times": times,
            "best_times_source": source, "needs": max(0, MIN_POSTS - len(posts))}
