'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { EventEmitter } = require('node:events');
const BaseAdapter = require('../src/adapters/base');

// Load the actual transport with a fake CLI; never start an agent or open a socket.
const wsl = require('../src/wsl');
const realSpawn = wsl.spawn;
let spawn;
wsl.spawn = (...args) => spawn(...args);
const Codex = require('../src/adapters/codex');
const OpenCode = require('../src/adapters/opencode');
const Claude = require('../src/adapters/claude');
const Antigravity = require('../src/adapters/antigravity');
wsl.spawn = realSpawn;

const FILE = 'OPENAGENTS_BENCHMARK_RECEIPTS_FILE';
const SCOPE = 'OPENAGENTS_BENCHMARK_WORKSPACE_ID';
const ch = 'discussion';
const message = (messageId, content, extra = {}) => ({
  sessionId: ch, senderType: 'human', senderName: 'member', messageId, content, ...extra,
});

function fixture(t, { scope = 'ws', writeError = false, badPath = false } = {}) {
  const dir = fs.mkdtempSync(path.join(__dirname, '.receipt-test-'));
  const file = path.join(dir, ...(badPath ? ['missing'] : []), 'agent_receipts.jsonl');
  const old = [process.env[FILE], process.env[SCOPE]];
  process.env[FILE] = file;
  if (scope === null) delete process.env[SCOPE]; else process.env[SCOPE] = scope;
  t.after(() => {
    for (const [i, key] of [FILE, SCOPE].entries()) {
      if (old[i] === undefined) delete process.env[key]; else process.env[key] = old[i];
    }
    if (fs.existsSync(file)) fs.unlinkSync(file);
    fs.rmdirSync(dir);
  });
  // Bypass adapter binary discovery, local session state, and workspace I/O.
  const a = new BaseAdapter({ workspaceId: 'ws', channelName: ch, agentName: 'reviewer', token: 'secret-token' });
  Object.setPrototypeOf(a, Codex.prototype);
  a._useCliMode = true;
  a._codexBin = 'fake-codex';
  a._channelThreads = {};
  a._channelProcesses = {};
  a._resolveExec = () => ({ file: 'fake-codex' });
  a._spawnArgv = () => ({ argv: [] });
  a._buildSystemContext = () => 'secret-token';
  a._adoptImportedThread = a._log = a._autoTitleChannel = a.sendStatus = a.sendThinking = () => {};
  const errors = [], replies = [], inputs = [];
  a.sendError = (_ch, text) => errors.push(text);
  a.sendResponse = (_ch, text) => replies.push(text);
  a.client = { getRecentMessages: async () => [] };
  spawn = () => {
    const proc = new EventEmitter();
    proc.stdout = new EventEmitter();
    proc.stdin = new EventEmitter();
    proc.stdin.write = (text, encoding, cb) => {
      inputs.push(text);
      if (cb) cb(writeError ? new Error('write failed') : null);
    };
    proc.stdin.end = () => setImmediate(() => {
      if (!writeError) proc.stdout.emit('data', '{"type":"turn.started"}\n{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n');
      proc.emit('exit', writeError ? 1 : 0);
      proc.emit('close', writeError ? 1 : 0);
    });
    return proc;
  };
  return { a, file, inputs, errors, replies, rows: () => !fs.existsSync(file) ? [] :
    fs.readFileSync(file, 'utf8').trimEnd().split('\n').map((line) => JSON.parse(line)) };
}

test('only IDs of text in the bounded, handed-off input reach JSONL', async (t) => {
  const { a, inputs, rows, errors, replies } = fixture(t);
  assert.equal(a.agentEnv[FILE], undefined); assert.equal(a.agentEnv[SCOPE], undefined);
  const duplicateText = 'same private text';
  a.client.getRecentMessages = async () => [
    ...Array.from({ length: 40 }, (_, i) => message(`old-${i}`, 'x'.repeat(1900))),
    message('budget', 'x'.repeat(2000)), ...Array.from({ length: 7 }, (_, i) => message(`long-${i}`, 'y'.repeat(2400))),
    message('whitespace-prefix', ' '.repeat(2000) + 'invisible text'),
    message('status', 'ignored', { messageType: 'thinking' }), message('other', 'ignored', { sessionId: 'other' }),
    message('a', duplicateText), message('a', 'duplicate event'), message('b', duplicateText),
    message('attachment', '', { attachments: [{ filename: 'private.pdf' }] }), message('trigger', 'current'),
  ];
  await a._channelWorker(ch, message('trigger', 'current'));
  assert.deepEqual(errors, []); assert.deepEqual(replies, ['ok']);
  assert.equal(inputs.length, 1);
  const lines = inputs[0].split('\n').filter((s) => s.startsWith('{')).map(JSON.parse);
  const numLong = lines.filter((item) => item.text.startsWith('yyyy')).length;
  assert.ok(numLong > 0 && numLong < 7);
  assert.ok(!inputs[0].includes('invisible text') && !inputs[0].includes('duplicate event'));
  const [row] = rows();
  assert.equal(rows().length, 1);
  assert.deepEqual(row, { workspace_id: 'ws', agent_name: 'reviewer',
    message_ids: ['a', 'b', 'trigger'],
    purpose: 'turn_input', timestamp: new Date(row.timestamp).toISOString() });
});

