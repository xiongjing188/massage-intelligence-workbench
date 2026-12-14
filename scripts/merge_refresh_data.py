"""Merge workflow-generated refresh data with the latest main branch without losing manual edits."""
import csv
import io
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git_show(base, path):
    try:
        return subprocess.check_output(["git", "show", f"{base}:{path}"], cwd=ROOT, text=True, encoding="utf-8")
    except subprocess.CalledProcessError:
        return None


def merge_intelligence(base):
    local_path = ROOT / "weekly-intel.json"
    local = json.loads(local_path.read_text(encoding="utf-8"))
    remote_text = git_show(base, "weekly-intel.json")
    if not remote_text:
        return
    remote = json.loads(remote_text)
    merged = {}
    order = []
    for item in remote.get("items", []):
        key = str(item.get("dedupe_key", ""))
        if key and key not in merged:
            merged[key] = item
            order.append(key)
    for item in local.get("items", []):
        key = str(item.get("dedupe_key", ""))
        if not key:
            continue
        if key not in merged:
            merged[key] = item
            order.append(key)
            continue
        current = merged[key]
        # Keep the latest main-branch/manual record as canonical. Add only missing
        # image metadata from this run, unless the record was explicitly rejected.
        if current.get("image_verification") != "rejected_non_core_or_brand_asset":
            for field in ("image_url", "image_alt", "image_credit", "image_source_url", "image_verification", "image_check_status"):
                if not current.get(field) and item.get(field):
                    current[field] = item[field]
        merged[key] = current
    result = dict(remote)
    result.update({k: v for k, v in local.items() if k != "items"})
    result["items"] = [merged[k] for k in order]
    local_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Merged {len(local.get('items', []))} run records with {len(remote.get('items', []))} latest-main records; final={len(result['items'])}.")


def merge_candidates(base):
    path = ROOT / "candidate-news-discovery.csv"
    if not path.exists():
        return
    remote_text = git_show(base, "candidate-news-discovery.csv")
    if not remote_text:
        return
    local_text = path.read_text(encoding="utf-8-sig")
    local_rows = list(csv.DictReader(io.StringIO(local_text)))
    remote_rows = list(csv.DictReader(io.StringIO(remote_text)))
    fields = list(dict.fromkeys((list(csv.DictReader(io.StringIO(remote_text)).fieldnames or []) + list(csv.DictReader(io.StringIO(local_text)).fieldnames or []))))
    if not fields:
        return
    rows = []
    seen = set()
    for row in remote_rows + local_rows:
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
