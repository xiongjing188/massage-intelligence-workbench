"""Merge workflow-generated refresh data with latest main, deduplicating by canonical source identity."""
import csv
import hashlib
import io
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]


def git_show(base, path):
    try:
        return subprocess.check_output(["git", "show", f"{base}:{path}"], cwd=ROOT, text=True, encoding="utf-8")
    except subprocess.CalledProcessError:
        return None


def source_identity(item):
    """Prefer DOI/PMID/PMCID identity over differing database and publisher URLs."""
    url = str(item.get("source_url", "") or "").strip()
    doi = str(item.get("doi", "") or "").strip()
    if not doi:
        match = re.search(r"(10\.\d{4,9}/[^?#\s]+)", url, re.I)
        if match:
            doi = unquote(match.group(1)).lower().rstrip(".,;)")
    if doi:
        return "doi:" + doi.lower().rstrip(".,;)")
    match = re.search(r"(?:pubmed\.ncbi\.nlm\.nih\.gov/|europepmc\.org/article/MED/)(\d+)", url, re.I)
    if match:
        return "pmid:" + match.group(1)
    match = re.search(r"(?:PMC|pmc)(\d+)", url)
    if match:
        return "pmc:PMC" + match.group(1)
    if url:
        parsed = urlparse(url)
        host = parsed.netloc.lower().removeprefix("www.")
        path = re.sub(r"/+", "/", parsed.path).rstrip("/").lower()
        return "url:" + host + path
    key = str(item.get("dedupe_key", "") or "").strip()
    return "key:" + key if key else ""


def record_score(item):
    grade = {"A": 3, "B": 2, "C": 1}.get(str(item.get("evidence_grade", "")).upper(), 0)
    url = str(item.get("source_url", "") or "").lower()
    source_bonus = 2 if any(host in url for host in (
        "pubs.acs.org", "science.org", "nature.com", "onlinelibrary.wiley.com",
        "advanced.onlinelibrary.wiley.com", "sciencedirect.com", "iopscience.iop.org",
        "jstage.jst.go.jp", "ijtmb.org", "pubmed.ncbi.nlm.nih.gov",
    )) else (0 if "doi.org/" in url else -1 if "europepmc.org/" in url else 0)
    verification = str(item.get("verification_status", "")).lower()
    verified_bonus = 1 if "已核验" in verification and "待人工核验" not in verification else 0
    return grade * 10 + source_bonus + verified_bonus


def merge_image_metadata(preferred, other):
    if preferred.get("image_verification") == "rejected_non_core_or_brand_asset":
        return preferred
    for field in ("image_url", "image_alt", "image_credit", "image_source_url", "image_verification", "image_check_status"):
        if not preferred.get(field) and other.get(field):
            preferred[field] = other[field]
    return preferred


def deduplicate_records(items):
    merged = {}
    order = []
    key_to_identity = {}

    def normalized_title(item):
        return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(item.get("title", "")).lower())

    for item in items:
        identity = source_identity(item)
        if not identity:
            identity = "key:" + str(item.get("dedupe_key", ""))
        key = str(item.get("dedupe_key", "") or "").strip()

        # Primary match: DOI / PMID / PMCID / canonical URL.
        if identity in merged:
            current = merged[identity]
            if record_score(item) > record_score(current):
                preferred = dict(item)
                preferred = merge_image_metadata(preferred, current)
                merged[identity] = preferred
            else:
                merged[identity] = merge_image_metadata(current, item)
            continue

        # Secondary match: the same stable dedupe key and exact normalized title
        # can identify a duplicate even when one record uses a PMCID URL and
        # another uses the publisher DOI URL.
        if key and key in key_to_identity:
            prior_identity = key_to_identity[key]
            current = merged[prior_identity]
            if normalized_title(item) == normalized_title(current):
                if record_score(item) > record_score(current):
                    preferred = dict(item)
                    preferred = merge_image_metadata(preferred, current)
                    merged[prior_identity] = preferred
                else:
                    merged[prior_identity] = merge_image_metadata(current, item)
                continue

        # A key collision with a different title is not automatically a duplicate.
        # Preserve both records; the deterministic suffix below makes the key unique.
        if identity not in merged:
            merged[identity] = item
            order.append(identity)
            if key and key not in key_to_identity:
                key_to_identity[key] = identity

    result = [merged[key] for key in order]
    used_keys = set()
    for item in result:
        key = str(item.get("dedupe_key", "") or "").strip()
        if not key:
            key = "source_" + hashlib.sha1(source_identity(item).encode("utf-8")).hexdigest()[:12]
        if key in used_keys:
            suffix = hashlib.sha1(source_identity(item).encode("utf-8")).hexdigest()[:8]
            candidate = key + "_" + suffix
            serial = 2
            while candidate in used_keys:
                candidate = key + "_" + suffix + "_" + str(serial)
                serial += 1
            key = candidate
            item["dedupe_key"] = key
        used_keys.add(key)
    return result


def merge_intelligence(base):
    local_path = ROOT / "weekly-intel.json"
    local = json.loads(local_path.read_text(encoding="utf-8"))
    remote_text = git_show(base, "weekly-intel.json")
    if not remote_text:
        return
    remote = json.loads(remote_text)
    # Main-branch records are first; canonical identity collapses alternate
    # Europe PMC / DOI resolver / publisher URLs for the same research article.
    combined = deduplicate_records(remote.get("items", []) + local.get("items", []))
    result = dict(remote)
    result.update({k: v for k, v in local.items() if k != "items"})
    result["items"] = combined
    local_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Keep public refresh totals aligned with the canonical merged data count.
    status_path = ROOT / "weekly-refresh-status.json"
    if status_path.exists():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        status["total_records"] = len(combined)
        status["canonical_source_records"] = len(combined)
        status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Merged {len(local.get('items', []))} run records with {len(remote.get('items', []))} latest-main records; canonical final={len(result['items'])}.")


def merge_candidates(base):
    path = ROOT / "candidate-news-discovery.csv"
    if not path.exists():
        return
    remote_text = git_show(base, "candidate-news-discovery.csv")
    if not remote_text:
        return
    # Strip all accumulated UTF-8 BOMs before parsing; normalize duplicate headers.
    local_text = path.read_text(encoding="utf-8-sig").lstrip("\ufeff")
    remote_text = remote_text.lstrip("\ufeff")
    local_reader = csv.DictReader(io.StringIO(local_text))
    remote_reader = csv.DictReader(io.StringIO(remote_text))
    local_rows = list(local_reader)
    remote_rows = list(remote_reader)
    raw_fields = list(remote_reader.fieldnames or []) + list(local_reader.fieldnames or [])
    fields = list(dict.fromkeys(str(name).lstrip("\ufeff") for name in raw_fields if name))
    if not fields:
        return
    rows = []
    seen = set()
    for raw_row in remote_rows + local_rows:
        row = {str(k).lstrip("\ufeff"): v for k, v in raw_row.items() if k}
        identity = row.get("dedupe_key") or row.get("guid") or row.get("url") or row.get("link") or json.dumps(row, sort_keys=True, ensure_ascii=False)
        if identity not in seen:
            seen.add(identity)
            rows.append(row)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(output.getvalue(), encoding="utf-8-sig")
    print(f"Merged candidate feed rows: {len(rows)}.")


if __name__ == "__main__":
    import sys
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    merge_intelligence(base)
    merge_candidates(base)
