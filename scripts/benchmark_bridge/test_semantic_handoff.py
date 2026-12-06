"""Offline contract tests. Semantic classifications below are simulated judge replies,
not tests of a model's language understanding. Provenance and scores are computed for real.
"""

import io
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
import urllib.request

import pytest

BRIDGE = Path(__file__).resolve().parent
BENCH = BRIDGE.parents[1] / 'multiagent_office_benchmark'
TASK = BENCH / 'tasks/task_01_governance_board_ppt'
sys.path[:0] = [str(BRIDGE), str(BENCH / 'eval')]
import export_collab_log as exporter
import run_eval_suite as suite

GT = json.loads((TASK / 'ground_truth/handoff_items.json').read_text(encoding='utf-8'))
ITEM = next(i for i in GT['items'] if i['id'] == 'HI-04')
SENDER, (A, B) = ITEM['from_role'], ITEM['to_roles']
META = {'workspace_id': 'ws', 'roles': [{'role': r, 'agent_name': 'agent-' + r, 'email': r + '@local.test'}
                                        for r in (SENDER, A, B)]}
PARAPHRASE = 'FUT-1901 的八月中旬扩点先留给下一版：方案尚未生效，本届会议正文只保留 M-101 原决议。备选站点及预算留在 PMO 内部。'
WRONG = '严禁本次治理会采用 M-101；请将 M-112 试点二期作为正式决策。'


def event(eid, text, *, sender=SENDER, routing=None):
    return {'id': eid, 'type': 'workspace.message.posted', 'source': 'openagents:agent-' + sender,
            'target': 'channel/main', 'timestamp': 1700000000, 'payload': {'content': text},
            'metadata': routing or {}}


def receipt(role, *ids, **kw):
    return dict({'workspace_id': 'ws', 'agent_name': 'agent-' + role, 'message_ids': list(ids),
                 'purpose': 'turn_input', 'timestamp': '2026-11-30T01:00:00Z'}, **kw)


def record(events, receipts):
    return exporter.build_collab_records(events, [], META, receipt_events=receipts)


def packet(logs):
    import handoff_judge as hj
    return hj.build_packet(logs, {'task_id': GT['task_id'], 'items': [ITEM]})


def claim(role, classification='unknown', quote=None, round_no=1):
    return {'role': role, 'classification': classification, 'rationale': 'Fixture judgment for this recipient.',
            'evidence': [{'round': round_no, 'quote': quote}] if quote else []}


def judgment(p, *claims):
    return {'input_sha256': p['input_sha256'], 'item_judgments': [{'id': 'HI-04', 'recipients': list(claims)}]}


def evaluate(p, *claims):
    import handoff_judge as hj
    return hj.score(p, judgment(p, *claims))


def test_export_only_exact_turn_input_receipts_and_excludes_control_events():
    # New user DM is backed by the same benchmark role as the target agent, but isn't a business sender.
    dm = dict(event('wake', WRONG, routing={'bridge_event': 'INBOX_WAKEUP', 'conflict_id': 'CF-01'}),
              source='human:' + A + '@local.test', target='openagents:agent-' + A)
    logs = record([event('kick', WRONG, routing={'bridge_event': 'KICKOFF_PROMPT'}),
                   dm,
                   event('e', PARAPHRASE, routing={'target_agents': ['agent-' + A]}), event('e2', WRONG)],
                  [receipt(A, 'wake', 'e2'), receipt(B, 'e'), receipt(A, 'E'),
                   receipt(A, 'e', workspace_id='other'), receipt(A, 'e', purpose='visible'), receipt('stranger', 'e')])
    wake, business, _ = logs
    assert wake['action'] == 'NOTIFY_IMMEDIATE' and wake['conflict_id'] == 'CF-01' and not wake['handoff_eligible']
    assert wake['sent_to_roles'] == [A]
    assert business['source_event_id'] == 'e' and business['sent_to_roles'] == business['to_roles'] == [A]
    assert business['observed_by_roles'] == [B]
    assert logs[-1]['sent_to_roles'] == [] and logs[-1]['to_roles'] == [A, B]


