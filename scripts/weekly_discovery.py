#!/usr/bin/env python3
"""Weekly, source-linked literature discovery. New records remain explicitly unverified."""
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "weekly-intel.json"
STATUS_PATH = ROOT / "weekly-refresh-status.json"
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
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=35) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            if attempt < 3:
                time.sleep((2, 5, 10)[attempt])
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
    seen = {x.get("dedupe_key") for x in data["items"]}
    candidates = {}
    succeeded = 0
    errors = []
    for query in QUERIES:
        try:
            for record in europe_pmc(query):
                item = to_item(record)
                if item and item["dedupe_key"] not in seen:
                    candidates[item["dedupe_key"]] = item
            succeeded += 1
        except Exception as exc:
            errors.append(f"{query}: {type(exc).__name__}: {exc}")
    new_items = sorted(candidates.values(), key=lambda x: x.get("published_at", ""), reverse=True)[:30]
    data["items"].extend(new_items)
    data["updated_at"] = TODAY.isoformat()
    data["week_of"] = (TODAY - timedelta(days=TODAY.weekday())).isoformat()
    data["note"] = (data.get("note", "").rstrip() + "；自动检索候选由Europe PMC公开接口补充，候选条目明确标记为待人工核验。").strip("；")
    DATA_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    week_of = (TODAY - timedelta(days=TODAY.weekday())).isoformat()
    prior_week_count = old_status.get("new_candidate_records", 0) if old_status.get("week_of") == week_of else 0
    status = {
        "status": "success" if succeeded == len(QUERIES) else ("partial" if succeeded else "failed"),
        "last_run_at": NOW_ISO,
        "last_success_at": NOW_ISO if succeeded == len(QUERIES) else old_status.get("last_success_at"),
        "week_of": week_of,
        "source": "Europe PMC public API",
        "queries_attempted": len(QUERIES),
        "queries_succeeded": succeeded,
        "new_candidate_records": prior_week_count + len(new_items),
        "last_run_new_candidate_records": len(new_items),
        "total_records": len(data["items"]),
        "errors": errors,
        "note": "自动检索只负责发现并附上可追溯数据库/出版来源；候选资料不自动标记为已完成全文核验。",
    }
    STATUS_PATH.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))
    if succeeded != len(QUERIES):
        raise RuntimeError(f"Only {succeeded}/{len(QUERIES)} Europe PMC queries succeeded; weekly refresh is partial or failed.")

if __name__ == "__main__":
    main()
