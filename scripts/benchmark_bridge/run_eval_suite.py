"""Aggregate OpenAgents Baseline metrics across all completed benchmark run directories."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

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
    hc = metrics.get("handoff_completeness", {})
    cr = metrics.get("conflict_resolution", {})
    rw = metrics.get("collaboration_rework", {})
    rework_val = rw.get("collaboration_rework_rate", "PENDING_JUDGE")
    return {
        "run": run_name,
        "task": meta.get("task_name", run_name),
        "rework_rate": rework_val,
        "avg_conflict_rounds": cr.get("average_resolution_rounds", "N/A"),
        "resolved_conflicts": f"{cr.get('resolved_count', 0)}/{cr.get('total_conflicts', 0)}",
        "handoff_rate": hc.get("handoff_completeness_rate", 0.0),
        "handoff_strict": hc.get("strict_binary_rate", 0.0),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export and aggregate 3-metric reports across benchmark runs.")
    parser.add_argument("--runs-root", required=True, help="Directory containing per-task run folders")
    parser.add_argument("--export-fresh", action="store_true", help="Re-export collab_log.jsonl & re-score each run first")
    parser.add_argument("--merge-judge", action="store_true", help="Merge judge_output.json into metrics_final.json when present")
    parser.add_argument("--summary-out", default="", help="Output Markdown summary path")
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
        merged_final = False
        if args.merge_judge and judge_json.is_file():
            res = subprocess.run(
                [
                    sys.executable,
                    str(score_py),
                    "--task-dir",
                    meta["task_dir"],
                    "--log",
                    str(rd / "collab_log.jsonl"),
                    "--judge-output",
                    str(judge_json),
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
        rows.append(extract_summary_row(rd.name, meta, metrics))

    lines = [
        "# OpenAgents Baseline 五题评测汇总报告",
        "",
        "| Run 目录 | 任务 | 协作返工率 | 冲突平均轮次 | 已解决冲突 | 交接完整率 | 严格二值通过率 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        rework_str = f"{r['rework_rate']:.2%}" if isinstance(r["rework_rate"], (int, float)) else str(r["rework_rate"])
        rounds_str = f"{r['avg_conflict_rounds']:.2f}" if isinstance(r["avg_conflict_rounds"], (int, float)) else str(r["avg_conflict_rounds"])
        lines.append(
            f"| `{r['run']}` | `{r['task']}` | {rework_str} | {rounds_str} | {r['resolved_conflicts']} | {r['handoff_rate']:.2%} | {r['handoff_strict']:.2%} |"
        )

    md = "\n".join(lines) + "\n"
    print(md)
    if args.summary_out:
        out = Path(args.summary_out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"[OK] Saved summary -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
