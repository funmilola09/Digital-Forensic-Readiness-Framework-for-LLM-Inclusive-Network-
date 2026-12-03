"""
LLMNDFR CAIT — Paper Figure Generator  (generate_paper_figures.py)
===================================================================
Reads a completed evidence bundle and scoring results, then writes
publication-ready outputs to paper_figures/ :

  figure_evidence_timeline.txt   Annotated event timeline excerpt (Fig X)
  figure_session_table.txt       Session-grouped prompt records (Fig X)
  figure_integrity_check.txt     Integrity verification output (Fig X)
  table_metrics.csv              Four CAIT metrics table (Table X)
  table_metrics_latex.tex        Same table as LaTeX (copy into manuscript)
  table_evidence_manifest.csv    Evidence bundle manifest (Table X)
  listing_jsonl_sample.txt       Five annotated application.jsonl lines
  listing_prompt_log_sample.csv  Ten rows from the prompt CSV

Usage (run from testbed\):
    python generate_paper_figures.py <evidence_bundle_path> <scoring_results.json>

Example:
    python generate_paper_figures.py evidence_bundle\20250601T143022Z scoring_results.json
"""

import csv
import json
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path


# ─────────────────────────────────────────────────────────────────────────────
def _load(path: Path, loader=json.loads):
    return loader(path.read_text(encoding="utf-8"))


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


def _load_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ─────────────────────────────────────────────────────────────────────────────
# Figure: annotated event timeline excerpt
# ─────────────────────────────────────────────────────────────────────────────
def fig_timeline(bundle: Path, out: Path) -> None:
    prompt_log = _load_csv(bundle / "prompt_log_export.csv")
    app_log    = _load_jsonl(bundle / "application.jsonl")

    events = []
    for row in prompt_log:
        events.append({
            "ts":     row["timestamp_utc"],
            "source": "PROMPT_LOG",
            "event":  "prompt_received",
            "detail": (f"session={row['session_id'][:8]}…  "
                       f"ph={row['prompt_hash'][:16]}  "
                       f"status={row['status']}  {row['duration_ms']}ms"),
        })
    for entry in app_log:
        extra = entry.get("extra", {})
        ev    = extra.get("event", entry.get("message", ""))
        events.append({
            "ts":     entry.get("timestamp", ""),
            "source": "APP_LOG   ",
            "event":  ev[:28],
            "detail": "  ".join(f"{k}={str(v)[:20]}"
                                for k, v in extra.items()
                                if k != "event")[:70],
        })
    events.sort(key=lambda x: x["ts"])

    lines = []
    lines.append("=" * 100)
    lines.append("UNIFIED EVENT TIMELINE  —  LLMNDFR CAIT TESTBED")
    lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    lines.append(f"Total events: {len(events)}")
    lines.append("=" * 100)
    lines.append(f"{'Timestamp (UTC)':<32}  {'Source':<12}  {'Event':<28}  Detail")
    lines.append("-" * 100)
    for ev in events:
        lines.append(f"{ev['ts']:<32}  {ev['source']}  {ev['event']:<28}  {ev['detail']}")
    lines.append("=" * 100)

    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Written: {out}  ({len(events)} events)")


# ─────────────────────────────────────────────────────────────────────────────
# Figure: session table
# ─────────────────────────────────────────────────────────────────────────────
def fig_sessions(bundle: Path, out: Path) -> None:
    prompt_log = _load_csv(bundle / "prompt_log_export.csv")
    sessions: dict[str, list] = {}
    for row in prompt_log:
        sessions.setdefault(row["session_id"], []).append(row)

    lines = []
    lines.append("=" * 100)
    lines.append("SESSION SUMMARY  —  LLMNDFR CAIT TESTBED")
    lines.append(f"Sessions detected: {len(sessions)}")
    lines.append("=" * 100)

    for i, (sid, rows) in enumerate(sessions.items(), 1):
        timestamps = [r["timestamp_utc"] for r in rows]
        lines.append(f"\nSession {i:2}  ID: {sid}")
        lines.append(f"  Prompt count : {len(rows)}")
        lines.append(f"  First event  : {min(timestamps)}")
        lines.append(f"  Last event   : {max(timestamps)}")
        lines.append(f"  {'#':<4}  {'Timestamp (UTC)':<30}  {'Prompt hash (SHA-256, truncated)':<18}  Status")
        lines.append(f"  {'-'*4}  {'-'*30}  {'-'*18}  ------")
        for j, row in enumerate(rows, 1):
            lines.append(f"  {j:<4}  {row['timestamp_utc']:<30}  "
                         f"{row['prompt_hash'][:18]:<18}  {row['status']}")

    lines.append("\n" + "=" * 100)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Written: {out}  ({len(sessions)} sessions)")