test('fully rendered history at the per-message limit counts; one missing character does not', async (t) => {
  const { a, rows, inputs } = fixture(t);
  const full = 'x'.repeat(2000);
  a.client.getRecentMessages = async () => [message('partial', full + '!'), message('full', full),
    message('recap', 'a summary', { originalContent: 'the full message' })];
  await a._channelWorker(ch, message('shortened-trigger', 'summary', { originalContent: 'complete original request' }));
  assert.ok(inputs[0].includes('… [truncated]'));
  assert.deepEqual(rows().map((r) => r.message_ids), [['full']]);
});

test('a failed history render cannot leak partially prepared IDs into the receipt', async (t) => {
  const { a, rows, inputs } = fixture(t);
  a.client.getRecentMessages = async () => [message('malformed', 'oops', { attachments: [null] }), message('unsent', 'did not render')];
  await a._channelWorker(ch, message('trigger', 'current'));
  assert.ok(!inputs[0].includes('did not render'));
  assert.deepEqual(rows().map((r) => r.message_ids), [['trigger']]);
});

test('bridge text trigger is counted when its entire content was sent', async (t) => {
  const { a, rows } = fixture(t);
  await a._channelWorker(ch, message('legacy-text', 'original text', { messageType: 'text' }));
  assert.deepEqual(rows().map((r) => r.message_ids), [['legacy-text']]);
});

test('queueing, cancellation, refused guests and stop during preparation produce no receipts', async (t) => {
  const { a, inputs, rows } = fixture(t);
  a._channelBusy.add(ch);
  const queued = message('cancelled', 'queued only');
  await a._dispatchMessage(queued);
  assert.ok(a._cancelQueuedMessage(ch, queued._queueId));
  a._channelBusy.delete(ch);
  await a._channelWorker(ch, message('guest', 'refused', { metadata: { guest: true } }));
  a.client.getRecentMessages = async () => { a._markStopRequested(ch); return [message('h', 'prepared only')]; };
  await a._channelWorker(ch, message('stopped', 'never sent'));
  assert.deepEqual(inputs, []); assert.deepEqual(rows(), []);
});

test('queue receipt appears on dequeue and is not reused by a synthetic turn', async (t) => {
  const { a, inputs, rows } = fixture(t);
  a._channelBusy.add(ch);
  await a._dispatchMessage(message('queued', 'second'));
  assert.deepEqual(rows(), []);
  await a._channelWorker(ch, message('first', 'first'));
  await a._channelWorker(ch, message('', 'synthetic'));
  assert.equal(inputs.length, 3);
  assert.deepEqual(rows().map((r) => r.message_ids), [['first'], ['queued']]);
});

for (const scope of [null, 'another-workspace']) {
  test(`no ledger without the matching launcher scope (${scope})`, async (t) => {
    const { a, rows, replies } = fixture(t, { scope });
    await a._channelWorker(ch, message('trigger', 'current'));
    assert.deepEqual(replies, ['ok']); assert.deepEqual(rows(), []);
  });
}

test('failed input write yields no receipt', async (t) => {
  const { a, rows, inputs } = fixture(t, { writeError: true });
  await a._channelWorker(ch, message('trigger', 'current'));
  assert.equal(inputs.length, 1); assert.deepEqual(rows(), []);
});

test('unwritable ledger does not change the turn or disclose an error in chat', async (t) => {
  const { a, replies, errors, rows } = fixture(t, { badPath: true });
  await a._channelWorker(ch, message('trigger', 'current'));
  assert.deepEqual(replies, ['ok']); assert.deepEqual(errors, []); assert.deepEqual(rows(), []);
});