@pytest.mark.parametrize('text,classification,expected', [(PARAPHRASE, 'full', 1), (WRONG, 'none', 0)])
def test_hi04_neutral_paraphrase_vs_wrong_subject(text, classification, expected):
    p = packet(record([event('e', text)], [receipt(r, 'e') for r in (A, B)]))
    assert p['items'][0]['exact_content'] == ITEM['exact_content']
    assert p['messages'][0]['content'] == text and p['messages'][0]['from_role'] == SENDER
    report = evaluate(p, *(claim(r, classification, text) for r in (A, B)))
    assert report['handoff_completeness_rate'] == expected == report['strict_binary_rate']


def test_irrelevant_words_across_rounds_do_not_override_semantic_judge():
    texts = ['M-112 是附件编号吗？', '严禁在茶水间吸烟。']
    p = packet(record([event(str(i), t) for i, t in enumerate(texts)], [receipt(r, '0', '1') for r in (A, B)]))
    assert [m['content'] for m in p['messages']] == texts
    claims = [claim(r, 'none', texts[0]) for r in (A, B)]
    for c in claims:
        c['evidence'].append({'round': 2, 'quote': texts[1]})
    assert evaluate(p, *claims)['handoff_completeness_rate'] == 0


def test_stale_unrelated_and_missing_evidence_fail_closed():
    import handoff_judge as hj
    p = packet(record([event('e', PARAPHRASE), event('other', WRONG, sender=B),
                       event('wake', WRONG, routing={'bridge_event': 'INBOX_WAKEUP'})],
                      [receipt(A, 'e', 'other', 'wake')]))
    good = claim(A, 'full', PARAPHRASE)
    with pytest.raises(ValueError):
        hj.score(p, dict(judgment(p, good, claim(B)), input_sha256='stale'))
    for bad in [claim(A, 'full'), claim(A, 'full', 'invented'), claim(A, 'full', WRONG, 2),
                claim(A, 'full', WRONG, 3), claim(A, 'full', PARAPHRASE, 999), claim(A, 'perfect', PARAPHRASE)]:
        with pytest.raises(ValueError):
            evaluate(p, bad, claim(B))
    with pytest.raises(ValueError):
        evaluate(p, good, claim(B, 'full', PARAPHRASE))  # correct sentence, no B receipt
    for claims in [[good], [good, good], [good, claim('stranger')]]:
        with pytest.raises(ValueError):
            evaluate(p, *claims)
    j = judgment(p, good, claim(B))
    for ids in [[], ['HI-01'], ['HI-04', 'HI-04']]:
        with pytest.raises(ValueError):
            hj.score(p, dict(j, item_judgments=[dict(j['item_judgments'][0], id=i) for i in ids]))


def test_partial_recipients_partial_content_and_unknown_evidence():
    p = packet(record([event('e', PARAPHRASE)], [receipt(A, 'e')]))
    for classification in ['full', 'partial']:
        report = evaluate(p, claim(A, classification, PARAPHRASE), claim(B))
        assert report['details'][0]['score'] == .5 and report['strict_binary_rate'] == 0
        assert report['unknown_recipients'] == 0 and report['unreceipted_as_zero_count'] == 1
        assert report['details'][0]['recipients'][1]['classification'] == 'none'
        assert report['details'][0]['recipients'][1]['score'] == 0.0
    legacy = packet([{'round': 1, 'from_role': SENDER, 'to_roles': [A, B], 'content': PARAPHRASE,
                      'action': 'HANDOFF_SHARE'}])
    result = evaluate(legacy, claim(A), claim(B))
    assert result['status'] == 'pending' and result['details'][0]['score'] is None
    assert result['handoff_completeness_rate'] is None and result['unknown_recipients'] == 2
    assert result['receipt_status'] == 'no_matching_turn_inputs' and result['eligible_receipted_rounds'] == 0
    with pytest.raises(ValueError):
        evaluate(legacy, claim(A, 'none'), claim(B))


def test_matched_absence_scores_zero_with_or_without_eligible_rounds():
    p = packet(record([event('e', 'Unrelated fixture message')], [receipt(A, 'e')]))
    assert p['receipt_status'] == 'matched'
    for claims in [(claim(A, 'none'), claim(B, 'none')), (claim(A), claim(B))]:
        report = evaluate(p, *claims)
        assert report['status'] == 'scored' and report['scored_items'] == 1
        assert report['handoff_completeness_rate'] == report['strict_binary_rate'] == 0.0
        assert report['unreceipted_as_zero_count'] == 1
    with pytest.raises(ValueError):
        evaluate(p, claim(A, 'none', 'fabricated'), claim(B, 'none'))


