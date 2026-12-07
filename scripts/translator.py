"""Automatic, cached English-to-Simplified-Chinese translation for OSS Radar."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any, Callable
from urllib.parse import urlencode

from sources import http_get_json

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
ASCII_LETTER_RE = re.compile(r"[A-Za-z]")


def needs_translation(text: str | None) -> bool:
    """Return True when text is predominantly non-Chinese with enough English prose."""
    if not text:
        return False
    stripped = text.strip()
    if not stripped:
        return False
    ascii_letters = len(ASCII_LETTER_RE.findall(stripped))
    if ascii_letters < 6:
        return False
    cjk_chars = len(CJK_RE.findall(stripped))
    if cjk_chars >= 4 and cjk_chars >= ascii_letters * 0.2:
        return False
    return True


def parse_google_gtx_response(payload: Any) -> str:
    """Parse Google Translate GTX JSON payload into translated text."""
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
        return ""
    parts: list[str] = []
    for seg in payload[0]:
        if isinstance(seg, list) and seg and isinstance(seg[0], str):
            parts.append(seg[0])
    return "".join(parts).strip()


def parse_mymemory_response(payload: Any) -> str:
    """Parse MyMemory JSON response, rejecting quota/warning banners."""
    if not isinstance(payload, dict):
        return ""
    resp_data = payload.get("responseData")
    if not isinstance(resp_data, dict):
        return ""
    text = (resp_data.get("translatedText") or "").strip()
    if not text or "MYMEMORY WARNING" in text.upper():
        return ""
    return text


def translate_text(
    text: str,
    target_lang: str = "zh-CN",
    timeout: int = 12,
) -> str | None:
    """Translate text to Simplified Chinese via Google GTX with MyMemory fallback."""
    snippet = text.strip()[:480]
    if not snippet:
        return None

    # Primary: Google Translate GTX endpoint
    try:
        gtx_params = urlencode(
            {
                "client": "gtx",
                "sl": "auto",
                "tl": target_lang,
                "dt": "t",
                "q": snippet,
            }
        )
        gtx_url = f"https://translate.googleapis.com/translate_a/single?{gtx_params}"
        payload, _ = http_get_json(gtx_url, timeout=timeout)
        translated = parse_google_gtx_response(payload)
        if translated:
            return translated
    except Exception:
        pass

    # Fallback: MyMemory API
    try:
        mm_params = urlencode({"q": snippet, "langpair": f"en|{target_lang}"})
        mm_url = f"https://api.mymemory.translated.net/get?{mm_params}"
        payload, _ = http_get_json(mm_url, timeout=timeout)
        translated = parse_mymemory_response(payload)
        if translated:
            return translated
    except Exception:
        pass

    return None


def _cache_key(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]


def _load_cache(cache_path: Path | None, cutoff_date: str) -> dict[str, dict[str, str]]:
    if cache_path is None or not cache_path.exists():
        return {}
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        entries = raw.get("entries") if isinstance(raw, dict) else None
        if not isinstance(entries, dict):
            return {}
        pruned: dict[str, dict[str, str]] = {}
        for k, v in entries.items():
            if (
                isinstance(k, str)
                and isinstance(v, dict)
                and isinstance(v.get("zh"), str)
                and isinstance(v.get("updated"), str)
                and v["updated"] >= cutoff_date
            ):
                pruned[k] = {"zh": v["zh"], "updated": v["updated"]}
        return pruned
    except Exception:
        return {}


def _save_cache(cache_path: Path | None, entries: dict[str, dict[str, str]]) -> None:
    if cache_path is None:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            {"entries": dict(sorted(entries.items()))},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def translate_items(
    items: list[dict[str, Any]],
    cache_path: Path | None,
    now_utc: datetime,
    *,
    enabled: bool = True,
    target_lang: str = "zh-CN",
    retention_days: int = 180,
    translate_fn: Callable[[str, str], str | None] | None = None,
    max_workers: int = 4,
) -> dict[str, int]:
    """Translate item descriptions (and external titles) into Chinese with JSON caching."""
    if not enabled:
        return {"translated": 0, "cached": 0, "failed": 0}

    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")
    cutoff_date = (now_utc - timedelta(days=retention_days)).strftime("%Y-%m-%d")

    entries = _load_cache(cache_path, cutoff_date)

    # Collect unique source texts needing translation
    unique_texts: dict[str, str] = {}
    for item in items:
        desc = (item.get("description") or "").strip()
        if needs_translation(desc):
            unique_texts.setdefault(_cache_key(desc), desc)
        if item.get("category") == "external":
            title = (item.get("title") or "").strip()
            if needs_translation(title):
                unique_texts.setdefault(_cache_key(title), title)

    cached_count = 0
    to_fetch: dict[str, str] = {}
    resolved: dict[str, str] = {}

    for key, src_text in unique_texts.items():
        if key in entries:
            resolved[key] = entries[key]["zh"]
            cached_count += 1
        else:
            to_fetch[key] = src_text

    fn = translate_fn or (lambda txt, lang: translate_text(txt, target_lang=lang))
    translated_count = 0
    failed_count = 0

    if to_fetch:
        def _worker(pair: tuple[str, str]) -> tuple[str, str | None]:
            k, txt = pair
            time.sleep(0.08)
            return k, fn(txt, target_lang)

        workers = max(1, min(max_workers, len(to_fetch)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_worker, item) for item in to_fetch.items()]
            for fut in as_completed(futures):
                key, zh_text = fut.result()
                if zh_text and zh_text.strip():
                    clean_zh = zh_text.strip()
                    resolved[key] = clean_zh
                    entries[key] = {"zh": clean_zh, "updated": today_str}
                    translated_count += 1
                else:
                    failed_count += 1

    # Apply translations in-place
    for item in items:
        desc = (item.get("description") or "").strip()
        if needs_translation(desc):
            zh_desc = resolved.get(_cache_key(desc))
            if zh_desc:
                item["description_orig"] = desc
                item["description"] = zh_desc
                item["translated"] = True

        if item.get("category") == "external":
            title = (item.get("title") or "").strip()
            if needs_translation(title):
                zh_title = resolved.get(_cache_key(title))
                if zh_title:
                    item["title_orig"] = title
                    item["title"] = zh_title
                    item["translated"] = True

    _save_cache(cache_path, entries)
    return {
        "translated": translated_count,
        "cached": cached_count,
        "failed": failed_count,
    }
