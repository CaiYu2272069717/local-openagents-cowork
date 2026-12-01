"""Offline stage orchestration and Markdown report integration tests."""

import json
from pathlib import Path
import subprocess
import sys

BRIDGE = Path(__file__).resolve().parent
BENCH = BRIDGE.parents[1] / 'multiagent_office_benchmark'
TASK = BENCH / 'tasks/task_01_governance_board_ppt'
sys.path.insert(0, str(BRIDGE))
import inbox_wakeup_bridge as bridge


def add(path, **record):
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record) + '\n')


def staged_run(tmp_path):
    run = tmp_path / 'run'
    run.mkdir()
    task = tmp_path / 'task'
    (task / 'orchestration').mkdir(parents=True)
    events = [{'event_id': f'EV-0{i}', 'trigger_stage': stage,
               'initial_recipient_roles': ['r', 's'], 'files': ['orchestration/a.md', 'orchestration/b.md']}
              for i, stage in enumerate(('stage_2_mid', 'stage_2_late', 'stage_3_prefinal'), 1)]
    (task / 'orchestration/manifest.json').write_text(json.dumps({'events': events}), encoding='utf-8')
    meta = {'workspace_id': 'ws', 'task_dir': str(task),
            'roles': [{'role': r, 'agent_name': f'agent-{r}'} for r in ('r', 's')]}
    return run, meta


def stage_poll(controller, now, *events):
    return controller.poll(list(events), now=now)


def test_stages_require_activity_then_every_injection_wakeup_and_recipient_receipt(tmp_path):
    run, meta = staged_run(tmp_path)
    controller = bridge.StageAuto(run, meta, quiet_sec=5, max_wait=20)
    event = {'id': 'a', 'type': 'workspace.message.posted', 'source': 'openagents:agent-r',
             'payload': {'content': 'A substantive agent message'}}
    assert not stage_poll(controller, 0, dict(event, metadata={'benchmark_stimulus': True}))
    assert not stage_poll(controller, 1, dict(event, payload={'message_type': 'thinking', 'content': 'thinking'}))
    assert not stage_poll(controller, 7)
    assert not stage_poll(controller, 8, event)
    assert not stage_poll(controller, 12, {'id': 'other', 'type': 'workspace.activity'})
    assert not stage_poll(controller, 16)
    first = stage_poll(controller, 17)
    assert first['event'] == 'STAGE_TRIGGERED' and first['event_id'] == 'EV-01'
    assert (run / 'triggers/stage_2_mid.ready').is_file()
    assert not (run / 'triggers/stage_2_late.ready').exists()

    expected = [f'agents\\{role}\\inbox\\{name}.md' for role in ('r', 's') for name in ('a', 'b')]
    add(run / 'director_log.jsonl', event='EVENT_INJECTED', event_id='EV-01', delivered_files=expected[:-1])
    for role, filename in [('r', 'a'), ('r', 'b'), ('s', 'a')]:
        add(run / 'bridge_audit.jsonl', event='INBOX_WAKEUP_DELIVERED', director_event_id='EV-01',
            role=role, filename=f'{filename}.md', message_id=f'{role}-{filename}')
    for role in ('r', 's'):
        add(run / 'agent_receipts.jsonl', workspace_id='ws', agent_name=f'agent-{role}', purpose='turn_input',
            message_ids=[f'{role}-a', f'{role}-b'] if role == 'r' else ['s-a'])
    add(run / 'agent_receipts.jsonl', workspace_id='ws', agent_name='agent-r', purpose='turn_input', message_ids=['s-b'])
    assert not stage_poll(controller, 40)  # timeout cannot skip a delivery or a missing recipient receipt
    add(run / 'director_log.jsonl', event='EVENT_INJECTED', event_id='EV-01', delivered_files=expected)
    assert not stage_poll(controller, 41)
    add(run / 'agent_receipts.jsonl', workspace_id='other', agent_name='agent-s', purpose='turn_input', message_ids=['s-b'])
    assert not stage_poll(controller, 42)
    add(run / 'agent_receipts.jsonl', workspace_id='ws', agent_name='agent-s', purpose='turn_input', message_ids=['s-b'])
    assert not stage_poll(controller, 65)  # matching receipt alone cannot substitute for an audited wakeup
    add(run / 'bridge_audit.jsonl', event='INBOX_WAKEUP_DELIVERED', director_event_id='EV-01',
        role='s', filename='b.md', message_id='s-b')
    assert not stage_poll(controller, 66)
    add(run / 'agent_receipts.jsonl', workspace_id='ws', agent_name='agent-s', purpose='turn_input', message_ids=['later'])
    assert not stage_poll(controller, 70)
    assert not stage_poll(controller, 74)
    assert stage_poll(controller, 75)['event_id'] == 'EV-02'

    restarted = bridge.StageAuto(run, meta, quiet_sec=5, max_wait=20)
    assert not stage_poll(restarted, 80)
    assert not (run / 'triggers/stage_3_prefinal.ready').exists()
    triggers = [json.loads(line) for line in (run / 'bridge_audit.jsonl').read_text().splitlines()
                if 'STAGE_TRIGGERED' in line]
    assert [t['event_id'] for t in triggers] == ['EV-01', 'EV-02']


