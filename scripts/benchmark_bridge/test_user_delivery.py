"""Focused contract tests for benchmark stimuli. No external network, daemon, or model calls."""
import json
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))


def test_credentials_stay_on_loopback(monkeypatch):
    import user_delivery as delivery

    monkeypatch.setenv('OPENAGENTS_WORKSPACE_TOKEN', 'runtime')
    for bad in ('https://example.org', 'http://127.0.0.1@evil.test', 'http://localhost:8000/x',
                'file:///localhost', 'http://foo.localhost', 'http://localhost/?key=x'):
        with pytest.raises(ValueError, match='loopback'):
            delivery.get_workspace_token({'endpoint': bad, 'workspace_token': 'legacy'})
    meta = {'endpoint': 'http://[::1]:8000', 'workspace_token': 'legacy'}
    assert delivery.get_workspace_token(meta) == 'runtime'
    monkeypatch.delenv('OPENAGENTS_WORKSPACE_TOKEN')
    assert delivery.get_workspace_token(meta) == 'legacy'


def test_incomplete_overlay_fails_before_director_or_network(tmp_path, monkeypatch):
    import setup_benchmark_run as setup

    bench = tmp_path / 'benchmark'
    task = bench / 'tasks' / 'task_fixture'
    (task / 'agent_workspaces' / 'writer').mkdir(parents=True)
    (bench / 'neutral_role_briefs' / task.name).mkdir(parents=True)
    (bench / 'scripts').mkdir()
    (bench / 'scripts' / 'run_director.py').touch()
    run = tmp_path / 'run'
    monkeypatch.setattr(sys, 'argv', ['setup', '--task-dir', str(task), '--run-dir', str(run), '--benchmark-root', str(bench)])
    monkeypatch.setattr(setup.subprocess, 'run', lambda *a, **kw: pytest.fail('init ran with missing overlay'))
    assert setup.main() == 1
    assert not run.exists()


def test_launcher_refuses_live_daemon_before_mutating(tmp_path):
    import setup_benchmark_run as setup

    pwsh = shutil.which('pwsh') or shutil.which('powershell')
    if not pwsh:
        pytest.skip('PowerShell not installed')
    setup.write_connect_script(tmp_path)
    (tmp_path / 'openagents_run.json').write_text('{"connector_bin":"stub"}', encoding='utf-8')
    command = '''
function node { if ($args[1] -cne 'status') { throw "unexpected mutation" }; 'Daemon running (PID 123)'; $global:LASTEXITCODE=0 }
try { & ./connect_agents.ps1; exit 1 } catch { if ($_.Exception.Message -notlike 'An existing daemon*') { throw }; exit 0 }
'''
    subprocess.run([pwsh, '-NoProfile', '-NonInteractive', '-Command', command], cwd=tmp_path, check=True)


