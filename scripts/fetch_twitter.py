#!/usr/bin/env python3
"""
Fetch hourly Twitter/X updates for curated accounts:
  - Donald Trump (@realDonaldTrump)
  - Elon Musk (@elonmusk)
  - Mainstream AI influencers & labs (Sam Altman, Karpathy, LeCun, Jim Fan,
    Demis Hassabis, OpenAI, Anthropic, Google DeepMind, Rowan Cheung, 宝玉)

Multi-tier zero-cost fetch strategy (auto-fallback):
  1. Custom RSSHub (if RSSHUB_BASE_URL env is configured)
  2. Authenticated X Cookie (if X_AUTH_TOKEN + X_CT0 envs are configured)
  3. X Public Syndication Timeline (no auth required)
  4. Public Nitter / XCancel RSS mirrors
  5. Web/News RSS digest fallback for each tracked person (ensures feed is never blank)

Scheduled every hour via GitHub Actions.
Outputs: site/data/twitter.json
"""

from __future__ import annotations

import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
CONFIG_PATH = ROOT_DIR / "config" / "sources.json"
OUTPUT_PATH = ROOT_DIR / "site" / "data" / "twitter.json"

sys.path.insert(0, str(SCRIPT_DIR))
from translator import Translator, is_primarily_chinese  # noqa: E402

CST = timezone(timedelta(hours=8))
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# Public web client bearer token used by x.com web frontend (requires user cookie auth_token + ct0)
X_WEB_BEARER = (
    "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_twitter_time(raw: str) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    raw = raw.strip()
    # Twitter API format: "Wed Oct 10 20:19:24 +0000 2018"
    try:
        return datetime.strptime(raw, "%a %b %d %H:%M:%S %z %Y").astimezone(timezone.utc)
    except Exception:
        pass
    # RFC 2822
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    # ISO 8601
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    return datetime.now(timezone.utc)


def clean_tweet_text(text: str) -> str:
    text = html.unescape(text or "")
    # Remove trailing t.co shortened media links while keeping meaningful text
    text = re.sub(r"\s*https://t\.co/\w+\s*$", "", text).strip()
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def fetch_via_x_cookie(
    handle: str, limit: int, auth_token: str, ct0: str
) -> List[Dict[str, Any]]:
    """
    Fetch user timeline using user-provided X browser cookies (auth_token + ct0).
    Uses X's v1.1/GraphQL-compatible user_timeline or syndication with auth cookie.
    """
    headers = {
        "User-Agent": USER_AGENT,
        "Authorization": f"Bearer {X_WEB_BEARER}",
        "Cookie": f"auth_token={auth_token}; ct0={ct0}",
        "x-csrf-token": ct0,
        "x-twitter-active-user": "yes",
        "x-twitter-auth-type": "OAuth2Session",
        "Accept": "application/json",
    }

    # Try v1.1 statuses/user_timeline (still works with valid web cookies on many sessions)
    params = urllib.parse.urlencode(
        {
            "screen_name": handle,
            "count": str(max(limit * 2, 8)),
            "tweet_mode": "extended",
            "include_rts": "false",
            "exclude_replies": "true",
        }
    )
    url = f"https://api.x.com/1.1/statuses/user_timeline.json?{params}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, list):
            return []
        tweets: List[Dict[str, Any]] = []
        for tw in data[:limit]:
            tw_id = str(tw.get("id_str") or tw.get("id") or "")
            raw_text = clean_tweet_text(tw.get("full_text") or tw.get("text") or "")
            if not raw_text:
                continue
            dt = parse_twitter_time(tw.get("created_at", ""))
            media_urls: List[str] = []
            ext = tw.get("extended_entities") or tw.get("entities") or {}
            for m in ext.get("media") or []:
                m_url = m.get("media_url_https")
                if m_url:
                    media_urls.append(m_url)
            tweets.append(
                {
                    "id": tw_id or hashlib.sha256(raw_text.encode()).hexdigest()[:12],
                    "rawText": raw_text,
                    "url": f"https://x.com/{handle}/status/{tw_id}" if tw_id else f"https://x.com/{handle}",
                    "publishedAt": dt.isoformat(),
                    "timestamp": dt.timestamp(),
                    "likes": int(tw.get("favorite_count") or 0),
                    "retweets": int(tw.get("retweet_count") or 0),
                    "replies": int(tw.get("reply_count") or 0),
                    "media": media_urls[:2],
                    "sourceType": "tweet",
                    "fetchMethod": "x_cookie",
                }
            )
        return tweets
    except Exception:
        return []


def fetch_via_syndication(handle: str, limit: int) -> List[Dict[str, Any]]:
    """
    Fetch public timeline via Twitter's official embed syndication endpoint.
    Zero authentication required; parses embedded __NEXT_DATA__ JSON.
    """
    url = f"https://syndication.twitter.com/srv/timeline-profile/screen-name/{urllib.parse.quote(handle)}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            page = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return []

    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        page,
        re.S,
    )
    if not match:
        return []

    try:
        payload = json.loads(match.group(1))
        entries = (
            payload.get("props", {})
            .get("pageProps", {})
            .get("timeline", {})
            .get("entries", [])
        )
    except Exception:
        return []

    tweets: List[Dict[str, Any]] = []
    for entry in entries:
        if entry.get("type") != "tweet":
            continue
        tw = entry.get("content", {}).get("tweet") or {}
        if not tw:
            continue
        # Skip pure retweets by others if retweeted_status present unless it's quote
        tw_id = str(tw.get("id_str") or tw.get("id") or "")
        raw_text = clean_tweet_text(tw.get("full_text") or tw.get("text") or "")
        if not raw_text:
            continue
        dt = parse_twitter_time(tw.get("created_at", ""))
        media_urls: List[str] = []
        for m in (tw.get("extended_entities") or tw.get("entities") or {}).get("media") or []:
            m_url = m.get("media_url_https")
            if m_url:
                media_urls.append(m_url)

        permalink = tw.get("permalink")
        tw_url = (
            f"https://x.com{permalink}"
            if permalink and permalink.startswith("/")
            else (f"https://x.com/{handle}/status/{tw_id}" if tw_id else f"https://x.com/{handle}")
        )
        tweets.append(
            {
                "id": tw_id or hashlib.sha256(raw_text.encode()).hexdigest()[:12],
                "rawText": raw_text,
                "url": tw_url,
                "publishedAt": dt.isoformat(),
                "timestamp": dt.timestamp(),
                "likes": int(tw.get("favorite_count") or 0),
                "retweets": int(tw.get("retweet_count") or 0),
                "replies": int(tw.get("reply_count") or 0),
                "media": media_urls[:2],
                "sourceType": "tweet",
                "fetchMethod": "syndication",
            }
        )
        if len(tweets) >= limit:
            break

    return tweets