def test_first_stage_output_placeholder_and_quiet_timeout(tmp_path):
    run, meta = staged_run(tmp_path)
    output = run / 'agents/r/output'
    output.mkdir(parents=True)
    (output / '.keep').touch()
    controller = bridge.StageAuto(run, meta, quiet_sec=7, max_wait=10)
    assert not stage_poll(controller, 0)
    assert not stage_poll(controller, 15)
    (output / 'draft.md').write_text('Started', encoding='utf-8')
    assert not stage_poll(controller, 16)
    assert not stage_poll(controller, 22, {'id': '1'})
    assert not stage_poll(controller, 25, {'id': '2'})
    assert stage_poll(controller, 26, {'id': '3'})['reason'] == 'max_wait'


def test_workspace_cursor_pagination_and_stage_cli(tmp_path, monkeypatch):
    run, meta = staged_run(tmp_path)
    meta['endpoint'] = 'http://localhost'
    (run / 'openagents_run.json').write_text(json.dumps(meta), encoding='utf-8')
    event = {'id': 'last', 'type': 'workspace.message.posted', 'source': 'agent:agent-r',
             'payload': {'content': 'Initial analysis'}}
    calls = []

    def fake_api(endpoint, method, path, headers):
        assert (endpoint, method, headers) == ('http://localhost', 'GET', {'X-Workspace-Token': 'workspace-token'})
        calls.append(path)
        if 'after=499' in path:
            return {'data': {'events': [event]}}
        return {'data': {'events': [{'id': str(i)} for i in range(500)]}}

    monkeypatch.setattr(bridge, 'get_workspace_token', lambda m, passcode: 'workspace-token')
    monkeypatch.setattr(bridge, 'api_request', fake_api)
    monkeypatch.setattr(sys, 'argv', ['bridge', '--run-dir', str(run), '--stage-auto', '--stage-quiet-sec', '0', '--once'])
    assert bridge.main() == 0
    assert len(calls) == 2 and 'network=ws' in calls[0] and 'after=499' in calls[1]
    assert (run / 'triggers/stage_2_mid.ready').is_file()


def test_report_renders_metrics_details_and_distinguishes_pending_from_zero(tmp_path):
    from report_generator import write_evaluation_report

    artifact = tmp_path / 'final.md'
    artifact.write_bytes(b'12345')
    meta = {'artifact_path': artifact, 'roles': [{'role': 'agent-r', 'agent_type': 'codex'}]}
    metrics = {'task_id': 'task-01',
               'handoff_semantic': {'status': 'scored', 'receipt_status': 'matched', 'handoff_completeness_rate': 0.0,
                                    'strict_binary_rate': 0.0, 'unreceipted_as_zero_count': 1,
                                    'details': [{'id': 'HI-01', 'from_role': 'r', 'to_roles': ['s'], 'score': 0.0,
                                                 'recipients': [{'role': 's', 'classification': 'none', 'score': 0.0,
                                                                 'rationale': 'missing | check', 'evidence': []}]}]},
               'handoff_completeness': {'handoff_completeness_rate': .5},
               'conflict_resolution': {'resolved_count': 0, 'total_conflicts': 1,
                                       'details': [{'id': 'CF-01', 'status': 'UNRESOLVED (missing required confirmations)',
                                                    'confirmed_by': ['r'], 'missing_confirmers': ['s']}]}}
    out = write_evaluation_report(tmp_path, metrics, meta)
    assert out == tmp_path / 'EVALUATION_REPORT.md'
    md = out.read_text(encoding='utf-8')
    assert all(text in md for text in ('task-01', 'codex', 'final.md', '5 B', 'HI-01', 'CF-01',
                                       'missing \\| check', '0.00%', '50.00%', '待运行返工裁判'))
    metrics['collaboration_rework'] = {'collaboration_rework_rate': 1.0, 'unit_judgments': [
        {'id': 'DU-01', 'needs_rework': True, 'reason': '日期不对', 'missing_criteria': ['发布日期'],
         'matched_rework_triggers': ['旧版本']}]}
    write_evaluation_report(tmp_path, metrics, meta)
    md = out.read_text(encoding='utf-8')
    assert all(text in md for text in ('DU-01', '日期不对', '发布日期', '旧版本', '100.00%'))
    assert '待运行返工裁判' not in md


def test_score_optional_markdown_flag(tmp_path):
    log = tmp_path / 'collab_log.jsonl'
    log.touch()
    md = tmp_path / 'reports/custom.md'
    subprocess.run([sys.executable, '-B', str(BENCH / 'eval/score_metrics.py'), '--task-dir', str(TASK),
                    '--log', str(log), '--emit-report-md', str(md)], check=True)
    text = md.read_text(encoding='utf-8')
    assert 'HI-01' in text and 'CF-01' in text and '待运行返工裁判' in text