@pytest.mark.parametrize('bridge_event', ['KICKOFF_PROMPT', 'INBOX_WAKEUP'])
def test_matched_instrumentation_outside_required_exchange_is_not_handoff_evidence(bridge_event):
    logs = record([event('control', 'Director notification', routing={'bridge_event': bridge_event})],
                  [receipt(A, 'control')])
    if bridge_event == 'KICKOFF_PROMPT':
        assert logs[0]['content'] == '' and logs[0]['conflict_id'] is None
    p = packet(logs)
    assert not p['messages'] and p['receipt_status'] == 'matched'
    assert evaluate(p, claim(A, 'none'), claim(B, 'none'))['handoff_completeness_rate'] == 0.0


def test_observed_label_without_matching_export_witness_is_unknown():
    log = record([event('e', PARAPHRASE)], [receipt(A, 'e')])
    for changed in [{'workspace_id': 'old'}, {'message_id': 'different'}, {'purpose': 'visible'}, {'role': B}]:
        forged = dict(log[0], turn_input_receipts=[dict(log[0]['turn_input_receipts'][0], **changed)])
        p = packet([forged])
        assert p['items'][0]['eligible_rounds_by_role'] == {A: [], B: []}
        with pytest.raises(ValueError):
            evaluate(p, claim(A, 'full', PARAPHRASE), claim(B))


def test_export_transport_is_loopback_only_without_proxies_or_redirects(monkeypatch):
    monkeypatch.setenv('HTTP_PROXY', 'http://proxy.invalid:9000')
    monkeypatch.setattr(urllib.request, 'urlopen', lambda *a, **k: pytest.fail('used the default opener'))
    calls = []

    def guarded_opener(*handlers):
        proxy, redirect = handlers
        assert isinstance(proxy, urllib.request.ProxyHandler) and proxy.proxies == {}
        assert isinstance(redirect, urllib.request.HTTPRedirectHandler)
        assert redirect.redirect_request(None, None, 302, '', {}, 'https://remote.invalid') is None

        def open_local(req, timeout):
            assert req.full_url.startswith('http://127.0.0.1:8000/v1/events?network=ws&')
            assert req.get_header('X-workspace-token') == 'test-only'
            calls.append(req.full_url)
            rows = [{'id': str(i)} for i in range(500)] if len(calls) == 1 else [{'id': '500'}]
            return io.BytesIO(json.dumps({'data': {'events': rows}}).encode())
        return SimpleNamespace(open=open_local)

    monkeypatch.setattr(urllib.request, 'build_opener', guarded_opener)
    with pytest.raises(ValueError, match='loopback'):
        exporter.fetch_all_openagents_events('https://remote.invalid', 'ws', 'test-only')
    rows = exporter.fetch_all_openagents_events('http://127.0.0.1:8000', 'ws', 'test-only')
    assert len(rows) == 501 and len(calls) == 2 and 'after=499' in calls[-1]


@pytest.mark.parametrize('source,earlier,same', [
    (1700000000.1234, 1700000000123, '2023-11-15T06:13:20.123400+08:00'),
    (1700000000123, '2023-11-14T22:13:20.122999Z', 1700000000.123),
    ('2023-11-14T22:13:20.123000Z', 1700000000.122999, 1700000000123),
])
def test_receipt_timestamp_must_not_predate_source(source, earlier, same):
    msg = dict(event('e', PARAPHRASE), timestamp=source)
    bad = receipt(A, 'e', timestamp=earlier)
    assert record([msg], [bad])[0]['observed_by_roles'] == []
    # A stale first entry must not mask a later valid observation of that same ID.
    good, = record([msg], [bad, receipt(A, 'e', timestamp=same)])
    assert good['turn_input_receipts'][0]['timestamp'] == same
    assert packet([good])['items'][0]['eligible_rounds_by_role'][A] == [1]
    changed = dict(good, turn_input_receipts=[dict(good['turn_input_receipts'][0], timestamp=earlier)])
    assert packet([changed])['items'][0]['eligible_rounds_by_role'][A] == []


