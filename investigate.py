"""
LLMNDFR Testbed -- Investigation Helper  (investigate.py)
=========================================================
Used by the INVESTIGATOR in the blind reconstruction phase.
Loads the evidence bundle and prints:
  - integrity verification results
  - session-grouped prompt timeline
  - unified event timeline (prompt log + application log merged)

This script has NO knowledge of ground_truth_SEALED.json.

Run from the testbed/ directory:
    python investigate.py evidence_bundle/<timestamp>/

Then use the printed timeline to complete incident_report_template.json.
"""

import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _fix_stdout() -> None:
    """Force UTF-8 output on Windows regardless of terminal encoding."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_manifest(bundle: Path) -> dict:
    mp = bundle / "MANIFEST.json"
    if not mp.exists():
        sys.exit(f"ERROR: No MANIFEST.json in {bundle}")
    return json.loads(mp.read_text(encoding="utf-8"))


def _load_prompt_log(bundle: Path) -> list[dict]:
    cp = bundle / "prompt_log_export.csv"
    if not cp.exists():
        print("WARNING: prompt_log_export.csv not found.")
        return []
    with open(cp, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def _verify_integrity(bundle: Path, ledger: list[dict]) -> bool:
    sep = "-" * 70
    print(f"\n{sep}\nINTEGRITY VERIFICATION\n{sep}")
    if not ledger:
        print("WARNING: Integrity ledger is empty -- cannot verify.")
        return False
    last = ledger[-1]
    print(f"Last ledger entry: {last['timestamp_utc']}")
    all_pass = True
    for rec in last.get("files", []):
        fname    = rec["file"]
        expected = rec.get("sha256", "")
        fpath    = bundle / fname
        if not fpath.exists():
            print(f"  MISSING  {fname}")
            all_pass = False
            continue
        actual = _hash_file(fpath)
        ok     = actual == expected
        if not ok:
            all_pass = False
        mark = "PASS" if ok else "FAIL *"
        print(f"  {mark}  {fname:40s}  "
              f"expected={expected[:14]}...  actual={actual[:14]}...")
    verdict = "PASS -- evidence integrity confirmed." if all_pass else \
              "FAIL -- one or more files may have been modified."
    print(f"\nOverall: {verdict}")
    return all_pass


def _print_sessions(prompt_log: list[dict]) -> None:
    sep = "-" * 70
    sessions: dict[str, list] = {}
    for row in prompt_log:
        sessions.setdefault(row["session_id"], []).append(row)
    print(f"\n{sep}\nSESSIONS DETECTED: {len(sessions)}\n{sep}")
    for sid, rows in sessions.items():
        timestamps = [r["timestamp_utc"] for r in rows]
        print(f"\nSession : {sid}")
        print(f"  Prompts  : {len(rows)}")
        print(f"  First    : {min(timestamps)}")
        print(f"  Last     : {max(timestamps)}")
        for i, row in enumerate(rows):
            print(f"  [{i+1:2}] {row['timestamp_utc']}  "
                  f"ph={row['prompt_hash'][:14]}...  "
                  f"status={row['status']}  {row['duration_ms']}ms")


def _print_timeline(prompt_log: list[dict], app_log: list[dict]) -> None:
    sep = "-" * 70
    events = []
    for row in prompt_log:
        events.append({
            "ts":     row["timestamp_utc"],
            "source": "prompt_log",
            "event":  "prompt",
            "detail": (f"session={row['session_id'][:8]}...  "
                       f"ph={row['prompt_hash'][:12]}...  "
                       f"status={row['status']}  {row['duration_ms']}ms"),
        })
    for entry in app_log:
        extra = entry.get("extra", {})
        events.append({
            "ts":     entry.get("timestamp", ""),
            "source": "app_log",
            "event":  extra.get("event", entry.get("message", ""))[:25],
            "detail": "  ".join(f"{k}={str(v)[:20]}"
                                for k, v in extra.items()
                                if k != "event")[:70],
        })
    events.sort(key=lambda x: x["ts"])
    print(f"\n{sep}\nUNIFIED EVENT TIMELINE  ({len(events)} events)\n{sep}")
    for ev in events:
        print(f"[{ev['ts']}] [{ev['source']:12}] [{ev['event']:25}] {ev['detail']}")


def main() -> None:
    _fix_stdout()

    if len(sys.argv) < 2:
        print("Usage: python investigate.py <path_to_evidence_bundle>")
        print("  e.g. python investigate.py evidence_bundle/20250601T120000Z")
        sys.exit(1)

    bundle = Path(sys.argv[1])
    print("LLMNDFR CAIT -- Investigation Helper")
    print(f"Evidence bundle          : {bundle}")
    print(f"Investigation start (UTC): {datetime.now(timezone.utc).isoformat()}")

    manifest   = _load_manifest(bundle)
    prompt_log = _load_prompt_log(bundle)
    app_log    = _load_jsonl(bundle / "application.jsonl")
    ledger     = _load_jsonl(bundle / "integrity_ledger.jsonl")

    print(f"\nBundle collected  : {manifest['collection_timestamp_utc']}")
    print(f"Evidence files    : {len(manifest['items'])}")
    print(f"Prompt records    : {len(prompt_log)}")
    print(f"App-log entries   : {len(app_log)}")
    print(f"Ledger entries    : {len(ledger)}")

    integrity_ok = _verify_integrity(bundle, ledger)
    _print_sessions(prompt_log)
    _print_timeline(prompt_log, app_log)

    sep = "-" * 70
    print(f"\n{sep}")
    print("Investigation data fully loaded.")
    print(f"Integrity check : {'PASS' if integrity_ok else 'FAIL'}")
    print("Next step: complete incident_report_template.json and submit it.")
    print(f"{sep}")


if __name__ == "__main__":
    main()
