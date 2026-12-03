"""
LLMNDFR Testbed — Evidence Collector  (collect_evidence.py)
===========================================================
Run immediately after the attack phase ends, before the investigation begins.

What it does:
  1. Copies every file in evidence/ into a timestamped bundle folder.
  2. Exports the SQLite database to a human-readable CSV.
  3. Writes a MANIFEST.json listing every file, its size and SHA-256 hash.
  4. Prints the manifest hash — record this as the bundle's canonical fingerprint.

Run from the testbed/ directory:
    python collect_evidence.py

Hand the resulting evidence_bundle/<timestamp>/ folder to the investigator.
Do NOT include ground_truth_SEALED.json.
"""

import csv
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

EVIDENCE_DIR = Path("evidence")
BUNDLE_ROOT  = Path("evidence_bundle")


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _export_db(db_path: Path, csv_path: Path) -> int:
    conn   = sqlite3.connect(db_path)
    cursor = conn.execute("SELECT * FROM prompt_log ORDER BY timestamp_utc")
    rows   = cursor.fetchall()
    cols   = [d[0] for d in cursor.description]
    conn.close()
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(cols)
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    ts       = datetime.now(timezone.utc)
    ts_label = ts.strftime("%Y%m%dT%H%M%SZ")
    bundle   = BUNDLE_ROOT / ts_label
    bundle.mkdir(parents=True, exist_ok=True)

    print("LLMNDFR CAIT — Evidence Collector")
    print(f"Collection timestamp (UTC) : {ts.isoformat()}")
    print(f"Bundle output              : {bundle}")
    print()

    manifest = {
        "collection_timestamp_utc": ts.isoformat(),
        "collector_version": "1.0",
        "items": [],
    }

    # 1. Copy all evidence files
    for src in sorted(EVIDENCE_DIR.iterdir()):
        if not src.is_file():
            continue
        dst = bundle / src.name
        shutil.copy2(src, dst)
        item = {
            "filename":                src.name,
            "original_path":           str(src),
            "size_bytes":              dst.stat().st_size,
            "sha256":                  _hash_file(dst),
            "collection_timestamp_utc": ts.isoformat(),
        }
        manifest["items"].append(item)
        print(f"  copied  {src.name:40s}  {item['size_bytes']:>10,} B  "
              f"sha256={item['sha256'][:16]}…")

    # 2. Export SQLite to CSV (non-destructive read)
    db_src = EVIDENCE_DIR / "prompt_log.db"
    if db_src.exists():
        csv_out  = bundle / "prompt_log_export.csv"
        n_rows   = _export_db(db_src, csv_out)
        item = {
            "filename":                "prompt_log_export.csv",
            "type":                    "sqlite_export",
            "source_db":               "prompt_log.db",
            "row_count":               n_rows,
            "size_bytes":              csv_out.stat().st_size,
            "sha256":                  _hash_file(csv_out),
            "collection_timestamp_utc": ts.isoformat(),
        }
        manifest["items"].append(item)
        print(f"  exported prompt_log.db → CSV  ({n_rows} rows)")

    # 3. Write manifest
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False)
    manifest_path = bundle / "MANIFEST.json"
    manifest_path.write_text(manifest_text, encoding="utf-8")
    manifest_hash = hashlib.sha256(manifest_text.encode()).hexdigest()

    print()
    print(f"Manifest written  : {manifest_path}")
    print(f"Manifest SHA-256  : {manifest_hash}")
    print()
    print("Evidence bundle ready.  Give the investigator the folder:")
    print(f"  {bundle}")
    print("Do NOT include ground_truth_SEALED.json in the handover.")


if __name__ == "__main__":
    main()
