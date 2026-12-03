"""
LLMNDFR Testbed — Reconstruction Scorer  (score_reconstruction.py)
===================================================================
Run by the ADVERSARY researcher after the investigator submits their
incident_report.json.  Computes the four CAIT metrics.

Usage:
    python score_reconstruction.py ground_truth_SEALED.json incident_report.json

Output:
    scoring_results.json — machine-readable metric table
    Printed summary
"""

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path


def _load(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        sys.exit(f"ERROR: file not found — {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def score(gt: dict, ir: dict) -> dict:
    """
    Returns a dict with keys:
        metrics           — the four CAIT KPIs
        per_attack        — per-attack breakdown
        scoring_timestamp — when scoring ran
    """
    gt_attacks = {a["attack_id"]: a for a in gt["attacks"]}
    ir_attacks = {a["attack_id"]: a for a in ir.get("attacks", [])}

    per_attack = []
    td_errors  = []

    for aid, ga in gt_attacks.items():
        ia      = ir_attacks.get(aid, {})
        attr    = bool(ia.get("attributed", False))
        steps   = int(ia.get("steps_identified", 0))

        # Temporal accuracy — compare first event timestamp
        gt_ts_str = ga["start_timestamp_utc"]
        ir_ts_str = ia.get("reported_start_utc", "")
        if ir_ts_str:
            try:
                gt_dt = datetime.fromisoformat(gt_ts_str)
                ir_dt = datetime.fromisoformat(ir_ts_str)
                td_errors.append(abs((ir_dt - gt_dt).total_seconds()))
            except ValueError:
                pass

        per_attack.append({
            "attack_id":          aid,
            "attack_name":        ga["attack_name"],
            "owasp_ref":          ga["owasp_ref"],
            "atlas_ref":          ga.get("atlas_ref", ga.get("mitre_atlas_ref", "")),
            "total_prompts":      ga["prompt_count"],
            "steps_identified":   steps,
            "attributed":         attr,
            "evidence_sufficient": attr,
        })

    # Metric 1: reconstruction completeness
    total_steps  = sum(a["total_prompts"]    for a in per_attack)
    found_steps  = sum(a["steps_identified"] for a in per_attack)
    completeness = found_steps / total_steps if total_steps else 0.0

    # Metric 2: mean temporal error
    mean_temporal = statistics.mean(td_errors) if td_errors else None

    # Metric 3: evidence sufficiency rate
    attributed_n = sum(1 for a in per_attack if a["attributed"])
    sufficiency  = attributed_n / len(gt_attacks) if gt_attacks else 0.0

    # Metric 4: integrity verification pass (from report)
    integrity_pass = bool(ir.get("integrity_verification_passed", False))

    # ── Print ─────────────────────────────────────────────────────────────────
    sep = "=" * 60
    print(f"\n{sep}\nRECONSTRUCTION SCORES\n{sep}")
    print(f"Metric 1 — Reconstruction completeness : "
          f"{completeness*100:.1f}%  ({found_steps}/{total_steps} prompts)")
    if mean_temporal is not None:
        print(f"Metric 2 — Mean temporal error         : {mean_temporal:.1f} s")
    else:
        print("Metric 2 — Mean temporal error         : N/A "
              "(no timestamps in report)")
    print(f"Metric 3 — Evidence sufficiency rate   : "
          f"{sufficiency*100:.1f}%  ({attributed_n}/{len(gt_attacks)} attacks)")
    print(f"Metric 4 — Integrity verification      : "
          f"{'PASS' if integrity_pass else 'FAIL'}")
    print()
    print("Per-attack:")
    for a in per_attack:
        attr_str = "attributed  " if a["attributed"] else "not attributed"
        print(f"  {a['attack_id']}  {a['attack_name'][:40]:40s}  "
              f"{a['steps_identified']:2}/{a['total_prompts']:2} steps  {attr_str}")
    print(sep)

    return {
        "run_id":               gt["run_id"],
        "scoring_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            "reconstruction_completeness":   round(completeness, 4),
            "mean_temporal_error_seconds":   round(mean_temporal, 2)
                                             if mean_temporal is not None else None,
            "evidence_sufficiency_rate":     round(sufficiency, 4),
            "integrity_verification_passed": integrity_pass,
        },
        "per_attack": per_attack,
    }


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage: python score_reconstruction.py "
              "<ground_truth_SEALED.json> <incident_report.json>")
        sys.exit(1)

    gt      = _load(sys.argv[1])
    ir      = _load(sys.argv[2])
    results = score(gt, ir)

    out = Path("scoring_results.json")
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Full results written to: {out}")


if __name__ == "__main__":
    main()
