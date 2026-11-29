"""Automated experiment sandbox initializer and event director (SCHEMA v2.1).

Tasks already come with a ready-to-use live `shared_workspace/` linked into each role's
`agent_workspaces/<role>/shared_workspace`. Use `run_director.py init` when running repeated
experiments so the original benchmark stays clean (fresh copy + fresh live junction/symlink).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_director_event(run_dir: Path, payload: dict) -> None:
    log_path = run_dir / "director_log.jsonl"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def unlink_dir_link(link_path: Path) -> None:
    """Remove an NTFS junction or POSIX symlink without deleting its target contents."""
    if not (link_path.exists() or link_path.is_symlink()):
        return
    if link_path.is_symlink():
        link_path.unlink()
        return
    if sys.platform == "win32":
        res = subprocess.run(["cmd", "/c", "rmdir", str(link_path)], capture_output=True, check=False)
        if res.returncode == 0:
            return
    if link_path.exists():
        shutil.rmtree(link_path)


def safe_remove_dir(target: Path) -> None:
    """Safely remove a directory that may contain nested shared_workspace junctions/symlinks."""
    if not (target.exists() or target.is_symlink()):
        return
    for container_name in ("agents", "agent_workspaces"):
        cdir = target / container_name
        if cdir.is_dir():
            for role_dir in cdir.iterdir():
                if role_dir.is_dir():
                    for link_name in ("shared_workspace", "shared_baseline"):
                        unlink_dir_link(role_dir / link_name)
    shutil.rmtree(target)


def create_dir_link(link_path: Path, target_dir: Path) -> None:
    """Create a directory junction (Windows, no admin required) or symlink (POSIX)."""
    if sys.platform == "win32":
        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(f"mklink /J failed: {res.stderr or res.stdout}")
    else:
        os.symlink(target_dir, link_path, target_is_directory=True)


def cmd_init(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir).resolve()
    run_dir = Path(args.run_dir).resolve()
    src_aw = task_dir / "agent_workspaces"
    src_shared = task_dir / "shared_workspace"
    src_prompts = task_dir / "prompts"

    if not src_aw.is_dir() or not src_shared.is_dir():
        print(f"[ERROR] Invalid SCHEMA v2.1 task_dir: {task_dir}")
        return 1
    if run_dir.exists() and not args.force:
        print(f"[ERROR] run_dir already exists: {run_dir} (use --force to overwrite)")
        return 1
    if run_dir.exists():
        safe_remove_dir(run_dir)

    run_dir.mkdir(parents=True, exist_ok=True)
    if src_prompts.is_dir():
        shutil.copytree(src_prompts, run_dir / "prompts")

    roles = sorted(p.name for p in src_aw.iterdir() if p.is_dir())
    shared_real_dir = None
    if args.topology == "shared-link":
        shared_real_dir = run_dir / "shared_workspace"
        shutil.copytree(src_shared, shared_real_dir)

    for r in roles:
        dst_role = run_dir / "agents" / r
        dst_role.mkdir(parents=True, exist_ok=True)
        for sub in ("private_input", "inbox", "output"):
            src_sub = src_aw / r / sub
            if src_sub.is_dir():
                shutil.copytree(src_sub, dst_role / sub)
        if args.topology == "shared-link":
            create_dir_link(dst_role / "shared_workspace", shared_real_dir)
        else:
            shutil.copytree(src_shared, dst_role / "shared_workspace")

    meta = {
        "task_dir": str(task_dir),
        "topology": args.topology,
        "roles": roles,
        "shared_workspace": str(shared_real_dir) if shared_real_dir else None,
        "initialized_at": now_iso(),
    }
    (run_dir / "run_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    log_director_event(run_dir, {"event": "RUN_INITIALIZED", "timestamp": now_iso(), **meta})

    print(f"[OK] Initialized run sandbox at: {run_dir} (topology={args.topology})")
    print("Mount each Agent to its own single directory (send prompt from prompts/<role>.md):")
    for r in roles:
        print(f"  - {r}: {run_dir / 'agents' / r}  | prompt: {run_dir / 'prompts' / (r + '.md')}")
    if shared_real_dir:
        print(f"  - Live Shared Workspace: {shared_real_dir}")
    return 0


def inject_one_event(task_dir: Path, run_dir: Path, ev: dict) -> None:
    delivered = []
    agents_base = run_dir / "agents" if (run_dir / "agents").is_dir() else run_dir / "agent_workspaces"
    for role in ev["initial_recipient_roles"]:
        inbox = agents_base / role / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        for rel_file in ev["files"]:
            src = task_dir / rel_file
            dst = inbox / src.name
            shutil.copy2(src, dst)
            delivered.append(str(dst.relative_to(run_dir)))
    rec = {
        "event": "EVENT_INJECTED",
        "event_id": ev["event_id"],
        "conflict_id": ev["conflict_id"],
        "trigger_stage": ev["trigger_stage"],
        "recipients": ev["initial_recipient_roles"],
        "delivered_files": delivered,
        "timestamp": now_iso(),
    }
    log_director_event(run_dir, rec)
    print(f"[INJECTED] {ev['event_id']} ({ev['conflict_id']}) -> {ev['initial_recipient_roles']} ({len(delivered)} files)")


def cmd_watch(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta_file = run_dir / "run_meta.json"
    if meta_file.is_file():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        task_dir = Path(meta["task_dir"])
    else:
        # Allow running director directly against a task_dir if desired
        task_dir = run_dir
    manifest = json.loads((task_dir / "orchestration" / "manifest.json").read_text(encoding="utf-8"))
    events = manifest["events"]

    if args.event:
        matched = [e for e in events if e["event_id"] == args.event]
        if not matched:
            print(f"[ERROR] Unknown event_id: {args.event}")
            return 1
        inject_one_event(task_dir, run_dir, matched[0])
        return 0

    if args.mode == "timer":
        start = time.monotonic()
        pending = sorted(events, key=lambda e: e.get("delay_sec", 0))
        print(f"[DIRECTOR] Timer mode active (scale={args.time_scale}). Waiting to inject {len(pending)} events...")
        for ev in pending:
            target_sec = ev.get("delay_sec", 0) * args.time_scale
            wait = target_sec - (time.monotonic() - start)
            if wait > 0:
                time.sleep(wait)
            inject_one_event(task_dir, run_dir, ev)
        print("[DIRECTOR] All events injected.")
        return 0

    if args.mode == "stage":
        triggers_dir = run_dir / "triggers"
        triggers_dir.mkdir(exist_ok=True)
        pending = list(events)
        print(f"[DIRECTOR] Stage-marker mode active. Drop <trigger_stage>.ready into {triggers_dir}")
        while pending:
            still_pending = []
            for ev in pending:
                marker = triggers_dir / f"{ev['trigger_stage']}.ready"
                if marker.exists():
                    inject_one_event(task_dir, run_dir, ev)
                else:
                    still_pending.append(ev)
            pending = still_pending
            if pending:
                time.sleep(1.0)
        print("[DIRECTOR] All stage events injected.")
        return 0

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-agent benchmark sandbox initializer & automated event director.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize an isolated run copy with fresh live shared_workspace links")
    p_init.add_argument("--task-dir", required=True)
    p_init.add_argument("--run-dir", required=True)
    p_init.add_argument(
        "--topology",
        choices=["shared-link", "isolated-copy"],
        default="shared-link",
        help="shared-link (default): single physical shared_workspace mounted via OS junction/symlink; isolated-copy: static copies.",
    )
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_watch = sub.add_parser("watch", help="Automatically inject events into agents' inbox/")
    p_watch.add_argument("--run-dir", required=True)
    p_watch.add_argument("--mode", choices=["timer", "stage"], default="timer")
    p_watch.add_argument("--time-scale", type=float, default=1.0)
    p_watch.add_argument("--event", help="Inject a single event_id immediately and exit")
    p_watch.set_defaults(func=cmd_watch)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
