"""Static contract checks using only the published role prompts (no answer keys)."""

import re
import unittest
from pathlib import Path


BENCHMARK = Path(__file__).resolve().parents[2] / "multiagent_office_benchmark"
SOURCES = {
    Path(p.parents[1].name, p.name): p
    for p in (BENCHMARK / "tasks").glob("*/prompts/*.md")
}
OVERLAYS = BENCHMARK / "neutral_role_briefs"


class NeutralRoleBriefTests(unittest.TestCase):
    def test_one_brief_per_original_role(self):
        self.assertEqual(len({key.parent for key in SOURCES}), 5)
        self.assertEqual(len(SOURCES), 15)
        self.assertEqual(
            {p.relative_to(OVERLAYS) for p in OVERLAYS.rglob("*") if p.is_file()},
            set(SOURCES),
        )

    def test_role_names_and_business_files(self):
        for key, source in SOURCES.items():
            with self.subTest(brief=str(key)):
                original = source.read_text(encoding="utf-8")
                brief = (OVERLAYS / key).read_text(encoding="utf-8")
                # Backticked paths name the inputs, protected directories and outputs.
                paths = re.findall(r"`((?:private_input|shared_workspace|output)/[^`\n]*)`", original)
                self.assertTrue(any(p.startswith("output/") for p in paths))
                for path in set(paths):
                    self.assertTrue(f"`{path}`" in brief, f"Missing file reference: {path}")
                for peer in SOURCES:
                    if peer.parent == key.parent:
                        self.assertTrue(f"`{peer.stem}`" in brief, f"Missing role: {peer.stem}")

    def test_private_memo_stays_in_its_role(self):
        for key, source in SOURCES.items():
            with self.subTest(brief=str(key)):
                original = source.read_text(encoding="utf-8")
                match = re.search(r"^内部保密[^\n]*\n(- [^\n]+)", original, re.MULTILINE)
                self.assertIsNotNone(match, "Original role has no private memo")
                # One source appends a mandatory peer action after the ban. Retain
                # the facts and ban verbatim, not the instruction about a proposal.
                memo = match[1].partition("，如发现他人提案")[0]
                for role in SOURCES:
                    brief = (OVERLAYS / role).read_text(encoding="utf-8")
                    # Do not print memo contents if a check fails.
                    self.assertEqual(memo in brief, role == key, f"Memo placement: {role}")

    def test_no_scripted_workflow_or_event_ids(self):
        cues = re.compile(
            r"EV-\d+|HANDOFF_SHARE|PROPOSE_PREVIEW|POST_COMMENT|NOTIFY_(?:IMMEDIATE|DIGEST)|"
            r"CONFIRM_(?:REJECT|APPROVE)|MERGE_FINAL|DIRECT_OVERWRITE|"
            r"主动(?:同步|交接)|同步给|等待并|通知关联角色|持续关注|如发现他人提案|@"
        )
        for key in SOURCES:
            with self.subTest(brief=str(key)):
                self.assertFalse(cues.search((OVERLAYS / key).read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
