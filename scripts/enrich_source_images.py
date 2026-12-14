#!/usr/bin/env python3
"""Attach one verifiable image discovered in each record's own source page.
No image search, synthetic imagery, or guessed URLs are used.
"""
import json, re, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "weekly-intel.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MassageIntelligenceWorkbench/1.0; +https://github.com/xiongjing188/massage-intelligence-workbench)"}

class SourceImages(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.figure_depth = 0
        self.figures = []
        self.current = []
        self.meta = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "figure":
            if self.figure_depth == 0:
                self.current = []
            self.figure_depth += 1
        if tag == "img":
            src = a.get("src") or a.get("data-src") or a.get("data-original") or a.get("data-lazy-src") or a.get("data-original-src")
            srcset = a.get("srcset") or a.get("data-srcset") or a.get("data-lazy-srcset")
            if not src and srcset:
                src = srcset.split(",")[0].strip().split(" ")[0]
            if src:
                item = {"src": src, "alt": a.get("alt", "").strip()}
                if self.figure_depth:
                    self.current.append(item)
                elif item["alt"]:
                    self.meta.append(item)
        if tag == "meta":
            prop = (a.get("property") or a.get("name") or "").lower()
            content = a.get("content", "").strip()
            if prop in ("og:image", "twitter:image", "twitter:image:src") and content:
                self.meta.append({"src": content, "alt": ""})
    def handle_endtag(self, tag):
        if tag == "figure" and self.figure_depth:
            self.figure_depth -= 1
            if self.figure_depth == 0 and self.current:
                self.figures.extend(self.current)
                self.current = []

def usable_image(candidate, page_url):
    raw = candidate.get("src", "").strip()
    if not raw or raw.startswith(("data:", "javascript:")):
        return None
    url = urljoin(page_url, raw)
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    text = (url + " " + candidate.get("alt", "")).lower()
    if any(x in text for x in ("logo", "favicon", "avatar", "profile", "icon", "sprite", "tracking", "pixel", "校徽", "journal_cover", "cover_issue", "creative commons", "creativecommons", "license badge", "by-nc-nd", "88x31")):
        return None
    if "creativecommons.org" in p.netloc.lower():
        return None
    if re.search(r"\.(?:svg|gif)(?:[?#]|$)", p.path, re.I):
        return None
    return url

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    added = 0
    checked = 0
    skipped = 0
    for item in data.get("items", []):
        if item.get("image_verification") == "rejected_non_core_or_brand_asset":
            continue
        if item.get("image_url"):
            if isinstance(item["image_url"], list):
                item["image_url"] = item["image_url"][0] if item["image_url"] else ""
            item.setdefault("image_check_status", "existing_image_preserved")
            continue
        source = item.get("source_url", "")
        if not source.startswith("https://"):
            item["image_check_status"] = "source_url_missing_or_not_https"
            skipped += 1
            continue
        checked += 1
        try:
            req = Request(source, headers=HEADERS)
            with urlopen(req, timeout=20) as response:
                page_url = response.geturl()
                content_type = response.headers.get("Content-Type", "")
                if "html" not in content_type.lower():
                    item["image_check_status"] = "source_url_did_not_return_html"
                    skipped += 1
                    continue
                raw = response.read(5_000_000).decode("utf-8", "replace")
            parser = SourceImages()
            parser.feed(raw)
            candidates = parser.figures
            # A publisher's explicit social preview is a fallback only; reject generic branding.
            if not candidates:
                candidates = parser.meta
            chosen = None
            for candidate in candidates:
                chosen = usable_image(candidate, page_url)
                if chosen:
                    break
            if not chosen:
                item["image_check_status"] = "no_image_found_in_accessible_source_html"
                skipped += 1
                continue
            item["image_url"] = chosen
            item["image_alt"] = candidate.get("alt") or ("原始资料配图：" + item.get("title", ""))
            item["image_credit"] = "图片取自该条资料原始发布页面：" + page_url
            item["image_source_url"] = page_url
            item["image_verification"] = "source_page_html_extracted" if parser.figures else "source_page_metadata_extracted"
            item["image_check_status"] = "image_found_and_attached"
            added += 1
            time.sleep(0.25)
        except Exception as exc:
            item["image_check_status"] = "source_page_fetch_or_parse_failed:" + type(exc).__name__
            skipped += 1
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checked_without_image": checked, "images_added": added, "skipped_or_no_image": skipped, "total": len(data.get("items", []))}, ensure_ascii=False))

if __name__ == "__main__":
    main()
