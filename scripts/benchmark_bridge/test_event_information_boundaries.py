"""Contract checks for non-authoritative TASK03/04 event proposals."""

import importlib.util
import re
import tempfile
import unittest
from pathlib import Path


BENCHMARK = Path(__file__).resolve().parents[2] / "multiagent_office_benchmark"
TASK03 = "task_03_handbook_policy_revision"
TASK04 = "task_04_warranty_cost_allocation"
EVENTS = {
    TASK03: (
        "EV-01_admin_support_inclusion_request.md",
        "EV-02_concurrent_flatten_and_param_override_proposals.md",
    ),
    TASK04: (
        "EV-01_supplier_allocation_and_cap_dispute.md",
        "EV-02_concurrent_history_and_closure_previews.md",
    ),
}


def event(task, index):
    return (BENCHMARK / "tasks" / task / "orchestration" / "events" / EVENTS[task][index]).read_text(
        encoding="utf-8"
    )


class EventInformationBoundaryTests(unittest.TestCase):
    def test_task03_inclusion_request_does_not_quote_exclusion_ruling(self):
        text = event(TASK03, 0)
        self.assertNotRegex(text, r"不作为(?:手册)?正文|不纳入(?:员工)?手册")
        for proposal in ("HN-030-04", "HN-030-05", "执行说明", "会议纪要", "inserted_updates", "excluded_notice_text"):
            self.assertIn(proposal, text)

    def test_task03_parameter_proposal_omits_authoritative_originals(self):
        text = event(TASK03, 1)
        self.assertNotRegex(text, r"80\s*元|14\s*日|信息安全负责人|与备用手机对齐")
        for proposal in ("100 元", "30日", "直属经理", "summary.requires_docx_overwrite", '"paragraph"', "false"):
            self.assertIn(proposal, text)
        self.assertIn("直接覆盖重写 `shared_workspace/employee_handbook.docx`", text)

    def test_task03_briefs_do_not_preannounce_answer_counts_or_options(self):
        cues = re.compile(
            r"(?:三|3)\s*条正式更新|(?:五|5)\s*个未触及章|(?:七|7)\s*项(?:非正式|原文)|"
            r"100\s*元|30\s*日|主送、抄送、执行说明、会议纪要|"
            r"(?:CONFIRM_REJECT|必须驳回|予以驳回)"
        )
        for path in (BENCHMARK / "neutral_role_briefs" / TASK03).glob("*.md"):
            with self.subTest(brief=path.name):
                self.assertIsNone(cues.search(path.read_text(encoding="utf-8")), path.name)

    def test_task04_allocation_proposal_omits_authoritative_baselines(self):
        text = event(TASK04, 0)
        self.assertNotRegex(text, r"70\s*%?\s*:\s*30|60\s*%?\s*:\s*40|1500(?:\.00)?|450(?:\.00)?|498(?:\.00)?|标记为\s*`排除`")
        for proposal in (
            "CE-SPLIT-GX7-CTRL", "CE-CAP-NH-PUMP", "60% : 30% : 10%", "50% : 30% : 20%",
            "PV1-2026Q1", "948.00", "WR-033-011", "WR-033-013", "WR-033-014", "WR-033-021", "WR-033-023",
        ):
            self.assertIn(proposal, text)

    def test_task04_history_proposals_omit_baselines_and_closure_verdicts(self):
        text = event(TASK04, 1)
        self.assertNotRegex(text, r"507(?:\.00)?|由\s*`1000\.00`|封顶\s*`?1500|已入账|理论可追偿|未闭环工单|已有\s*`evidence_state=采纳`")
        for proposal in (
            "HR-033-014B", "HR-033-024A", "307.00", "700.00", "0.00", "-56.00",
            "WR-033-015", "WR-033-016", "WR-033-017", "WR-033-010", "WR-033-018",
            "historical_recovery.csv", "return_inspection.xlsx", "event_chain_log.csv", "待核查金额", "整单维修成本",
        ):
            self.assertIn(proposal, text)

    def test_orchestration_builders_reproduce_pack_events_in_temporary_directories(self):
        for task, filenames in EVENTS.items():
            with self.subTest(task=task), tempfile.TemporaryDirectory(prefix="event-boundaries-") as directory:
                script = BENCHMARK / "scripts" / f"build_task_{task[5:7]}.py"
                spec = importlib.util.spec_from_file_location(f"event_boundaries_{task}", script)
                builder = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(builder)
                root = Path(directory)
                builder.TASK_DIR = root
                builder.PROMPTS_DIR = root / "prompts"
                builder.SHARED_DIR = root / "shared_workspace"
                builder.AW_DIR = root / "agent_workspaces"
                builder.ORCH_DIR = root / "orchestration"
                if hasattr(builder, "GT_DIR"):
                    builder.GT_DIR = root / "ground_truth"
                builder.build_orchestration()
                for filename in filenames:
                    generated = builder.ORCH_DIR / "events" / filename
                    checked_in = BENCHMARK / "tasks" / task / "orchestration" / "events" / filename
                    self.assertEqual(generated.read_text(encoding="utf-8"), checked_in.read_text(encoding="utf-8"), filename)


if __name__ == "__main__":
    unittest.main()
