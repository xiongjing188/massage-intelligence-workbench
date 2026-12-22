#!/usr/bin/env python3
"""Weekly, source-linked literature discovery. New records remain explicitly unverified."""
import csv
import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from patent_discovery import collect_patents
from merge_refresh_data import deduplicate_records, source_identity
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "weekly-intel.json"
STATUS_PATH = ROOT / "weekly-refresh-status.json"
NEWS_CANDIDATE_PATH = ROOT / "candidate-news-discovery.csv"
VOC_IMPORT_PATH = ROOT / "voc-import.csv"
UTC = timezone.utc
NOW = datetime.now(UTC)
TODAY = NOW.date()
SINCE = TODAY - timedelta(days=7)
NOW_ISO = datetime.now(ZoneInfo("Asia/Singapore")).isoformat(timespec="seconds")
HEADERS = {"User-Agent": "massage-intelligence-workbench/1.0 (weekly public-literature discovery)"}

QUERIES = [
    'TITLE_ABS:(massage OR "massage robot")',
    'TITLE_ABS:("soft robotics" OR "soft actuator" OR "pneumatic actuator")',
    'TITLE_ABS:(haptic OR tactile OR "skin stretch")',
    'TITLE_ABS:("rehabilitation robot" OR exoskeleton)',
    'TITLE_ABS:(ergonomics OR biomechanics OR "pressure mapping")',
    'TITLE_ABS:("wearable robotics" OR "smart textile")',
]

def get_json(url):
    last_error = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=18) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(2)
    raise last_error

def clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

def europe_pmc(query):
    params = {
        "query": f"{query} AND FIRST_PDATE:[{SINCE.isoformat()} TO {TODAY.isoformat()}]",
        "format": "json",
        "resultType": "core",
        "pageSize": "100",
        "sort_date": "y",
    }
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(params)
    payload = get_json(url)
    return payload.get("resultList", {}).get("result", [])