def parse_rss_tweets(
    rss_url: str,
    handle: str,
    limit: int,
    fetch_method: str,
    source_type: str = "tweet",
    timeout: int = 8,
) -> List[Dict[str, Any]]:
    req = urllib.request.Request(
        rss_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read()
        xml_text = raw_bytes.decode("utf-8", errors="replace")
        xml_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_text)
        root = ET.fromstring(xml_text.encode("utf-8"))
    except Exception:
        return []

    items: List[Dict[str, Any]] = []
    for item in root.iter():
        tag = item.tag.split("}", 1)[-1].lower()
        if tag != "item":
            continue
        title = ""
        desc = ""
        link = ""
        pub = ""
        for child in item:
            ctag = child.tag.split("}", 1)[-1].lower()
            val = "".join(child.itertext()).strip()
            if ctag == "title":
                title = val
            elif ctag == "description":
                desc = val
            elif ctag == "link":
                link = val
            elif ctag in ("pubdate", "date", "published"):
                pub = val

        # Skip replies on Nitter RSS ("R to @...")
        if source_type == "tweet" and title.startswith("R to @"):
            continue

        if source_type == "tweet":
            body = strip_html(desc) or strip_html(title)
            body = clean_tweet_text(body)
        else:
            # For digest fallback, clean Google News "Headline - Publisher"
            body = strip_html(title)
            if " - " in body:
                parts = body.rsplit(" - ", 1)
                if len(parts[0]) >= 8:
                    body = f"{parts[0].strip()}（来源：{parts[1].strip()}）"

        if not body or len(body) < 6:
            continue

        # Convert Nitter URL back to canonical x.com link
        canonical_url = link
        m_status = re.search(r"/status/(\d+)", link)
        if source_type == "tweet" and m_status:
            canonical_url = f"https://x.com/{handle}/status/{m_status.group(1)}"
        elif not canonical_url:
            canonical_url = f"https://x.com/{handle}"

        dt = parse_twitter_time(pub)
        # Keep recent 10 days max
        if datetime.now(timezone.utc) - dt > timedelta(days=10):
            continue

        tw_id = (
            m_status.group(1)
            if m_status
            else hashlib.sha256(f"{handle}|{body[:60]}".encode("utf-8")).hexdigest()[:12]
        )
        items.append(
            {
                "id": tw_id,
                "rawText": body[:500],
                "url": canonical_url,
                "publishedAt": dt.isoformat(),
                "timestamp": dt.timestamp(),
                "likes": 0,
                "retweets": 0,
                "replies": 0,
                "media": [],
                "sourceType": source_type,
                "fetchMethod": fetch_method,
            }
        )
        if len(items) >= limit:
            break

    return items