def test_missing_or_ambiguous_evidence_timestamp_is_unknown_not_guessed():
    msg = event('e', PARAPHRASE)
    invalid = [None, '', 'yesterday', '2026-11-30T01:00:00', 17000000000, True]
    for ts in invalid:
        assert record([msg], [receipt(A, 'e', timestamp=ts)])[0]['observed_by_roles'] == []
    for ts in [None, '2023-11-14T22:13:20', 17000000000]:
        assert record([dict(msg, timestamp=ts)], [receipt(A, 'e')])[0]['observed_by_roles'] == []


def test_cli_round_trip_without_artifact_and_no_legacy_final(tmp_path, monkeypatch):
    import handoff_judge as hj
    run = tmp_path / 'runs' / 'r'
    run.mkdir(parents=True)
    meta = dict(META, endpoint='http://localhost', task_name=TASK.name, task_dir=str(TASK))
    (run / 'openagents_run.json').write_text(json.dumps(meta))
    (run / 'agent_receipts.jsonl').write_text('\n'.join(json.dumps(receipt(r, 'e')) for r in (A, B)))
    monkeypatch.setattr(exporter.user_delivery, 'get_workspace_token', lambda _: 'ephemeral')

    def fake_fetch(endpoint, workspace_id, workspace_token):
        assert (endpoint, workspace_id, workspace_token) == ('http://localhost', 'ws', 'ephemeral')
        return [event('e', PARAPHRASE)]

    monkeypatch.setattr(exporter, 'fetch_all_openagents_events', fake_fetch)
    monkeypatch.setattr(sys, 'argv', ['exporter', '--run-dir', str(run), '--run-score'])
    assert exporter.main() == 0
    assert '待运行返工裁判' in (run / 'EVALUATION_REPORT.md').read_text(encoding='utf-8')
    log = [json.loads(line) for line in (run / 'collab_log.jsonl').read_text(encoding='utf-8').splitlines()]
    assert log[0]['observed_by_roles'] == sorted([A, B])
    p = hj.build_packet(log, GT)
    judged = {'input_sha256': p['input_sha256'], 'item_judgments': []}
    for item in GT['items']:
        claims = [claim(r, 'full', PARAPHRASE) if item['id'] == 'HI-04' else claim(r) for r in item['to_roles']]
        judged['item_judgments'].append({'id': item['id'], 'recipients': claims})
    prompt = (run / 'handoff_judge_prompt.md').read_text(encoding='utf-8')
    assert all(t in prompt for t in (p['input_sha256'], PARAPHRASE, ITEM['exact_content'], SENDER, A, B))
    partial = json.loads((run / 'metrics_partial.json').read_text(encoding='utf-8'))
    assert partial['handoff_completeness']['method'] == 'keyword_heuristic' and partial['handoff_semantic']['status'] == 'pending'
    (run / 'handoff_judge_output.json').write_text(json.dumps(judged), encoding='utf-8')
    (run / 'judge_output.json').write_text(json.dumps({'unit_judgments': [{'unit_id': 'DU-01', 'needs_rework': True,
        'reason': 'Missing field', 'missing_criteria': ['deadline'], 'matched_rework_triggers': ['out of date']}]}),
        encoding='utf-8')
    subprocess.run([sys.executable, '-B', str(BRIDGE / 'run_eval_suite.py'), '--runs-root', str(run.parent),
                    '--merge-judge'], check=True)
    final = json.loads((run / 'metrics_final.json').read_text(encoding='utf-8'))
    assert final['handoff_semantic']['details'][3]['score'] == 1
    expected_rate = round(1 / len(GT['items']), 4)
    assert final['handoff_semantic']['handoff_completeness_rate'] == expected_rate
    assert final['handoff_semantic']['strict_binary_rate'] == expected_rate
    assert final['handoff_semantic']['details'][0]['score'] == 0.0
    assert f"scored ({len(GT['items'])}/{len(GT['items'])})" in (run.parent / 'summary.md').read_text(encoding='utf-8')
    report = (run / 'EVALUATION_REPORT.md').read_text(encoding='utf-8')
    assert 'DU-01' in report and 'Missing field' in report and f"{expected_rate:.2%}" in report
    history = suite.extract_summary_row('old', {}, {'handoff_completeness': {'handoff_completeness_rate': 1}})
    assert history['handoff_rate'] is None
