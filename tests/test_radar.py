"""Offline unit tests for OSS Radar parsers, scoring, history, and rendering."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fetch_radar import run_radar  # noqa: E402
from render import render_readme, update_history  # noqa: E402
from sources import (  # noqa: E402
    make_item,
    parse_github_trending_html,
    parse_hellogithub_markdown,
    parse_rss_or_atom,
    parse_ruanyf_weekly_markdown,
    parse_show_hn_json,
    parse_v2ex_json,
    score_github_repo,
)


class TestRadar(unittest.TestCase):
    def test_parse_github_trending_html(self) -> None:
        html = """
        <div class="Box">
          <article class="Box-row">
            <h2 class="h3 lh-condensed">
              <a href="/LunFengChen/HGhubX">
                <span>LunFengChen /</span> HGhubX
              </a>
            </h2>
            <p class="col-9 color-fg-muted my-1 pr-4">
              Plugin-based cross-platform media player built with Tauri 2 &amp; Rust.
            </p>
            <div class="f6 color-fg-muted mt-2">
              <span itemprop="programmingLanguage">Rust</span>
              <a href="/LunFengChen/HGhubX/stargazers" class="Link">12,345</a>
              <span class="d-inline-block float-sm-right">1,234 stars this week</span>
            </div>
          </article>
          <article class="Box-row">
            <h2 class="h3 lh-condensed">
              <a href="/awesome/no-lang">awesome / no-lang</a>
            </h2>
            <p>No language specified tool.</p>
            <div>
              <a href="/awesome/no-lang/stargazers">987</a>
              <span class="float-sm-right">89 stars this week</span>
            </div>
          </article>
        </div>
        """
        items = parse_github_trending_html(html, since="weekly", limit=10)
        self.assertEqual(len(items), 2)

        first = items[0]
        self.assertEqual(first["id"], "github:lunfengchen/hghubx")
        self.assertEqual(first["title"], "LunFengChen/HGhubX")
        self.assertEqual(first["language"], "Rust")
        self.assertEqual(first["stars"], 12345)
        self.assertEqual(first["stars_period"], 1234)
        self.assertEqual(first["releases_url"], "https://github.com/LunFengChen/HGhubX/releases")
        self.assertIn("Tauri 2 & Rust", first["description"])

        second = items[1]
        self.assertEqual(second["language"], "")
        self.assertEqual(second["stars"], 987)
        self.assertEqual(second["stars_period"], 89)

    def test_score_github_repo_prefers_fast_rising_new_repo(self) -> None:
        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        fast_new = {
            "stargazers_count": 1200,
            "created_at": "2026-11-27T00:00:00Z",  # 10 days old -> 120/day
            "pushed_at": "2026-12-07T00:00:00Z",
        }
        stagnant_old = {
            "stargazers_count": 3000,
            "created_at": "2021-12-07T00:00:00Z",  # 5 years old -> ~1.6/day
            "pushed_at": "2026-06-01T00:00:00Z",
        }
        s_new = score_github_repo(fast_new, now_utc=now)
        s_old = score_github_repo(stagnant_old, now_utc=now)
        self.assertGreater(s_new["stars_per_day"], s_old["stars_per_day"])
        self.assertGreater(s_new["score"], s_old["score"])

    def test_parse_ruanyf_weekly_markdown(self) -> None:
        md = """
# 科技爱好者周刊（第 380 期）

