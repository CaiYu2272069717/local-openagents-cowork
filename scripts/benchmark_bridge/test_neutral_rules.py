from pathlib import Path
import shutil

import pytest


RULES = {
    "task_01_governance_board_ppt": "governance_material_rules.md",
    "task_02_prd_system_breakdown": "collaboration_rules.md",
    "task_03_handbook_policy_revision": "handbook_revision_rules.md",
    "task_04_warranty_cost_allocation": "recovery_collaboration_rules.md",
    "task_05_ops_handoff_migration": "migration_rules.md",
}
TASKS = Path(__file__).resolve().parents[2] / "multiagent_office_benchmark" / "tasks"


@pytest.mark.parametrize("task, filename", RULES.items())
def test_projection_only_removes_protocol_from_copied_rules(tmp_path, task, filename):
    from neutral_rules import project_neutral_rules

    original = TASKS / task / "shared_workspace" / filename
    before = original.read_bytes()
    sandbox = tmp_path / "shared_workspace"
    sandbox.mkdir()
    copy = sandbox / filename
    shutil.copyfile(original, copy)
    other = sandbox / "unrelated.md"
    other.write_text("other", encoding="utf-8")

    project_neutral_rules(task, tmp_path)
    result = copy.read_text(encoding="utf-8")
    assert "PROPOSE_PREVIEW" not in result
    assert "MERGE_FINAL" not in result
    assert "预览 → 评论/通知 → 确认 → 合入" not in result
    assert result.count("\n## ") >= 1
    assert "在三方确认后" not in result
    assert original.read_bytes() == before
    assert other.read_text(encoding="utf-8") == "other"


def test_project_rule_copies_for_isolated_copy(tmp_path):
    from neutral_rules import project_neutral_rules

    task, name = next(iter(RULES.items()))
    for role in ("a", "b"):
        dest = tmp_path / "agents" / role / "shared_workspace"
        dest.mkdir(parents=True)
        shutil.copyfile(TASKS / task / "shared_workspace" / name, dest / name)
    project_neutral_rules(task, tmp_path)
    for role in ("a", "b"):
        assert "非冲突式协作规则" not in (tmp_path / "agents" / role / "shared_workspace" / name).read_text(encoding="utf-8")
