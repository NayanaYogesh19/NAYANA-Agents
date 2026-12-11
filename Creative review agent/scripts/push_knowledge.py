"""Copies one client's knowledge records to Supabase.

    python scripts/push_knowledge.py <client-folder> [--dry-run]

Needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env, and supabase/schema.sql already run.
Original documents and creatives are not uploaded.
"""
import argparse
import json
import sys
from pathlib import Path

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import config  # noqa: E402


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def rows_for(slug):
    folder = config.KNOWLEDGE_DIR / slug
    if not (folder / "client.yaml").is_file():
        sys.exit(f"No client folder called '{slug}'.")
    records, current = {}, {}
    for path in sorted((folder / "records").glob("*.yaml")):
        data = load(path)
        for raw in data.get("records", []):
            rec = {**data.get("defaults", {}), **raw}
            current[rec["id"]] = rec
            records[(rec["id"], rec.get("version", 1))] = (rec, True)
    for path in sorted((folder / "history").glob("*-v*.yaml")):
        data = load(path)
        old = data if isinstance(data, list) else data.get("records") or [data]
        for rec in old:
            if isinstance(rec, dict) and rec.get("id", "").count("-") == 2:
                records.setdefault((rec["id"], rec.get("version", 1)), (rec, False))
    rows = [{"client_slug": slug, "record_id": rid, "version": version, "is_current": is_current,
             "active": bool(is_current and rec.get("active", True)), "authority": rec.get("authority"), "record": rec}
            for (rid, version), (rec, is_current) in records.items()]
    docs = [{"client_slug": slug, "name": path.stem, "content": load(path)}
            for path in sorted(folder.glob("*.yaml"))]
    return rows, docs


def upsert(table, keys, rows):
    key = config.SUPABASE_SERVICE_ROLE_KEY
    response = httpx.post(
        f"{config.SUPABASE_URL}/rest/v1/{table}?on_conflict={keys}", content=json.dumps(rows, default=str),
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Prefer": "resolution=merge-duplicates"}, timeout=60)
    if response.status_code >= 300:
        sys.exit(f"Supabase refused {table}: {response.status_code} {response.text[:300]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("client")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    rows, docs = rows_for(args.client)
    old = sum(not r["is_current"] for r in rows)
    print(f"{len(rows) - old} current records, {old} older versions, {len(docs)} documents.")
    if args.dry_run:
        return
    if not (config.SUPABASE_URL and config.SUPABASE_SERVICE_ROLE_KEY):
        sys.exit("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env first.")
    upsert("knowledge_records", "client_slug,record_id,version", rows)
    upsert("knowledge_documents", "client_slug,name", docs)
    print("Done.")


if __name__ == "__main__":
    main()