## 资讯
1、[某个行业新闻](https://example.com/news)：不应该被收录。

## 工具
1、[Gopeed](https://github.com/GopeedLab/gopeed)：现代化的跨平台高速下载器。
2、[LocalSend](https://localsend.org)
无需联网的局域网文件互传工具。

## 文章
1、[一篇长文章](https://example.com/article)：不应该被收录。

## 资源
- [Awesome Tauri](https://github.com/tauri-apps/awesome-tauri) - Tauri 桌面应用大全。
        """
        items = parse_ruanyf_weekly_markdown(md, limit=10)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["title"], "Gopeed")
        self.assertEqual(items[0]["repo_url"], "https://github.com/GopeedLab/gopeed")
        self.assertEqual(items[1]["title"], "LocalSend")
        self.assertIn("局域网文件互传", items[1]["description"])
        self.assertEqual(items[2]["title"], "Awesome Tauri")

    def test_parse_rss_and_atom(self) -> None:
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
          <channel>
            <title>小众软件</title>
            <item>
              <title>开源文件神器</title>
              <link>https://www.appinn.com/open-tool/</link>
              <description><![CDATA[<p>推荐查看 <a href="https://github.com/foo/bar">GitHub 仓库</a> &amp; 使用教程。</p>]]></description>
              <pubDate>2026-12-06T10:00:00Z</pubDate>
            </item>
          </channel>
        </rss>"""
        rss_items = parse_rss_or_atom(rss_xml, "小众软件", limit=10)
        self.assertEqual(len(rss_items), 1)
        self.assertEqual(rss_items[0]["repo_url"], "https://github.com/foo/bar")
        self.assertIn("GitHub 仓库 & 使用教程", rss_items[0]["description"])

        atom_xml = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>HelloGitHub</title>
          <entry>
            <title>第 108 期开源月刊</title>
            <link rel="alternate" href="https://hellogithub.com/periodical/volume/108" />
            <summary type="html">&lt;b&gt;本期亮点&lt;/b&gt; https://github.com/OpenListTeam/OpenList</summary>
            <updated>2026-12-01T08:00:00Z</updated>
          </entry>
        </feed>"""
        atom_items = parse_rss_or_atom(atom_xml, "HelloGitHub", limit=10)
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0]["url"], "https://hellogithub.com/periodical/volume/108")
        self.assertEqual(atom_items[0]["repo_url"], "https://github.com/OpenListTeam/OpenList")

    def test_parse_hellogithub_show_hn_and_v2ex(self) -> None:
        hg_md = """
## Rust 项目
### [rustdesk](https://github.com/rustdesk/rustdesk)
开源远程桌面工具，开箱即用。
        """
        hg_items = parse_hellogithub_markdown(hg_md)
        self.assertEqual(len(hg_items), 1)
        self.assertEqual(hg_items[0]["source"], "HelloGitHub")
        self.assertEqual(hg_items[0]["repo_url"], "https://github.com/rustdesk/rustdesk")

        hn_payload = {
            "hits": [
                {
                    "objectID": "4200001",
                    "title": "Show HN: Fast WebDAV CLI",
                    "url": "https://github.com/demo/fastdav",
                    "points": 156,
                    "num_comments": 24,
                    "created_at": "2026-12-05T15:00:00Z",
                }
            ]
        }
        hn_items = parse_show_hn_json(hn_payload)
        self.assertEqual(len(hn_items), 1)
        self.assertEqual(hn_items[0]["title"], "Fast WebDAV CLI")
        self.assertEqual(hn_items[0]["points"], 156)
        self.assertEqual(hn_items[0]["repo_url"], "https://github.com/demo/fastdav")

        v2ex_payload = [
            {
                "title": "做了一个支持网盘挂载的小工具",
                "url": "https://www.v2ex.com/t/1099999",
                "content": "欢迎试用并提建议，开源地址：https://github.com/indie/netdisk-mount 谢谢大家！",
                "replies": 18,
                "created": 1796500000,
            }
        ]
        v2ex_items = parse_v2ex_json(v2ex_payload)
        self.assertEqual(len(v2ex_items), 1)
        self.assertEqual(v2ex_items[0]["repo_url"], "https://github.com/indie/netdisk-mount")
        self.assertEqual(v2ex_items[0]["points"], 18)

    def test_update_history_new_badge_and_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hist_path = Path(tmp) / "history.json"
            hist_path.write_text(
                json.dumps(
                    {
                        "seen": {
                            "github:old/retained": "2026-11-01",
                            "github:ancient/expired": "2025-01-01",
                        }
                    }
                ),
                encoding="utf-8",
            )
            now = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)
            items = [
                make_item(
                    title="old/retained",
                    url="https://github.com/old/retained",
                    category="desktop",
                    source="GitHub Search",
                ),
                make_item(
                    title="fresh/brandnew",
                    url="https://github.com/fresh/brandnew",
                    category="desktop",
                    source="GitHub Search",
                ),
            ]
            seen = update_history(
                items,
                history_path=hist_path,
                now_utc=now,
                new_badge_days=7,
                retention_days=180,
            )
            self.assertFalse(items[0]["is_new"])
            self.assertTrue(items[1]["is_new"])
            self.assertEqual(seen["github:old/retained"], "2026-11-01")
            self.assertEqual(seen["github:fresh/brandnew"], "2026-12-07")
            self.assertNotIn("github:ancient/expired", seen)

    def test_render_readme_escaping_and_sections(self) -> None:
        config = json.loads((REPO_ROOT / "config.json").read_text(encoding="utf-8"))
        items = [
            make_item(
                title="foo/bar",
                url="https://github.com/foo/bar",
                description="Line 1\nLine 2 | with pipe",
                category="cloud_download",
                source="GitHub Search",
                language="Go",
                stars=1500,
                stars_per_day=25.0,
                is_new=True,
            ),
            make_item(
                title="周刊工具",
                url="https://example.com/tool",
                description="实用工具描述",
                category="external",
                source="阮一峰周刊",
            ),
        ]
        payload = {
            "meta": {
                "site_title": config["site_title"],
                "updated_at_local": "2026-12-07 18:30 UTC+8",
                "is_demo": True,
            },
            "sources_status": [{"name": "GitHub Search", "ok": True, "count": 1, "error": ""}],
            "items": items,
        }
        md = render_readme(payload, config)
        self.assertIn("Line 1 Line 2 \\| with pipe", md)
        self.assertIn("Demo Mode", md)
        self.assertIn("## 🔥 本周趋势 & 飙升黑马", md)
        self.assertIn("## ☁️ 网盘与下载工具", md)
        self.assertIn("## 📡 站外精选雷达", md)
        self.assertIn("### 📌 阮一峰周刊", md)

    def test_demo_end_to_end_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cfg_copy = tmp_dir / "config.json"
            shutil.copy2(REPO_ROOT / "config.json", cfg_copy)

            rc = run_radar(cfg_copy, demo=True, dry_run=False)
            self.assertEqual(rc, 0)
            self.assertTrue((tmp_dir / "README.md").exists())
            self.assertTrue((tmp_dir / "docs" / "data.json").exists())
            self.assertTrue((tmp_dir / "data" / "history.json").exists())

            data = json.loads((tmp_dir / "docs" / "data.json").read_text(encoding="utf-8"))
            self.assertTrue(data["meta"]["is_demo"])
            self.assertGreater(len(data["items"]), 10)


if __name__ == "__main__":
    unittest.main()
