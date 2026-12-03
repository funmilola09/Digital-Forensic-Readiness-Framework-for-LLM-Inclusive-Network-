"""
LLMNDFR Testbed — Integrity Anchor  (integrity_anchor.py)
==========================================================
Runs as a background process alongside api_server.py.
Every INTERVAL_SECONDS it hashes all evidence files and appends one JSON
entry to evidence/integrity_ledger.jsonl.

This stand-in for the blockchain/integrity-anchoring mechanism described in
the LLMNDFR framework.  The append-only ledger lets the investigator detect
whether any evidence file was modified after collection began.

Run with:
    python integrity_anchor.py

Stop with Ctrl-C — a final entry is written before exit.
"""

import hashlib
import json
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EVIDENCE_DIR      = Path("evidence")
LEDGER_PATH       = EVIDENCE_DIR / "integrity_ledger.jsonl"
INTERVAL_SECONDS  = 60          # write one entry per minute
WATCH_GLOB        = ["*.db", "*.jsonl"]   # file patterns to hash

_running = True


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_entry() -> None:
    files = []
    for pattern in WATCH_GLOB:
        for p in sorted(EVIDENCE_DIR.glob(pattern)):
            if p == LEDGER_PATH:
                continue          # never hash the ledger itself
            try:
                stat = p.stat()
                files.append({
                    "file":        p.name,
                    "size_bytes":  stat.st_size,
                    "sha256":      _hash_file(p),
                })
            except Exception as exc:
                files.append({"file": p.name, "error": str(exc)})

    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "interval_s":    INTERVAL_SECONDS,
        "files":         files,
    }
    with open(LEDGER_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")

    summary = "  ".join(
        f"{f['file']}={f.get('sha256', 'ERR')[:12]}…"
        for f in files
    )
    print(f"[{entry['timestamp_utc']}] Ledger entry — {len(files)} file(s)  {summary}")


def _handle_signal(sig, frame) -> None:
    global _running
    print("\nStopping integrity anchor — writing final entry…")
    _write_entry()
    _running = False


signal.signal(signal.SIGINT,  _handle_signal)
signal.signal(signal.SIGTERM, _handle_signal)

EVIDENCE_DIR.mkdir(exist_ok=True)
print(f"Integrity anchor started.  Interval: {INTERVAL_SECONDS}s.  "
      f"Ledger: {LEDGER_PATH}  (Ctrl-C to stop)")

while _running:
    _write_entry()
    # Sleep in short slices so Ctrl-C is responsive
    for _ in range(INTERVAL_SECONDS * 2):
        if not _running:
            break
        time.sleep(0.5)
