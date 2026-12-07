"""History tracking, README.md rendering, and dashboard JSON output for OSS Radar."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any

ANCHOR_CLEAN_RE = re.compile(r"[^\w\u4e00-\u9fff-]+")


def _escape_cell(text: str | None, max_len: int = 100) -> str:
    """Escape Markdown table pipes and collapse newlines."""
    if not text:
        return "—"
    cleaned = " ".join(str(text).replace("\r", " ").replace("\n", " ").split())
    cleaned = cleaned.replace("|", "\\|")
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def _format_number(value: int | None) -> str:
    if value is None:
        return "—"
    if value >= 1000:
        return f"{value / 1000:.1f}k" if value < 100000 else f"{value // 1000}k"
    return str(value)


def update_history(
    items: list[dict[str, Any]],
    history_path: Path,
    now_utc: datetime,
    new_badge_days: int = 7,
    retention_days: int = 180,
) -> dict[str, str]:
    """Update first-seen dates, mark NEW items, and prune expired history entries."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")

    seen: dict[str, str] = {}
    if history_path.exists():
        try:
            raw = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("seen"), dict):
                seen = {
                    str(k): str(v)
                    for k, v in raw["seen"].items()
                    if isinstance(k, str) and isinstance(v, str)
                }
        except Exception:
            seen = {}

    cutoff_retention = (now_utc - timedelta(days=retention_days)).strftime("%Y-%m-%d")
    pruned_seen = {
        item_id: first_date
        for item_id, first_date in seen.items()
        if first_date >= cutoff_retention
    }

    new_cutoff = now_utc - timedelta(days=max(new_badge_days - 1, 0))
    new_cutoff_str = new_cutoff.strftime("%Y-%m-%d")

    for item in items:
        item_id = item["id"]
        first_seen = pruned_seen.get(item_id)
        if not first_seen:
            first_seen = today_str
            pruned_seen[item_id] = first_seen
        item["is_new"] = first_seen >= new_cutoff_str

    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(
        json.dumps({"seen": dict(sorted(pruned_seen.items()))}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    return pruned_seen


def _format_github_metrics(item: dict[str, Any]) -> str:
    parts: list[str] = []
    if item.get("stars") is not None:
        parts.append(f"⭐ {_format_number(item['stars'])}")
    if item.get("stars_period") is not None:
        parts.append(f"🔥 +{_format_number(item['stars_period'])}/周")
    elif item.get("stars_per_day") is not None and item["stars_per_day"] > 0:
        parts.append(f"⚡ {item['stars_per_day']:.1f}★/天")
    return " · ".join(parts) if parts else "—"


def _render_github_table(items: list[dict[str, Any]]) -> list[str]:
    if not items:
        return ["_本轮暂无抓取到数据（可能受限流或网络波动影响，下次运行将自动恢复）。_", ""]

    lines = [
        "| 项目 | 热度 / 增速 | 语言 | 简介 | 快捷操作 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for item in items:
        badge = "🆕 " if item.get("is_new") else ""
        title_cell = f"{badge}[**{_escape_cell(item['title'], 60)}**]({item['url']})"
        metrics_cell = _format_github_metrics(item)
        lang_cell = _escape_cell(item.get("language") or "—", 24)
        desc_cell = _escape_cell(item.get("description") or "暂无简介", 95)
        actions: list[str] = []
        if item.get("repo_url"):
            actions.append(f"[Repo]({item['repo_url']})")
        if item.get("releases_url"):
            actions.append(f"[Releases]({item['releases_url']})")
        action_cell = " · ".join(actions) if actions else f"[打开]({item['url']})"
        lines.append(
            f"| {title_cell} | {metrics_cell} | {lang_cell} | {desc_cell} | {action_cell} |"
        )
    lines.append("")
    return lines


def _render_external_table(items: list[dict[str, Any]]) -> list[str]:
    if not items:
        return ["_暂无条目。_", ""]
    lines = [
        "| 标题 | 热度 / 标签 | 简介 | 链接 |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for item in items:
        badge = "🆕 " if item.get("is_new") else ""
        title_cell = f"{badge}[**{_escape_cell(item['title'], 70)}**]({item['url']})"
        meta_parts: list[str] = []
        if item.get("points") is not None:
            meta_parts.append(f"💬 {item['points']}")
        if item.get("tags"):
            meta_parts.append(" / ".join(_escape_cell(t, 20) for t in item["tags"][:2]))
        meta_cell = " · ".join(meta_parts) if meta_parts else "—"
        desc_cell = _escape_cell(item.get("description") or "点击查看详情", 95)
        links = [f"[原文]({item['url']})"]
        if item.get("repo_url") and item["repo_url"] != item["url"]:
            links.append(f"[GitHub]({item['repo_url']})")
        if item.get("releases_url"):
            links.append(f"[Releases]({item['releases_url']})")
        lines.append(
            f"| {title_cell} | {meta_cell} | {desc_cell} | {' · '.join(links)} |"
        )
    lines.append("")
    return lines


def render_readme(payload: dict[str, Any], config: dict[str, Any]) -> str:
    """Render the full GitHub README.md report from normalized radar payload."""
    meta = payload.get("meta", {})
    items = payload.get("items", [])
    sources_status = payload.get("sources_status", [])

    site_title = config.get("site_title", "OSS Radar · 开源宝藏软件雷达")
    updated_local = meta.get("updated_at_local", "")
    total_count = len(items)
    new_count = sum(1 for item in items if item.get("is_new"))

    lines: list[str] = [
        f"# 🛰️ {site_title}",
        "",
        f"> **每日自动聚合 GitHub 高速飙升开源项目与高质量野生软件首发源** · 上次更新：`{updated_local}` · 共收录 **{total_count}** 项（其中 🆕 新发现 **{new_count}** 项）",
        "",
    ]

    if meta.get("is_demo"):
        lines.extend(
            [
                "> [!NOTE]",
                "> 当前显示的是**离线示例数据（Demo Mode）**，用于本地预览排版与交互看板。推送至 GitHub 并运行一次 `Actions -> Update OSS Radar` 后，将自动替换为实时抓取数据。详见 [SETUP.md](SETUP.md)。",
                "",
            ]
        )

    lines.extend(
        [
            "### 🧭 快速入口",
            "",
            "- 🌐 **交互式网页看板**：启用 GitHub Pages（`main` 分支 `/docs` 目录）后可按关键词搜索、分类筛选、一键收藏（源码见 [`docs/index.html`](docs/index.html)）",
            "- ⚙️ **部署与自定义指南**：[SETUP.md](SETUP.md) · 订阅方向配置：[`config.json`](config.json)",
            "- 📑 **直达板块**：[🔥 趋势与飙升黑马](#-本周趋势--飙升黑马) · [☁️ 网盘与下载](#️-网盘与下载工具) · [🎬 影音与娱乐](#-影音与娱乐) · [🖥️ 桌面效率](#️-桌面效率与系统增强) · [🤖 AI与开发](#-ai-应用与开发提效) · [🏠 自托管极客](#-自托管与极客工具) · [📡 站外精选雷达](#-站外精选雷达)",
            "",
        ]
    )

    if sources_status:
        lines.extend(
            [
                "<details>",
                "<summary>📡 数据源抓取状态总览（点击展开）</summary>",
                "",
                "| 数据源 | 状态 | 收录数 | 备注 |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for st in sources_status:
            state = "✅ 正常" if st.get("ok") else "⚠️ 跳过/异常"
            err = _escape_cell(st.get("error") or "—", 60)
            lines.append(
                f"| {_escape_cell(st.get('name', ''), 40)} | {state} | {st.get('count', 0)} | {err} |"
            )
        lines.extend(["", "</details>", ""])

    # Section 1: Trending & Fast Rising
    trending_items = [i for i in items if i.get("category") == "trending"]
    fast_items = [i for i in items if i.get("category") == "fast_rising"]

    lines.extend(
        [
            "---",
            "",
            "## 🔥 本周趋势 & 飙升黑马",
            "",
            "### 📈 GitHub Weekly Trending",
            "",
            *_render_github_table(trending_items),
            "### 🚀 近期新建 & 高速飙升黑马",
            "",
            *_render_github_table(fast_items),
        ]
    )

    # Section 2: 5 Category Sections
    for cat in config.get("github", {}).get("categories", []):
        cat_id = cat["id"]
        emoji = cat.get("emoji", "📦")
        cat_name = cat["name"]
        cat_desc = cat.get("description", "")
        cat_items = [i for i in items if i.get("category") == cat_id]
        lines.extend(
            [
                "---",
                "",
                f"## {emoji} {cat_name}",
                "",
                f"_{cat_desc}_",
                "",
                *_render_github_table(cat_items),
            ]
        )

    # Section 3: External Sources grouped by source name
    external_items = [i for i in items if i.get("category") == "external"]
    lines.extend(
        [
            "---",
            "",
            "## 📡 站外精选雷达",
            "",
            "_聚合阮一峰周刊「工具/资源」、HelloGitHub、Show HN、V2EX 分享创造、小众软件等首发源。_",
            "",
        ]
    )

    seen_sources: list[str] = []
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in external_items:
        src = item.get("source") or "其他"
        if src not in grouped:
            grouped[src] = []
            seen_sources.append(src)
        grouped[src].append(item)

    if not seen_sources:
        lines.extend(["_本轮暂无站外精选数据。_", ""])
    else:
        for src in seen_sources:
            lines.extend([f"### 📌 {src}", "", *_render_external_table(grouped[src])])

    return "\n".join(lines).rstrip() + "\n"


def write_dashboard_data(payload: dict[str, Any], output_path: Path) -> None:
    """Write normalized radar payload to docs/data.json."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
