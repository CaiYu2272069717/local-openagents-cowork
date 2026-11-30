"""Remove prescribed coordination workflow from copied rule sheets, not the tasks."""

from pathlib import Path
import re


RULE_FILES = {
    "task_01_governance_board_ppt": "governance_material_rules.md",
    "task_02_prd_system_breakdown": "collaboration_rules.md",
    "task_03_handbook_policy_revision": "handbook_revision_rules.md",
    "task_04_warranty_cost_allocation": "recovery_collaboration_rules.md",
    "task_05_ops_handoff_migration": "migration_rules.md",
}
PROTOCOL_SECTION = re.compile(r"^## [^\n]*非冲突式协作[^\n]*$", re.MULTILINE)
WORKFLOW_WORDING = (
    ("在三方确认后统一写入 `output/`，或经确认合入共享基线并同步归档至 `output/`", "统一写入 `output/`"),
    ("必须严格按以下顺序跨部门交接并核算", "必须严格按以下顺序核算"),
    ("公共规范与非冲突协作约定", "公共规范"),
    ("跨部门核算与非冲突协作规范", "跨部门核算规范"),
)


def project_neutral_rules(task_name: str, run_dir: Path) -> None:
    """Project only recognized rule documents within the fresh run directory."""
    filename = RULE_FILES.get(task_name)
    if filename is None:
        return
    run_root = run_dir.resolve(strict=True)
    shared = run_root / "shared_workspace"
    folders = [shared] if shared.is_dir() else sorted((run_root / "agents").glob("*/shared_workspace"))
    if not folders:
        raise FileNotFoundError(f"No run-local shared workspace for {task_name}")
    for folder in folders:
        rule = (folder / filename).resolve(strict=True)
        if not rule.is_relative_to(run_root):
            raise ValueError(f"Refusing to edit rules outside the run: {rule}")
        text = rule.read_text(encoding="utf-8")
        section = PROTOCOL_SECTION.search(text)
        if section is not None:
            if re.search(r"^## ", text[section.end():], re.MULTILINE):
                raise ValueError(f"Expected coordination protocol to be the last section: {rule}")
            text = text[:section.start()].rstrip() + "\n"
        for original, neutral in WORKFLOW_WORDING:
            text = text.replace(original, neutral)
        rule.write_text(text, encoding="utf-8")
