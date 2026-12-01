"""Aggregate OpenAgents Baseline metrics across all completed benchmark run directories."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from report_generator import write_evaluation_report

BRIDGE_DIR = Path(__file__).resolve().parent
DEFAULT_BENCHMARK_ROOT = Path(__file__).resolve().parents[2] / "multiagent_office_benchmark"


def load_best_metrics(run_dir: Path, prefer_fresh_partial: bool = False) -> dict[str, Any] | None:
    order = ("metrics_partial.json", "metrics_final.json") if prefer_fresh_partial else ("metrics_final.json", "metrics_partial.json")
    for name in order:
        p = run_dir / name
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def extract_summary_row(run_name: str, meta: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:
    hc = metrics.get("handoff_semantic", {})
    status = hc.get("status", "legacy_keyword_only" if "handoff_completeness" in metrics else "unavailable")
    scored = hc.get("method") == "semantic_judge" and status == "scored"
    cs = metrics.get("conflict_semantic", {})
    cr = cs if (cs.get("method") == "semantic_judge" and cs.get("status") == "scored") else metrics.get("conflict_resolution", {})
    rw = metrics.get("collaboration_rework", {})
    rework_val = rw.get("collaboration_rework_rate", "PENDING_JUDGE")
    return {
        "run": run_name,
        "task": meta.get("task_name", run_name),
        "rework_rate": rework_val,
        "avg_conflict_rounds": cr.get("average_resolution_rounds", "N/A"),
        "resolved_conflicts": f"{cr.get('resolved_count', 0)}/{cr.get('total_conflicts', 0)}",
        "handoff_rate": hc.get("handoff_completeness_rate") if scored else None,
        "handoff_strict": hc.get("strict_binary_rate") if scored else None,
        "handoff_status": status,
        "handoff_coverage": f"{hc.get('scored_items', 0)}/{hc.get('total_items', '?')}",
        "unknown_recipients": hc.get("unknown_recipients"),
        "receipt_status": hc.get("receipt_status"),
        "unreceipted_as_zero_count": hc.get("unreceipted_as_zero_count"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export and aggregate 3-metric reports across benchmark runs.")
    parser.add_argument("--runs-root", required=True, help="Directory containing per-task run folders")
    parser.add_argument("--export-fresh", action="store_true", help="Re-export collab_log.jsonl & re-score each run first")
    parser.add_argument("--merge-judge", action="store_true", help="Merge available rework and/or handoff judge outputs into metrics_final.json")
    parser.add_argument("--summary-out", default="", help="Output Markdown summary path (default: <runs-root>/summary.md)")
    parser.add_argument("--benchmark-root", default=str(DEFAULT_BENCHMARK_ROOT))
    args = parser.parse_args()

    runs_root = Path(args.runs_root).resolve()
    run_dirs = sorted(p.parent for p in runs_root.glob("*/openagents_run.json"))
    if not run_dirs:
        print(f"[WARN] No initialized OpenAgents runs found under {runs_root}", file=sys.stderr)
        return 1

    score_py = Path(args.benchmark_root).resolve() / "eval" / "score_metrics.py"
    rows = []
    for rd in run_dirs:
        meta = json.loads((rd / "openagents_run.json").read_text(encoding="utf-8"))
        if args.export_fresh:
            res = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_DIR / "export_collab_log.py"),
                    "--run-dir",
                    str(rd),
                    "--run-score",
                    "--benchmark-root",
                    args.benchmark_root,
                ],
                check=False,
            )
            if res.returncode != 0:
                print(f"[ERROR] Fresh export/score failed for {rd} (exit {res.returncode})", file=sys.stderr)
                return res.returncode

        judge_json = rd / "judge_output.json"
        handoff_json = rd / "handoff_judge_output.json"
        conflict_json = rd / "conflict_judge_output.json"
        merged_final = False
        if args.merge_judge and (judge_json.is_file() or handoff_json.is_file() or conflict_json.is_file()):
            res = subprocess.run(
                [
                    sys.executable,
                    str(score_py),
                    "--task-dir",
                    meta["task_dir"],
                    "--log",
                    str(rd / "collab_log.jsonl"),
                    *(["--judge-output", str(judge_json)] if judge_json.is_file() else []),
                    *(["--handoff-judge-output", str(handoff_json)] if handoff_json.is_file() else []),
                    *(["--conflict-judge-output", str(conflict_json)] if conflict_json.is_file() else []),
                    "--report-out",
                    str(rd / "metrics_final.json"),
                ],
                check=False,
            )
            if res.returncode != 0:
                print(f"[ERROR] Judge merge failed for {rd} (exit {res.returncode})", file=sys.stderr)
                return res.returncode
            merged_final = True

        metrics = load_best_metrics(rd, prefer_fresh_partial=(args.export_fresh and not merged_final))
        if not metrics:
            continue
        report_path = write_evaluation_report(rd, metrics, meta)
        print(f'[OK] Report saved -> {report_path}')
        rows.append(extract_summary_row(rd.name, meta, metrics))

    lines = [
        "# OpenAgents Baseline 五题评测汇总报告",
        "",
        "语义交接：已验证轮次输入采集时，缺少交接证据记零分；无法验证采集时保留未知。零分不代表收件方一定没看到或没理解。历史关键词分不作为语义分。",
        "",
        "| Run 目录 | 任务 | 协作返工率 | 冲突平均轮次 | 已解决冲突 | 语义交接完整率 | 严格通过率 | 语义状态（已评分项/总项） |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        rework_str = f"{r['rework_rate']:.2%}" if isinstance(r["rework_rate"], (int, float)) else '待运行返工裁判'
        rounds_str = f"{r['avg_conflict_rounds']:.2f}" if isinstance(r["avg_conflict_rounds"], (int, float)) else '—'
        rate = f"{r['handoff_rate']:.2%}" if r['handoff_rate'] is not None else '—'
        strict = f"{r['handoff_strict']:.2%}" if r['handoff_strict'] is not None else '—'
        evidence = ('；无匹配回执' if r['receipt_status'] == 'no_matching_turn_inputs' else '')
        if r['unknown_recipients']:
            evidence += f"；{r['unknown_recipients']} 项接收方判断未知"
        if r['unreceipted_as_zero_count']:
            evidence += f"；{r['unreceipted_as_zero_count']} 个接收方因缺少合格回执计零"
        lines.append(
            f"| `{r['run']}` | `{r['task']}` | {rework_str} | {rounds_str} | {r['resolved_conflicts']} | {rate} | {strict} | {r['handoff_status']} ({r['handoff_coverage']}){evidence} |"
        )

    md = "\n".join(lines) + "\n"
    print(md)
    out = Path(args.summary_out).resolve() if args.summary_out else runs_root / 'summary.md'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"[OK] Saved summary -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
