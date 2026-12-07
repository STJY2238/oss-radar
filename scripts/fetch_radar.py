"""CLI entry point for OSS Radar."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any

# Allow direct execution as `python scripts/fetch_radar.py`
_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPTS_DIR.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from render import render_readme, update_history, write_dashboard_data  # noqa: E402
from translator import translate_items  # noqa: E402
from sources import (  # noqa: E402
    fetch_appinn,
    fetch_github_category,
    fetch_github_trending,
    fetch_global_fast_rising,
    fetch_hellogithub,
    fetch_ruanyf_weekly,
    fetch_show_hn,
    fetch_v2ex_create,
    make_item,
)


def _dedupe_within_categories(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (item.get("category", ""), item.get("id", ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def build_demo_data(now_utc: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build curated offline demo items covering every section for local preview."""
    today = now_utc.strftime("%Y-%m-%d")
    demo_items = [
        # Trending
        make_item(
            title="localsend/localsend",
            url="https://github.com/localsend/localsend",
            repo_url="https://github.com/localsend/localsend",
            description="开源跨平台局域网文件互传神器，无需联网或配置，支持 Windows/macOS/Linux/Android/iOS。",
            category="trending",
            source="GitHub Trending",
            language="Dart",
            stars=54200,
            stars_period=1240,
            stars_per_day=177.1,
            updated_at=today,
            tags=["weekly", "cross-platform"],
            score=2550.0,
        ),
        make_item(
            title="2dust/v2rayN",
            url="https://github.com/2dust/v2rayN",
            repo_url="https://github.com/2dust/v2rayN",
            description="支持多核心与跨平台桌面的网络代理客户端，界面直观，社区生态丰富。",
            category="trending",
            source="GitHub Trending",
            language="C#",
            stars=72800,
            stars_period=860,
            stars_per_day=122.9,
            updated_at=today,
            tags=["weekly", "desktop"],
            score=1790.0,
        ),
        # Fast rising
        make_item(
            title="LunFengChen/HGhubX",
            url="https://github.com/LunFengChen/HGhubX",
            repo_url="https://github.com/LunFengChen/HGhubX",
            description="基于 Tauri 2 + Rust + React 的插件化跨平台媒体播放器，支持竖屏短剧流与多端适配。",
            category="fast_rising",
            source="GitHub Search",
            language="Rust",
            stars=1850,
            stars_per_day=46.3,
            created_at=today,
            updated_at=today,
            tags=["高速飙升", "tauri", "player"],
            score=1120.0,
        ),
        make_item(
            title="OpenListTeam/OpenList",
            url="https://github.com/OpenListTeam/OpenList",
            repo_url="https://github.com/OpenListTeam/OpenList",
            description="社区驱动的多网盘文件列表与 WebDAV 挂载服务，支持数十种主流云盘统一管理。",
            category="fast_rising",
            source="GitHub Search",
            language="Go",
            stars=4600,
            stars_per_day=68.5,
            created_at=today,
            updated_at=today,
            tags=["新锐项目", "webdav", "netdisk"],
            score=1480.0,
        ),
        # cloud_download
        make_item(
            title="GopeedLab/gopeed",
            url="https://github.com/GopeedLab/gopeed",
            repo_url="https://github.com/GopeedLab/gopeed",
            description="现代化的高速跨平台下载器，支持 HTTP/BitTorrent/Magnet 协议与扩展插件生态。",
            category="cloud_download",
            source="GitHub Search",
            language="Dart",
            stars=17200,
            stars_per_day=24.8,
            updated_at=today,
            tags=["downloader", "aria2", "flutter"],
            score=620.0,
        ),
        make_item(
            title="agalwood/Motrix",
            url="https://github.com/agalwood/Motrix",
            repo_url="https://github.com/agalwood/Motrix",
            description="全能型桌面下载工具，内置 aria2 核心，支持 HTTP/FTP/BT/磁力链与简洁界面。",
            category="cloud_download",
            source="GitHub Search",
            language="JavaScript",
            stars=45900,
            stars_per_day=19.2,
            updated_at=today,
            tags=["downloader", "aria2"],
            score=530.0,
        ),
        # media
        make_item(
            title="Minireel/HGhub",
            url="https://github.com/Minireel/HGhub",
            repo_url="https://github.com/Minireel/HGhub",
            description="基于 Tauri 2 与 Rust 的插件化通用视频播放器，轻量跨端，支持订阅源扩展。",
            category="media",
            source="GitHub Search",
            language="Rust",
            stars=1420,
            stars_per_day=31.5,
            updated_at=today,
            tags=["video-player", "tauri"],
            score=760.0,
        ),
        make_item(
            title="jellyfin/jellyfin",
            url="https://github.com/jellyfin/jellyfin",
            repo_url="https://github.com/jellyfin/jellyfin",
            description="完全免费开源的个人媒体服务器系统，支持硬解转码、海报墙与多端客户端播放。",
            category="media",
            source="GitHub Search",
            language="C#",
            stars=36800,
            stars_per_day=22.4,
            updated_at=today,
            tags=["media-server", "self-hosted"],
            score=580.0,
        ),
        # desktop
        make_item(
            title="Flow-Launcher/Flow.Launcher",
            url="https://github.com/Flow-Launcher/Flow.Launcher",
            repo_url="https://github.com/Flow-Launcher/Flow.Launcher",
            description="Windows 键盘效率启动器，支持文件搜索、命令行、网页直达与丰富的社区插件。",
            category="desktop",
            source="GitHub Search",
            language="C#",
            stars=9400,
            stars_per_day=15.6,
            updated_at=today,
            tags=["launcher", "windows"],
            score=490.0,
        ),
        make_item(
            title="EcoPasteHub/EcoPaste",
            url="https://github.com/EcoPasteHub/EcoPaste",
            repo_url="https://github.com/EcoPasteHub/EcoPaste",
            description="基于 Tauri v2 开发的跨平台开源剪贴板管理工具，纯本地离线存储与极速检索。",
            category="desktop",
            source="GitHub Search",
            language="TypeScript",
            stars=4100,
            stars_per_day=28.0,
            updated_at=today,
            tags=["tauri", "clipboard"],
            score=710.0,
        ),
        # ai_dev
        make_item(
            title="CherryHQ/cherry-studio",
            url="https://github.com/CherryHQ/cherry-studio",
            repo_url="https://github.com/CherryHQ/cherry-studio",
            description="支持多模型提供商与 MCP 工具扩展的桌面 AI 客户端，开箱即用，支持知识库与助手。",
            category="ai_dev",
            source="GitHub Search",
            language="TypeScript",
            stars=18500,
            stars_per_day=95.0,
            updated_at=today,
            tags=["llm-client", "mcp", "desktop"],
            score=1420.0,
        ),
        make_item(
            title="sst/opencode",
            url="https://github.com/sst/opencode",
            repo_url="https://github.com/sst/opencode",
            description="终端原生的开源 AI 编程助手，支持多模型接入、工具调用与流畅 TUI 交互。",
            category="ai_dev",
            source="GitHub Search",
            language="Go",
            stars=9200,
            stars_per_day=84.2,
            updated_at=today,
            tags=["coding-agent", "cli"],
            score=1310.0,
        ),
        # selfhosted
        make_item(
            title="immich-app/immich",
            url="https://github.com/immich-app/immich",
            repo_url="https://github.com/immich-app/immich",
            description="高性能自托管照片与视频备份管理方案，支持移动端自动同步与 AI 人脸语义搜索。",
            category="selfhosted",
            source="GitHub Search",
            language="TypeScript",
            stars=56000,
            stars_per_day=58.0,
            updated_at=today,
            tags=["self-hosted", "nas", "photos"],
            score=960.0,
        ),
        make_item(
            title="louislam/uptime-kuma",
            url="https://github.com/louislam/uptime-kuma",
            repo_url="https://github.com/louislam/uptime-kuma",
            description="颜值出众的自托管服务状态监控面板，支持 HTTP/TCP/Docker 检测与多渠道告警。",
            category="selfhosted",
            source="GitHub Search",
            language="JavaScript",
            stars=62400,
            stars_per_day=34.0,
            updated_at=today,
            tags=["self-hosted", "monitoring"],
            score=720.0,
        ),
        # external sources
        make_item(
            title="科技爱好者周刊：每周工具精选示例",
            url="https://github.com/ruanyf/weekly",
            repo_url="https://github.com/ruanyf/weekly",
            description="示例条目：周刊「工具」与「资源」板块会在正式联网抓取后自动填充最新一期内容。",
            category="external",
            source="阮一峰周刊",
            updated_at=today,
            tags=["Demo", "工具"],
            score=85.0,
        ),
        make_item(
            title="HelloGitHub 月刊开源精选示例",
            url="https://hellogithub.com/",
            description="示例条目：正式运行时将自动同步 HelloGitHub RSS / 月刊精选项目。",
            category="external",
            source="HelloGitHub",
            updated_at=today,
            tags=["Demo", "月刊"],
            score=84.0,
        ),
        make_item(
            title="Show HN 热门开源首发示例",
            url="https://news.ycombinator.com/show",
            description="示例条目：正式运行时将自动抓取近 14 天高赞 Show HN 新项目。",
            category="external",
            source="Show HN",
            points=128,
            updated_at=today,
            tags=["Show HN"],
            score=82.0,
        ),
        make_item(
            title="V2EX 分享创造 · 独立开发者自荐示例",
            url="https://www.v2ex.com/go/create",
            description="示例条目：正式运行时自动抓取分享创造节点并智能识别正文内的 GitHub 仓库链接。",
            category="external",
            source="V2EX 分享创造",
            points=24,
            updated_at=today,
            tags=["分享创造"],
            score=78.0,
        ),
        make_item(
            title="小众软件 · 实用效率工具示例",
            url="https://www.appinn.com/",
            description="示例条目：正式运行时自动同步小众软件最新推荐工具文章。",
            category="external",
            source="小众软件",
            updated_at=today,
            tags=["RSS"],
            score=75.0,
        ),
    ]
    demo_status = [
        {"name": "Demo Dataset (Offline Preview)", "ok": True, "count": len(demo_items), "error": ""}
    ]
    return demo_items, demo_status


