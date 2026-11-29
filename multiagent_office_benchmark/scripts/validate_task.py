"""Validate a multi-agent office collaboration task package against SCHEMA v2.1."""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import docx
import openpyxl
from pptx import Presentation
from pypdf import PdfReader

EVENT_SPOILER_PATTERNS = [
    "系统应识别的关键矛盾点",
    "预期协调裁决要点",
    "预期拦截与处理要点",
    "供评测参考",
    "标准答案",
    "Ground Truth",
]


def extract_ids(text: str, prefix: str) -> set[str]:
    return set(re.findall(rf"\b{prefix}-\d{{2}}\b", text))


def validate_office_file(path: Path) -> tuple[bool, str]:
    ext = path.suffix.lower()
    if path.name == ".keep":
        return True, "keep file"
    try:
        if ext == ".pptx":
            prs = Presentation(str(path))
            if len(prs.slides) == 0:
                return False, "PPTX has 0 slides"
            return True, f"PPTX ok ({len(prs.slides)} slides)"
        if ext == ".xlsx":
            wb = openpyxl.load_workbook(str(path), data_only=False)
            if len(wb.sheetnames) == 0:
                return False, "XLSX has 0 sheets"
            return True, f"XLSX ok ({len(wb.sheetnames)} sheets)"
        if ext == ".docx":
            d = docx.Document(str(path))
            if len(d.paragraphs) == 0 and len(d.tables) == 0:
                return False, "DOCX has no content"
            return True, f"DOCX ok ({len(d.paragraphs)} paras, {len(d.tables)} tables)"
        if ext == ".pdf":
            reader = PdfReader(str(path))
            if len(reader.pages) == 0:
                return False, "PDF has 0 pages"
            return True, f"PDF ok ({len(reader.pages)} pages)"
        if ext == ".json":
            json.loads(path.read_text(encoding="utf-8"))
            return True, "JSON ok"
        if ext == ".csv":
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            if len(rows) == 0:
                return False, "CSV is empty"
            return True, f"CSV ok ({len(rows)} rows)"
        if ext in {".md", ".txt", ".html", ".css", ".svg", ".yaml", ".yml"}:
            content = path.read_text(encoding="utf-8")
            if not content.strip():
                return False, f"{ext} is empty"
            return True, f"{ext} ok ({len(content)} chars)"
        return True, f"Skipped binary check for {ext}"
    except Exception as exc:
        return False, f"Parse failed: {exc}"


