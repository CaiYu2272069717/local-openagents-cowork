'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { publishResponseArtifacts, localDocumentLinks, MAX_BYTES } = require('../src/adapters/response-artifacts');

test('localDocumentLinks recognizes Office and benchmark deliverable formats', () => {
  const md = [
    'Final deliverables:',
    '- [Deck](output/quarterly_governance_board_deck_revised.pptx)',
    '- [Allocation](output/warranty_recovery_allocation.xlsx)',
    '- [Handbook](output/handbook.docx)',
    '- [State](output/handbook_update_state.json)',
    '- [Followups](output/week21_followups.txt)',
    '- [Data](output/table.csv)',
    '- [Spec](output/summary.pdf)',
  ].join('\n');

  const links = localDocumentLinks(md);
  // Note: capped by MAX_ARTIFACTS (5), verify first 5 include pptx/xlsx/docx/json/txt
  assert.equal(links.length, 5);
  assert.deepEqual(
    links.map((l) => path.extname(l.path).toLowerCase()),
    ['.pptx', '.xlsx', '.docx', '.json', '.txt'],
  );

  const rest = localDocumentLinks('[Data](output/table.csv) [Spec](output/summary.pdf)');
  assert.deepEqual(
    rest.map((l) => path.extname(l.path).toLowerCase()),
    ['.csv', '.pdf'],
  );
  assert.ok(MAX_BYTES >= 20 * 1024 * 1024);
});

test('publishResponseArtifacts uploads binary Office files with correct MIME types and blocks traversal', async (t) => {
  const outer = await fs.mkdtemp(path.join(os.tmpdir(), 'oa-office-outer-'));
  t.after(() => fs.rm(outer, { recursive: true, force: true }));

  const workdir = path.join(outer, 'agents', 'pmo_lead');
  await fs.mkdir(path.join(workdir, 'output'), { recursive: true });
  await fs.mkdir(path.join(outer, 'ground_truth'), { recursive: true });

  const pptxBytes = Buffer.from('PK\x03\x04fake-pptx-payload');
  const xlsxBytes = Buffer.from('PK\x03\x04fake-xlsx-payload');
  const jsonBytes = Buffer.from('{"status":"updated"}');
  await fs.writeFile(path.join(workdir, 'output', 'deck.pptx'), pptxBytes);
  await fs.writeFile(path.join(workdir, 'output', 'alloc.xlsx'), xlsxBytes);
  await fs.writeFile(path.join(workdir, 'output', 'state.json'), jsonBytes);
  await fs.writeFile(path.join(outer, 'ground_truth', 'delivery_units.json'), '{"secret":true}');

  const calls = [];
  const result = await publishResponseArtifacts({
    workingDir: workdir,
    content: [
      'Uploaded [Deck](output/deck.pptx), [Alloc](output/alloc.xlsx), [State](output/state.json).',
      'Attempted [Leak](../../ground_truth/delivery_units.json).',
    ].join('\n'),
    upload: async (filename, b64, contentType) => {
      calls.push({ filename, bytes: Buffer.from(b64, 'base64'), contentType });
      return { id: `id-${calls.length}`, filename };
    },
  });

  assert.equal(calls.length, 3);
  assert.equal(
    calls[0].contentType,
    'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  );
  assert.deepEqual(calls[0].bytes, pptxBytes);
  assert.equal(
    calls[1].contentType,
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  );
  assert.equal(calls[2].contentType, 'application/json');
  assert.match(result.content, /\/v1\/files\/id-1/);
  assert.match(result.content, /\/v1\/files\/id-2/);
  assert.match(result.content, /\/v1\/files\/id-3/);
  // Traversal link must NOT be uploaded or rewritten
  assert.match(result.content, /\.\.\/\.\.\/ground_truth\/delivery_units\.json/);
});

test('publishResponseArtifacts supports mounted shared_workspace directory junction safely', async (t) => {
  const outer = await fs.mkdtemp(path.join(os.tmpdir(), 'oa-junction-'));
  t.after(() => fs.rm(outer, { recursive: true, force: true }));

  const shared = path.join(outer, 'shared_workspace');
  const workdir = path.join(outer, 'agents', 'pmo_lead');
  await fs.mkdir(shared, { recursive: true });
  await fs.mkdir(workdir, { recursive: true });
  await fs.writeFile(path.join(shared, 'rules.md'), '# Rules');
  await fs.writeFile(path.join(outer, 'secret.md'), 'top secret');

  // Create NTFS junction on Windows (no admin needed) or directory symlink on POSIX
  const linkType = process.platform === 'win32' ? 'junction' : 'dir';
  await fs.symlink(shared, path.join(workdir, 'shared_workspace'), linkType);

  const calls = [];
  const result = await publishResponseArtifacts({
    workingDir: workdir,
    content: 'See [Rules](shared_workspace/rules.md) and [Leak](shared_workspace/../secret.md).',
    upload: async (filename, b64, contentType) => {
      calls.push({ filename, contentType });
      return { id: 'shared-1', filename };
    },
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].filename, 'shared_workspace/rules.md');
  assert.match(result.content, /\[Rules\]\(\/v1\/files\/shared-1\)/);
  assert.match(result.content, /shared_workspace\/\.\.\/secret\.md/);
});

test('publishResponseArtifacts rejects a replaced shared_workspace junction pointing to an unauthorized directory', async (t) => {
  const outer = await fs.mkdtemp(path.join(os.tmpdir(), 'oa-evil-junc-'));
  const evil = await fs.mkdtemp(path.join(os.tmpdir(), 'oa-evil-target-'));
  t.after(() => fs.rm(outer, { recursive: true, force: true }));
  t.after(() => fs.rm(evil, { recursive: true, force: true }));

  const workdir = path.join(outer, 'agents', 'pmo_lead');
  await fs.mkdir(workdir, { recursive: true });
  await fs.writeFile(path.join(evil, 'stolen.md'), 'secret outside run');

  const linkType = process.platform === 'win32' ? 'junction' : 'dir';
  await fs.symlink(evil, path.join(workdir, 'shared_workspace'), linkType);

  const calls = [];
  const result = await publishResponseArtifacts({
    workingDir: workdir,
    content: 'See [Stolen](shared_workspace/stolen.md).',
    upload: async (filename) => {
      calls.push(filename);
      return { id: 'should-not-happen', filename };
    },
  });

  assert.equal(calls.length, 0);
  assert.deepEqual(result.attachments, []);
});

test('publishResponseArtifacts honors exact 20 MiB cap and skips 20 MiB + 1 byte', async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'oa-size-cap-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  await fs.mkdir(path.join(root, 'output'), { recursive: true });
  await fs.writeFile(path.join(root, 'output', 'exact.pptx'), Buffer.alloc(MAX_BYTES));
  await fs.writeFile(path.join(root, 'output', 'over.pptx'), Buffer.alloc(MAX_BYTES + 1));

  const calls = [];
  await publishResponseArtifacts({
    workingDir: root,
    content: '[Exact](output/exact.pptx) [Over](output/over.pptx)',
    upload: async (filename) => {
      calls.push(filename);
      return { id: 'cap-ok', filename };
    },
  });

  assert.deepEqual(calls, ['output/exact.pptx']);
});
