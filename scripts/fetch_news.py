#!/usr/bin/env python3
"""
Fetch domestic & international news for 3 categories:
  - finance (财经): 10 items
  - ai (AI 前沿): 10 items
  - society (社会动态): 10 items

Scheduled twice daily (morning & afternoon Beijing time) via GitHub Actions.
Outputs: site/data/news.json
"""

from __future__ import annotations

import concurrent.futures
import email.utils
import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
CONFIG_PATH = ROOT_DIR / "config" / "sources.json"
OUTPUT_PATH = ROOT_DIR / "site" / "data" / "news.json"

sys.path.insert(0, str(SCRIPT_DIR))
from translator import Translator, is_primarily_chinese  # noqa: E402

CST = timezone(timedelta(hours=8))
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_datetime(raw: str) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    raw = raw.strip()
    # Try RFC 2822 (RSS pubDate)
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    # Try ISO 8601 (Atom updated/published)
    iso = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    # Fallback patterns
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            continue
    return datetime.now(timezone.utc)


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def find_child_text(elem: ET.Element, names: Tuple[str, ...]) -> str:
    for child in elem:
        if local_name(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def find_atom_link(elem: ET.Element) -> str:
    fallback = ""
    for child in elem:
        if local_name(child.tag) == "link":
            href = (child.attrib.get("href") or "").strip()
            rel = (child.attrib.get("rel") or "alternate").strip().lower()
            if href and rel == "alternate":
                return href
            if href and not fallback:
                fallback = href
            if not href and child.text and child.text.strip():
                fallback = child.text.strip()
    return fallback


def fetch_feed(feed_cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    url = feed_cfg["url"]
    source_name = feed_cfg["name"]
    region = feed_cfg.get("region", "international")
    lang = feed_cfg.get("lang", "en")

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw_bytes = resp.read()
    except Exception as exc:
        return [], f"{source_name}: {exc}"

    try:
        # Remove invalid control chars & repair bare ampersands common in Chinese RSS feeds
        xml_text = raw_bytes.decode("utf-8", errors="replace")
        xml_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_text)
        xml_text = re.sub(
            r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)",
            "&amp;",
            xml_text,
        )
        root = ET.fromstring(xml_text.encode("utf-8"))
    except Exception as exc:
        return [], f"{source_name} XML parse error: {exc}"

    items: List[Dict[str, Any]] = []
    root_tag = local_name(root.tag)

    entries: List[ET.Element] = []
    if root_tag == "feed":
        entries = [el for el in root if local_name(el.tag) == "entry"]
    else:
        for child in root.iter():
            if local_name(child.tag) == "item":
                entries.append(child)

    now_utc = datetime.now(timezone.utc)
    max_age = timedelta(days=7)

    for entry in entries[:20]:
        raw_title = strip_html(find_child_text(entry, ("title",)))
        if not raw_title or len(raw_title) < 4:
            continue

        if root_tag == "feed":
            link = find_atom_link(entry)
            pub_raw = find_child_text(entry, ("published", "updated", "date"))
            desc_raw = find_child_text(entry, ("summary", "content"))
        else:
            link = find_child_text(entry, ("link",))
            if not link:
                link = find_atom_link(entry)
            pub_raw = find_child_text(entry, ("pubdate", "date", "published", "updated"))
            desc_raw = find_child_text(entry, ("description", "summary", "encoded", "content"))

        if not link:
            continue

        # Extract real source name from Google News "Title - Source" format
        display_source = source_name
        clean_title = raw_title
        if "news.google.com" in url and " - " in raw_title:
            parts = raw_title.rsplit(" - ", 1)
            if len(parts[0]) >= 6 and len(parts[1]) <= 32:
                clean_title = parts[0].strip()
                display_source = parts[1].strip()

        summary = strip_html(desc_raw)
        # Google News RSS descriptions are often just a repeat of the title + source
        if "news.google.com" in url or summary.startswith(clean_title[:24]):
            summary = ""
        if len(summary) > 180:
            summary = summary[:177].rstrip() + "..."

        dt = parse_datetime(pub_raw)
        # Clamp future timestamps slightly ahead of now
        if dt > now_utc + timedelta(hours=2):
            dt = now_utc
        # Skip very stale items (>7 days)
        if now_utc - dt > max_age:
            continue

        item_id = hashlib.sha256(f"{link}|{clean_title}".encode("utf-8")).hexdigest()[:12]
        items.append(
            {
                "id": item_id,
                "rawTitle": clean_title,
                "rawSummary": summary,
                "url": link,
                "source": display_source,
                "feedName": source_name,
                "region": region,
                "lang": lang,
                "publishedAt": dt.isoformat(),
                "timestamp": dt.timestamp(),
            }
        )

    return items, None


