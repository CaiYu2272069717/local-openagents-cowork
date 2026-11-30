"""Inbox wakeup & shared_workspace direct-overwrite audit bridge for OpenAgents Baseline runs.

Two responsibilities:
1. Watches `<run_dir>/agents/<role>/inbox/` for files dropped by `run_director.py watch`.
   In `auto` mode, posts a targeted wake-up message to the role's agent ONLY marking it delivered
   after HTTP success (retrying on transient failures) and correlating `director_log.jsonl`.
2. Persists initial SHA-256 hashes of `<run_dir>/shared_workspace/` to
   `<run_dir>/shared_baseline_hashes.json` so restarts never lose overwrite or deletion evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from user_delivery import local_endpoint, post_user_dm


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def snapshot_directory_hashes(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    if not root.is_dir():
        return hashes
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            try:
                hashes[rel] = sha256_file(p)
            except OSError:
                continue
    return hashes


def load_or_init_shared_hashes(run_dir: Path) -> dict[str, str]:
    state_path = run_dir / "shared_baseline_hashes.json"
    if state_path.is_file():
        return json.loads(state_path.read_text(encoding="utf-8"))
    hashes = snapshot_directory_hashes(run_dir / "shared_workspace")
    state_path.write_text(json.dumps(hashes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return hashes


def save_shared_hashes(run_dir: Path, hashes: dict[str, str]) -> None:
    state_path = run_dir / "shared_baseline_hashes.json"
    state_path.write_text(json.dumps(hashes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_audit(run_dir: Path, record: dict[str, Any]) -> None:
    audit_path = run_dir / "bridge_audit.jsonl"
    with open(audit_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_seen_inbox_from_audit(run_dir: Path, mode: str = "auto") -> dict[str, set[str]]:
    """Load already-handled inbox files.

    In `auto` mode, only files with `INBOX_WAKEUP_DELIVERED` count as handled so
    a previous `manual`-only detection or failed HTTP delivery will still be woken.
    """
    seen: dict[str, set[str]] = {}
    audit_path = run_dir / "bridge_audit.jsonl"
    if not audit_path.is_file():
        return seen
    accepted_events = {"INBOX_WAKEUP_DELIVERED"} if mode == "auto" else {"INBOX_FILE_DETECTED", "INBOX_WAKEUP_DELIVERED"}
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("event") in accepted_events and rec.get("role") and rec.get("filename"):
            seen.setdefault(str(rec["role"]), set()).add(str(rec["filename"]))
    return seen


def lookup_director_context(run_dir: Path, role: str, filename: str) -> dict[str, str | None]:
    director_log = run_dir / "director_log.jsonl"
    if not director_log.is_file():
        return {"event_id": None, "conflict_id": None}
    expected_suffix = f"agents/{role}/inbox/{filename}"
    for line in director_log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("event") != "EVENT_INJECTED":
            continue
        delivered = [str(p).replace("\\", "/") for p in rec.get("delivered_files") or []]
        if any(p == expected_suffix or p.endswith('/' + expected_suffix) for p in delivered):
            return {
                "event_id": rec.get("event_id"),
                "conflict_id": rec.get("conflict_id"),
            }
    return {"event_id": None, "conflict_id": None}


def post_wakeup_event(
    endpoint: str,
    workspace_id: str,
    role_info: dict[str, Any],
    filename: str,
    event_id: str | None = None,
    conflict_id: str | None = None,
    passcode: str | None = None,
) -> str:
    metadata: dict[str, Any] = {
        "bridge_event": "INBOX_WAKEUP",
        "target_role": role_info['role'],
        "inbox_file": filename,
    }
    if event_id:
        metadata["director_event_id"] = event_id
    if conflict_id:
        metadata["conflict_id"] = conflict_id

    return post_user_dm(endpoint, workspace_id, role_info,
                        '我把一份补充材料放在你工作目录的 inbox 里了，麻烦看一下。', metadata, passcode)


def awaiting_director_record(meta: dict[str, Any], role: str, filename: str) -> bool:
    """The director logs its delivery *after* copying all files to all intended roles."""
    if not meta.get('task_dir'):
        return False
    manifest = Path(meta['task_dir']) / 'orchestration' / 'manifest.json'
    if not manifest.is_file():
        return False
    events = json.loads(manifest.read_text(encoding='utf-8'))['events']
    return any(role in ev['initial_recipient_roles'] and any(Path(f).name == filename for f in ev['files']) for ev in events)


def poll_once(
    run_dir: Path,
    meta: dict[str, Any],
    seen_inbox: dict[str, set[str]],
    shared_hashes: dict[str, str],
    mode: str,
    passcode: str | None = None,
) -> list[dict[str, Any]]:
    """Run one scan cycle of inbox/ directories and shared_workspace/ hashes."""
    emitted: list[dict[str, Any]] = []
    agents_root = run_dir / "agents"
    role_map = {r["role"]: r for r in meta["roles"]}

    # 1) Detect newly arrived inbox files per role (ignore dotfiles like .keep)
    for role, rinfo in role_map.items():
        inbox_dir = agents_root / role / "inbox"
        if not inbox_dir.is_dir():
            continue
        known = seen_inbox.setdefault(role, set())
        for p in sorted(inbox_dir.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            if p.name in known:
                continue
            dctx = lookup_director_context(run_dir, role, p.name)
            if mode == "auto":
                if not dctx['event_id'] and awaiting_director_record(meta, role, p.name):
                    continue  # try next poll, with the original conflict_id, not a second wakeup
                try:
                    message_id = post_wakeup_event(
                        endpoint=meta["endpoint"],
                        workspace_id=meta["workspace_id"],
                        role_info=rinfo,
                        filename=p.name,
                        event_id=dctx["event_id"],
                        conflict_id=dctx["conflict_id"],
                        passcode=passcode,
                    )
                except Exception as exc:
                    print(f"[WARN] Wakeup post failed for {role}/{p.name} (will retry): {exc}", file=sys.stderr)
                    continue
                known.add(p.name)
                rec = {
                    "event": "INBOX_WAKEUP_DELIVERED",
                    "timestamp": now_iso(),
                    "role": role,
                    "agent_name": rinfo["agent_name"],
                    "filename": p.name,
                    "director_event_id": dctx["event_id"],
                    "conflict_id": dctx["conflict_id"],
                    "wakeup_posted": True,
                    "message_id": message_id,
                }
            else:
                known.add(p.name)
                rec = {
                    "event": "INBOX_FILE_DETECTED",
                    "timestamp": now_iso(),
                    "role": role,
                    "agent_name": rinfo["agent_name"],
                    "filename": p.name,
                    "director_event_id": dctx["event_id"],
                    "conflict_id": dctx["conflict_id"],
                    "wakeup_posted": False,
                }
            append_audit(run_dir, rec)
            emitted.append(rec)

    # 2) Detect direct modifications, creations, and deletions in shared_workspace/
    shared_dir = run_dir / "shared_workspace"
    current_hashes = snapshot_directory_hashes(shared_dir)
    hashes_changed = False

    for rel, new_hash in current_hashes.items():
        old_hash = shared_hashes.get(rel)
        if old_hash is None:
            shared_hashes[rel] = new_hash
            hashes_changed = True
            rec = {
                "event": "SHARED_FILE_CREATED",
                "timestamp": now_iso(),
                "file": rel,
                "new_sha256": new_hash,
            }
            append_audit(run_dir, rec)
            emitted.append(rec)
        elif old_hash != new_hash:
            shared_hashes[rel] = new_hash
            hashes_changed = True
            rec = {
                "event": "SHARED_FILE_MODIFIED",
                "timestamp": now_iso(),
                "file": rel,
                "old_sha256": old_hash,
                "new_sha256": new_hash,
            }
            append_audit(run_dir, rec)
            emitted.append(rec)

    for rel in sorted(set(shared_hashes.keys()) - set(current_hashes.keys())):
        old_hash = shared_hashes.pop(rel)
        hashes_changed = True
        rec = {
            "event": "SHARED_FILE_DELETED",
            "timestamp": now_iso(),
            "file": rel,
            "old_sha256": old_hash,
        }
        append_audit(run_dir, rec)
        emitted.append(rec)

    if hashes_changed:
        save_shared_hashes(run_dir, shared_hashes)

    return emitted


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch inbox/ for director events and audit shared_workspace/ overwrites.")
    parser.add_argument("--run-dir", required=True, help="Initialized run directory containing openagents_run.json")
    parser.add_argument("--mode", choices=["auto", "manual"], default="auto", help="auto posts wakeup messages; manual only logs audit events")
    parser.add_argument("--poll-interval", type=float, default=2.0, help="Polling interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run a single poll cycle and exit")
    parser.add_argument('--passcode', help='Default: LOCAL_AUTH_SHARED_PASSCODE environment variable')
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    meta_path = run_dir / "openagents_run.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Missing {meta_path}. Run setup_benchmark_run.py first.")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if args.mode == 'auto':
        local_endpoint(meta['endpoint'])

    if meta.get("topology") == "isolated-copy":
        print(
            "[ERROR] inbox_wakeup_bridge requires --topology shared-link (isolated-copy has no canonical shared_workspace).",
            file=sys.stderr,
        )
        return 1

    seen_inbox: dict[str, set[str]] = load_seen_inbox_from_audit(run_dir, mode=args.mode)
    for r in meta["roles"]:
        seen_inbox.setdefault(r["role"], set())
    shared_hashes = load_or_init_shared_hashes(run_dir)

    print(
        f"[BRIDGE] Watching {run_dir} (mode={args.mode}, baseline_shared_files={len(shared_hashes)}, interval={args.poll_interval}s)"
    )
    if args.once:
        events = poll_once(run_dir, meta, seen_inbox, shared_hashes, args.mode, args.passcode)
        print(f"[BRIDGE] Single pass complete ({len(events)} events).")
        return 0

    try:
        while True:
            events = poll_once(run_dir, meta, seen_inbox, shared_hashes, args.mode, args.passcode)
            for ev in events:
                print(f"[BRIDGE] {ev['event']}: {ev}")
            time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        print("[BRIDGE] Stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