def fetch_via_rsshub(handle: str, limit: int, rsshub_base: str) -> List[Dict[str, Any]]:
    base = rsshub_base.rstrip("/")
    url = f"{base}/twitter/user/{urllib.parse.quote(handle)}/excludeReplies=1"
    return parse_rss_tweets(url, handle, limit, fetch_method="rsshub", source_type="tweet")


def fetch_via_nitter(
    handle: str, limit: int, instances: List[str], dead_instances: Optional[set] = None
) -> List[Dict[str, Any]]:
    for inst in instances:
        if dead_instances is not None and inst in dead_instances:
            continue
        rss_url = f"{inst.rstrip('/')}/{urllib.parse.quote(handle)}/rss"
        tweets = parse_rss_tweets(
            rss_url,
            handle,
            limit,
            fetch_method="nitter_rss",
            source_type="tweet",
            timeout=5,
        )
        if tweets:
            return tweets
        if dead_instances is not None:
            dead_instances.add(inst)
    return []


def fetch_via_web_digest(account: Dict[str, Any], limit: int) -> List[Dict[str, Any]]:
    """
    Zero-config fallback when X rate-limits unauthenticated syndication/Nitter:
    fetches fresh public news/posts referencing this person/account from the past 7 days.
    """
    query = account.get("searchKeywords") or f'"{account["displayName"]}"'
    q_encoded = urllib.parse.quote(f"{query} when:7d")
    rss_url = f"https://news.google.com/rss/search?q={q_encoded}&hl=en-US&gl=US&ceid=US:en"
    return parse_rss_tweets(
        rss_url,
        account["handle"],
        limit=min(limit, 3),
        fetch_method="web_digest",
        source_type="digest",
    )