test('Claude persistent stdin: failed or replaced input is not credited; late ack stays with its turn', async (t) => {
  const { a, rows } = fixture(t);
  const acks = [];
  a._startWatchdog = a._stopWatchdog = () => {};
  const pp = { msgChannel: ch, proc: { stdin: { write(json, _encoding, cb) {
    acks.push([JSON.parse(json).message.content[0].text, cb]); pp.messageResolve({});
  } } } };
  a._handleMessage = (msg) => Claude.prototype._sendToPersistentProc.call(a, pp,
    msg.messageId === 'replaced' ? 'different prompt' : msg.content);
  for (const id of ['a', 'b', 'replaced']) await a._channelWorker(ch, message(id, `input ${id}`));
  assert.deepEqual(rows(), []);
  assert.deepEqual(acks.map(([text]) => text), ['input a', 'input b', 'different prompt']);
  acks[1][1](new Error('EPIPE')); acks[2][1]?.(); acks[0][1]();
  assert.deepEqual(rows().map((r) => r.message_ids), [['a']]);
});

test('Codex direct mode: a confirmed request counts; a refused request does not', async (t) => {
  const { a, rows } = fixture(t);
  a._useCliMode = false; a._directMode = true; a._conversationHistory = []; a._directBaseUrl = 'http://mock.invalid';
  let status = 401, sent;
  t.mock.method(require('node:http'), 'request', (_url, _opts, cb) => {
    const req = new EventEmitter();
    req.write = (body) => { sent = JSON.parse(body).messages.at(-1).content; };
    req.end = () => {
      const res = new EventEmitter(); res.statusCode = status; res.setEncoding = () => {};
      cb(res); res.emit('data', '{"choices":[{"message":{"content":"ok"}}]}'); res.emit('end');
    };
    return req;
  });
  await a._channelWorker(ch, message('refused', 'first')); assert.equal(sent, 'first');
  status = 200;
  await a._channelWorker(ch, message('accepted', 'second')); assert.equal(sent, 'second');
  assert.deepEqual(rows().map((r) => r.message_ids), [['accepted']]);
});

test('OpenCode warm server: only a confirmed message POST counts', async (t) => {
  const { a, rows } = fixture(t);
  Object.setPrototypeOf(a, OpenCode.prototype);
  let fail = true, sent;
  a._getServer = () => ({ acquire: async () => true, release() {}, subscribe: () => () => {},
    request: async (_, url, body) => {
      assert.equal(url, '/session/sid/message'); sent = body.parts[0].text;
      if (fail) throw Object.assign(new Error(), { status: 404 });
      return { info: {}, parts: [] };
    } });
  a._settleOutcome = () => ({ text: 'ok' });
  a._handleMessage = (msg) => a._runViaServer({ msgChannel: ch, model: 'test/model', sessionId: 'sid', fullPrompt: msg.content });
  await a._channelWorker(ch, message('failed', 'first')); assert.equal(sent, 'first');
  fail = false;
  await a._channelWorker(ch, message('accepted', 'second')); assert.equal(sent, 'second');
  assert.deepEqual(rows().map((r) => r.message_ids), [['accepted']]);
});

test('OpenCode CLI hands the resumed prompt to stdin', async (t) => {
  const { a, inputs, rows } = fixture(t);
  Object.setPrototypeOf(a, OpenCode.prototype);
  a._opencodeBinary = 'fake'; a._freshChannels = new Set(); a._channelSessions = { [ch]: 'sid' };
  a._preflight = () => ({ ok: true }); a._resolveCwd = () => __dirname; a._resolveModel = () => 'test/model';
  a._ensureCustomProviderConfig = () => {}; a._spawnEnv = () => ({}); a._serverEnabled = () => false;
  a._settleOutcome = () => ({ text: 'ok' });
  a._handleMessage = (msg) => a._runOpencode(msg.content, ch);
  await a._channelWorker(ch, message('cli', 'resumed request'));
  assert.deepEqual(inputs, ['resumed request']); assert.deepEqual(rows().map((r) => r.message_ids), [['cli']]);
});

test('Antigravity: argv spawn and streaming stdin handoffs', async (t) => {
  const { a, rows } = fixture(t);
  Object.setPrototypeOf(a, Antigravity.prototype);
  a._titledSessions.add(ch);
  a._buildAgyCmd = (text) => text === 'short' ? { cmd: ['agy', '-p', text] }
    : { cmd: ['agy', '--input-format', 'stream-json'], stdinPrompt: text };
  const sent = [];
  spawn = (_, argv) => {
    const p = new EventEmitter(); p.stdout = new EventEmitter(); p.stdin = new EventEmitter();
    if (argv[0] === '-p') sent.push(argv[1]);
    p.stdin.end = (body, _enc, cb) => { sent.push(JSON.parse(body).message.content); cb?.(); };
    setImmediate(() => { p.emit('spawn'); p.emit('exit', 0); });
    return p;
  };
  await a._channelWorker(ch, message('arg', 'short')); await a._channelWorker(ch, message('stdin', 'long'));
  assert.deepEqual(sent, ['short', 'long']); assert.deepEqual(rows().map((r) => r.message_ids), [['arg'], ['stdin']]);
});
