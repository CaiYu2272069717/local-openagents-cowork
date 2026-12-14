#!/usr/bin/env node
'use strict';

/**
 * Lightweight CLI helper for RQ1 & RQ2 Multi-Agent Collaboration (`/v1/rq/*`).
 *
 * Usage:
 *   node rq-tool.js <command> [--json '{...}'] [--id <id>] [--role <role>]
 *   (or pipe JSON via stdin)
 *
 * Reads defaults from env: OA_ENDPOINT, OA_WORKSPACE_ID, OA_WORKSPACE_TOKEN, OA_AGENT_NAME, OA_ROLE.
 */

const fs = require('node:fs');

function parseArgs(argv) {
  const out = { cmd: argv[0], flags: {} };
  for (let i = 1; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const k = a.slice(2);
      const v = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : 'true';
      out.flags[k] = v;
    }
  }
  return out;
}

async function readStdinJson() {
  if (process.stdin.isTTY) return {};
  const chunks = [];
  for await (const c of process.stdin) chunks.push(c);
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  if (!raw) return {};
  return JSON.parse(raw);
}

async function main() {
  const { cmd, flags } = parseArgs(process.argv.slice(2));
  if (!cmd || cmd === '--help' || cmd === 'help') {
    console.log([
      'RQ1/RQ2 Collaboration Tool — commands:',
      '  snapshot             Read tasks, dependencies, authorized contexts, changes, conflicts, reworks',
      '  upsert-task          Create/update own task in shared task pool',
      '  add-dep              Add dependency edge (upstream_task_id, downstream_task_id, kind)',
      '  publish-context      Publish must_share/subscribable summary or save isolated note',
      '  propose-change       Propose change (auto dependency routing + compound aggregation)',
      '  confirm-change       Confirm or object to a change (--id <change_id>)',
      '  create-conflict      Coordinator: open S3/S4 conflict and solicit involved roles',
      '  respond-conflict     Specialist: submit constraint/negotiable/cost (--id <conflict_id>)',
      '  propose-resolution   Coordinator: propose compatible resolution (--id <conflict_id>)',
      '  confirm-conflict     Confirm/object to conflict resolution (--id <conflict_id>)',
      '  verify-conflict      Coordinator: verify post-adjustment result (--id <conflict_id>)',
      '  create-rework        Coordinator: issue S5 localized rework plan',
      '  update-rework        Update rework status (--id <rework_id>)',
    ].join('\n'));
    return;
  }

  const endpoint = (flags.endpoint || process.env.OA_ENDPOINT || 'http://127.0.0.1:8200').replace(/\/+$/, '');
  const network = flags.network || process.env.OA_WORKSPACE_ID || '';
  const token = flags.token || process.env.OA_WORKSPACE_TOKEN || '';
  const agentName = flags.agent || process.env.OA_AGENT_NAME || '';
  const role = flags.role || process.env.OA_ROLE || agentName;

  if (!network) {
    console.error('Error: missing workspace ID (set OA_WORKSPACE_ID or --network)');
    process.exit(1);
  }

  let body = {};
  if (flags.json) {
    body = JSON.parse(flags.json);
  } else if (flags.file) {
    body = JSON.parse(fs.readFileSync(flags.file, 'utf8'));
  } else if (cmd !== 'snapshot' && cmd !== 'metrics') {
    body = await readStdinJson();
  }

  const headers = { 'Content-Type': 'application/json' };
  if (token) headers['X-Workspace-Token'] = token;

  let method = 'POST';
  let url = '';
  const id = flags.id || body.id || body.change_id || body.conflict_id || body.rework_id;

  switch (cmd) {
    case 'snapshot': {
      method = 'GET';
      const q = new URLSearchParams({ network });
      if (role) q.set('viewer_role', role);
      if (flags.full !== 'true') q.set('compact', 'true');
      url = `${endpoint}/v1/rq/snapshot?${q.toString()}`;
      break;
    }
    case 'metrics': {
      method = 'GET';
      url = `${endpoint}/v1/rq/metrics?network=${encodeURIComponent(network)}`;
      break;
    }
    case 'upsert-task':
      url = `${endpoint}/v1/rq/tasks`;
      body = { owner_role: role, agent_name: agentName || undefined, ...body, network };
      break;
    case 'add-dep':
      url = `${endpoint}/v1/rq/dependencies`;
      body = { created_by: role, ...body, network };
      break;
    case 'publish-context':
      url = `${endpoint}/v1/rq/contexts`;
      body = { owner_role: role, owner_agent: agentName || undefined, ...body, network };
      break;
    case 'propose-change':
      url = `${endpoint}/v1/rq/changes`;
      body = { proposed_by: role, ...body, network };
      break;
    case 'confirm-change':
      if (!id) throw new Error('Missing --id <change_id>');
      url = `${endpoint}/v1/rq/changes/${encodeURIComponent(id)}/confirm`;
      body = { role, actor: agentName || role, actor_type: 'agent', decision: 'agree', ...body, network };
      break;
    case 'create-conflict':
      url = `${endpoint}/v1/rq/conflicts`;
      body = { detected_by: agentName || 'coordinator', ...body, network };
      break;
    case 'respond-conflict':
      if (!id) throw new Error('Missing --id <conflict_id>');
      url = `${endpoint}/v1/rq/conflicts/${encodeURIComponent(id)}/respond`;
      body = { role, ...body, network };
      break;
    case 'propose-resolution':
      if (!id) throw new Error('Missing --id <conflict_id>');
      url = `${endpoint}/v1/rq/conflicts/${encodeURIComponent(id)}/propose`;
      body = { proposed_by: role || 'coordinator', ...body, network };
      break;
    case 'confirm-conflict':
      if (!id) throw new Error('Missing --id <conflict_id>');
      url = `${endpoint}/v1/rq/conflicts/${encodeURIComponent(id)}/confirm`;
      body = { role, actor: agentName || role, actor_type: 'agent', decision: 'agree', ...body, network };
      break;
    case 'verify-conflict':
      if (!id) throw new Error('Missing --id <conflict_id>');
      url = `${endpoint}/v1/rq/conflicts/${encodeURIComponent(id)}/verify`;
      body = { passed: true, ...body, network };
      break;
    case 'create-rework':
      url = `${endpoint}/v1/rq/reworks`;
      body = { ...body, network };
      break;
    case 'update-rework':
      if (!id) throw new Error('Missing --id <rework_id>');
      method = 'PATCH';
      url = `${endpoint}/v1/rq/reworks/${encodeURIComponent(id)}`;
      body = { ...body, network };
      break;
    default:
      throw new Error(`Unknown command: ${cmd}`);
  }

  const resp = await fetch(url, {
    method,
    headers,
    ...(method === 'GET' ? {} : { body: JSON.stringify(body) }),
  });
  const text = await resp.text();
  let parsed;
  try { parsed = JSON.parse(text); } catch { parsed = { raw: text }; }
  if (!resp.ok || (parsed && typeof parsed.code === 'number' && parsed.code !== 0)) {
    console.error(JSON.stringify({ ok: false, status: resp.status, response: parsed }, null, 2));
    process.exit(1);
  }
  const payload = parsed.data !== undefined ? parsed.data : parsed;
  const compactOut = cmd === 'snapshot' && flags.full !== 'true';
  console.log(compactOut ? JSON.stringify(payload) : JSON.stringify(payload, null, 2));
}

main().catch((err) => {
  console.error(`rq-tool error: ${err.message}`);
  process.exit(1);
});
