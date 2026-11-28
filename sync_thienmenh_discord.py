#!/usr/bin/env python3
"""
sync_thienmenh_discord.py — Quét bài mới trên thienmenh.top (Mẹo Hay & Tin Tức AI)
và đồng bộ tự động lên các kênh Discord tương ứng (chống đăng trùng 100%).

Routing:
  - Mẹo Hay     -> #💡mẹo-vặt-ai (1571556020172623912)
  - Tin Tức AI  -> Forum #📰tin-tức-ai (1572215963708031015) kèm đúng tag phân loại
  - Việc Làm AI -> Ngoài Forum #📰tin-tức-ai (tag Việc Làm AI), đồng bộ thêm vào #🆘việc-làm-ai (1571539879030947850)

Usage:
  python sync_thienmenh_discord.py --dry-run
  python sync_thienmenh_discord.py --publish
  python sync_thienmenh_discord.py --publish --since-date 2026-11-21
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import os

CONFIG_PATH = Path(os.environ.get("DISCORD_BOT_CONFIG", Path(__file__).with_name("config.json")))
_SYNC_CFG: Dict[str, Any] = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
_SYNC_CH = _SYNC_CFG.get("channels", {})

GUILD_ID = str(os.environ.get("DISCORD_GUILD_ID") or _SYNC_CFG.get("guild_id") or "")
CH_MEO_VAT = str(_SYNC_CH.get("meo_vat") or "")
CH_TIN_TUC_FORUM = str(_SYNC_CH.get("tin_tuc_forum") or "")
CH_VIEC_LAM = str(_SYNC_CH.get("viec_lam") or "")
CH_FREE_RES = str(_SYNC_CH.get("free_resources") or "")

THIENMENH_INDEX_URL = _SYNC_CFG.get("source_index_url", "https://thienmenh.top/meo-vat-ai/")
FAVICON_URL = _SYNC_CFG.get("source_favicon_url", "https://thienmenh.top/favicon.svg")

FORUM_TAG_MAP: Dict[str, str] = _SYNC_CFG.get("forum_tag_map", {
    "Mô Hình & Công Cụ": "",
    "Ưu Đãi AI": "",
    "Ảnh & Video AI": "",
    "Nghiên Cứu & Hạ Tầng": "",
    "Việc Làm AI": "",
})

NEWS_COLOR_MAP: Dict[str, int] = {
    "Mô Hình & Công Cụ": 3447003,     # Blue
    "Ưu Đãi AI": 15105570,            # Orange
    "Ảnh & Video AI": 10181046,       # Purple
    "Nghiên Cứu & Hạ Tầng": 1752220,  # Teal
    "Việc Làm AI": 3066993,           # Green
}

SKIP_HEADINGS = {
    "nguồn tham khảo",
    "cộng đồng",
    "bài viết liên quan",
    "xem thêm",
    "tham khảo",
}


def load_token() -> str:
    tok = os.environ.get("DISCORD_BOT_TOKEN") or _SYNC_CFG.get("bot_token", "")
    if not tok:
        raise RuntimeError("Missing DISCORD_BOT_TOKEN env var or bot_token in config.json")
    return tok


def discord_req(
    token: str,
    method: str,
    path: str,
    payload: Optional[Dict[str, Any]] = None,
) -> Any:
    url = f"https://discord.com/api/v10{path}"
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": "DiscordBot (https://thienmenh.top, 1.0)",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    for _ in range(6):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            if e.code == 429:
                try:
                    retry = float(json.loads(body).get("retry_after", 2.0))
                except Exception:
                    retry = float(e.headers.get("Retry-After", "2.0"))
                time.sleep(retry + 0.4)
                continue
            raise RuntimeError(f"Discord HTTP {e.code} on {method} {path}: {body[:400]}")
    raise RuntimeError(f"Discord rate-limited repeatedly on {method} {path}")


def http_get_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def norm_title(s: str) -> str:
    s = html.unescape(s or "")
    s = s.replace("\u2011", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"^[^\wÀ-ỹ]+", "", s, flags=re.U)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def clean_html_text(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    text = re.sub(r"</p>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "• ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return (cut if len(cut) > limit // 2 else text[: limit - 1]).rstrip() + "…"


def fetch_all_channel_messages(token: str, cid: str, max_msgs: int = 300) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    before = None
    while len(out) < max_msgs:
        q = f"/channels/{cid}/messages?limit=100" + (f"&before={before}" if before else "")
        batch = discord_req(token, "GET", q)
        if not batch:
            break
        out.extend(batch)
        before = batch[-1]["id"]
        if len(batch) < 100:
            break
    return out


def collect_existing_discord_state(token: str) -> Tuple[Set[str], Set[str], Set[str], Set[str]]:
    """Returns (all_slugs, all_titles, all_prefixes, job_channel_slugs)."""
    all_slugs: Set[str] = set()
    all_titles: Set[str] = set()
    job_slugs: Set[str] = set()

    for cid in (CH_MEO_VAT, CH_VIEC_LAM, CH_FREE_RES):
        msgs = fetch_all_channel_messages(token, cid, max_msgs=300)
        for m in msgs:
            blob = (m.get("content") or "") + " " + json.dumps(m.get("embeds", []), ensure_ascii=False)
            found = re.findall(r"(?:item/|meo-vat-ai/)([a-z0-9\-]+)", blob)
            for s in found:
                all_slugs.add(s)
                if cid == CH_VIEC_LAM:
                    job_slugs.add(s)
            for e in m.get("embeds", []):
                if e.get("title"):
                    all_titles.add(norm_title(e["title"]))

    # Collect active + all archived threads in #📰tin-tức-ai
    threads: Dict[str, Dict[str, Any]] = {}
    for t in discord_req(token, "GET", f"/guilds/{GUILD_ID}/threads/active").get("threads", []):
        if t.get("parent_id") == CH_TIN_TUC_FORUM:
            threads[t["id"]] = t

    before_ts = None
    while True:
        q = f"/channels/{CH_TIN_TUC_FORUM}/threads/archived/public?limit=100" + (
            f"&before={before_ts}" if before_ts else ""
        )
        res = discord_req(token, "GET", q)
        ths = res.get("threads", [])
        for t in ths:
            threads[t["id"]] = t
        if not res.get("has_more") or not ths:
            break
        before_ts = ths[-1]["thread_metadata"]["archive_timestamp"]

    for t in threads.values():
        all_titles.add(norm_title(t["name"]))
        if len(t["name"]) >= 90:
            try:
                m = discord_req(token, "GET", f"/channels/{t['id']}/messages/{t['id']}")
                blob = (m.get("content") or "") + " " + json.dumps(m.get("embeds", []), ensure_ascii=False)
                for s in re.findall(r"(?:item/|meo-vat-ai/)([a-z0-9\-]+)", blob):
                    all_slugs.add(s)
                for e in m.get("embeds", []):
                    if e.get("title"):
                        all_titles.add(norm_title(e["title"]))
            except Exception:
                pass
            time.sleep(0.1)

    prefixes = {t[:72] for t in all_titles if len(t) >= 72}
    return all_slugs, all_titles, prefixes, job_slugs


def parse_index_articles() -> List[Dict[str, Any]]:
    page = http_get_text(THIENMENH_INDEX_URL)
    starts = [m.start() for m in re.finditer(r'<article\b[^>]*data-category="[^"]+"', page)]
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()

    for idx, s in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else min(len(page), s + 3500)
        chunk = page[s : min(end, s + 3500)]
        cm = re.search(r'data-category="([^"]+)"', chunk)
        cat = html.unescape(cm.group(1)) if cm else ""
        if cat not in ("Mẹo Hay", "Tin Tức AI"):
            continue
        hm = re.search(r'href="(?:https://thienmenh\.top)?/meo-vat-ai/([a-z0-9\-]+)/?"', chunk)
        if not hm:
            continue
        slug = hm.group(1)
        if slug in seen:
            continue
        seen.add(slug)

        tm = re.search(r"<h[234][^>]*>([\s\S]*?)</h[234]>", chunk)
        title = html.unescape(re.sub(r"<[^>]+>", "", tm.group(1)).strip()) if tm else slug
        dm = re.search(r"<p(?![^>]*class=\"category)[^>]*>([\s\S]*?)</p>", chunk)
        desc = html.unescape(re.sub(r"<[^>]+>", "", dm.group(1)).strip()) if dm else ""
        nm = re.search(r'data-tip-news="([^"]+)"', chunk)
        tool_m = re.search(r'data-tip-tool="([^"]+)"', chunk)
        subcat = html.unescape(nm.group(1)) if nm else (html.unescape(tool_m.group(1)) if tool_m else "")

        out.append({
            "order": idx,
            "category": cat,
            "subcategory": subcat,
            "slug": slug,
            "title": title,
            "summary": desc,
            "pinned": "data-pinned" in chunk[:220],
        })
    return out


def enrich_article_details(item: Dict[str, Any]) -> Dict[str, Any]:
    url = f"https://thienmenh.top/meo-vat-ai/{item['slug']}/"
    raw = http_get_text(url)

    dm = re.search(r'"datePublished"\s*:\s*"([^"]+)"', raw)
    date_pub = dm.group(1)[:10] if dm else ""

    og_desc_m = re.search(r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"', raw)
    summary = html.unescape(og_desc_m.group(1)).strip() if og_desc_m else item["summary"]

    og_img_m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', raw)
    img = og_img_m.group(1).strip() if og_img_m else ""
    if img.startswith("/"):
        img = "https://thienmenh.top" + img

    dl_m = re.search(r'href="([^"]*tai-lieu/[^"]+)"', raw)
    dl_url = ""
    if dl_m:
        dl_url = dl_m.group(1)
        if dl_url.startswith("/"):
            dl_url = "https://thienmenh.top" + dl_url

    # Extract top 2-3 H2 sections & bodies
    sections: List[Tuple[str, str]] = []
    h2_matches = list(re.finditer(r"<h2[^>]*>([\s\S]*?)</h2>", raw))
    for i, m in enumerate(h2_matches):
        heading = html.unescape(re.sub(r"<[^>]+>", "", m.group(1)).strip())
        if not heading or heading.lower() in SKIP_HEADINGS:
            continue
        body_start = m.end()
        body_end = h2_matches[i + 1].start() if i + 1 < len(h2_matches) else min(len(raw), body_start + 3000)
        body_html = raw[body_start:body_end]
        # Stop before footer/nav/script/section end if no next h2
        body_html = re.split(r"</article>|</main>|<footer\b", body_html, maxsplit=1, flags=re.I)[0]
        body_txt = clean_html_text(body_html)
        if body_txt:
            sections.append((heading, truncate(body_txt, 380)))
        if len(sections) >= 3:
            break

    enriched = dict(item)
    enriched.update({
        "date_published": date_pub,
        "summary": summary or item["summary"],
        "image": img,
        "download_url": dl_url,
        "sections": sections,
        "spa_url": f"https://thienmenh.top/#page-meo-vat-ai/item/{item['slug']}",
        "canonical_url": url,
    })
    return enriched


def build_meo_embed(art: Dict[str, Any]) -> Dict[str, Any]:
    desc_lines = [
        f"**{art['summary']}**",
        "",
        f"👉 **[ĐỌC HƯỚNG DẪN & COPY PROMPT TRÊN THIÊN MỆNH ↗]({art['spa_url']})**",
    ]
    if art.get("download_url"):
        desc_lines.append(f"📥 **[TẢI FILE TÀI LIỆU / SKILL KÈM THEO ↗]({art['download_url']})**")
    desc_lines.append(f"🔗 Link trực tiếp: {art['spa_url']}")

    fields = [
        {"name": f"🛠️ {truncate(h, 240)}", "value": truncate(v, 950), "inline": False}
        for h, v in art["sections"][:3]
    ]
    embed: Dict[str, Any] = {
        "title": truncate(f"💡 {art['title']}", 250),
        "url": art["spa_url"],
        "description": "\n".join(desc_lines),
        "color": 15844367,
        "fields": fields,
        "footer": {
            "text": "Thiên Mệnh AI • Chuyên mục Mẹo Vặt & Kỹ Năng AI",
            "icon_url": FAVICON_URL,
        },
    }
    if art.get("image"):
        embed["image"] = {"url": art["image"]}
    return embed


def build_news_forum_payload(art: Dict[str, Any]) -> Dict[str, Any]:
    sub = art["subcategory"] or "Mô Hình & Công Cụ"
    tag_id = FORUM_TAG_MAP.get(sub, FORUM_TAG_MAP["Mô Hình & Công Cụ"])
    color = NEWS_COLOR_MAP.get(sub, 10181046)

    content = (
        f"📢 **{art['title']}**\n"
        f"🏷️ Phân loại: **{sub}**\n"
        f"👉 Xem bài viết chi tiết tại: {art['spa_url']}"
    )
    description = (
        f"**{art['summary']}**\n\n"
        f"👉 **[BẤM VÀO ĐÂY ĐỂ ĐỌC BÀI VIẾT ĐẦY ĐỦ TRÊN THIÊN MỆNH ↗]({art['spa_url']})**\n"
        f"🔗 Link dự phòng: {art['spa_url']}"
    )
    fields = [
        {"name": f"📌 {truncate(h, 240)}", "value": truncate(v, 950), "inline": False}
        for h, v in art["sections"][:2]
    ]
    embed: Dict[str, Any] = {
        "title": truncate(art["title"], 250),
        "url": art["spa_url"],
        "description": description,
        "color": color,
        "fields": fields,
        "footer": {
            "text": f"Thiên Mệnh AI • Chuyên mục: {sub}",
            "icon_url": FAVICON_URL,
        },
    }
    if art.get("image"):
        embed["image"] = {"url": art["image"]}

    return {
        "name": truncate(art["title"], 98),
        "applied_tags": [tag_id],
        "message": {
            "content": content,
            "embeds": [embed],
        },
    }


def build_job_embed(art: Dict[str, Any]) -> Dict[str, Any]:
    description = (
        f"**{art['summary']}**\n\n"
        f"👉 **[XEM CHI TIẾT YÊU CẦU & CÁCH ĐĂNG KÝ TRÊN THIÊN MỆNH ↗]({art['spa_url']})**\n"
        f"🔗 Link trực tiếp: {art['spa_url']}"
    )
    fields = [
        {"name": f"📌 {truncate(h, 240)}", "value": truncate(v, 950), "inline": False}
        for h, v in art["sections"][:2]
    ]
    embed: Dict[str, Any] = {
        "title": truncate(f"💼 [VIỆC LÀM AI] {art['title']}", 250),
        "url": art["spa_url"],
        "description": description,
        "color": 3066993,
        "fields": fields,
        "footer": {
            "text": "Thiên Mệnh AI • Chuyên mục Việc Làm AI",
            "icon_url": FAVICON_URL,
        },
    }
    if art.get("image"):
        embed["image"] = {"url": art["image"]}
    return embed


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync new thienmenh.top AI tips & news to Discord.")
    parser.add_argument("--publish", action="store_true", help="Actually post new articles to Discord (default: dry-run)")
    parser.add_argument(
        "--since-date",
        default="2026-11-21",
        help="Only sync articles published on or after YYYY-MM-DD (default: 2026-11-21)",
    )
    args = parser.parse_args()

    token = load_token()
    all_slugs, all_titles, all_prefixes, job_slugs = collect_existing_discord_state(token)
    web_items = parse_index_articles()

    def is_posted(it: Dict[str, Any]) -> bool:
        nt = norm_title(it["title"])
        if it["slug"] in all_slugs or nt in all_titles:
            return True
        if len(nt) >= 72 and nt[:72] in all_prefixes:
            return True
        return False

    unposted = [it for it in web_items if not is_posted(it)]
    print(f"[*] Scanned {len(web_items)} web articles (Mẹo Hay + Tin Tức AI); {len(unposted)} not yet on Discord.")

    to_publish: List[Dict[str, Any]] = []
    skipped_old: List[Tuple[str, str, str]] = []
    for it in unposted:
        art = enrich_article_details(it)
        dp = art["date_published"]
        if dp and dp < args.since_date:
            skipped_old.append((dp, art["category"], art["slug"]))
            continue
        if not dp:
            skipped_old.append(("no-date", art["category"], art["slug"]))
            continue
        to_publish.append(art)

    # Sort oldest -> newest (and reverse web order within same date) so newest sits on top in Discord!
    to_publish.sort(key=lambda x: (x["date_published"], -x["order"]))

    meo_batch = [a for a in to_publish if a["category"] == "Mẹo Hay"]
    tin_batch = [a for a in to_publish if a["category"] == "Tin Tức AI"]

    print(f"[*] Ready to sync (>= {args.since_date}): {len(meo_batch)} Mẹo Hay, {len(tin_batch)} Tin Tức AI (skipped {len(skipped_old)} older/undated).")
    for a in meo_batch:
        print(f"  [MẸO -> #💡mẹo-vặt-ai] {a['date_published']} | {a['slug']} | {a['title']}")
    for a in tin_batch:
        extra = " + #🆘việc-làm-ai" if (a["subcategory"] == "Việc Làm AI" and a["slug"] not in job_slugs) else ""
        print(f"  [TIN -> #📰tin-tức-ai ({a['subcategory']}){extra}] {a['date_published']} | {a['slug']} | {a['title']}")

    if not args.publish:
        print("[*] Dry-run complete. Re-run with --publish to post to Discord.")
        return 0

    posted_log: List[Dict[str, str]] = []

    for art in meo_batch:
        embed = build_meo_embed(art)
        res = discord_req(token, "POST", f"/channels/{CH_MEO_VAT}/messages", {"embeds": [embed]})
        print(f"[OK] Posted Mẹo Hay msg={res.get('id')} -> {art['slug']}")
        posted_log.append({"channel": "#💡mẹo-vặt-ai", "slug": art["slug"], "title": art["title"], "id": str(res.get("id"))})
        time.sleep(1.3)

    for art in tin_batch:
        payload = build_news_forum_payload(art)
        res = discord_req(token, "POST", f"/channels/{CH_TIN_TUC_FORUM}/threads", payload)
        print(f"[OK] Posted Tin Tức AI thread={res.get('id')} [{art['subcategory']}] -> {art['slug']}")
        posted_log.append({"channel": f"#📰tin-tức-ai ({art['subcategory']})", "slug": art["slug"], "title": art["title"], "id": str(res.get("id"))})
        time.sleep(1.5)

        if art["subcategory"] == "Việc Làm AI" and art["slug"] not in job_slugs:
            j_embed = build_job_embed(art)
            j_res = discord_req(token, "POST", f"/channels/{CH_VIEC_LAM}/messages", {"embeds": [j_embed]})
            print(f"[OK] Cross-posted Việc Làm AI msg={j_res.get('id')} -> {art['slug']}")
            posted_log.append({"channel": "#🆘việc-làm-ai", "slug": art["slug"], "title": art["title"], "id": str(j_res.get("id"))})
            time.sleep(1.3)

    print(f"\n[DONE] Published {len(posted_log)} Discord posts successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
