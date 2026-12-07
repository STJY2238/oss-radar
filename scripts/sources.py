"""Data collectors and pure parsers for OSS Radar (Python stdlib only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
import json
import math
import os
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

GITHUB_REPO_RE = re.compile(
    r"https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?=$|[^A-Za-z0-9_.-])"
)
GITHUB_IGNORED_OWNERS = {
    "topics",
    "trending",
    "explore",
    "marketplace",
    "features",
    "sponsors",
    "settings",
    "notifications",
    "login",
    "signup",
    "orgs",
    "users",
    "apps",
    "about",
    "pricing",
    "security",
    "enterprise",
    "site",
    "search",
}
HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
PERIOD_STARS_RE = re.compile(
    r"([\d,]+)\s+stars\s+(today|this week|this month)", re.IGNORECASE
)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
RUANYF_ISSUE_RE = re.compile(r"issue-(\d+)\.md$", re.IGNORECASE)
HELLOGITHUB_ISSUE_RE = re.compile(r"HelloGitHub(\d+)\.md$", re.IGNORECASE)

_LAST_GITHUB_SEARCH_TS = 0.0


def _clean_text(text: str | None) -> str:
    if not text:
        return ""
    stripped = HTML_TAG_RE.sub(" ", unescape(text))
    return WHITESPACE_RE.sub(" ", stripped).strip()


def _parse_int(value: str | int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None


def _parse_iso_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    raw = date_str.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _format_date_only(dt_str: str | None) -> str:
    dt = _parse_iso_date(dt_str)
    if dt:
        return dt.strftime("%Y-%m-%d")
    if dt_str and re.match(r"^\d{4}-\d{2}-\d{2}", dt_str.strip()):
        return dt_str.strip()[:10]
    return ""


def extract_github_repo_url(text: str | None) -> str:
    """Extract canonical https://github.com/owner/repo from text if present."""
    if not text:
        return ""
    for match in GITHUB_REPO_RE.finditer(text):
        owner, repo = match.group(1), match.group(2).rstrip(".")
        if not repo or owner.lower() in GITHUB_IGNORED_OWNERS:
            continue
        return f"https://github.com/{owner}/{repo}"
    return ""


def make_item(
    *,
    title: str,
    url: str,
    description: str = "",
    category: str = "external",
    source: str = "",
    repo_url: str = "",
    language: str = "",
    stars: int | None = None,
    stars_period: int | None = None,
    stars_per_day: float | None = None,
    points: int | None = None,
    created_at: str = "",
    updated_at: str = "",
    tags: list[str] | None = None,
    score: float = 0.0,
    is_new: bool = False,
    item_id: str | None = None,
) -> dict[str, Any]:
    """Create a normalized OSS Radar item dict."""
    canonical_repo = repo_url or extract_github_repo_url(url)
    releases_url = f"{canonical_repo}/releases" if canonical_repo else ""
    if not item_id:
        if canonical_repo:
            slug = canonical_repo.removeprefix("https://github.com/").lower()
            item_id = f"github:{slug}"
        else:
            item_id = f"url:{url.strip()}"
    return {
        "id": item_id,
        "title": _clean_text(title),
        "url": url.strip(),
        "repo_url": canonical_repo,
        "releases_url": releases_url,
        "description": _clean_text(description),
        "category": category,
        "source": source,
        "language": (language or "").strip(),
        "stars": stars,
        "stars_period": stars_period,
        "stars_per_day": stars_per_day,
        "points": points,
        "created_at": created_at,
        "updated_at": updated_at,
        "tags": list(tags or []),
        "score": round(float(score), 2),
        "is_new": bool(is_new),
    }


