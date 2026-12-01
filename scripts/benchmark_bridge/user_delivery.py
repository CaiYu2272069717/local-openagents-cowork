"""Loopback-only benchmark credentials and private, authenticated user stimuli."""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


def local_endpoint(endpoint: str) -> str:
    message = 'A loopback HTTP(S) origin without credentials, path, query or fragment is required'
    try:
        u = urllib.parse.urlsplit(endpoint)
        host = u.hostname
        if (not host or u.scheme not in ('http', 'https') or u.username is not None or u.password is not None
                or u.path not in ('', '/') or u.query or u.fragment or '%' in host or '\\' in endpoint
                or (host != 'localhost' and not ipaddress.ip_address(host).is_loopback)):
            raise ValueError(message)
        # Rebuild the authority rather than passing unvalidated text to another HTTP client.
        authority = f'[{host}]' if ':' in host else host
        if u.port is not None:
            authority += f':{u.port}'
        origin = f'{u.scheme}://{authority}'
        if endpoint.lower().rstrip('/') != origin:
            raise ValueError(message)
        return origin
    except ValueError:
        raise ValueError(message) from None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api_request(endpoint, method, path, payload=None, headers=None):
    origin = local_endpoint(endpoint)
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(origin + path, data=data, method=method, headers={
        'Accept': 'application/json', 'Content-Type': 'application/json', **(headers or {})})
    # Never forward a passcode / bearer to an environment proxy or a redirect destination.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(req, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Invitation URLs, error bodies and headers can contain reusable credentials.
        raise RuntimeError(f'Local workspace API: {method} failed (HTTP {exc.code})') from None


def role_headers(endpoint, role, passcode=None):
    email = role['email']
    body = {'email': email, 'display_name': role.get('display_name') or role['role'].replace('_', ' ').title()}
    code = passcode if passcode is not None else os.environ.get('LOCAL_AUTH_SHARED_PASSCODE')
    if code:
        body['passcode'] = code
    data = api_request(endpoint, 'POST', '/v1/auth/local-login', payload=body)['data']
    if data.get('email') != email or not data.get('session_token'):
        raise RuntimeError('Local login did not return the requested role identity')
    return {'Authorization': f"Bearer {data['session_token']}"}


def get_workspace_token(meta, passcode=None):
    """Machine access for connector/admin tools ONLY. Never used to send a user message."""
    origin = local_endpoint(meta['endpoint'])
    token = os.environ.get('OPENAGENTS_WORKSPACE_TOKEN') or meta.get('workspace_token')  # legacy runs
    if token:
        return token
    owner = next(r for r in meta['roles'] if r.get('is_owner'))
    headers = role_headers(origin, owner, passcode)
    rows = api_request(origin, 'GET', '/v1/account/workspaces', headers=headers)['data']
    for row in rows:
        if row.get('workspaceId') == meta['workspace_id'] and row.get('role') == 'owner' and row.get('token'):
            return row['token']
    raise RuntimeError('The signed-in owner does not own the requested workspace')


def post_user_dm(endpoint, workspace_id, role, content, metadata, passcode=None):
    agent = role['agent_name']
    target = 'openagents:' + agent
    # Native DM: the server derives both human:<email> and target_agents. No workspace token,
    # client-authored sender identity, @mention, or broadcast fallback.
    key = json.dumps([workspace_id, role['email'], target, metadata['bridge_event'], metadata.get('inbox_file')])
    body = {'network': workspace_id, 'type': 'workspace.message.posted', 'source': 'human:user',
            'visibility': 'direct', 'target': target, 'payload': {'content': content},
            'metadata': {**metadata, 'benchmark_stimulus': True},
            'idempotency_key': str(uuid.uuid5(uuid.NAMESPACE_URL, key))}
    data = api_request(endpoint, 'POST', '/v1/events', body, role_headers(endpoint, role, passcode))['data']
    if (data.get('source') != 'human:' + role['email'] or data.get('target') != target
            or data.get('metadata', {}).get('target_agents') != [agent] or not data.get('id')):
        raise RuntimeError('Workspace did not confirm the expected sender and single DM recipient')
    return data['id']


def wait_for_agents_online(meta, timeout_sec, passcode=None):
    expected = {r['agent_name'] for r in meta['roles']}
    deadline = time.monotonic() + timeout_sec
    headers = {'X-Workspace-Token': get_workspace_token(meta, passcode)}
    while time.monotonic() <= deadline:
        ws = api_request(meta['endpoint'], 'GET', f"/v1/workspaces/{meta['workspace_id']}", headers=headers)['data']
        if expected <= {a['agentName'] for a in ws['agents'] if a['status'] == 'online'}:
            return True
        time.sleep(2)
    return False


def bind_agent_owners(meta, passcode=None):
    """Assign each role's agent to its own human email so DMs are treated as owner requests, not teammate shares."""
    headers = {'X-Workspace-Token': get_workspace_token(meta, passcode)}
    for entry in meta['roles']:
        api_request(
            meta['endpoint'],
            'PATCH',
            f"/v1/workspaces/{meta['workspace_id']}/members/{urllib.parse.quote(entry['agent_name'], safe='')}",
            payload={'owner_email': entry['email']},
            headers=headers,
        )


def kickoff_main(run_dir):
    parser = argparse.ArgumentParser(description='Send each role a private user kickoff')
    parser.add_argument('--passcode', help='Default: LOCAL_AUTH_SHARED_PASSCODE environment variable')
    parser.add_argument('--delay', type=float, default=3.0)
    parser.add_argument('--no-wait', action='store_true')
    parser.add_argument('--wait-timeout', type=float, default=60.0)
    args = parser.parse_args()
    meta = json.loads((run_dir / 'openagents_run.json').read_text(encoding='utf-8'))
    if not args.no_wait and not wait_for_agents_online(meta, args.wait_timeout, args.passcode):
        print('[ERROR] Role agents not online. Run connect_agents.ps1 first.', file=sys.stderr)
        return 1
    bind_agent_owners(meta, args.passcode)
    for entry in meta['roles']:
        post_user_dm(meta['endpoint'], meta['workspace_id'], entry,
                     '你好，麻烦帮我处理一下这项工作。具体要求在你工作目录的 ROLE_BRIEF.md 里。',
                     {'bridge_event': 'KICKOFF_PROMPT', 'private_role': entry['role']}, args.passcode)
        print(f"[KICKOFF] {entry['role']} -> {entry['agent_name']} (DM)")
        time.sleep(args.delay)
    return 0


if __name__ == '__main__':
    # Private stdout pipe to connect_agents.ps1, not a log or a generated token file.
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    print(get_workspace_token(json.loads(args.manifest.read_text(encoding='utf-8'))))