def normalize_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[\s\W_]+", "", t)
    return t


def is_duplicate(title_norm: str, seen_norms: List[str]) -> bool:
    if not title_norm:
        return True
    for s in seen_norms:
        if title_norm == s:
            return True
        # Check strong prefix/substring overlap for near-duplicate wire headlines
        shorter, longer = (title_norm, s) if len(title_norm) <= len(s) else (s, title_norm)
        if len(shorter) >= 12 and shorter[:16] in longer:
            return True
    return False


def select_balanced_items(
    raw_items: List[Dict[str, Any]],
    total_target: int,
    domestic_target: int,
    intl_target: int,
    global_seen_norms: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    # Sort newest first
    sorted_items = sorted(raw_items, key=lambda x: x["timestamp"], reverse=True)

    deduped_dom: List[Dict[str, Any]] = []
    deduped_intl: List[Dict[str, Any]] = []
    seen_urls = set()
    seen_norms: List[str] = list(global_seen_norms) if global_seen_norms else []
    source_counts: Dict[str, int] = {}

    # Pass 1: diversify sources (max 3 per single source)
    for item in sorted_items:
        norm = normalize_title(item["rawTitle"])
        if item["url"] in seen_urls or is_duplicate(norm, seen_norms):
            continue
        src_key = item["source"].lower()
        if source_counts.get(src_key, 0) >= 3:
            continue
        seen_urls.add(item["url"])
        seen_norms.append(norm)
        source_counts[src_key] = source_counts.get(src_key, 0) + 1
        if item["region"] == "domestic":
            deduped_dom.append(item)
        else:
            deduped_intl.append(item)

    # Pass 2: relax source cap if we still don't have enough
    if len(deduped_dom) < domestic_target or len(deduped_intl) < intl_target:
        for item in sorted_items:
            norm = normalize_title(item["rawTitle"])
            if item["url"] in seen_urls or is_duplicate(norm, seen_norms):
                continue
            seen_urls.add(item["url"])
            seen_norms.append(norm)
            if item["region"] == "domestic":
                deduped_dom.append(item)
            else:
                deduped_intl.append(item)

    picked_dom = deduped_dom[:domestic_target]
    picked_intl = deduped_intl[:intl_target]

    # Top up from whichever side has extras so we hit exact total_target (10)
    remaining_dom = deduped_dom[len(picked_dom):]
    remaining_intl = deduped_intl[len(picked_intl):]
    combined = picked_dom + picked_intl

    if len(combined) < total_target:
        extras = sorted(remaining_dom + remaining_intl, key=lambda x: x["timestamp"], reverse=True)
        combined.extend(extras[: total_target - len(combined)])

    # Interleave domestic and international nicely while keeping newest near top
    dom_list = sorted(
        [x for x in combined if x["region"] == "domestic"],
        key=lambda x: x["timestamp"],
        reverse=True,
    )
    intl_list = sorted(
        [x for x in combined if x["region"] != "domestic"],
        key=lambda x: x["timestamp"],
        reverse=True,
    )
    interleaved: List[Dict[str, Any]] = []
    di = ii = 0
    while len(interleaved) < total_target and (di < len(dom_list) or ii < len(intl_list)):
        if di < len(dom_list):
            interleaved.append(dom_list[di])
            di += 1
        if len(interleaved) < total_target and ii < len(intl_list):
            interleaved.append(intl_list[ii])
            ii += 1

    return interleaved[:total_target]


def load_previous() -> Dict[str, Any]:
    try:
        if OUTPUT_PATH.exists():
            return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def main() -> int:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    news_cfg = config["news"]
    total_target = int(news_cfg.get("itemsPerCategory", 10))
    dom_target = int(news_cfg.get("domesticTarget", 5))
    intl_target = int(news_cfg.get("internationalTarget", 5))

    prev_data = load_previous()
    prev_categories = prev_data.get("categories", {})

    translator = Translator()
    now_utc = datetime.now(timezone.utc)
    now_cst = now_utc.astimezone(CST)
    edition = "早报" if now_cst.hour < 13 else "午报"

    categories_out: Dict[str, Any] = {}
    errors: List[str] = []
    total_fetched_items = 0
    global_seen_norms: List[str] = []

    for cat in news_cfg["categories"]:
        cat_id = cat["id"]
        feeds = cat["feeds"]
        raw_items: List[Dict[str, Any]] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(fetch_feed, f) for f in feeds]
            for fut in concurrent.futures.as_completed(futures):
                items, err = fut.result()
                if err:
                    errors.append(f"[{cat_id}] {err}")
                raw_items.extend(items)

        selected = select_balanced_items(
            raw_items, total_target, dom_target, intl_target, global_seen_norms
        )
        for s_item in selected:
            global_seen_norms.append(normalize_title(s_item["rawTitle"]))

        if not selected and cat_id in prev_categories:
            print(f"[warn] Category '{cat_id}' fetched 0 items; preserving previous items.")
            categories_out[cat_id] = prev_categories[cat_id]
            continue

        formatted_items: List[Dict[str, Any]] = []
        for idx, item in enumerate(selected, start=1):
            raw_title = item["rawTitle"]
            raw_summary = item["rawSummary"]
            title_zh, summary_zh, translated = translator.translate_news_item(
                raw_title, raw_summary
            )
            pub_cst = datetime.fromisoformat(item["publishedAt"]).astimezone(CST)
            formatted_items.append(
                {
                    "rank": idx,
                    "id": item["id"],
                    "title": title_zh,
                    "originalTitle": raw_title if translated and raw_title != title_zh else "",
                    "summary": summary_zh,
                    "originalSummary": raw_summary if translated and raw_summary and raw_summary != summary_zh else "",
                    "translated": translated,
                    "source": item["source"],
                    "region": item["region"],
                    "regionLabel": "国内" if item["region"] == "domestic" else "国际",
                    "url": item["url"],
                    "publishedAt": item["publishedAt"],
                    "publishedAtCST": pub_cst.strftime("%m-%d %H:%M"),
                }
            )

        total_fetched_items += len(formatted_items)
        categories_out[cat_id] = {
            "id": cat_id,
            "name": cat["name"],
            "subtitle": cat.get("subtitle", ""),
            "count": len(formatted_items),
            "items": formatted_items,
        }
        print(
            f"[news] {cat['name']} ({cat_id}): selected {len(formatted_items)} "
            f"(domestic={sum(1 for x in formatted_items if x['region']=='domestic')}, "
            f"intl={sum(1 for x in formatted_items if x['region']!='domestic')}) "
            f"from {len(raw_items)} raw items"
        )

    translator.save_cache()

    payload = {
        "updatedAt": now_utc.isoformat(),
        "updatedAtCST": now_cst.strftime("%Y-%m-%d %H:%M"),
        "edition": edition,
        "schedule": "每日上下午各更新一次（08:00 / 16:00 北京时间）",
        "translationMode": translator.mode,
        "totalCount": sum(c.get("count", 0) for c in categories_out.values()),
        "categories": categories_out,
        "meta": {
            "feedErrors": errors[:15],
            "status": "ok" if total_fetched_items > 0 else "cached",
        },
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[news] Wrote {OUTPUT_PATH} (total={payload['totalCount']}, errors={len(errors)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
