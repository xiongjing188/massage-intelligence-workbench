#!/usr/bin/env python3
"""Discover candidate intelligence records. Never promotes leads to verified records."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, re, time, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "sources" / "source-registry.json"
INBOX = ROOT / "discovery-inbox.json"
TODAY = dt.datetime.now(dt.timezone.utc).date().isoformat()
SESSION = requests.Session()
SESSION.headers.update({"User-Agent":"MassageIntelligenceWorkbench/1.0 public research discovery"})

def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()

def record(title, source, source_url, domain, published=None, abstract="", doi=None, authors=None, kind="discovery"):
    title=clean(title)
    if not title: return None
    doi_url=("https://doi.org/"+doi.strip()) if doi else None
    primary=doi_url or source_url
    key=hashlib.sha256((clean(primary).lower() or title.lower()).encode()).hexdigest()[:20]
    return {"discovery_id":key,"title":title,"domain_bucket":domain,"source_name":source,
      "discovery_source_url":source_url,"primary_source_url":primary,"doi":doi,"published_at":published,
      "abstract_or_snippet":clean(abstract)[:1000],"authors":authors or [],"discovery_kind":kind,
      "discovered_at":TODAY,"verification_status":"待核验",
      "verification_note":"自动采集候选线索；尚未完成原始来源核验。不得直接作为已证实事实展示。",
      "ingestion_policy":"仅在人工/可信来源核验通过后，才可转入 intelligence-records.json"}

def is_relevant_candidate(x):
    """Conservative relevance gate: discovery is broad, but inbox should stay on-topic."""
    text=(clean(x.get("title",""))+" "+clean(x.get("abstract_or_snippet",""))).lower()
    domain=x.get("domain_bucket","")
    if domain=="科研论文":
        return bool(re.search(r"massage|massager|percussive|soft robot|pneumatic|actuator|haptic|tactile|ergonomic|biomechan|muscle|tissue|wearable|pressure sensor|force sensor|rehabilitation robot|smart textile|按摩|触觉|气动|软体机器人|康复机器人|生物力学|肌肉|人体工学|压力传感|力传感|マッサージ|触覚|空気圧|筋肉|人間工学|마사지|촉각|압력 센서",text,re.I))
    rules={
      "市场研究": r"massage|massager|massage chair|massage equipment|按摩|マッサージ|마사지",
      "竞品研究": r"massage|massager|massage chair|therabody|theragun|hyperice|skg|panasonic|beurer|bodyfriend|按摩|マッサージ|마사지",
      "专利情报": r"patent|patented|patent application|专利|特許|특허",
      "用户VOC": r"massage|massager|massage gun|neck massager|massage chair|按摩|マッサージ|마사지",
      "技术研究": r"massage|massager|soft robot|pneumatic|actuator|haptic|tactile|wearable|force sensor|pressure sensor|biomechan|ergonomic|按摩|气动|软体机器人|触觉|柔性传感|生物力学|マッサージ|空気圧|触覚|마사지",
    }
    rule=rules.get(domain)
    return True if not rule else bool(re.search(rule,text,re.I))

def get_json(url,params=None):
    try:
        r=SESSION.get(url,params=params,timeout=35); r.raise_for_status(); return r.json()
    except Exception as e:
        print(f"[WARN] API failed {url}: {e}"); return None

def date_parts(x):
    p=x.get("published",{}).get("date-parts",[[None]])[0]
    return "-".join([str(v) if i==0 else str(v).zfill(2) for i,v in enumerate(p)]) if p and p[0] else None

def crossref(terms,days,limit):
    out=[]; since=(dt.date.today()-dt.timedelta(days=days)).isoformat()
    for term in terms:
        d=get_json("https://api.crossref.org/works",{"query.bibliographic":term,"filter":f"from-pub-date:{since},until-pub-date:{TODAY}","rows":limit,"select":"DOI,title,author,published,URL,abstract"})
        if d:
            for x in d.get("message",{}).get("items",[]):
                doi=x.get("DOI"); title=(x.get("title") or [""])[0]
                authors=[clean(a.get("given","")+" "+a.get("family","")) for a in x.get("author",[])[:12]]
                abstract=re.sub(r"<[^>]+>"," ",x.get("abstract",""))
                out.append(record(title,"Crossref",x.get("URL") or ("https://doi.org/"+doi if doi else ""),"科研论文",date_parts(x),abstract,doi,authors,"bibliographic_api"))
        time.sleep(.25)
    return out

def openalex(terms,days,limit):
    out=[]; since=(dt.date.today()-dt.timedelta(days=days)).isoformat()
    for term in terms:
        d=get_json("https://api.openalex.org/works",{"search":term,"filter":f"from_publication_date:{since},to_publication_date:{TODAY}","per-page":limit,"select":"id,doi,title,publication_date,authorships"})
        if d:
            for x in d.get("results",[]):
                doi=(x.get("doi") or "").replace("https://doi.org/","") or None
                authors=[a.get("author",{}).get("display_name","") for a in x.get("authorships",[])[:12]]
                out.append(record(x.get("title"),"OpenAlex",x.get("doi") or x.get("id") or "","科研论文",x.get("publication_date"),"",doi,authors,"scholarly_index"))
        time.sleep(.25)
    return out

def europepmc(terms,days,limit):
    out=[]; since=(dt.date.today()-dt.timedelta(days=days)).strftime("%Y-%m-%d")
    for term in terms:
        d=get_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search",{"query":f"({term}) AND FIRST_PDATE:[{since} TO {TODAY}]","format":"json","pageSize":limit,"resultType":"core"})
        if d:
            for x in d.get("resultList",{}).get("result",[]):
                doi=x.get("doi"); url=("https://doi.org/"+doi) if doi else (f"https://europepmc.org/article/MED/{x.get('pmid')}" if x.get("pmid") else "https://europepmc.org/")
                out.append(record(x.get("title"),"Europe PMC",url,"科研论文",x.get("firstPublicationDate"),x.get("abstractText",""),doi,[x.get("authorString","")],"biomedical_index"))
        time.sleep(.25)
    return out

def arxiv(terms,days,limit):
    out=[]; ns={"a":"http://www.w3.org/2005/Atom"}
    cutoff=(dt.date.today()-dt.timedelta(days=days)).isoformat()
    for term in terms:
        q=urllib.parse.quote(f'all:"{term}"')
        url=f"https://export.arxiv.org/api/query?search_query={q}&start=0&max_results={limit}&sortBy=submittedDate&sortOrder=descending"
        try:
            root=ET.fromstring(SESSION.get(url,timeout=35).content)
            for e in root.findall("a:entry",ns):
                pub=(e.findtext("a:published",default="",namespaces=ns) or "")[:10]
                if pub and pub<cutoff: continue
                link=next((l.attrib.get("href") for l in e.findall("a:link",ns) if l.attrib.get("type")=="text/html"),"")
                authors=[a.findtext("a:name",default="",namespaces=ns) for a in e.findall("a:author",ns)]
                out.append(record(e.findtext("a:title",default="",namespaces=ns),"arXiv",link,"科研论文",pub,e.findtext("a:summary",default="",namespaces=ns),None,authors,"preprint"))
        except Exception as e: print(f"[WARN] arXiv query failed: {e}")
        time.sleep(1)
    return out

def news_locale(term):
    if any(0x3040 <= ord(ch) <= 0x30ff for ch in term): return ("ja-JP","JP:ja")
    if any(0xac00 <= ord(ch) <= 0xd7af for ch in term): return ("ko-KR","KR:ko")
    if any(0x4e00 <= ord(ch) <= 0x9fff for ch in term): return ("zh-CN","CN:zh-Hans")
    return ("en-US","US:en")

def rss(url,source,domain,kind,limit):
    out=[]
    try:
        r=SESSION.get(url,timeout=35); r.raise_for_status(); root=ET.fromstring(r.content)
        for x in root.findall(".//item")[:limit]:
            desc=re.sub(r"<[^>]+>"," ",x.findtext("description",""))
            out.append(record(x.findtext("title",""),source,x.findtext("link",""),domain,x.findtext("pubDate"),desc,None,[],kind))
        if not out:
            ns={"a":"http://www.w3.org/2005/Atom"}
            for x in root.findall("a:entry",ns)[:limit]:
                link=next((l.attrib.get("href") for l in x.findall("a:link",ns) if l.attrib.get("rel") in (None,"alternate")),"")
                out.append(record(x.findtext("a:title",default="",namespaces=ns),source,link,domain,None,x.findtext("a:summary",default="",namespaces=ns),None,[],kind))
    except Exception as e: print(f"[WARN] RSS failed {url}: {e}")
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--days",type=int,default=14); p.add_argument("--max-per-query",type=int,default=8)
    a=p.parse_args(); reg=json.loads(REGISTRY.read_text(encoding="utf-8")); topics=reg["search_topics"]
    scholarly=[t for t in topics if t["domain"] in ("科研论文","技术研究")]
    terms=[term for t in scholarly for term in t["terms"][:3]]
    found=crossref(terms,a.days,a.max_per_query)
    found+=openalex(terms,a.days,a.max_per_query)
    bio_terms=[x for x in terms if any(k in x.lower() for k in ["rehab","biomech","康复","人体工学","ergonomics"])]
    found+=europepmc(bio_terms,a.days,a.max_per_query)
    arxiv_terms=[x for x in terms if any(k in x.lower() for k in ["robot","soft","sensor","触觉","气动"])]
    found+=arxiv(arxiv_terms,a.days,a.max_per_query)
    # Google News is a discovery layer only; original publisher pages must be verified.
    for t in topics:
        if t["id"] in ("market","competitors","patents","voc","cross_industry"):
            for term in t["terms"]:
                hl,region=news_locale(term)
                gl,lang=region.split(":")
                url="https://news.google.com/rss/search?q="+urllib.parse.quote(term)+f"&hl={hl}&gl={gl}&ceid={region}"
                found+=rss(url,"Google News RSS",t["domain"],"news_discovery",a.max_per_query)
                time.sleep(.15)
    # Reddit public search RSS returned 404/429 during live validation; disabled until an authorized API is available.
    before_filter=len(found)
    found=[x for x in found if x and is_relevant_candidate(x)]
    print(f"Relevance gate retained {len(found)} of {before_filter} discovered records; discarded {before_filter-len(found)} off-topic records.")
    old={"policy":"候选线索收件箱。自动采集不等于核验通过；不得直接并入正式资料库。","items":[]}
    if INBOX.exists():
        try: old=json.loads(INBOX.read_text(encoding="utf-8"))
        except Exception: pass
    by={x.get("discovery_id"):x for x in old.get("items",[]) if x.get("discovery_id")}; added=0
    for x in found:
        if x and x["discovery_id"] not in by: by[x["discovery_id"]]=x; added+=1
    items=sorted(by.values(),key=lambda x:(x.get("discovered_at",""),x.get("title","")),reverse=True)[:1500]
    payload={"schema_version":"1.0","updated_at":TODAY,"policy":old.get("policy", "候选线索收件箱。自动采集不等于核验通过。"),"total_candidates":len(items),"new_candidates_this_run":added,"items":items}
    INBOX.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"Discovered {len(found)} candidates; {added} new; inbox total {len(items)}.")

if __name__=="__main__": main()