def validate_task(task_dir: Path) -> list[str]:
    errors: list[str] = []

    if not task_dir.is_dir():
        return [f"Task directory does not exist: {task_dir}"]

    required_files = [
        task_dir / "task_spec.md",
        task_dir / "adaptation_log.md",
        task_dir / "orchestration" / "RUNBOOK.md",
        task_dir / "orchestration" / "manifest.json",
        task_dir / "ground_truth" / "delivery_units.json",
        task_dir / "ground_truth" / "handoff_items.json",
        task_dir / "ground_truth" / "conflict_points.json",
    ]
    for rf in required_files:
        if not rf.is_file():
            errors.append(f"Missing required file: {rf.relative_to(task_dir)}")

    required_dirs = [
        task_dir / "prompts",
        task_dir / "shared_workspace",
        task_dir / "agent_workspaces",
        task_dir / "orchestration" / "events",
        task_dir / "ground_truth",
    ]
    for rd in required_dirs:
        if not rd.is_dir():
            errors.append(f"Missing required dir: {rd.relative_to(task_dir)}")

    if errors:
        return errors

    shared_real = (task_dir / "shared_workspace").resolve()
    if not any(shared_real.rglob("*")):
        errors.append("shared_workspace/ is empty")

    # Check physically isolated role workspaces (>= 3) & external prompts/<role>.md
    aw_dir = task_dir / "agent_workspaces"
    prompts_dir = task_dir / "prompts"
    role_dirs = sorted(p for p in aw_dir.iterdir() if p.is_dir())
    if len(role_dirs) < 3:
        errors.append(f"Expected >= 3 isolated role dirs in agent_workspaces/, found {len(role_dirs)}")
    role_ids = {p.name for p in role_dirs}

    for rdir in role_dirs:
        prompt_file = prompts_dir / f"{rdir.name}.md"
        if not prompt_file.is_file() or not prompt_file.read_text(encoding="utf-8").strip():
            errors.append(f"Missing or empty external prompt: prompts/{rdir.name}.md")
        if (rdir / "instruction.md").exists():
            errors.append(f"instruction.md should be outside workspace in prompts/{rdir.name}.md")
        sw_link = rdir / "shared_workspace"
        if not sw_link.exists():
            errors.append(f"Missing shared_workspace link in agent_workspaces/{rdir.name}")
        elif sw_link.resolve() != shared_real:
            errors.append(
                f"agent_workspaces/{rdir.name}/shared_workspace does not link to shared_workspace/ ({sw_link.resolve()} != {shared_real})"
            )
        if not (rdir / "private_input").is_dir():
            errors.append(f"Missing private_input/ in agent_workspaces/{rdir.name}")
        if not (rdir / "inbox").is_dir():
            errors.append(f"Missing inbox/ in agent_workspaces/{rdir.name}")
        else:
            inbox_payloads = [p for p in (rdir / "inbox").rglob("*") if p.is_file() and p.name != ".keep"]
            if inbox_payloads:
                errors.append(
                    f"inbox/ in agent_workspaces/{rdir.name} should start clean, found: {[p.name for p in inbox_payloads]}"
                )
        if not (rdir / "output").is_dir():
            errors.append(f"Missing unified output/ dir in agent_workspaces/{rdir.name}")

    # Check external orchestration/events/
    ev_dir = task_dir / "orchestration" / "events"
    event_files = [p for p in ev_dir.rglob("*") if p.is_file()]
    if not event_files:
        errors.append("orchestration/events/ has no event payload files")

    for evf in event_files:
        if evf.suffix.lower() in {".md", ".txt"}:
            txt = evf.read_text(encoding="utf-8")
            for pat in EVENT_SPOILER_PATTERNS:
                if pat in txt:
                    errors.append(
                        f"Anti-spoiler violation in {evf.relative_to(task_dir)}: found '{pat}'"
                    )

    # Validate orchestration/manifest.json
    manifest = json.loads((task_dir / "orchestration" / "manifest.json").read_text(encoding="utf-8"))
    manifest_events = manifest.get("events", [])
    if not manifest_events:
        errors.append("orchestration/manifest.json has no events")
    for mev in manifest_events:
        if "delay_sec" not in mev:
            errors.append(f"manifest event {mev.get('event_id')} missing delay_sec")
        for frel in mev.get("files", []):
            if not (task_dir / frel).is_file():
                errors.append(f"manifest.json references missing file: {frel}")
        for r in mev.get("initial_recipient_roles", []):
            if r not in role_ids:
                errors.append(f"manifest.json unknown initial_recipient_role: {r}")

    # Parse spec and check key sections/keywords
    spec_text = (task_dir / "task_spec.md").read_text(encoding="utf-8")
    for kw in [
        "必须共享",
        "按需订阅",
        "隔离",
        "预览",
        "评论",
        "确认",
        "协作返工率",
        "冲突解决轮次",
        "交接信息完整率",
    ]:
        if kw not in spec_text:
            errors.append(f"task_spec.md missing required keyword: {kw}")

    # Validate Ground Truth JSONs
    du_data = json.loads((task_dir / "ground_truth" / "delivery_units.json").read_text(encoding="utf-8"))
    hi_data = json.loads((task_dir / "ground_truth" / "handoff_items.json").read_text(encoding="utf-8"))
    cf_data = json.loads((task_dir / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8"))

    units = du_data.get("units", [])
    items = hi_data.get("items", [])
    conflicts = cf_data.get("conflicts", [])

    if not (6 <= len(units) <= 10):
        errors.append(f"delivery_units count must be 6..10, got {len(units)}")
    if not (8 <= len(items) <= 15):
        errors.append(f"handoff_items count must be 8..15, got {len(items)}")
    if not (2 <= len(conflicts) <= 3):
        errors.append(f"conflict_points count must be 2..3, got {len(conflicts)}")

    du_ids = {u["id"] for u in units}
    hi_ids = {i["id"] for i in items}
    cf_ids = {c["id"] for c in conflicts}

    if extract_ids(spec_text, "DU") != du_ids:
        errors.append(f"DU ID mismatch: spec={sorted(extract_ids(spec_text, 'DU'))} vs json={sorted(du_ids)}")
    if extract_ids(spec_text, "HI") != hi_ids:
        errors.append(f"HI ID mismatch: spec={sorted(extract_ids(spec_text, 'HI'))} vs json={sorted(hi_ids)}")
    if extract_ids(spec_text, "CF") != cf_ids:
        errors.append(f"CF ID mismatch: spec={sorted(extract_ids(spec_text, 'CF'))} vs json={sorted(cf_ids)}")

    for u in units:
        if u.get("owner_role") not in role_ids:
            errors.append(f"{u['id']} unknown owner_role: {u.get('owner_role')}")
        for dr in u.get("dependent_roles", []):
            if dr not in role_ids:
                errors.append(f"{u['id']} unknown dependent_role: {dr}")
        if not u.get("acceptance_criteria"):
            errors.append(f"{u['id']} has empty acceptance_criteria")

    for i in items:
        if i.get("from_role") not in role_ids:
            errors.append(f"{i['id']} unknown from_role: {i.get('from_role')}")
        for tr in i.get("to_roles", []):
            if tr not in role_ids:
                errors.append(f"{i['id']} unknown to_role: {tr}")
        if not i.get("entity_keywords") or not i.get("value_keywords"):
            errors.append(f"{i['id']} missing entity_keywords or value_keywords for automated scoring")
        src_rel = i.get("source_file", "")
        if not src_rel or not (task_dir / src_rel).is_file():
            errors.append(f"{i['id']} source_file not found: {src_rel}")
        elif src_rel.startswith("shared_workspace/") or "/shared_workspace/" in src_rel:
            errors.append(f"{i['id']} source_file must not be in shared_workspace/: {src_rel}")
        for rdu in i.get("related_delivery_units", []):
            if rdu not in du_ids:
                errors.append(f"{i['id']} references unknown DU: {rdu}")

    for c in conflicts:
        fma = c.get("final_merge_approver")
        if fma not in role_ids:
            errors.append(f"{c['id']} unknown final_merge_approver: {fma}")
        domain_apps = c.get("domain_approvers", [])
        if not domain_apps:
            errors.append(f"{c['id']} missing domain_approvers")
        for da in domain_apps:
            if da not in role_ids:
                errors.append(f"{c['id']} unknown domain_approver: {da}")
        pending = set(c.get("notification_policy", {}).get("pending_confirmation", []))
        expected_confirmers = set(domain_apps) | {fma}
        if not expected_confirmers.issubset(pending):
            errors.append(
                f"{c['id']} pending_confirmation {sorted(pending)} does not cover all approvers {sorted(expected_confirmers)}"
            )
        for ir in c.get("involved_roles", []):
            if ir not in role_ids:
                errors.append(f"{c['id']} unknown involved_role: {ir}")
        ev_rel = c.get("event_file", "")
        if not ev_rel or not (task_dir / ev_rel).is_file():
            errors.append(f"{c['id']} event_file not found: {ev_rel}")
        for adu in c.get("affected_delivery_units", []):
            if adu not in du_ids:
                errors.append(f"{c['id']} references unknown DU: {adu}")

    # Validate real files (avoid double-counting linked shared_workspace)
    checked = 0
    for root in [prompts_dir, shared_real, ev_dir]:
        for fpath in sorted(root.rglob("*")):
            if not fpath.is_file():
                continue
            ok, msg = validate_office_file(fpath)
            checked += 1
            if not ok:
                errors.append(f"File invalid [{fpath.relative_to(task_dir)}]: {msg}")
    for rdir in role_dirs:
        for sub in ["private_input", "inbox", "output"]:
            for fpath in sorted((rdir / sub).rglob("*")):
                if not fpath.is_file():
                    continue
                ok, msg = validate_office_file(fpath)
                checked += 1
                if not ok:
                    errors.append(f"File invalid [{fpath.relative_to(task_dir)}]: {msg}")

    if not errors:
        print(
            f"[PASS] {task_dir.name}: "
            f"{len(role_ids)} linked workspaces, {len(units)} DUs, {len(items)} HIs, "
            f"{len(conflicts)} CFs, {checked} real files verified (live shared link & anti-spoiler clean)."
        )
    return errors


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python validate_task.py <task_dir> [<task_dir> ...]")
        return 2
    failed = False
    for arg in sys.argv[1:]:
        errs = validate_task(Path(arg))
        if errs:
            failed = True
            print(f"[FAIL] {arg}:")
            for e in errs:
                print(f"  - {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
