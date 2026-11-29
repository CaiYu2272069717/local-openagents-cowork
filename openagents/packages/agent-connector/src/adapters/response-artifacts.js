'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const { fileURLToPath } = require('node:url');

const MAX_BYTES = 20 * 1024 * 1024;
const MAX_ARTIFACTS = 5;

const MIME_BY_EXT = {
  '.html': 'text/html',
  '.htm': 'text/html',
  '.md': 'text/markdown',
  '.markdown': 'text/markdown',
  '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.pdf': 'application/pdf',
  '.json': 'application/json',
  '.csv': 'text/csv',
  '.txt': 'text/plain',
};

const ALLOWED_EXT_RE = /\.(html?|md|markdown|pptx|xlsx|docx|pdf|json|csv|txt)$/i;

function isSafeRelative(rel) {
  return Boolean(
    rel
    && !rel.startsWith('..' + path.sep)
    && rel !== '..'
    && !path.isAbsolute(rel)
    && !rel.split(path.sep).some((part) => part.startsWith('.')),
  );
}

// Only explicit document links in the final answer are delivery candidates.
// Never scan a directory, code block, or the agent's intermediate tool output.
function localDocumentLinks(content) {
  const text = String(content || '').replace(/```[\s\S]*?```|~~~[\s\S]*?~~~/g, '');
  const links = [];
  const pattern = /(?<!!)\[[^\]\n]+\]\(\s*(?:<([^>]+)>|([^\s)]+))(?:\s+"[^"]*")?\s*\)/g;
  for (const match of text.matchAll(pattern)) {
    const href = match[1] || match[2];
    if (/^(?:https?:|data:|javascript:|\/\/)/i.test(href)) continue;
    try {
      let filename = href.startsWith('file:') ? fileURLToPath(href) : decodeURIComponent(href);
      filename = filename.replace(/#.*$/, '').replace(/:(\d+)(?::\d+)?$/, '');
      if (!ALLOWED_EXT_RE.test(filename)) continue;
      if (/^[a-z][a-z\d+.-]*:/i.test(filename) && !path.isAbsolute(filename)) continue;
      if (!links.some((link) => link.path === filename)) links.push({ href, path: filename });
    } catch { /* Malformed URLs are ordinary prose, not file reads. */ }
    if (links.length >= MAX_ARTIFACTS) break;
  }
  return links;
}

function hasRawTraversal(rawPath) {
  return String(rawPath || '').split(/[\\/]/).some((seg) => seg === '..');
}

async function resolveApprovedSharedRoot(root, allowedSharedDir) {
  const candidates = [];
  const configured = allowedSharedDir || process.env.OPENAGENTS_ALLOWED_SHARED_DIR;
  if (configured) candidates.push(configured);
  const parentName = path.basename(path.dirname(root));
  if (parentName === 'agents' || parentName === 'agent_workspaces') {
    candidates.push(path.resolve(root, '..', '..', 'shared_workspace'));
  }
  const approved = [];
  for (const dir of candidates) {
    try {
      approved.push(await fs.realpath(dir));
    } catch { /* candidate does not exist */ }
  }
  return approved;
}

async function resolveAllowedArtifact(root, rawPath, allowedSharedDir) {
  if (hasRawTraversal(rawPath)) return null;
  const candidate = path.resolve(root, rawPath);
  const lexicalRel = path.relative(root, candidate);
  if (!isSafeRelative(lexicalRel)) return null;

  const real = await fs.realpath(candidate);
  if (!ALLOWED_EXT_RE.test(real)) return null;

  const realRel = path.relative(root, real);
  if (isSafeRelative(realRel)) {
    return { real, relative: realRel };
  }

  // Only allow `shared_workspace/` junction when its canonical target matches
  // an explicitly approved shared workspace directory (not an arbitrary target).
  const firstSegment = lexicalRel.split(path.sep)[0];
  if (firstSegment === 'shared_workspace') {
    const sharedRealRoot = await fs.realpath(path.join(root, 'shared_workspace'));
    const approvedRoots = await resolveApprovedSharedRoot(root, allowedSharedDir);
    if (!approvedRoots.includes(sharedRealRoot)) return null;
    const sharedSubRel = path.relative(sharedRealRoot, real);
    if (isSafeRelative(sharedSubRel)) {
      return { real, relative: path.join('shared_workspace', sharedSubRel) };
    }
  }
  return null;
}

/** Deliver explicitly linked local outputs with the same access scope as the reply. */
async function publishResponseArtifacts({ content, workingDir, upload, allowedSharedDir, onError = () => {} }) {
  let root;
  const attachments = [];
  let updated = content;
  if (!workingDir) return { content, attachments };
  try { root = await fs.realpath(workingDir); } catch { return { content, attachments }; }
  const seen = new Set();
  for (const link of localDocumentLinks(content)) {
    try {
      const resolved = await resolveAllowedArtifact(root, link.path, allowedSharedDir);
      if (!resolved) continue;
      const { real, relative } = resolved;
      if (seen.has(real)) continue;
      seen.add(real);
      const handle = await fs.open(real, 'r');
      let bytes;
      try {
        const stat = await handle.stat();
        if (!stat.isFile() || stat.size > MAX_BYTES) continue;
        const buffer = Buffer.alloc(MAX_BYTES + 1);
        let count = 0;
        while (count < buffer.length) {
          const result = await handle.read(buffer, count, buffer.length - count, count);
          if (!result.bytesRead) break;
          count += result.bytesRead;
        }
        if (count > MAX_BYTES) continue;
        bytes = buffer.subarray(0, count);
      } finally { await handle.close(); }
      const ext = path.extname(real).toLowerCase();
      const contentType = MIME_BY_EXT[ext] || 'application/octet-stream';
      const result = await upload(relative.split(path.sep).join('/'), bytes.toString('base64'), contentType);
      const id = result.id || result.file_id;
      if (!id) continue;
      attachments.push({ file_id: id, filename: result.filename || relative, content_type: contentType, size: bytes.length });
      // File IDs make repeated filenames unambiguous and avoid exposing device paths.
      updated = updated.split(link.href).join(`/v1/files/${encodeURIComponent(id)}`);
    } catch (error) { onError(error); }
  }
  return { content: updated, attachments };
}

module.exports = { publishResponseArtifacts, localDocumentLinks, MAX_BYTES, MIME_BY_EXT };
