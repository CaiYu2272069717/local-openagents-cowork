"""Wait until a benchmark run produces its final deliverable and the thread settles."""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from export_collab_log import TASK_DELIVERABLES


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--quiet-sec", type=float, default=45.0)
    parser.add_argument("--timeout-sec", type=float, default=600.0)
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    meta = json.loads((run_dir / "openagents_run.json").read_text(encoding="utf-8"))
    finalizer, filenames = TASK_DELIVERABLES[meta["task_name"]]
    expected_files = [run_dir / "agents" / finalizer / "output" / f for f in filenames]

    params = urllib.parse.urlencode({"network": meta["workspace_id"], "sort": "desc", "limit": "5"})
    url = f"{meta['endpoint'].rstrip('/')}/v1/events?{params}"
    headers = {"X-Workspace-Token": meta["workspace_token"], "Accept": "application/json"}

    start = time.monotonic()
    last_ev_id = None
    last_change = time.monotonic()
    while time.monotonic() - start < args.timeout_sec:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                evs = (json.loads(resp.read().decode("utf-8")).get("data") or {}).get("events") or []
            top_id = evs[0]["id"] if evs else None
            if top_id != last_ev_id:
                last_ev_id = top_id
                last_change = time.monotonic()
        except Exception:
            pass
        all_ready = all(p.is_file() and p.stat().st_size > 100 for p in expected_files)
        quiet = time.monotonic() - last_change
        if all_ready and quiet >= args.quiet_sec:
            sizes = {p.name: p.stat().st_size for p in expected_files}
            print(f"[DONE] Deliverables ready ({sizes}) and thread quiet for {int(quiet)}s.")
            return 0
        time.sleep(10)

    status = {p.name: (p.stat().st_size if p.is_file() else None) for p in expected_files}
    print(f"[TIMEOUT] elapsed={int(time.monotonic() - start)}s, deliverables={status}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