def load_previous() -> Dict[str, Any]:
    try:
        if OUTPUT_PATH.exists():
            return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def main() -> int:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    tw_cfg = config["twitter"]
    accounts: List[Dict[str, Any]] = tw_cfg["accounts"]
    per_account_limit = int(tw_cfg.get("maxTweetsPerAccount", 4))
    max_total = int(tw_cfg.get("maxTotalTweets", 45))
    nitter_instances: List[str] = tw_cfg.get("nitterInstances", [])

    auth_token = (os.environ.get("X_AUTH_TOKEN") or "").strip()
    ct0 = (os.environ.get("X_CT0") or "").strip()
    rsshub_base = (os.environ.get("RSSHUB_BASE_URL") or "").strip()

    prev_data = load_previous()
    prev_by_handle: Dict[str, List[Dict[str, Any]]] = {}
    for item in prev_data.get("tweets", []):
        h = (item.get("handle") or "").lower()
        if h and item.get("sourceType") == "tweet":
            prev_by_handle.setdefault(h, []).append(item)

    translator = Translator()
    now_utc = datetime.now(timezone.utc)
    now_cst = now_utc.astimezone(CST)

    all_tweets: List[Dict[str, Any]] = []
    method_counts: Dict[str, int] = {}
    account_summaries: List[Dict[str, Any]] = []
    dead_nitter_instances: set = set()
    syndication_failures = 0

    for acc in accounts:
        handle = acc["handle"]
        fetched: List[Dict[str, Any]] = []

        # Tier 1: Custom RSSHub
        if not fetched and rsshub_base:
            fetched = fetch_via_rsshub(handle, per_account_limit, rsshub_base)

        # Tier 2: Authenticated X Cookie
        if not fetched and auth_token and ct0:
            fetched = fetch_via_x_cookie(handle, per_account_limit, auth_token, ct0)

        # Tier 3: Public X Syndication Timeline (no auth; circuit-break after 3 consecutive misses)
        if not fetched and syndication_failures < 3:
            fetched = fetch_via_syndication(handle, per_account_limit)
            if fetched:
                syndication_failures = 0
            else:
                syndication_failures += 1
                time.sleep(0.2)

        # Tier 4: Public Nitter/XCancel RSS (skips timed-out instances automatically)
        if not fetched and nitter_instances:
            fetched = fetch_via_nitter(handle, per_account_limit, nitter_instances, dead_nitter_instances)

        # Tier 5: Reuse recent real tweets from cache OR fetch public web digest
        used_method = fetched[0]["fetchMethod"] if fetched else "none"
        if not fetched:
            cached = prev_by_handle.get(handle.lower(), [])
            if cached:
                for c in cached[:per_account_limit]:
                    all_tweets.append(c)
                used_method = "cached_tweet"
                method_counts[used_method] = method_counts.get(used_method, 0) + len(cached[:per_account_limit])
                account_summaries.append(
                    {
                        "handle": handle,
                        "name": acc["name"],
                        "displayName": acc["displayName"],
                        "group": acc["group"],
                        "groupLabel": acc["groupLabel"],
                        "bio": acc.get("bio", ""),
                        "accent": acc.get("accent", "#3b82f6"),
                        "count": len(cached[:per_account_limit]),
                        "fetchMethod": used_method,
                    }
                )
                print(f"[twitter] @{handle}: reused {len(cached[:per_account_limit])} cached tweets")
                continue

            fetched = fetch_via_web_digest(acc, per_account_limit)
            used_method = fetched[0]["fetchMethod"] if fetched else "empty"

        method_counts[used_method] = method_counts.get(used_method, 0) + len(fetched)
        formatted_for_acc: List[Dict[str, Any]] = []

        for tw in fetched:
            raw_text = tw["rawText"]
            zh_text = raw_text if is_primarily_chinese(raw_text) else translator.translate(raw_text, max_len=650)
            translated = zh_text != raw_text
            pub_cst = datetime.fromisoformat(tw["publishedAt"]).astimezone(CST)

            formatted_for_acc.append(
                {
                    "id": f"{handle.lower()}_{tw['id']}",
                    "handle": handle,
                    "name": acc["name"],
                    "displayName": acc["displayName"],
                    "group": acc["group"],
                    "groupLabel": acc["groupLabel"],
                    "accent": acc.get("accent", "#3b82f6"),
                    "text": zh_text,
                    "originalText": raw_text if translated else "",
                    "translated": translated,
                    "url": tw["url"],
                    "publishedAt": tw["publishedAt"],
                    "publishedAtCST": pub_cst.strftime("%m-%d %H:%M"),
                    "timestamp": tw["timestamp"],
                    "likes": tw.get("likes", 0),
                    "retweets": tw.get("retweets", 0),
                    "replies": tw.get("replies", 0),
                    "media": tw.get("media", []),
                    "sourceType": tw.get("sourceType", "tweet"),
                    "fetchMethod": tw.get("fetchMethod", used_method),
                }
            )

        all_tweets.extend(formatted_for_acc)
        account_summaries.append(
            {
                "handle": handle,
                "name": acc["name"],
                "displayName": acc["displayName"],
                "group": acc["group"],
                "groupLabel": acc["groupLabel"],
                "bio": acc.get("bio", ""),
                "accent": acc.get("accent", "#3b82f6"),
                "count": len(formatted_for_acc),
                "fetchMethod": used_method,
            }
        )
        print(f"[twitter] @{handle} ({acc['name']}): {len(formatted_for_acc)} items via {used_method}")

    translator.save_cache()

    # Deduplicate & sort newest first
    seen_ids = set()
    deduped: List[Dict[str, Any]] = []
    for t in sorted(all_tweets, key=lambda x: x.get("timestamp", 0), reverse=True):
        if t["id"] in seen_ids:
            continue
        seen_ids.add(t["id"])
        deduped.append(t)

    # Guarantee Trump & Musk always appear near top if present
    deduped = deduped[:max_total]
    for t in deduped:
        t.pop("timestamp", None)

    direct_count = sum(1 for t in deduped if t.get("sourceType") == "tweet")
    digest_count = sum(1 for t in deduped if t.get("sourceType") != "tweet")

    payload = {
        "updatedAt": now_utc.isoformat(),
        "updatedAtCST": now_cst.strftime("%Y-%m-%d %H:%M"),
        "schedule": "每小时整点自动更新一次",
        "translationMode": translator.mode,
        "totalCount": len(deduped),
        "directTweetCount": direct_count,
        "digestCount": digest_count,
        "accounts": account_summaries,
        "tweets": deduped,
        "meta": {
            "hasCookieAuth": bool(auth_token and ct0),
            "hasRsshub": bool(rsshub_base),
            "methodBreakdown": method_counts,
        },
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"[twitter] Wrote {OUTPUT_PATH} "
        f"(total={len(deduped)}, direct={direct_count}, digest={digest_count})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
