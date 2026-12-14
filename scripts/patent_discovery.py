#!/usr/bin/env python3
"""Optional patent discovery adapters for official EPO OPS and USPTO ODP APIs.

Credentials are read only from environment variables injected by GitHub Actions.
No credentials are required for the rest of the weekly workflow.
"""
import base64
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

def clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

def local_name(tag):
    return tag.split("}")[-1]

def first_text(node, name):
    for child in node.iter():
        if local_name(child.tag) == name:
            value = clean(" ".join(child.itertext()))
            if value:
                return value
    return ""

def is_relevant_title(title):
    value = clean(title).lower()
    terms = (
        "massage", "massager", "soft robot", "soft actuator",
        "pneumatic actuator", "haptic", "tactile", "exoskeleton",
        "rehabilitation", "wearable robot", "percussive",
    )
    return any(term in value for term in terms)

def make_item(title, applicant, pub_number, pub_date, abstract, source, url, key):
    if not title or not is_relevant_title(title) or not url.startswith("https://"):
        return None
    summary = abstract or "官方专利题录未返回摘要；请打开专利原文核验说明书与权利要求。"
    return {
        "category": "全球专利情报｜官方数据库自动检索候选",
        "title": title,
        "source": source,
        "published_at": pub_date or "未注明",
        "source_url": url,
        "summary": summary[:900],
        "key_data": "公开编号：" + (pub_number or "未返回") + "；申请人：" + (applicant or "未返回"),
        "evidence_type": "EPO/USPTO官方专利数据库API题录候选",
        "evidence_grade": "C",
        "verification_status": "已取得官方数据库题录候选；尚未人工核对说明书、独立权利要求、专利族及法律状态。",
        "rd_relevance": "用于发现按摩机构、软体/气动执行器、触觉与可穿戴康复相关专利；必须逐件核验权利要求后再判断技术路线与规避风险。",
        "limitations": "关键词检索会有漏检和误检；题录命中不代表专利有效、可实施或覆盖某产品。法律状态与权利要求解释须回到官方专利文件核实。",
        "updated_at": None,
        "dedupe_key": key,
    }

def epo_collect(since, today):
    key = clean(__import__("os").environ.get("EPO_OPS_CONSUMER_KEY"))
    secret = clean(__import__("os").environ.get("EPO_OPS_CONSUMER_SECRET"))
    if not key or not secret:
        return [], {"status": "blocked_missing_credentials", "records": 0}
    token_req = urllib.request.Request(
        "https://ops.epo.org/3.2/auth/accesstoken",
        data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
        headers={
            "Authorization": "Basic " + base64.b64encode((key + ":" + secret).encode()).decode(),
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(token_req, timeout=30) as response:
        token = json.loads(response.read().decode()).get("access_token")
    if not token:
        raise RuntimeError("EPO OPS OAuth response did not include access_token")
    terms = (
        'ta=massage OR ta=massager OR ta="massage chair" OR ta="massage gun" OR '
        'ta="neck massager" OR ta="pneumatic actuator" OR ta="soft robot" OR ta=haptic OR ta=tactile'
    )
    query = "(" + terms + ') AND pd within "' + since.strftime("%Y%m%d") + " " + today.strftime("%Y%m%d") + '"'
    url = "https://ops.epo.org/3.2/rest-services/published-data/search/biblio?" + urllib.parse.urlencode({"q": query})
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/exchange+xml",
        "Range": "1-100",
    })
    with urllib.request.urlopen(req, timeout=45) as response:
        root = ET.fromstring(response.read())
    items = []
    for doc in root.iter():
        if local_name(doc.tag) != "exchange-document":
            continue
        title = first_text(doc, "invention-title")
        abstract = first_text(doc, "abstract")
        applicant = first_text(doc, "applicant-name") or first_text(doc, "applicant")
        country = clean(doc.attrib.get("country"))
        number = clean(doc.attrib.get("doc-number"))
        kind = clean(doc.attrib.get("kind"))
        date = clean(doc.attrib.get("date-publ"))
        pub_number = country + number + kind
        if not pub_number:
            pub_number = first_text(doc, "doc-number")
        # Link to the official EPO Espacenet record, not a third-party patent aggregator.
        url = ""
        if country and number and kind:
            url = "https://worldwide.espacenet.com/publicationDetails/biblio?" + urllib.parse.urlencode(
                {"CC": country, "NR": number, "KC": kind}
            )
        link_id = re.sub(r"[^A-Za-z0-9]", "", pub_number)
        item = make_item(title, applicant, pub_number, date, abstract, "European Patent Office｜Open Patent Services (OPS)；官方记录链接：Espacenet", url, "epo_" + (link_id or "unknown"))
        if item:
            items.append(item)
    return items, {"status": "success", "records": len(items)}

