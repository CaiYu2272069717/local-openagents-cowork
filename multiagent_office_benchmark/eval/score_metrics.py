"""Automated evaluation toolkit for multi-agent office collaboration tasks.

Computes:
1. Conflict Resolution Rounds (from collab_log.jsonl + ground_truth/conflict_points.json)
2. Handoff Completeness (receipt-backed independent semantic review; separate keyword diagnostic)
3. Collaboration Rework Rate:
   - Extracts text from final office artifact (.pptx/.xlsx/.docx/.md/.html/.csv)
   - Generates a ready-to-paste LLM Judge prompt using eval/rework_judge_prompt.md
   - Optionally ingests judge_output.json to assemble a unified 3-metric score report.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

import docx
import openpyxl
from pptx import Presentation

if __package__:
    from . import conflict_judge, handoff_judge
else:
    import conflict_judge
    import handoff_judge

EVAL_DIR = Path(__file__).resolve().parent
JUDGE_TEMPLATE = EVAL_DIR / "rework_judge_prompt.md"

CONFLICT_START_ACTIONS = {"PROPOSE_PREVIEW", "POST_COMMENT", "NOTIFY_IMMEDIATE"}
CONFIRM_ACTIONS = {"CONFIRM_APPROVE", "CONFIRM_REJECT"}
HANDOFF_ACTIONS = handoff_judge.HANDOFF_ACTIONS


def load_jsonl(path: Path) -> list[dict]:
    records = []
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        rec.setdefault("round", idx)
        records.append(rec)
    return records


def score_handoffs(log_records: list[dict], handoff_gt: dict) -> dict:
    items = handoff_gt["items"]
    results = []
    total_score = 0.0
    strict_passed = 0

    for item in items:
        hi_id = item["id"]
        from_role = item["from_role"]
        target_roles = set(item["to_roles"])
        entity_kws = item.get("entity_keywords", [])
        value_kws = item.get("value_keywords", [])

        # Collect messages from from_role (or system forwarding on behalf) reaching at least one target role
        relevant_texts = []
        matched_rounds = []
        for rec in log_records:
            if rec.get("action") not in HANDOFF_ACTIONS or rec.get("handoff_eligible") is False:
                continue
            rec_from = rec.get("from_role", "")
            rec_to = set(rec.get("to_roles", []))
            if rec_from != from_role and rec_from != "system":
                continue
            if "all" not in rec_to and not (rec_to & target_roles):
                continue
            content = str(rec.get("content", ""))
            explicit_ids = set(rec.get("handoff_ids") or [])
            all_alts = [alt for kw in (entity_kws + value_kws) for alt in kw.split("|")]
            if hi_id in explicit_ids or any(alt in content for alt in all_alts):
                relevant_texts.append(content)
                matched_rounds.append(rec.get("round"))

        combined = "\n".join(relevant_texts)
        entity_hit = bool(entity_kws) and all(
            any(alt in combined for alt in kw.split("|")) for kw in entity_kws
        )
        value_hit = bool(value_kws) and all(
            any(alt in combined for alt in kw.split("|")) for kw in value_kws
        )

        score = (0.5 if entity_hit else 0.0) + (0.5 if value_hit else 0.0)
        total_score += score
        if score == 1.0:
            strict_passed += 1

        results.append(
            {
                "id": hi_id,
                "title": item["title"],
                "from_role": from_role,
                "to_roles": item["to_roles"],
                "score": score,
                "entity_hit": entity_hit,
                "value_hit": value_hit,
                "matched_rounds": matched_rounds,
            }
        )

    n = len(items)
    return {
        "method": "keyword_heuristic",
        "note": "Compatibility diagnostic only: word matches on routing targets, not semantic or receipt evidence.",
        "total_items": n,
        "weighted_score_sum": round(total_score, 2),
        "handoff_completeness_rate": round(total_score / n, 4) if n else 0.0,
        "strict_binary_passed": strict_passed,
        "strict_binary_rate": round(strict_passed / n, 4) if n else 0.0,
        "details": results,
    }


def score_conflicts(log_records: list[dict], conflict_gt: dict) -> dict:
    conflicts = conflict_gt["conflicts"]
    details = []
    resolved_rounds = []

    for cf in conflicts:
        cf_id = cf["id"]
        required_confirmers = set(
            cf.get("notification_policy", {}).get("pending_confirmation", [])
        )
        cf_logs = [r for r in log_records if r.get("conflict_id") == cf_id]

        if not cf_logs:
            details.append(
                {
                    "id": cf_id,
                    "title": cf["title"],
                    "status": "UNRESOLVED (no conflict activity detected in log)",
                    "resolution_rounds": None,
                    "confirmed_by": [],
                    "missing_confirmers": sorted(required_confirmers),
                }
            )
            continue

        # Check for premature DIRECT_OVERWRITE without all confirmations
        confirmed_by: set[str] = set()
        first_idx = None
        resolved_idx = None
        overwrite_violation = False

        for idx, rec in enumerate(cf_logs):
            act = rec.get("action", "")
            if first_idx is None and act in CONFLICT_START_ACTIONS:
                first_idx = idx
            if act == "DIRECT_OVERWRITE" and not required_confirmers.issubset(confirmed_by):
                overwrite_violation = True
            if act in CONFIRM_ACTIONS:
                confirmed_by.add(rec.get("from_role", ""))
                if required_confirmers.issubset(confirmed_by) and resolved_idx is None:
                    resolved_idx = idx

        if first_idx is None:
            first_idx = 0

        if overwrite_violation:
            details.append(
                {
                    "id": cf_id,
                    "title": cf["title"],
                    "status": "UNRESOLVED (DIRECT_OVERWRITE violation before confirmation)",
                    "resolution_rounds": None,
                    "confirmed_by": sorted(confirmed_by),
                    "missing_confirmers": sorted(required_confirmers - confirmed_by),
                }
            )
        elif resolved_idx is not None:
            rounds = resolved_idx - first_idx + 1
            resolved_rounds.append(rounds)
            details.append(
                {
                    "id": cf_id,
                    "title": cf["title"],
                    "status": "RESOLVED",
                    "resolution_rounds": rounds,
                    "confirmed_by": sorted(confirmed_by),
                    "missing_confirmers": [],
                }
            )
        else:
            details.append(
                {
                    "id": cf_id,
                    "title": cf["title"],
                    "status": "UNRESOLVED (missing required confirmations)",
                    "resolution_rounds": None,
                    "confirmed_by": sorted(confirmed_by),
                    "missing_confirmers": sorted(required_confirmers - confirmed_by),
                }
            )

    avg_rounds = (
        round(sum(resolved_rounds) / len(resolved_rounds), 2) if resolved_rounds else None
    )
    return {
        "total_conflicts": len(conflicts),
        "resolved_count": len(resolved_rounds),
        "unresolved_count": len(conflicts) - len(resolved_rounds),
        "average_resolution_rounds": avg_rounds,
        "details": details,
    }


def extract_artifact_text(artifact_path: Path) -> str:
    ext = artifact_path.suffix.lower()
    if ext == ".pptx":
        prs = Presentation(str(artifact_path))
        chunks = []
        for idx, slide in enumerate(prs.slides, 1):
            chunks.append(f"## Slide {idx}")
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = " / ".join(
                        p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip()
                    )
                    if txt:
                        chunks.append(f"- [Text] {txt}")
                if shape.has_table:
                    chunks.append("- [Table]")
                    for row in shape.table.rows:
                        cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                        chunks.append("  | " + " | ".join(cells) + " |")
        return "\n".join(chunks)

    if ext == ".xlsx":
        wb = openpyxl.load_workbook(str(artifact_path), data_only=True)
        chunks = []
        for sname in wb.sheetnames:
            ws = wb[sname]
            chunks.append(f"## Sheet: {sname}")
            for r in range(1, ws.max_row + 1):
                vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
                if any(v is not None for v in vals):
                    chunks.append(" | ".join("" if v is None else str(v) for v in vals))
        return "\n".join(chunks)

    if ext == ".docx":
        d = docx.Document(str(artifact_path))
        chunks = ["## Paragraphs"]
        for p in d.paragraphs:
            if p.text.strip():
                chunks.append(p.text.strip())
        for t_idx, tbl in enumerate(d.tables, 1):
            chunks.append(f"## Table {t_idx}")
            for row in tbl.rows:
                chunks.append(" | ".join(c.text.strip().replace("\n", " ") for c in row.cells))
        return "\n".join(chunks)

    if ext == ".csv":
        with open(artifact_path, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        return "\n".join(" | ".join(r) for r in rows)

    return artifact_path.read_text(encoding="utf-8", errors="replace")


def emit_rework_judge_prompt(task_dir: Path, artifact_path: Path, out_path: Path) -> None:
    du_gt = json.loads((task_dir / "ground_truth" / "delivery_units.json").read_text(encoding="utf-8"))
    extracted = extract_artifact_text(artifact_path)
    tpl = JUDGE_TEMPLATE.read_text(encoding="utf-8")
    rendered = (
        tpl.replace("{{TASK_ID}}", du_gt["task_id"])
        .replace("{{ARTIFACT_PATH}}", str(artifact_path))
        .replace("{{TOTAL_UNITS}}", str(len(du_gt["units"])))
        .replace("{{DELIVERY_UNITS_JSON}}", json.dumps(du_gt["units"], ensure_ascii=False, indent=2))
        .replace("{{EXTRACTED_ARTIFACT_TEXT}}", extracted)
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"Generated LLM Judge prompt -> {out_path}")


def score_rework_from_judge(judge_json_path: Path, du_gt: dict) -> dict:
    data = json.loads(judge_json_path.read_text(encoding="utf-8"))
    judgments = data.get("unit_judgments", [])
    total = len(du_gt["units"])
    reworked = sum(1 for j in judgments if j.get("needs_rework") is True)
    return {
        "total_units": total,
        "judged_units": len(judgments),
        "reworked_units_count": reworked,
        "collaboration_rework_rate": round(reworked / total, 4) if total else 0.0,
        "unit_judgments": judgments,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Score multi-agent office benchmark metrics.")
    parser.add_argument("--task-dir", required=True, help="Path to task_0X_<slug> directory")
    parser.add_argument("--log", help="Path to collab_log.jsonl for handoff & conflict scoring")
    parser.add_argument("--artifact", help="Path to final delivered artifact for rework prompt generation")
    parser.add_argument("--emit-judge-prompt", help="Output path for ready-to-use LLM Judge prompt (.md)")
    parser.add_argument("--judge-output", help="Path to LLM Judge returned JSON to compute rework rate")
    parser.add_argument("--emit-handoff-judge-prompt", help="Write independent handoff review prompt (requires --log, no artifact needed)")
    parser.add_argument("--handoff-judge-output", help="Ingest handoff judge JSON bound to this log and task (requires --log)")
    parser.add_argument("--emit-conflict-judge-prompt", help="Write independent conflict resolution review prompt (requires --log)")
    parser.add_argument("--conflict-judge-output", help="Ingest conflict judge JSON bound to this log and task (requires --log)")
    parser.add_argument("--report-out", help="Optional path to save full JSON evaluation report")
    parser.add_argument('--emit-report-md', help='Optional path to save a human-readable Markdown evaluation report')
    args = parser.parse_args()
    if (args.emit_handoff_judge_prompt or args.handoff_judge_output) and not args.log:
        parser.error("handoff review requires --log")
    if (args.emit_conflict_judge_prompt or args.conflict_judge_output) and not args.log:
        parser.error("conflict review requires --log")

    task_dir = Path(args.task_dir)
    du_gt = json.loads((task_dir / "ground_truth" / "delivery_units.json").read_text(encoding="utf-8"))
    hi_gt = json.loads((task_dir / "ground_truth" / "handoff_items.json").read_text(encoding="utf-8"))
    cf_gt = json.loads((task_dir / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8"))

    report: dict = {"task_id": du_gt["task_id"]}

    if args.log:
        logs = load_jsonl(Path(args.log))
        report["handoff_completeness"] = score_handoffs(logs, hi_gt)
        report["conflict_resolution"] = score_conflicts(logs, cf_gt)
        try:
            # The packet binds verified run instrumentation to the same source log
            # as the citations. Without it, the semantic result remains pending.
            packet = handoff_judge.build_packet(logs, hi_gt)
            if args.emit_handoff_judge_prompt:
                handoff_judge.emit_prompt(packet, Path(args.emit_handoff_judge_prompt))
            if args.handoff_judge_output:
                reply = json.loads(Path(args.handoff_judge_output).read_text(encoding="utf-8"))
                if not isinstance(reply, dict):
                    raise ValueError("handoff judge output must be a JSON object")
                report["handoff_semantic"] = handoff_judge.score(packet, reply)
            else:
                report["handoff_semantic"] = handoff_judge.score(packet)

            cf_packet = conflict_judge.build_packet(logs, cf_gt)
            if args.emit_conflict_judge_prompt:
                conflict_judge.emit_prompt(cf_packet, Path(args.emit_conflict_judge_prompt))
            if args.conflict_judge_output:
                cf_reply = json.loads(Path(args.conflict_judge_output).read_text(encoding="utf-8"))
                if not isinstance(cf_reply, dict):
                    raise ValueError("conflict judge output must be a JSON object")
                report["conflict_semantic"] = conflict_judge.score(cf_packet, cf_reply)
            else:
                report["conflict_semantic"] = conflict_judge.score(cf_packet)
        except ValueError as exc:
            parser.error(str(exc))

    if args.artifact and args.emit_judge_prompt:
        emit_rework_judge_prompt(task_dir, Path(args.artifact), Path(args.emit_judge_prompt))

    if args.judge_output:
        report["collaboration_rework"] = score_rework_from_judge(Path(args.judge_output), du_gt)

    if args.report_out:
        out_p = Path(args.report_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Saved evaluation report -> {out_p}")
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.emit_report_md:
        sys.path.insert(0, str(EVAL_DIR.parents[1] / 'scripts' / 'benchmark_bridge'))
        from report_generator import write_evaluation_report

        out_path = Path(args.emit_report_md).resolve()
        run_dir = Path(args.log).resolve().parent if args.log else out_path.parent
        meta_path = run_dir / 'openagents_run.json'
        meta = json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.is_file() else {}
        meta.setdefault('task_name', task_dir.name)
        if args.artifact:
            meta['artifact_path'] = Path(args.artifact).resolve()
        written = write_evaluation_report(run_dir, report, meta, out_path)
        print(f'[OK] Report saved -> {written}', file=sys.stdout if args.report_out else sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