# Google News RSS is an unofficial, non-guaranteed discovery feed (not an official API).
NEWS_FEEDS = [
    ("en-US", "massage gun OR massage device OR neck massager OR massage chair (launch OR launches OR unveiled OR introduces OR new)", "US", "en"),
    ("en-GB", "massage device OR massage chair OR massage gun (launch OR launches OR unveiled OR new product)", "GB", "en"),
    ("zh-CN", "按摩仪 OR 按摩椅 OR 按摩枪 (新品 OR 发布 OR 上市 OR 新款)", "CN", "zh-Hans"),
    ("ja-JP", "マッサージガン OR マッサージ機 (新製品 OR 発売 OR 発表)", "JP", "ja"),
    ("ko-KR", "마사지기 OR 안마의자 (신제품 OR 출시 OR 공개)", "KR", "ko"),
    ("brand-watch", "SKG OR Breo OR Therabody OR Hyperice OR OSIM massage (launch OR new OR product)", "US", "en"),
]
def company_watch_feeds():
    """Build country/language-specific weekly discovery feeds for the domestic source list and overseas watchlist."""
    path = ROOT / "company-watchlist.csv"
    if not path.exists():
        return []
    groups = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            name = clean(row.get("normalized_company_name") or row.get("company_name_as_shown"))
            country = clean(row.get("feed_country")) or "CN"
            language = clean(row.get("feed_language")) or "zh-CN"
            if name and len(name) >= 4 and "及其相关生态链" not in name:
                group = groups.setdefault((country, language), [])
                if name not in group:
                    group.append(name)
    keyword_sets = {
        "zh-CN": "新品 OR 发布 OR 上市 OR 专利 OR 研发 OR 投资 OR 收购 OR 合作 OR 产品",
        "ja": "新製品 OR 発売 OR 発表 OR 特許 OR 開発 OR 提携 OR 製品",
        "ko": "신제품 OR 출시 OR 발표 OR 특허 OR 개발 OR 협력 OR 제품",
        "de": "Massagegerät OR Massageprodukte OR Markteinführung OR Patent OR Entwicklung",
        "fr": "appareil de massage OR lancement OR brevet OR développement",
        "en": "new product OR launch OR patent OR development OR partnership OR release",
    }
    feeds = []
    for (country, language), names in sorted(groups.items()):
        keywords = keyword_sets.get(language, keyword_sets["en"])
        for start in range(0, len(names), 6):
            batch = names[start:start + 6]
            terms = " OR ".join(chr(34) + name.replace(chr(34), "") + chr(34) for name in batch)
            query = "(" + terms + ") (" + keywords + ")"
            feed_name = "company-watch-" + country.lower() + "-" + language + "-" + str(start // 6 + 1)
            feeds.append((feed_name, query, country, language))
    return feeds

def is_company_watch_title(title):
    path = ROOT / "company-watchlist.csv"
    if not path.exists():
        return False
    value = clean(title)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            name = clean(row.get("normalized_company_name") or row.get("company_name_as_shown"))
            if len(name) >= 4 and name in value:
                return True
    return False

def strip_markup(value):
    value = re.sub(r"<[^>]+>", " ", str(value or ""))
    return clean(html.unescape(value))

def google_news_items(query, country, language):
    q = urllib.parse.quote(query + " when:7d", safe="")
    ceid = country + ":" + language
    url = f"https://news.google.com/rss/search?q={q}&hl={language}&gl={country}&ceid={urllib.parse.quote(ceid, safe=':')}"
    req = urllib.request.Request(url, headers={**HEADERS, "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(req, timeout=18) as response:
        root = ET.fromstring(response.read())
    results = []
    for node in root.findall("./channel/item"):
        title = strip_markup(node.findtext("title"))
        link = clean(node.findtext("link"))
        if not title or not link:
            continue
        source_node = node.find("source")
        publisher = clean(source_node.text if source_node is not None else "")
        description = strip_markup(node.findtext("description"))
        raw_date = clean(node.findtext("pubDate"))
        try:
            published = parsedate_to_datetime(raw_date).date().isoformat()
        except Exception:
            published = raw_date or "未注明"
        guid = clean(node.findtext("guid")) or link
        results.append({"title": title, "link": link, "publisher": publisher, "description": description, "published": published, "guid": guid})
    return results

def canonical_news_title(title, publisher=""):
    value = clean(title)
    # Google News appends the publisher after the final " - " in the title.
    if " - " in value:
        value = value.rsplit(" - ", 1)[0]
    return clean(value)

def news_category(title):
    value = clean(title).lower()
    market_terms = ("market", "costco ceo", "消费盘点", "市场展望", "市场预测", "消费趋势", "销量")
    if any(term in value for term in market_terms):
        return "全球市场研究｜按摩仪市场与消费动态"
    return "全球竞品研究｜公开新品与行业动态"

def is_relevant_news_title(title):
    value = clean(title).lower()
    excluded_terms = (
        "promo code", "promo codes", "coupon", "discount", "sale", "deals", "off everywhere", "50% off", "25% off", "off a massage chair",
        "gift guide", "gifts for", "walmart deals", "best massage", "best of",
        "massage therapist jobs", "spa hiring", "panic buying", "top-rated wellness gifts",
        "大促", "优惠", "折扣", "促销", "优惠券", "怎么选", "产品推荐",
        "按摩椅消费盘点", "热门排行榜", "推荐热门", "特价", "优惠活动", "抽奖", "等你赢", "giveaway", "raffle", "콧볼", "복코", "鼻翼缩小",
        "특가", "할인", "추천", "퀴즈", "수상", "우수브랜드", "사은품",
        "ランキング", "おすすめ", "セール", "割引", "クーポン",
    )
    if any(term in value for term in excluded_terms):
        return False
    product_terms = (
        "massage gun", "massage chair", "massage device", "neck massager", "massagegerät", "massageprodukte", "appareil de massage", "masajeador", "massageadores", "alat pijat",
        "neck wrap", "massage wrap", "massage pillow", "massage cushion",
        "foot massager", "leg massager", "percussion head", "robot massage",
        "massage sofa", "massager", "안마의자", "마사지기", "마사지건",
        "マッサージガン", "マッサージチェア", "マッサージ機", "フットマッサージャー",
        "按摩仪", "按摩椅", "按摩枪", "按摩器", "按摩披肩", "按摩靠垫",
        "按摩沙发", "按摩座椅", "颈椎按摩", "筋膜枪", "头皮按摩器",
    )
    return any(term in value for term in product_terms)

def to_news_item(record, feed_name):
    title = clean(record.get("title"))
    publisher = clean(record.get("publisher"))
    if not title or not (is_relevant_news_title(title) or (feed_name.startswith("company-watch-") and is_company_watch_title(title))):
        return None
    link = clean(record.get("link"))
    if not link.startswith("https://"):
        return None
    canonical = canonical_news_title(title, publisher)
    key = re.sub(r"[^\w]+", "_", canonical.lower(), flags=re.UNICODE).strip("_")[-100:]
    if not key:
        return None
    description = clean(record.get("description"))
    if len(description) > 700:
        description = description[:697] + "..."
    publisher = publisher or "Google News RSS聚合索引"
    return {
        "category": news_category(title),
        "title": title,
        "source": f"Google News RSS索引｜{publisher}｜检索组：{feed_name}",
        "published_at": clean(record.get("published")) or "未注明",
        "source_url": link,
        "summary": description or "RSS仅返回标题；请打开链接核对出版商原文。",
        "key_data": "未从新闻标题推断产品参数；参数、发布日期及上市地区需以品牌/出版商原文为准。",
        "evidence_type": "新闻聚合RSS发现线索（非品牌官方数据库）",
        "evidence_grade": "C",
        "verification_status": "已获取RSS标题、日期及来源标识；尚未核对出版商原文，不能视为品牌官方确认。",
        "rd_relevance": "用于发现竞品新品、功能变化与行业动向；需回到品牌官网或原始报道核验型号、功能、价格和销售地区。",
        "limitations": "Google News RSS为非官方聚合接口，覆盖和排序不保证完整；可能重复、误收或遗漏。此记录不是用户VOC，也不是专利法律状态记录。",
        "updated_at": TODAY.isoformat(),
        "dedupe_key": "gnews_" + key,
    }


def append_news_candidates(items):
    """Persist RSS results as unverified discovery leads; never promote them to public intelligence."""
    fields = ["discovery_date", "title", "publisher", "feed_name", "published_at", "rss_url",
              "summary", "verification_status", "dedupe_key"]
    existing = {}
    if NEWS_CANDIDATE_PATH.exists():
        with NEWS_CANDIDATE_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("dedupe_key"):
                    existing[row["dedupe_key"]] = row
    added = []
    for item in items:
        key = item.get("dedupe_key", "")
        if not key or key in existing:
            continue
        parts = str(item.get("source", "")).split("｜")
        row = {
            "discovery_date": TODAY.isoformat(),
            "title": item.get("title", ""),
            "publisher": parts[1] if len(parts) > 1 else "Unknown",
            "feed_name": parts[2].replace("检索组：", "") if len(parts) > 2 else "",
            "published_at": item.get("published_at", ""),
            "rss_url": item.get("source_url", ""),
            "summary": item.get("summary", ""),
            "verification_status": "待回查出版商/品牌官方原文；不得进入正式展示",
            "dedupe_key": key,
        }
        existing[key] = row
        added.append(row)
    with NEWS_CANDIDATE_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(existing.values(), key=lambda x: (x.get("published_at", ""), x.get("title", "")), reverse=True))
    return added

def load_voc_import():
    if not VOC_IMPORT_PATH.exists():
        return []
    items = []
    with VOC_IMPORT_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            platform = clean(row.get("platform"))
            country = clean(row.get("country"))
            brand = clean(row.get("brand"))
            model = clean(row.get("model"))
            product_url = clean(row.get("product_url"))
            review_url = clean(row.get("review_url"))
            review_date = clean(row.get("review_date"))
            review_text = clean(row.get("review_text"))
            if not platform or not review_text or not (review_url or product_url):
                continue
            source_url = review_url or product_url
            if not source_url.startswith(("https://", "http://")):
                continue
            title = clean(row.get("review_title")) or (brand + " " + model).strip() or review_text[:70]
            digest = hashlib.sha256((platform + "|" + model + "|" + review_date + "|" + review_text).encode("utf-8")).hexdigest()[:24]
            rating = clean(row.get("rating"))
            verified = clean(row.get("verified_purchase"))
            items.append({
                "category": "全球用户VOC｜平台评价导入候选",
                "title": title,
                "source": platform + (("｜" + country) if country else "") + (("｜" + brand + " " + model) if (brand or model) else ""),
                "published_at": review_date or "未注明",
                "source_url": source_url,
                "summary": review_text[:1200],
                "key_data": "评分：" + (rating or "未提供") + "；已验证购买：" + (verified or "未提供") + "；商品链接：" + (product_url or "未提供"),
                "evidence_type": "平台授权导出/用户提供的评价记录",
                "evidence_grade": "C",
                "verification_status": "CSV导入记录；平台原始页面、SKU对应关系及购买验证状态待核验。",
                "rd_relevance": "可用于建立产品型号级VOC问题库；需进一步编码问题类型、发生条件、频次及影响程度。",
                "limitations": "仅处理合法授权导出或用户提供的数据；不自动登录、不绕过验证码或反爬限制，不将媒体测评当作买家VOC。",
                "updated_at": TODAY.isoformat(),
                "dedupe_key": "voc_" + digest,
            })
    return items

def is_relevant_title(title):
    value = clean(title).lower()
    excluded_terms = (
        "economic positioning", "program evaluation", "professional practice",
        "patient-centered medical home", "therapist-observed outcomes",
        "vitrectomy", "corneal", "haptic fixation", "arterial wall",
        "smooth muscle cells", "mandibular", "construction site", "moss ",
        "sickle cell", "intraocular", "dental", "operating room",
    )
    if any(term in value for term in excluded_terms):
        return False
    relevant_terms = (
        "massage", "soft robot", "soft actuator", "pneumatic actuator",
        "tactile sensor", "tactile interface", "haptic", "skin stretch",
        "wearable robot", "exoskeleton", "smart textile", "pressure mapping",
        "force control", "rehabilitation robot", "rehabilitation glove",
        "robotic massage", "massage device", "massage gun", "percussive massage",
        "wearable triboelectric", "directional shear", "soft robotics",
    )
    return any(term in value for term in relevant_terms)

def to_item(record):
    title = clean(record.get("title"))
    if not title or not is_relevant_title(title):
        return None
    doi = clean(record.get("doi")).lower()
    pmid = clean(record.get("pmid"))
    pmcid = clean(record.get("pmcid"))
    if doi:
        source_url = "https://doi.org/" + doi
        key = "doi_" + re.sub(r"[^a-z0-9]+", "_", doi).strip("_")
    elif pmcid:
        source_url = "https://europepmc.org/articles/" + pmcid
        key = "pmcid_" + pmcid.lower()
    elif pmid:
        source_url = "https://europepmc.org/article/MED/" + pmid
        key = "pmid_" + pmid
    else:
        return None
    authors = record.get("authorList", {}).get("author", [])
    author_text = ", ".join(clean(a.get("fullName")) for a in authors[:5] if a.get("fullName"))
    journal = clean(record.get("journalTitle") or record.get("journalInfo", {}).get("journal", {}).get("title"))
    source = "Europe PMC" + (("｜" + journal) if journal else "") + (("｜" + author_text) if author_text else "")
    abstract = clean(record.get("abstractText"))
    if len(abstract) > 900:
        abstract = abstract[:897] + "..."
    published = clean(record.get("firstPublicationDate") or record.get("journalInfo", {}).get("printPublicationDate") or record.get("journalInfo", {}).get("journalIssueId"))
    return {
        "category": (
            "前沿科研与论文｜按摩相关研究候选" if "massage" in title.lower()
            else "前沿科研与论文｜软体机器人与可穿戴候选" if any(t in title.lower() for t in ("soft robot", "actuator", "exoskeleton", "textile", "wearable robot"))
            else "前沿科研与论文｜触觉传感与生物力学候选"
        ),
        "title": title,
        "source": source,
        "published_at": published or "未注明",
        "source_url": source_url,
        "summary": abstract or "数据库记录未提供摘要；请打开原始出版页面核验全文。",
        "key_data": "自动采集仅提取书目信息/摘要；未从全文核验量化实验数据。",
        "evidence_type": "Europe PMC公开文献数据库记录",
        "evidence_grade": "C",
        "verification_status": "已核验Europe PMC书目信息与原始记录链接；全文方法、实验数据及适用边界待人工核验。",
        "rd_relevance": "待结合全文判断其与按摩产品的技术迁移价值；本条不自动生成工程结论。",
        "limitations": "自动发现候选，不等于完成来源全文审查；摘要可能不足以判断实验质量、样本量、性能和安全边界。",
        "updated_at": TODAY.isoformat(),
        "dedupe_key": "epmc_" + key,
    }

def main():
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if not isinstance(data.get("items"), list):
        raise RuntimeError("weekly-intel.json items must be a list")
    old_status = {}
    if STATUS_PATH.exists():
        try:
            old_status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        except Exception:
            old_status = {}
    # Purge only auto-discovered records that fail the tightened title relevance gate.
    data["items"] = [
        x for x in data["items"]
        if not str(x.get("dedupe_key", "")).startswith("epmc_")
        or is_relevant_title(x.get("title", ""))
    ]
    # Remove out-of-scope news and collapse syndicated copies of the same headline.
    cleaned_items = []
    seen_news_titles = set()
    for existing in data["items"]:
        key = str(existing.get("dedupe_key", ""))
        source_url = str(existing.get("source_url", ""))
        # Non-primary aggregators are discovery-only and are excluded from public intelligence.
        if key.startswith("gnews_") or "news.google.com/" in source_url or "patents.google.com/" in source_url:
            continue
        cleaned_items.append(existing)
    data["items"] = deduplicate_records(cleaned_items)
    seen = {source_identity(x) for x in data["items"] if source_identity(x)}
    candidates = {}
    succeeded = 0
    errors = []
    for query in QUERIES:
        try:
            for record in europe_pmc(query):
                item = to_item(record)
                identity = source_identity(item) if item else ""
                if item and identity and identity not in seen:
                    candidates[identity] = item
            succeeded += 1
        except Exception as exc:
            errors.append(f"{query}: {type(exc).__name__}: {exc}")
    paper_items = sorted(candidates.values(), key=lambda x: x.get("published_at", ""), reverse=True)[:30]
    seen.update(source_identity(x) for x in paper_items if source_identity(x))
    news_candidates = {}
    news_succeeded = 0
    news_errors = []
    all_news_feeds = NEWS_FEEDS + company_watch_feeds()
    for feed_name, query, country, language in all_news_feeds:
        try:
            for record in google_news_items(query, country, language):
                item = to_news_item(record, feed_name)
                identity = source_identity(item) if item else ""
                if item and identity and identity not in seen:
                    news_candidates[identity] = item
            news_succeeded += 1
        except Exception as exc:
            news_errors.append(f"{feed_name}: {type(exc).__name__}: {exc}")
    news_items = sorted(news_candidates.values(), key=lambda x: x.get("published_at", ""), reverse=True)[:40]
    news_items = append_news_candidates(news_items)
    patent_items, patent_status = collect_patents(SINCE, TODAY)
    voc_candidates = load_voc_import()
    existing_keys = {source_identity(x) for x in data["items"] if source_identity(x)}
    patent_items = [x for x in patent_items if source_identity(x) not in existing_keys]
    voc_items = [x for x in voc_candidates if source_identity(x) not in existing_keys]
    for item in patent_items:
        item["updated_at"] = TODAY.isoformat()
    # Qualified authoritative institutions and verifiable primary sources may enter the public database.
    # Google News RSS remains discovery-only until the actual publisher is checked.
    data["items"].extend(paper_items + patent_items + voc_items)
    data["items"] = deduplicate_records(data["items"])
    data["updated_at"] = TODAY.isoformat()
    week_of = (TODAY - timedelta(days=TODAY.weekday())).isoformat()
    data["week_of"] = week_of
    data["note"] = "正式展示准入：政府与公共机构、国际组织、权威媒体、科研与学术出版机构、专业协会/研究机构、企业等经核验具备公信力或专业能力的机构均可作为来源。媒体原创报道须标注媒体报道，不得表述为官方确认；聚合RSS仅作发现线索。专利法律事实须回查专利局记录；VOC须来自可追溯用户原始评价。图片仅展示对应原始资料中可确认的一张核心图片，无图或无法确认则不展示。自动新增资料按题录、全文及原始证据核验程度分别标注。"
    DATA_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    weekly_papers = sum(1 for x in data["items"] if str(x.get("dedupe_key", "")).startswith("epmc_") and str(x.get("updated_at", "")) >= week_of)
    weekly_news = len(news_items)
    weekly_patents = sum(1 for x in data["items"] if str(x.get("dedupe_key", "")).startswith(("epo_", "uspto_")) and str(x.get("updated_at", "")) >= week_of)
    weekly_voc = sum(1 for x in data["items"] if str(x.get("dedupe_key", "")).startswith("voc_") and str(x.get("updated_at", "")) >= week_of)
    paper_ok = succeeded == len(QUERIES)
    news_ok = news_succeeded == len(all_news_feeds)
    patent_ok = patent_status["status"] == "success"
    voc_ok = bool(voc_candidates)
    all_ok = paper_ok and news_ok and patent_ok and voc_ok
    any_ok = succeeded > 0 or news_succeeded > 0 or patent_status.get("configured", False)
    status = {
        "status": "success" if all_ok else ("partial" if any_ok else "failed"),
        "last_run_at": NOW_ISO,
        "last_success_at": NOW_ISO if all_ok else old_status.get("last_success_at"),
        "week_of": week_of,
        "sources": {
            "europe_pmc": {"status": "success" if paper_ok else ("partial" if succeeded else "failed"), "queries_attempted": len(QUERIES), "queries_succeeded": succeeded, "last_run_new_records": len(paper_items), "weekly_new_records": weekly_papers},
            "google_news_rss": {"status": "success" if news_ok else ("partial" if news_succeeded else "failed"), "feeds_attempted": len(all_news_feeds), "feeds_succeeded": news_succeeded, "last_run_new_records": len(news_items), "weekly_new_records": weekly_news, "storage": "candidate-news-discovery.csv only", "coverage_note": "非官方聚合RSS，仅用于发现；不进入weekly-intel.json，不作为网站正式情报展示。每条必须回查企业/出版商官方原文。"},
            "patents": {"status": patent_status["status"], "weekly_new_records": weekly_patents, "sources": patent_status["sources"]},
            "voc_import": {"status": "success" if weekly_voc else "awaiting_authorized_export", "weekly_new_records": weekly_voc, "source": "voc-import.csv"},
        },
        "paper_new_candidate_records": weekly_papers,
        "news_new_candidate_records": weekly_news,
        "patent_new_candidate_records": weekly_patents,
        "voc_new_candidate_records": weekly_voc,
        "patent_status": patent_status,
        "new_candidate_records": weekly_papers + weekly_news + weekly_patents + weekly_voc,
        "last_run_new_candidate_records": len(paper_items) + len(news_items) + len(patent_items) + len(voc_items),
        "total_records": len(data["items"]),
        "errors": errors + news_errors + patent_status.get("errors", []),
        "note": "正式展示接收经核验的权威政府/国际组织/媒体/科研出版/专业协会/企业等机构资料；Google News RSS仅作候选发现。专利需核对专利局记录，VOC需有可追溯用户原始评价；图片只取对应原始页面可确认的核心图，无图不展示。专利自动化凭证未配置时保持待接入；WIPO PATENTSCOPE不使用服务器机器人采集。",
    }
    STATUS_PATH.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))
    # Partial coverage is a valid refresh outcome when at least one source ran.
    # Preserve per-source partial/blocked states in weekly-refresh-status.json.
    # Fail only when every discovery channel is unavailable.
    if not any_ok:
        raise RuntimeError("All discovery channels failed; see weekly-refresh-status.json for details.")

if __name__ == "__main__":
    main()