def uspto_collect(since, today):
    api_key = clean(__import__("os").environ.get("USPTO_ODP_API_KEY"))
    if not api_key:
        return [], {"status": "blocked_missing_credentials", "records": 0}
    terms = '(massage OR massager OR "massage chair" OR "massage gun" OR "neck massager" OR "pneumatic actuator" OR "soft robot" OR haptic OR tactile OR exoskeleton)'
    query = "applicationMetaData.earliestPublicationDate:[" + since.isoformat() + " TO " + today.isoformat() + "] AND " + terms
    params = {
        "q": query,
        "limit": "100",
        "sort": "applicationMetaData.earliestPublicationDate desc",
        "fields": ",".join([
            "applicationNumberText",
            "applicationMetaData.inventionTitle",
            "applicationMetaData.firstApplicantName",
            "applicationMetaData.earliestPublicationDate",
            "applicationMetaData.earliestPublicationNumber",
            "applicationMetaData.patentNumber",
            "applicationMetaData.filingDate",
        ]),
    }
    url = "https://api.uspto.gov/api/v1/patent/applications/search?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"X-API-KEY": api_key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as response:
        payload = json.loads(response.read().decode())
    bag = payload.get("patentFileWrapperDataBag", [])
    items = []
    for record in bag:
        meta = record.get("applicationMetaData", {})
        title = clean(meta.get("inventionTitle"))
        applicant = clean(meta.get("firstApplicantName"))
        pub_number = clean(meta.get("earliestPublicationNumber") or meta.get("patentNumber"))
        pub_date = clean(meta.get("earliestPublicationDate") or meta.get("filingDate"))
        app_no = clean(record.get("applicationNumberText"))
        link_id = re.sub(r"[^A-Za-z0-9]", "", pub_number)
        # Patent Center is the USPTO's official application record. If no application
        # number is returned, do not publish a generic or third-party fallback link.
        app_digits = re.sub(r"[^0-9]", "", app_no)
        url = "https://patentcenter.uspto.gov/applications/" + app_digits if app_digits else ""
        item = make_item(title, applicant, pub_number, pub_date, "", "United States Patent and Trademark Office｜Open Data Portal (ODP)；官方记录链接：Patent Center", url, "uspto_" + (app_no or link_id or "unknown"))
        if item:
            items.append(item)
    return items, {"status": "success", "records": len(items)}

def collect_patents(since, today):
    all_items = []
    source_status = {}
    errors = []
    configured = False
    import os
    epo_ready = bool(os.environ.get("EPO_OPS_CONSUMER_KEY") and os.environ.get("EPO_OPS_CONSUMER_SECRET"))
    uspto_ready = bool(os.environ.get("USPTO_ODP_API_KEY"))
    for name, ready, collector in (
        ("epo_ops", epo_ready, epo_collect),
        ("uspto_odp", uspto_ready, uspto_collect),
    ):
        if not ready:
            source_status[name] = {"status": "blocked_missing_credentials", "records": 0}
            continue
        configured = True
        try:
            records, result = collector(since, today)
            all_items.extend(records)
            source_status[name] = result
        except Exception as exc:
            source_status[name] = {"status": "failed", "records": 0, "error": type(exc).__name__ + ": " + str(exc)}
            errors.append(name + ": " + type(exc).__name__ + ": " + str(exc))
    if not configured:
        status = "blocked_missing_credentials"
    elif errors and not all_items:
        status = "failed"
    elif errors:
        status = "partial"
    else:
        status = "success"
    return all_items, {"status": status, "configured": configured, "sources": source_status, "errors": errors}