def test_private_role_delivery_with_backend(tmp_path, monkeypatch):
    import inbox_wakeup_bridge as bridge
    import setup_benchmark_run as setup
    import user_delivery as delivery

    # Same in-memory SQLite, dependency override and app as backend tests.
    monkeypatch.syspath_prepend(str(ROOT / 'openagents/workspace/backend'))
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    monkeypatch.setenv('REDIS_URL', '')
    connect = socket.socket.connect
    def only_self_pipe(sock, address):
        # asyncio uses loopback socketpairs on Windows. No external hosts permitted.
        if address[0] not in ('127.0.0.1', '::1'):
            pytest.fail('outbound connection')
        return connect(sock, address)
    monkeypatch.setattr(socket.socket, 'connect', only_self_pipe)
    from tests import conftest as backend
    from app.config import config
    from app.models import Channel, EventRecord, WorkspaceMember
    from fastapi.testclient import TestClient

    monkeypatch.setattr(config, 'LOCAL_AUTH_ENABLED', True)
    monkeypatch.setattr(config, 'LOCAL_AUTH_SHARED_PASSCODE', 'guarded-test-passcode')
    monkeypatch.setattr(config, 'WORKSPACE_SESSION_SECRET', 'offline-test-secret-at-least-32-bytes')
    monkeypatch.setenv('LOCAL_AUTH_SHARED_PASSCODE', config.LOCAL_AUTH_SHARED_PASSCODE)
    monkeypatch.delenv('OPENAGENTS_WORKSPACE_TOKEN', raising=False)
    for target in ('cloud_agent.invoke_cloud_agents', 'integrations.relay_for_event', 'push.fanout_for_event',
                   'workflow.advance_workflow', 'watches.notify_watchers'):
        monkeypatch.setattr('app.services.' + target, lambda *a, **kw: None)
    backend.Base.metadata.create_all(backend.engine)
    client = TestClient(backend.app)  # no lifespan/maintenance jobs
    secrets = [config.LOCAL_AUTH_SHARED_PASSCODE]
    event_posts = []

    def api(endpoint, method, path, payload=None, headers=None):
        response = client.request(method, path, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()['data']
        if path == '/v1/auth/local-login':
            secrets.append(data['session_token'])
        elif path == '/v1/workspaces':
            secrets.append(data['token'])
        elif path.endswith('/invites'):
            secrets.append(data['url'].split('/')[-1])
        if path == '/v1/events' and payload['type'] == 'workspace.message.posted':
            event_posts.append((headers, payload, data))
        return response.json()

    monkeypatch.setattr(delivery, 'api_request', api)
    monkeypatch.setattr(setup, 'api_request', api)
    bench = tmp_path / 'benchmark'
    task = bench / 'tasks/task_fixture'
    run = tmp_path / 'run'
    roles = ['drafter', 'reviewer', 'writer']
    (bench / 'scripts').mkdir(parents=True)
    shutil.copyfile(ROOT / 'multiagent_office_benchmark/scripts/run_director.py', bench / 'scripts/run_director.py')
    (task / 'prompts').mkdir(parents=True)
    (task / 'shared_workspace').mkdir()
    overlay = bench / 'neutral_role_briefs' / task.name
    overlay.mkdir(parents=True)
    for role in roles:
        (task / 'agent_workspaces' / role / 'inbox').mkdir(parents=True)
        (task / 'prompts' / f'{role}.md').write_bytes(b'original private prompt')
        (overlay / f'{role}.md').write_bytes(f'neutral {role}'.encode())
    monkeypatch.setattr(sys, 'argv', ['setup', '--task-dir', str(task), '--run-dir', str(run),
                                     '--benchmark-root', str(bench), '--topology', 'isolated-copy'])
    try:
        assert setup.main() == 0
        meta = json.loads((run / 'openagents_run.json').read_text(encoding='utf-8'))
        assert 'workspace_token' not in meta and 'invite_url' not in meta
        for role in roles:
            assert (run / 'agents' / role / 'ROLE_BRIEF.md').read_bytes() == (overlay / f'{role}.md').read_bytes()
            assert (run / 'prompts' / f'{role}.md').read_bytes() == b'original private prompt'
        token = delivery.get_workspace_token(meta)
        assert token in secrets
        for entry in meta['roles']:
            # Seed real join/poll state in SQLite, without running any agent or daemon.
            response = client.post('/v1/join', json={'network': meta['workspace_id'], 'token': token,
                                                     'agent_name': entry['agent_name'], 'agent_type': 'opencode'})
            assert response.status_code == 200
        launcher = (run / 'connect_agents.ps1').read_text(encoding='utf-8-sig')
        assert 'OPENAGENTS_BENCHMARK_WORKSPACE_ID' in launcher and 'agent_receipts.jsonl' in launcher
        assert launcher.index('status') < launcher.index('foreach ($RoleInfo')
        assert 'OPENAGENTS_BENCHMARK_RECEIPTS_FILE' in launcher and '"down"' not in launcher
        monkeypatch.setattr(sys, 'argv', ['kickoff', '--wait-timeout', '5', '--delay', '0'])
        with pytest.raises(SystemExit) as ex:
            runpy.run_path(str(run / 'kickoff_prompts.py'), run_name='__main__')
        assert ex.value.code == 0
        r = meta['roles'][1]  # non-owner sender
        f = 'private-deal.md'
        (run / 'agents' / r['role'] / 'inbox' / f).write_bytes(b'sensitive contents')
        (task / 'orchestration').mkdir()
        (task / 'orchestration/manifest.json').write_text(json.dumps({'events': [{'event_id': 'EV-02',
            'initial_recipient_roles': [r['role']], 'files': ['orchestration/events/' + f]}]}), encoding='utf-8')
        # File appears before the director commits the matching EVENT_INJECTED row. Do not notify on a partial copy.
        seen = {}
        assert bridge.poll_once(run, meta, seen, {}, 'auto') == []
        (run / 'director_log.jsonl').write_text(json.dumps({'event': 'EVENT_INJECTED', 'event_id': 'EV-02',
            'conflict_id': 'CF-02', 'delivered_files': [f'agents/{r["role"]}/inbox/{f}']}), encoding='utf-8')
        # A rejected login is not a delivery; the bridge must not fall back to the machine credential.
        assert bridge.poll_once(run, meta, seen, {}, 'auto', passcode='incorrect') == []
        assert not seen[r['role']]
        assert bridge.poll_once(run, meta, seen, {}, 'auto')[0]['conflict_id'] == 'CF-02'
        assert bridge.poll_once(run, meta, seen, {}, 'auto') == []
        assert len(event_posts) == len(roles) + 1
        with backend.TestingSessionLocal() as db:
            # Both roles can still use the single original shared thread; none of these stimuli is in it.
            channel = db.query(Channel).filter_by(name=meta['channel_name']).one()
            assert {p.agent_name for p in channel.participants} == {e['agent_name'] for e in meta['roles']}
            for entry, (headers, body, data) in zip([*meta['roles'], r], event_posts):
                assert set(headers) == {'Authorization'} and headers['Authorization'].startswith('Bearer ')
                assert body['source'] == 'human:user' and 'target_agents' not in body['metadata']
                stored = db.get(EventRecord, data['id'])
                assert (stored.source, stored.target, stored.visibility) == (
                    'human:' + entry['email'], 'openagents:' + entry['agent_name'], 'direct')
                assert stored.payload['sender_email'] == entry['email']
                assert stored.metadata_['target_agents'] == [entry['agent_name']]
                assert all(word not in stored.payload['content'] for word in (
                    '协同', '协作', '频道', '核验', '交接', 'CF-', '@', f, 'sensitive contents'))
            assert event_posts[-1][2]['metadata']['bridge_event'] == 'INBOX_WAKEUP'
            assert event_posts[-1][2]['metadata']['conflict_id'] == 'CF-02'
        # Same scoped poll as WorkspaceClient.pollPending: only the intended agent gets each stimulus.
        for entry in meta['roles']:
            agent = entry['agent_name']
            poll = client.get('/v1/events', params={'network': meta['workspace_id'], 'type': 'workspace.message.posted',
                'target_agents': agent, 'limit': 500}, headers={'X-Workspace-Token': token, 'X-Agent-Name': agent})
            poll.raise_for_status()
            assert {e['id'] for e in poll.json()['data']['events'] if e['metadata'].get('benchmark_stimulus')} == {
                post['id'] for _, _, post in event_posts if post['target'] == 'openagents:' + agent}
        # An unrelated human member cannot fetch the other person's DM conversation.
        peer = meta['roles'][0]
        peer_headers = delivery.role_headers(meta['endpoint'], peer)
        response = client.get('/v1/events', headers=peer_headers, params={'network': meta['workspace_id'],
            'conversation': f'human:{r["email"]},openagents:{r["agent_name"]}'})
        assert response.status_code == 200 and response.json()['data']['events'] == []
        # Each role's agent must be owned by its own human role (not all owned by workspace creator),
        # otherwise OpenAgents treats non-creator human DMs as untrusted teammate shared requests.
        with backend.TestingSessionLocal() as db:
            members = db.query(WorkspaceMember).filter_by(workspace_id=meta['workspace_id']).all()
            owners_by_agent = {m.agent_name: m.owner_email for m in members}
        for entry in meta['roles']:
            assert owners_by_agent[entry['agent_name']] == entry['email']
        # Lost HTTP receipt/restart before local audit: replaying the same stimulus recovers that exact message.
        first_id = event_posts[-1][2]['id']
        assert bridge.poll_once(run, meta, {}, {}, 'auto')[0]['message_id'] == first_id
        for path in run.iterdir():
            if path.is_file():
                assert not any(s.encode() in path.read_bytes() for s in secrets)
    finally:
        client.close()
        backend.Base.metadata.drop_all(backend.engine)