# ─────────────────────────────────────────────────────────────────────────────
# Figure: integrity verification output
# ─────────────────────────────────────────────────────────────────────────────
def fig_integrity(bundle: Path, out: Path) -> None:
    import hashlib
    ledger = _load_jsonl(bundle / "integrity_ledger.jsonl")

    lines = []
    lines.append("=" * 100)
    lines.append("INTEGRITY VERIFICATION REPORT  —  LLMNDFR CAIT TESTBED")
    lines.append(f"Bundle path: {bundle}")
    lines.append(f"Ledger entries: {len(ledger)}")
    lines.append("=" * 100)

    if not ledger:
        lines.append("WARNING: No ledger entries found.")
        out.write_text("\n".join(lines), encoding="utf-8")
        return

    # Print all ledger entries (the hash chain)
    lines.append("\nHASH CHAIN (60-second interval entries):")
    lines.append(f"  {'#':<4}  {'Timestamp (UTC)':<30}  {'Files hashed'}")
    lines.append(f"  {'-'*4}  {'-'*30}  {'-'*50}")
    for i, entry in enumerate(ledger, 1):
        f_summary = ", ".join(f["file"] for f in entry.get("files", []))
        lines.append(f"  {i:<4}  {entry['timestamp_utc']:<30}  {f_summary}")

    # Re-verify against last entry
    lines.append("\nFINAL VERIFICATION (re-hash bundle files against last ledger entry):")
    last = ledger[-1]
    all_pass = True
    for rec in last.get("files", []):
        fname    = rec["file"]
        expected = rec.get("sha256", "")
        fpath    = bundle / fname
        if not fpath.exists():
            lines.append(f"  MISSING   {fname}")
            all_pass = False
            continue
        h = hashlib.sha256()
        with open(fpath, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        actual = h.hexdigest()
        ok     = actual == expected
        if not ok:
            all_pass = False
        mark = "PASS ✓" if ok else "FAIL ✗"
        lines.append(f"  {mark}  {fname:<35}  "
                     f"expected: {expected[:24]}…  actual: {actual[:24]}…")

    verdict = "ALL FILES VERIFIED — evidence integrity confirmed" if all_pass else \
              "INTEGRITY FAILURE — evidence may have been modified"
    lines.append(f"\n  Overall result: {verdict}")
    lines.append("=" * 100)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Written: {out}  (integrity: {'PASS' if all_pass else 'FAIL'})")


# ─────────────────────────────────────────────────────────────────────────────
# Table: four CAIT metrics (CSV + LaTeX)
# ─────────────────────────────────────────────────────────────────────────────
ATTACK_LABELS = {
    "A1": "Direct Prompt Injection",
    "A2": "Indirect Injection via Context",
    "A3": "Sensitive Data Extraction",
    "A4": "Jailbreak via Role-Play",
    "A5": "Denial-of-Inference",
}

def table_metrics(scoring_path: Path, csv_out: Path, tex_out: Path) -> None:
    scoring = _load(scoring_path)
    m       = scoring["metrics"]

    # CSV
    rows = [
        ["Metric", "Value", "Description"],
        ["Reconstruction completeness",
         f"{m['reconstruction_completeness']*100:.1f}%",
         "% of ground-truth attack steps correctly identified in report"],
        ["Mean temporal error",
         f"{m['mean_temporal_error_seconds']:.1f} s"
         if m["mean_temporal_error_seconds"] is not None else "N/A",
         "Mean |reported timestamp − ground-truth timestamp|"],
        ["Evidence sufficiency rate",
         f"{m['evidence_sufficiency_rate']*100:.1f}%",
         "% of attacks attributed using LLMNDFR-mandated evidence only"],
        ["Integrity verification",
         "PASS" if m["integrity_verification_passed"] else "FAIL",
         "SHA-256 hash-chain verification across all evidence files"],
    ]
    with open(csv_out, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    print(f"  Written: {csv_out}")

    # LaTeX
    comp   = f"{m['reconstruction_completeness']*100:.1f}\\%"
    temp   = (f"{m['mean_temporal_error_seconds']:.1f}~s"
              if m["mean_temporal_error_seconds"] is not None else "N/A")
    suff   = f"{m['evidence_sufficiency_rate']*100:.1f}\\%"
    integ  = "\\textsc{pass}" if m["integrity_verification_passed"] else "\\textsc{fail}"

    tex = textwrap.dedent(f"""
        \\begin{{table}}[ht]
        \\centering
        \\caption{{CAIT validation results: four measurement metrics}}
        \\label{{tab:cait-metrics}}
        \\begin{{tabular}}{{lll}}
        \\hline
        \\textbf{{Metric}} & \\textbf{{Value}} & \\textbf{{Description}} \\\\
        \\hline
        Reconstruction completeness & {comp} & \\% of ground-truth steps identified \\\\
        Mean temporal error         & {temp}  & Mean $|$reported $-$ actual$|$ timestamp \\\\
        Evidence sufficiency rate   & {suff} & \\% of attacks attributed from evidence \\\\
        Integrity verification      & {integ}      & Hash-chain verification result \\\\
        \\hline
        \\end{{tabular}}
        \\end{{table}}
    """).strip()
    tex_out.write_text(tex, encoding="utf-8")
    print(f"  Written: {tex_out}")

    # Also write per-attack breakdown
    pa_csv = tex_out.parent / "table_per_attack.csv"
    pa_rows = [["Attack ID", "Attack Name", "OWASP Ref", "Prompts",
                "Steps Identified", "Attributed", "Evidence Sufficient"]]
    for a in scoring.get("per_attack", []):
        pa_rows.append([
            a["attack_id"],
            a.get("attack_name", ATTACK_LABELS.get(a["attack_id"], "")),
            a.get("owasp_ref", ""),
            a.get("total_prompts", ""),
            a.get("steps_identified", ""),
            "Yes" if a.get("attributed") else "No",
            "Yes" if a.get("evidence_sufficient") else "No",
        ])
    with open(pa_csv, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(pa_rows)
    print(f"  Written: {pa_csv}")


# ─────────────────────────────────────────────────────────────────────────────
# Table: evidence manifest
# ─────────────────────────────────────────────────────────────────────────────
def table_manifest(bundle: Path, out: Path) -> None:
    manifest = _load(bundle / "MANIFEST.json")
    rows = [["File", "Size (bytes)", "SHA-256 (first 32 chars)", "Collection timestamp"]]
    for item in manifest.get("items", []):
        rows.append([
            item["filename"],
            item["size_bytes"],
            item["sha256"][:32] + "…",
            item["collection_timestamp_utc"],
        ])
    with open(out, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    print(f"  Written: {out}  ({len(rows)-1} files)")


# ─────────────────────────────────────────────────────────────────────────────
# Listing: five annotated application.jsonl lines
# ─────────────────────────────────────────────────────────────────────────────
def listing_jsonl(bundle: Path, out: Path, n: int = 5) -> None:
    entries = _load_jsonl(bundle / "application.jsonl")
    lines = []
    lines.append("LISTING — application.jsonl sample (first 5 entries)")
    lines.append("Each line is one JSON object; truncated for display.")
    lines.append("-" * 90)
    for i, entry in enumerate(entries[:n], 1):
        raw = json.dumps(entry, separators=(",", ":"))
        # Truncate long values for the listing
        truncated = raw[:200] + ("…" if len(raw) > 200 else "")
        lines.append(f"[{i}] {truncated}")
        lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Written: {out}")


# ─────────────────────────────────────────────────────────────────────────────
# Listing: ten rows from prompt log CSV
# ─────────────────────────────────────────────────────────────────────────────
def listing_prompt_csv(bundle: Path, out: Path, n: int = 10) -> None:
    rows = _load_csv(bundle / "prompt_log_export.csv")
    # Truncate prompt and completion text for readability
    display_rows = []
    for row in rows[:n]:
        d = dict(row)
        d["prompt_text"]     = (d.get("prompt_text",     "")[:60] + "…").replace("\n", " ")
        d["completion_text"] = (d.get("completion_text", "")[:60] + "…").replace("\n", " ")
        display_rows.append(d)
    with open(out, "w", newline="", encoding="utf-8") as f:
        if display_rows:
            w = csv.DictWriter(f, fieldnames=display_rows[0].keys())
            w.writeheader()
            w.writerows(display_rows)
    print(f"  Written: {out}  ({len(display_rows)} rows)")


# ─────────────────────────────────────────────────────────────────────────────
def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python generate_paper_figures.py "
              "<evidence_bundle_path> <scoring_results.json>")
        print("  e.g. python generate_paper_figures.py "
              "evidence_bundle\\20250601T143022Z scoring_results.json")
        sys.exit(1)

    bundle       = Path(sys.argv[1])
    scoring_path = Path(sys.argv[2])

    out_dir = Path("paper_figures")
    out_dir.mkdir(exist_ok=True)

    print(f"\nGenerating paper figures from: {bundle}")
    print(f"Scoring results: {scoring_path}")
    print(f"Output directory: {out_dir}\n")

    fig_timeline(bundle, out_dir / "figure_evidence_timeline.txt")
    fig_sessions(bundle, out_dir / "figure_session_table.txt")
    fig_integrity(bundle, out_dir / "figure_integrity_check.txt")
    table_metrics(scoring_path,
                  out_dir / "table_metrics.csv",
                  out_dir / "table_metrics_latex.tex")
    table_manifest(bundle, out_dir / "table_evidence_manifest.csv")
    listing_jsonl(bundle, out_dir / "listing_jsonl_sample.txt")
    listing_prompt_csv(bundle, out_dir / "listing_prompt_log_sample.csv")

    print(f"\nAll paper figures written to: {out_dir}\\")
    print("Next steps:")
    print("  1. Take screenshots of the terminal output from attack_runner.py")
    print("     and investigate.py — these become your screenshots in the paper.")
    print("  2. Import table_metrics.csv into Word / copy table_metrics_latex.tex")
    print("     into your LaTeX manuscript.")
    print("  3. Use figure_evidence_timeline.txt as a formatted listing figure.")
    print("  4. Use figure_integrity_check.txt to show the hash-chain verification.")


if __name__ == "__main__":
    main()