def run_live_collectors(
    config: dict[str, Any], now_utc: datetime
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run all configured GitHub and external collectors gracefully."""
    all_items: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []

    gh_cfg = config.get("github", {})
    if gh_cfg.get("trending_enabled", True):
        items, st = fetch_github_trending(limit=int(gh_cfg.get("trending_limit", 20)))
        all_items.extend(items)
        statuses.append(st)

    fast_cfg = gh_cfg.get("global_fast_rising")
    if fast_cfg:
        items, st = fetch_global_fast_rising(fast_cfg, now_utc=now_utc)
        all_items.extend(items)
        statuses.append(st)

    for cat_cfg in gh_cfg.get("categories", []):
        items, st = fetch_github_category(cat_cfg, now_utc=now_utc)
        all_items.extend(items)
        statuses.append(st)

    ext_cfg = config.get("external_sources", {})
    if ext_cfg.get("ruanyf_weekly", {}).get("enabled", True):
        items, st = fetch_ruanyf_weekly(
            limit=int(ext_cfg["ruanyf_weekly"].get("limit", 15))
        )
        all_items.extend(items)
        statuses.append(st)

    if ext_cfg.get("hellogithub", {}).get("enabled", True):
        items, st = fetch_hellogithub(
            limit=int(ext_cfg["hellogithub"].get("limit", 15))
        )
        all_items.extend(items)
        statuses.append(st)

    if ext_cfg.get("show_hn", {}).get("enabled", True):
        items, st = fetch_show_hn(
            limit=int(ext_cfg["show_hn"].get("limit", 15)),
            min_points=int(ext_cfg["show_hn"].get("min_points", 30)),
        )
        all_items.extend(items)
        statuses.append(st)

    if ext_cfg.get("v2ex_create", {}).get("enabled", True):
        items, st = fetch_v2ex_create(
            limit=int(ext_cfg["v2ex_create"].get("limit", 15))
        )
        all_items.extend(items)
        statuses.append(st)

    if ext_cfg.get("appinn", {}).get("enabled", True):
        items, st = fetch_appinn(limit=int(ext_cfg["appinn"].get("limit", 12)))
        all_items.extend(items)
        statuses.append(st)

    return _dedupe_within_categories(all_items), statuses


def run_radar(
    config_path: Path,
    *,
    demo: bool = False,
    dry_run: bool = False,
) -> int:
    """Execute one OSS Radar aggregation & rendering pass."""
    resolved_cfg = config_path.resolve()
    root_dir = resolved_cfg.parent
    config = json.loads(resolved_cfg.read_text(encoding="utf-8"))

    now_utc = datetime.now(timezone.utc)
    offset_hours = int(config.get("timezone_offset_hours", 8))
    tz_local = timezone(timedelta(hours=offset_hours))
    now_local = now_utc.astimezone(tz_local)

    translation_stats = {"translated": 0, "cached": 0, "failed": 0}
    if demo:
        items, statuses = build_demo_data(now_utc)
    else:
        items, statuses = run_live_collectors(config, now_utc)
        if not any(st.get("ok") for st in statuses):
            print("ERROR: All enabled data sources failed.", file=sys.stderr)
            for st in statuses:
                print(f" - {st['name']}: {st.get('error')}", file=sys.stderr)
            return 1

        trans_cfg = config.get("translation", {})
        if trans_cfg.get("enabled", True):
            translation_stats = translate_items(
                items,
                cache_path=None if dry_run else (root_dir / "data" / "translations.json"),
                now_utc=now_utc,
                enabled=True,
                target_lang=str(trans_cfg.get("target_lang", "zh-CN")),
                retention_days=int(config.get("history_retention_days", 180)),
            )
            translated_total = translation_stats["translated"] + translation_stats["cached"]
            statuses.append(
                {
                    "name": "自动中文翻译",
                    "ok": translated_total > 0 or translation_stats["failed"] == 0,
                    "count": translated_total,
                    "error": (
                        f"失败 {translation_stats['failed']} 项"
                        if translation_stats["failed"]
                        else ""
                    ),
                }
            )

    history_path = root_dir / "data" / "history.json"
    if not dry_run:
        update_history(
            items,
            history_path=history_path,
            now_utc=now_utc,
            new_badge_days=int(config.get("new_badge_days", 7)),
            retention_days=int(config.get("history_retention_days", 180)),
        )
    else:
        for item in items:
            item["is_new"] = True

    categories_meta = [
        {
            "id": "trending",
            "name": "本周趋势",
            "emoji": "📈",
            "description": "GitHub Weekly Trending 热门仓库",
        },
        {
            "id": "fast_rising",
            "name": "飙升黑马",
            "emoji": "🚀",
            "description": "近期新建与高速增星的潜力仓库",
        },
        *[
            {
                "id": c["id"],
                "name": c["name"],
                "emoji": c.get("emoji", "📦"),
                "description": c.get("description", ""),
            }
            for c in config.get("github", {}).get("categories", [])
        ],
        {
            "id": "external",
            "name": "站外精选",
            "emoji": "📡",
            "description": "阮一峰周刊、HelloGitHub、Show HN、V2EX、小众软件",
        },
    ]

    payload = {
        "meta": {
            "site_title": config.get("site_title", "OSS Radar · 开源宝藏软件雷达"),
            "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "updated_at_local": now_local.strftime("%Y-%m-%d %H:%M UTC+8"),
            "is_demo": bool(demo),
            "total_items": len(items),
            "new_items": sum(1 for item in items if item.get("is_new")),
            "translation": translation_stats,
        },
        "categories": categories_meta,
        "sources_status": statuses,
        "items": items,
    }

    readme_text = render_readme(payload, config)

    if dry_run:
        print(
            f"[dry-run] collected {len(items)} items across {len(statuses)} sources "
            f"(demo={demo})."
        )
        return 0

    (root_dir / "README.md").write_text(readme_text, encoding="utf-8")
    write_dashboard_data(payload, root_dir / "docs" / "data.json")
    print(
        f"OSS Radar updated: {len(items)} items written to README.md & docs/data.json "
        f"(demo={demo})."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OSS Radar aggregator & renderer")
    parser.add_argument(
        "--config",
        type=Path,
        default=_REPO_ROOT / "config.json",
        help="Path to config.json",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run offline using built-in curated demo data",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Collect and render in memory without writing files",
    )
    args = parser.parse_args(argv)
    return run_radar(args.config, demo=args.demo, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
