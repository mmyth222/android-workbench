#!/usr/bin/env python3
"""
Translation & optional LLM summarization utility.

Priority:
1. If text is already primarily Chinese, return as-is.
2. Check local cache to avoid redundant network requests.
3. If LLM_API_KEY (or OPENAI_API_KEY) is configured, use an OpenAI-compatible
   chat completion endpoint for high-quality translation + concise summary.
4. Otherwise, fall back to Google Translate free public endpoint.
5. If all network calls fail, gracefully return the original text.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

CACHE_PATH = Path(__file__).resolve().parent / ".cache" / "translations.json"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def is_primarily_chinese(text: str) -> bool:
    if not text:
        return True
    cleaned = re.sub(r"https?://\S+|@\w+|#\w+|[\s\d\W_]+", "", text)
    if not cleaned:
        return True
    cjk_count = sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff")
    return (cjk_count / max(len(cleaned), 1)) >= 0.35


class Translator:
    def __init__(self, cache_path: Path = CACHE_PATH) -> None:
        self.cache_path = cache_path
        self.cache: Dict[str, str] = {}
        self.llm_api_key = (
            os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        ).strip()
        self.llm_base_url = (
            os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        self.llm_model = (os.environ.get("LLM_MODEL") or "gpt-4o-mini").strip()
        self._load_cache()

    @property
    def mode(self) -> str:
        return f"llm:{self.llm_model}" if self.llm_api_key else "google_free"

    def _load_cache(self) -> None:
        try:
            if self.cache_path.exists():
                data = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self.cache = data
        except Exception:
            self.cache = {}

    def save_cache(self) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            # Keep cache bounded to most recent 2000 entries
            if len(self.cache) > 2000:
                keys = list(self.cache.keys())[-2000:]
                self.cache = {k: self.cache[k] for k in keys}
            self.cache_path.write_text(
                json.dumps(self.cache, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    @staticmethod
    def _key(prefix: str, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]
        return f"{prefix}:{digest}"

    def translate(self, text: str, max_len: int = 800) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        if is_primarily_chinese(text):
            return text

        clipped = text[:max_len]
        cache_key = self._key("tr", clipped)
        if cache_key in self.cache:
            return self.cache[cache_key]

        translated = ""
        if self.llm_api_key:
            translated = self._translate_via_llm(clipped)
        if not translated:
            translated = self._translate_via_google_client5(clipped)
        if not translated:
            translated = self._translate_via_mymemory(clipped)
        if not translated:
            translated = self._translate_via_google(clipped)

        if translated and translated != clipped:
            self.cache[cache_key] = translated
            return translated
        return clipped

    def translate_news_item(
        self, title: str, summary: str
    ) -> Tuple[str, str, bool]:
        """Return (title_zh, summary_zh, was_translated)."""
        title = (title or "").strip()
        summary = (summary or "").strip()

        title_is_zh = is_primarily_chinese(title)
        summary_is_zh = is_primarily_chinese(summary) if summary else True

        if title_is_zh and summary_is_zh:
            return title, summary, False

        if self.llm_api_key:
            cache_key = self._key("news_llm", f"{title}\n---\n{summary[:500]}")
            cached = self.cache.get(cache_key)
            if cached:
                try:
                    parsed = json.loads(cached)
                    return (
                        parsed.get("title_zh") or title,
                        parsed.get("summary_zh") or summary,
                        True,
                    )
                except Exception:
                    pass

            llm_res = self._summarize_news_via_llm(title, summary[:600])
            if llm_res:
                self.cache[cache_key] = json.dumps(llm_res, ensure_ascii=False)
                return (
                    llm_res.get("title_zh") or title,
                    llm_res.get("summary_zh") or summary,
                    True,
                )

        title_zh = title if title_is_zh else self.translate(title, max_len=300)
        summary_zh = (
            summary
            if (not summary or summary_is_zh)
            else self.translate(summary, max_len=450)
        )
        return title_zh, summary_zh, (title_zh != title or summary_zh != summary)

    def _translate_via_google_client5(self, text: str) -> str:
        params = urllib.parse.urlencode(
            {
                "client": "dict-chrome-ex",
                "sl": "auto",
                "tl": "zh-CN",
                "q": text,
            }
        )
        url = f"https://clients5.google.com/translate_a/t?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, list) and payload:
                first = payload[0]
                if isinstance(first, str) and first.strip():
                    return first.strip()
                if isinstance(first, list) and first and isinstance(first[0], str):
                    return first[0].strip()
        except Exception:
            pass
        return ""

    def _translate_via_mymemory(self, text: str) -> str:
        # MyMemory supports up to 500 chars per request
        snippet = text[:480]
        params = urllib.parse.urlencode({"q": snippet, "langpair": "en|zh-CN"})
        url = f"https://api.mymemory.translated.net/get?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("quotaFinished"):
                return ""
            translated = (payload.get("responseData", {}).get("translatedText") or "").strip()
            if translated and "MYMEMORY WARNING" not in translated.upper():
                return translated
        except Exception:
            pass
        return ""

    def _translate_via_google(self, text: str) -> str:
        params = urllib.parse.urlencode(
            {
                "client": "gtx",
                "sl": "auto",
                "tl": "zh-CN",
                "dt": "t",
                "q": text,
            }
        )
        url = f"https://translate.googleapis.com/translate_a/single?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            segments = payload[0] if isinstance(payload, list) and payload else []
            result = "".join(
                seg[0] for seg in segments if isinstance(seg, list) and seg and seg[0]
            ).strip()
            if result:
                return result
        except Exception:
            pass
        return ""

    def _translate_via_llm(self, text: str) -> str:
        prompt = (
            "请将以下英文内容准确、自然地翻译成简洁流畅的中文，保留专有名词"
            "（如 OpenAI、Claude、Tesla、Grok 等）与人名习惯译法。只返回译文，不要加任何说明：\n\n"
            f"{text}"
        )
        return self._call_llm(prompt, max_tokens=400)

    def _summarize_news_via_llm(
        self, title: str, summary: str
    ) -> Optional[Dict[str, str]]:
        prompt = (
            "请将下面这条新闻的标题和摘要翻译成简洁专业的中文财经/科技资讯风格，"
            "摘要控制在 1-2 句话（不超过 80 字）。请严格返回 JSON："
            '{"title_zh": "...", "summary_zh": "..."}\n\n'
            f"标题：{title}\n摘要：{summary}"
        )
        raw = self._call_llm(prompt, max_tokens=300)
        if not raw:
            return None
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict) and data.get("title_zh"):
                return {
                    "title_zh": str(data["title_zh"]).strip(),
                    "summary_zh": str(data.get("summary_zh", "")).strip(),
                }
        except Exception:
            return None
        return None

    def _call_llm(self, prompt: str, max_tokens: int = 350) -> str:
        endpoint = f"{self.llm_base_url}/chat/completions"
        body = json.dumps(
            {
                "model": self.llm_model,
                "messages": [
                    {
                        "role": "system",
                        "content": "你是专业的双语财经与科技新闻编译助手。",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "max_tokens": max_tokens,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.llm_api_key}",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if choices:
                return (choices[0].get("message", {}).get("content") or "").strip()
        except Exception:
            return ""
        return ""