def http_get(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
) -> tuple[bytes, dict[str, str]]:
    """Fetch URL using stdlib urllib with safe GitHub token scoping."""
    req_headers: dict[str, str] = {
        "User-Agent": "oss-radar/1.0 (+https://github.com)",
        "Accept": "*/*",
    }
    if headers:
        req_headers.update(headers)

    host = (urlparse(url).hostname or "").lower()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if (
        token
        and host in {"api.github.com", "raw.githubusercontent.com"}
        and "Authorization" not in req_headers
    ):
        req_headers["Authorization"] = f"Bearer {token}"

    req = Request(url, headers=req_headers, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return body, resp_headers
    except HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(300).decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        raise RuntimeError(f"HTTP {exc.code} for {url}: {detail or exc.reason}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error for {url}: {exc.reason}") from exc


def http_get_text(
    url: str, headers: dict[str, str] | None = None, timeout: int = 20
) -> tuple[str, dict[str, str]]:
    body, resp_headers = http_get(url, headers=headers, timeout=timeout)
    return body.decode("utf-8", errors="replace"), resp_headers


def http_get_json(
    url: str, headers: dict[str, str] | None = None, timeout: int = 20
) -> tuple[Any, dict[str, str]]:
    merged = {"Accept": "application/vnd.github+json, application/json"}
    if headers:
        merged.update(headers)
    text, resp_headers = http_get_text(url, headers=merged, timeout=timeout)
    return json.loads(text), resp_headers


class _GitHubTrendingParser(HTMLParser):
    """Lightweight stdlib parser for GitHub Trending repository cards."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict[str, str]] = []
        self._in_article = False
        self._article_depth = 0
        self._current: dict[str, Any] | None = None
        self._capture_target: str | None = None
        self._capture_depth = 0
        self._buf: list[str] = []

    @staticmethod
    def _has_class(attrs: dict[str, str], target: str) -> bool:
        classes = attrs.get("class", "").split()
        return target in classes

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {k: (v or "") for k, v in attrs_list}
        if tag == "article" and self._has_class(attrs, "Box-row"):
            self._in_article = True
            self._article_depth = 1
            self._current = {
                "repo": "",
                "description": "",
                "language": "",
                "stars": "",
                "period_text": "",
            }
            return

        if not self._in_article or self._current is None:
            return

        self._article_depth += 1

        if tag == "h2":
            self._start_capture("h2")
        elif tag == "a" and self._capture_target == "h2":
            href = attrs.get("href", "").strip()
            parts = [p for p in href.split("/") if p]
            if len(parts) == 2 and not self._current["repo"]:
                self._current["repo"] = f"{parts[0]}/{parts[1]}"
        elif tag == "p" and not self._current["description"]:
            self._start_capture("p")
        elif (
            tag == "span"
            and attrs.get("itemprop") == "programmingLanguage"
            and not self._current["language"]
        ):
            self._start_capture("language")
        elif tag == "a" and attrs.get("href", "").endswith("/stargazers"):
            self._start_capture("stars")
        elif tag == "span" and self._has_class(attrs, "float-sm-right"):
            self._start_capture("period")

    def handle_endtag(self, tag: str) -> None:
        if not self._in_article or self._current is None:
            return

        if self._capture_target is not None:
            self._capture_depth -= 1
            if self._capture_depth <= 0:
                text = WHITESPACE_RE.sub(" ", "".join(self._buf)).strip()
                if self._capture_target == "h2" and not self._current["repo"]:
                    cleaned = text.replace(" ", "")
                    if "/" in cleaned:
                        self._current["repo"] = cleaned
                elif self._capture_target == "p":
                    self._current["description"] = text
                elif self._capture_target == "language":
                    self._current["language"] = text
                elif self._capture_target == "stars":
                    self._current["stars"] = text
                elif self._capture_target == "period":
                    self._current["period_text"] = text
                self._capture_target = None
                self._buf = []

        self._article_depth -= 1
        if self._article_depth <= 0:
            if self._current["repo"]:
                self.rows.append(self._current)
            self._in_article = False
            self._current = None

    def handle_data(self, data: str) -> None:
        if self._capture_target is not None:
            self._buf.append(data)

    def _start_capture(self, target: str) -> None:
        if self._capture_target is None:
            self._capture_target = target
            self._capture_depth = 1
            self._buf = []
        elif self._capture_target == target:
            self._capture_depth += 1


def parse_github_trending_html(
    html_text: str, since: str = "weekly", limit: int = 20
) -> list[dict[str, Any]]:
    """Parse GitHub Trending HTML into normalized radar items."""
    parser = _GitHubTrendingParser()
    parser.feed(html_text)
    parser.close()

    items: list[dict[str, Any]] = []
    divisor = {"daily": 1.0, "weekly": 7.0, "monthly": 30.0}.get(since, 7.0)

    for row in parser.rows[:limit]:
        repo_slug = row["repo"].strip("/")
        if "/" not in repo_slug:
            continue
        repo_url = f"https://github.com/{repo_slug}"
        stars = _parse_int(row.get("stars"))
        period_match = PERIOD_STARS_RE.search(row.get("period_text", ""))
        stars_period = _parse_int(period_match.group(1)) if period_match else None
        velocity = (
            round(stars_period / divisor, 1) if stars_period is not None else None
        )
        score = float(stars_period or 0) * 2.0 + math.log10(max((stars or 1), 1)) * 15.0
        items.append(
            make_item(
                title=repo_slug,
                url=repo_url,
                repo_url=repo_url,
                description=row.get("description", ""),
                category="trending",
                source="GitHub Trending",
                language=row.get("language", ""),
                stars=stars,
                stars_period=stars_period,
                stars_per_day=velocity,
                tags=[since],
                score=score,
            )
        )
    return items


def score_github_repo(
    repo_dict: dict[str, Any],
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Compute star velocity and freshness-weighted ranking metrics for a GitHub API repo."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    stars = int(repo_dict.get("stargazers_count") or 0)
    created_dt = _parse_iso_date(repo_dict.get("created_at")) or now
    pushed_dt = _parse_iso_date(
        repo_dict.get("pushed_at") or repo_dict.get("updated_at")
    ) or now

    age_days = max(1.0, (now - created_dt).total_seconds() / 86400.0)
    days_since_push = max(0.0, (now - pushed_dt).total_seconds() / 86400.0)
    stars_per_day = stars / age_days

    youth_bonus = 1.0 + max(0.0, (180.0 - min(age_days, 180.0)) / 90.0)
    recency_bonus = 1.0 + max(0.0, (30.0 - min(days_since_push, 30.0)) / 60.0)
    score = (stars_per_day * 12.0 + math.log10(max(stars, 1)) * 20.0) * youth_bonus * recency_bonus

    return {
        "age_days": round(age_days, 1),
        "stars_per_day": round(stars_per_day, 1),
        "recency_bonus": round(recency_bonus, 3),
        "youth_bonus": round(youth_bonus, 3),
        "score": round(score, 2),
    }


def _repo_dict_to_item(
    repo_dict: dict[str, Any],
    category: str,
    source: str,
    now_utc: datetime,
) -> dict[str, Any]:
    metrics = score_github_repo(repo_dict, now_utc=now_utc)
    full_name = repo_dict.get("full_name") or repo_dict.get("name") or ""
    html_url = repo_dict.get("html_url") or (
        f"https://github.com/{full_name}" if full_name else ""
    )
    topics = [str(t) for t in (repo_dict.get("topics") or [])[:5]]
    return make_item(
        title=full_name,
        url=html_url,
        repo_url=html_url,
        description=repo_dict.get("description") or "",
        category=category,
        source=source,
        language=repo_dict.get("language") or "",
        stars=int(repo_dict.get("stargazers_count") or 0),
        stars_per_day=metrics["stars_per_day"],
        created_at=_format_date_only(repo_dict.get("created_at")),
        updated_at=_format_date_only(
            repo_dict.get("pushed_at") or repo_dict.get("updated_at")
        ),
        tags=topics,
        score=metrics["score"],
    )


def fetch_github_search(
    query: str,
    per_page: int = 30,
    sort: str = "stars",
    token: str | None = None,
) -> list[dict[str, Any]]:
    """Query GitHub Search Repositories API with polite rate-limit pacing."""
    global _LAST_GITHUB_SEARCH_TS
    effective_token = (token if token is not None else os.environ.get("GITHUB_TOKEN", "")).strip()
    if not effective_token and _LAST_GITHUB_SEARCH_TS > 0:
        elapsed = time.monotonic() - _LAST_GITHUB_SEARCH_TS
        if elapsed < 1.2:
            time.sleep(1.2 - elapsed)

    params = urlencode(
        {
            "q": query,
            "sort": sort,
            "order": "desc",
            "per_page": min(max(per_page, 1), 50),
        }
    )
    url = f"https://api.github.com/search/repositories?{params}"
    headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
    if effective_token:
        headers["Authorization"] = f"Bearer {effective_token}"

    data, resp_headers = http_get_json(url, headers=headers)
    _LAST_GITHUB_SEARCH_TS = time.monotonic()

    remaining = _parse_int(resp_headers.get("x-ratelimit-remaining"))
    if remaining is not None and remaining <= 1:
        time.sleep(2.0)

    return list(data.get("items") or [])


def fetch_github_trending(limit: int = 20, since: str = "weekly") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    name = "GitHub Trending"
    try:
        html_text, _ = http_get_text(f"https://github.com/trending?since={quote(since)}")
        items = parse_github_trending_html(html_text, since=since, limit=limit)
        if not items:
            return [], {"name": name, "ok": False, "count": 0, "error": "Parsed 0 trending repos"}
        return items, {"name": name, "ok": True, "count": len(items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": str(exc)}


def fetch_global_fast_rising(
    cfg: dict[str, Any], now_utc: datetime | None = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Discover new repositories and rapidly accelerating recent repos."""
    name = "GitHub 飙升黑马"
    now = now_utc or datetime.now(timezone.utc)
    try:
        new_days = int(cfg.get("new_repos_days", 14))
        new_min = int(cfg.get("new_repos_min_stars", 100))
        new_limit = int(cfg.get("limit", 12))

        rockets_days = int(cfg.get("rockets_days", 90))
        rockets_min = int(cfg.get("rockets_min_stars", 500))
        rockets_pushed = int(cfg.get("rockets_pushed_days", 14))
        rockets_limit = int(cfg.get("rockets_limit", 12))

        created_new = (now - timedelta(days=new_days)).strftime("%Y-%m-%d")
        created_rocket = (now - timedelta(days=rockets_days)).strftime("%Y-%m-%d")
        pushed_rocket = (now - timedelta(days=rockets_pushed)).strftime("%Y-%m-%d")

        q1 = f"created:>{created_new} stars:>={new_min} archived:false fork:false"
        q2 = f"created:>{created_rocket} pushed:>{pushed_rocket} stars:>={rockets_min} archived:false fork:false"

        raw1 = fetch_github_search(q1, per_page=max(new_limit * 2, 20))
        raw2 = fetch_github_search(q2, per_page=max(rockets_limit * 2, 20))

        seen_ids: set[str] = set()
        combined: list[dict[str, Any]] = []
        for raw, tag_label in [(raw1, "新锐项目"), (raw2, "高速飙升")]:
            for repo_dict in raw:
                item = _repo_dict_to_item(
                    repo_dict,
                    category="fast_rising",
                    source="GitHub Search",
                    now_utc=now,
                )
                if item["id"] in seen_ids:
                    continue
                seen_ids.add(item["id"])
                if tag_label not in item["tags"]:
                    item["tags"] = [tag_label] + item["tags"][:4]
                combined.append(item)

        combined.sort(key=lambda x: x["score"], reverse=True)
        final_items = combined[: max(new_limit, rockets_limit) + 6]
        return final_items, {"name": name, "ok": True, "count": len(final_items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": str(exc)}


def fetch_github_category(
    cat_cfg: dict[str, Any], now_utc: datetime | None = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch and velocity-rank GitHub repos for one user category."""
    now = now_utc or datetime.now(timezone.utc)
    cat_id = cat_cfg["id"]
    cat_name = cat_cfg["name"]
    try:
        min_stars = int(cat_cfg.get("min_stars", 100))
        pushed_days = int(cat_cfg.get("pushed_days", 60))
        limit = int(cat_cfg.get("limit", 10))
        pushed_after = (now - timedelta(days=pushed_days)).strftime("%Y-%m-%d")

        parts = [
            cat_cfg["query_terms"],
            f"stars:>={min_stars}",
            f"pushed:>{pushed_after}",
            "archived:false",
            "fork:false",
        ]
        if cat_cfg.get("created_days"):
            created_after = (now - timedelta(days=int(cat_cfg["created_days"]))).strftime(
                "%Y-%m-%d"
            )
            parts.append(f"created:>{created_after}")

        raw = fetch_github_search(" ".join(parts), per_page=max(limit * 3, 25))
        items = [
            _repo_dict_to_item(
                repo_dict,
                category=cat_id,
                source="GitHub Search",
                now_utc=now,
            )
            for repo_dict in raw
        ]
        items.sort(key=lambda x: x["score"], reverse=True)
        selected = items[:limit]
        return selected, {"name": f"GitHub · {cat_name}", "ok": True, "count": len(selected), "error": ""}
    except Exception as exc:
        return [], {"name": f"GitHub · {cat_name}", "ok": False, "count": 0, "error": str(exc)}


def parse_ruanyf_weekly_markdown(
    md_text: str, issue_url: str = "", limit: int = 15
) -> list[dict[str, Any]]:
    """Extract items under '## 工具' and '## 资源' headings from Ruanyf Weekly markdown."""
    items: list[dict[str, Any]] = []
    in_target_section = False
    current_heading = ""
    current_item: dict[str, Any] | None = None

    def _flush_current() -> None:
        nonlocal current_item
        if current_item is not None and len(items) < limit:
            items.append(current_item)
        current_item = None

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            _flush_current()
            heading_text = line[3:].strip()
            in_target_section = ("工具" in heading_text) or ("资源" in heading_text)
            current_heading = heading_text
            continue
        if line.startswith("# "):
            _flush_current()
            in_target_section = False
            continue
        if not in_target_section or not line:
            continue
        if line.startswith("![") or line.startswith("<img"):
            continue

        # Match numbered/bulleted items or bold/plain markdown links
        # e.g. "1、[ProjectName](https://...)：desc" or "- [ProjectName](https://...) - desc"
        link_match = MD_LINK_RE.search(line)
        is_entry_start = bool(
            re.match(r"^(?:\d+[、.)\s]|[-*]\s)", line) and link_match
        )
        if is_entry_start and link_match:
            _flush_current()
            title = link_match.group(1).strip()
            url = link_match.group(2).strip()
            after = line[link_match.end() :].lstrip(" ：:,-—–")
            repo_url = extract_github_repo_url(url)
            current_item = make_item(
                title=title,
                url=url,
                repo_url=repo_url,
                description=after,
                category="external",
                source="阮一峰周刊",
                tags=[current_heading] if current_heading else ["周刊"],
                score=85.0 - len(items),
            )
        elif current_item is not None and not line.startswith(("```", ">", "|")):
            # Append first descriptive sentence if item had no inline description
            if not current_item["description"]:
                current_item["description"] = _clean_text(line)
            elif len(current_item["description"]) < 80:
                extra = _clean_text(line)
                if extra:
                    current_item["description"] = f"{current_item['description']} {extra}".strip()

    _flush_current()
    if issue_url:
        for item in items:
            item.setdefault("tags", [])
    return items[:limit]


def fetch_ruanyf_weekly(limit: int = 15) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    name = "阮一峰周刊"
    try:
        entries, _ = http_get_json("https://api.github.com/repos/ruanyf/weekly/contents/docs")
        candidates: list[tuple[int, dict[str, Any]]] = []
        for entry in entries:
            m = RUANYF_ISSUE_RE.search(entry.get("name", ""))
            if m and entry.get("download_url"):
                candidates.append((int(m.group(1)), entry))
        if not candidates:
            return [], {"name": name, "ok": False, "count": 0, "error": "No issue markdown found"}
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        issue_num, latest = candidates[0]
        md_text, _ = http_get_text(latest["download_url"])
        issue_url = latest.get("html_url", "")
        items = parse_ruanyf_weekly_markdown(md_text, issue_url=issue_url, limit=limit)
        for item in items:
            item["tags"] = [f"第{issue_num}期"] + item["tags"][:2]
        return items, {"name": name, "ok": True, "count": len(items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": str(exc)}


def parse_rss_or_atom(
    xml_text: str, source_name: str, limit: int = 15
) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML feeds without external dependencies."""
    root = ET.fromstring(xml_text.strip())
    root_name = root.tag.rsplit("}", 1)[-1].lower()
    items: list[dict[str, Any]] = []

    def _child_text(elem: ET.Element, target: str) -> str:
        for child in elem:
            if child.tag.rsplit("}", 1)[-1].lower() == target:
                return "".join(child.itertext()).strip()
        return ""

    if root_name == "rss" or any(
        child.tag.rsplit("}", 1)[-1].lower() == "channel" for child in root
    ):
        channel = None
        for child in root:
            if child.tag.rsplit("}", 1)[-1].lower() == "channel":
                channel = child
                break
        container = channel if channel is not None else root
        raw_entries = [
            child
            for child in container
            if child.tag.rsplit("}", 1)[-1].lower() == "item"
        ]
        for idx, entry in enumerate(raw_entries[:limit]):
            title = _child_text(entry, "title")
            link = _child_text(entry, "link")
            desc_raw = _child_text(entry, "description") or _child_text(entry, "encoded")
            pub_date = _child_text(entry, "pubdate")
            repo_url = extract_github_repo_url(link) or extract_github_repo_url(desc_raw)
            if title and link:
                items.append(
                    make_item(
                        title=title,
                        url=link,
                        repo_url=repo_url,
                        description=_clean_text(desc_raw)[:240],
                        category="external",
                        source=source_name,
                        updated_at=_format_date_only(pub_date),
                        score=80.0 - idx,
                    )
                )
    else:
        raw_entries = [
            child for child in root if child.tag.rsplit("}", 1)[-1].lower() == "entry"
        ]
        for idx, entry in enumerate(raw_entries[:limit]):
            title = _child_text(entry, "title")
            link = ""
            for child in entry:
                if child.tag.rsplit("}", 1)[-1].lower() == "link":
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate")
                    if href and (rel == "alternate" or not link):
                        link = href
            if not link:
                link = _child_text(entry, "link")
            desc_raw = _child_text(entry, "summary") or _child_text(entry, "content")
            updated = _child_text(entry, "updated") or _child_text(entry, "published")
            repo_url = extract_github_repo_url(link) or extract_github_repo_url(desc_raw)
            if title and link:
                items.append(
                    make_item(
                        title=title,
                        url=link,
                        repo_url=repo_url,
                        description=_clean_text(desc_raw)[:240],
                        category="external",
                        source=source_name,
                        updated_at=_format_date_only(updated),
                        score=80.0 - idx,
                    )
                )
    return items


def parse_hellogithub_markdown(
    md_text: str, issue_url: str = "", limit: int = 15
) -> list[dict[str, Any]]:
    """Parse HelloGitHub monthly issue markdown into normalized items."""
    items: list[dict[str, Any]] = []
    current_section = ""
    current_item: dict[str, Any] | None = None

    def _flush() -> None:
        nonlocal current_item
        if current_item is not None and len(items) < limit:
            items.append(current_item)
        current_item = None

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            _flush()
            current_section = line[3:].strip()
            continue
        if line.startswith("### "):
            _flush()
            link_match = MD_LINK_RE.search(line)
            if link_match:
                title = link_match.group(1).strip()
                url = link_match.group(2).strip()
                repo_url = extract_github_repo_url(url)
                current_item = make_item(
                    title=title,
                    url=url,
                    repo_url=repo_url,
                    description="",
                    category="external",
                    source="HelloGitHub",
                    tags=[current_section] if current_section else ["月刊"],
                    score=88.0 - len(items),
                )
            continue
        if current_item is not None and line and not line.startswith(("![", "<img", "```", "|")):
            cleaned = _clean_text(line.lstrip("> "))
            if cleaned and not cleaned.startswith("http"):
                if not current_item["description"]:
                    current_item["description"] = cleaned[:240]
                elif len(current_item["description"]) < 100:
                    current_item["description"] = f"{current_item['description']} {cleaned}"[:240]

    _flush()
    return items[:limit]


def fetch_hellogithub(limit: int = 15) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    name = "HelloGitHub"
    rss_err = ""
    try:
        xml_text, _ = http_get_text("https://hellogithub.com/rss")
        items = parse_rss_or_atom(xml_text, source_name=name, limit=limit)
        if items:
            return items, {"name": name, "ok": True, "count": len(items), "error": ""}
        rss_err = "RSS returned 0 items"
    except Exception as exc:
        rss_err = str(exc)

    # Fallback to official GitHub monthly markdown repository
    try:
        entries, _ = http_get_json(
            "https://api.github.com/repos/521xueweihan/HelloGitHub/contents/content"
        )
        candidates: list[tuple[int, dict[str, Any]]] = []
        for entry in entries:
            m = HELLOGITHUB_ISSUE_RE.search(entry.get("name", ""))
            if m and entry.get("download_url"):
                candidates.append((int(m.group(1)), entry))
        if not candidates:
            return [], {"name": name, "ok": False, "count": 0, "error": rss_err or "No fallback issues"}
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        issue_num, latest = candidates[0]
        md_text, _ = http_get_text(latest["download_url"])
        items = parse_hellogithub_markdown(
            md_text, issue_url=latest.get("html_url", ""), limit=limit
        )
        for item in items:
            item["tags"] = [f"第{issue_num}期"] + item["tags"][:2]
        return items, {"name": name, "ok": True, "count": len(items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": f"{rss_err}; fallback: {exc}"}


def parse_show_hn_json(payload: dict[str, Any], limit: int = 15) -> list[dict[str, Any]]:
    """Parse Algolia HN Show HN search response."""
    items: list[dict[str, Any]] = []
    for hit in (payload.get("hits") or [])[:limit]:
        raw_title = (hit.get("title") or "").strip()
        if not raw_title:
            continue
        title = re.sub(r"^Show HN:\s*", "", raw_title, flags=re.IGNORECASE).strip()
        object_id = hit.get("objectID", "")
        hn_url = f"https://news.ycombinator.com/item?id={object_id}" if object_id else ""
        url = (hit.get("url") or "").strip() or hn_url
        repo_url = extract_github_repo_url(url) or extract_github_repo_url(
            hit.get("story_text") or ""
        )
        points = _parse_int(hit.get("points")) or 0
        comments = _parse_int(hit.get("num_comments")) or 0
        desc = _clean_text(hit.get("story_text") or "")[:200]
        if not desc:
            desc = f"HN 热度 {points} pts · {comments} 条讨论"
        items.append(
            make_item(
                title=title,
                url=url,
                repo_url=repo_url,
                description=desc,
                category="external",
                source="Show HN",
                points=points,
                created_at=_format_date_only(hit.get("created_at")),
                tags=["Show HN"],
                score=float(points) + comments * 0.5,
            )
        )
    return items


def fetch_show_hn(
    limit: int = 15, min_points: int = 30
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    name = "Show HN"
    try:
        since_ts = int((datetime.now(timezone.utc) - timedelta(days=14)).timestamp())
        params = urlencode(
            {
                "tags": "show_hn",
                "numericFilters": f"created_at_i>{since_ts},points>={min_points}",
                "hitsPerPage": limit,
            }
        )
        data, _ = http_get_json(f"https://hn.algolia.com/api/v1/search?{params}")
        items = parse_show_hn_json(data, limit=limit)
        return items, {"name": name, "ok": True, "count": len(items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": str(exc)}


def parse_v2ex_json(payload: list[dict[str, Any]], limit: int = 15) -> list[dict[str, Any]]:
    """Parse V2EX topics API list and extract GitHub links from topic content."""
    items: list[dict[str, Any]] = []
    for idx, topic in enumerate(payload[:limit]):
        title = (topic.get("title") or "").strip()
        url = (topic.get("url") or "").strip()
        if not title or not url:
            continue
        content = topic.get("content") or topic.get("content_rendered") or ""
        repo_url = extract_github_repo_url(content) or extract_github_repo_url(url)
        replies = _parse_int(topic.get("replies")) or 0
        created_ts = topic.get("created")
        created_at = ""
        if isinstance(created_ts, (int, float)):
            created_at = datetime.fromtimestamp(created_ts, tz=timezone.utc).strftime(
                "%Y-%m-%d"
            )
        desc = _clean_text(content)[:200]
        items.append(
            make_item(
                title=title,
                url=url,
                repo_url=repo_url,
                description=desc,
                category="external",
                source="V2EX 分享创造",
                points=replies,
                created_at=created_at,
                tags=["开源自荐"] if repo_url else ["分享创造"],
                score=70.0 + replies - idx * 0.5,
            )
        )
    return items


def fetch_v2ex_create(limit: int = 15) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    name = "V2EX 分享创造"
    try:
        data, _ = http_get_json("https://www.v2ex.com/api/topics/show.json?node_name=create")
        if not isinstance(data, list):
            return [], {"name": name, "ok": False, "count": 0, "error": "Unexpected JSON shape"}
        items = parse_v2ex_json(data, limit=limit)
        return items, {"name": name, "ok": True, "count": len(items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": str(exc)}


def fetch_appinn(limit: int = 12) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    name = "小众软件"
    try:
        xml_text, _ = http_get_text("https://www.appinn.com/feed/")
        items = parse_rss_or_atom(xml_text, source_name=name, limit=limit)
        return items, {"name": name, "ok": True, "count": len(items), "error": ""}
    except Exception as exc:
        return [], {"name": name, "ok": False, "count": 0, "error": str(exc)}
