# -*- coding: utf-8 -*-
"""
Workspace-wide collaboration overview endpoints (read-only).

GET /v1/collab/overview           Workspace-wide message flow, files, and file lifecycle events
GET /v1/collab/files/{file_id}    Workspace-member read-only file preview / download
"""

from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EventRecord, FileRecord
from app.response import ResponseCode, json_response, success_response
from app.routers.files import INLINE_SAFE_CONTENT_TYPES
from app.routers.network import _resolve_workspace, _verify_workspace_access
from app.storage import get_file_store

router = APIRouter(prefix="/v1", tags=["collab"])

IGNORED_MESSAGE_TYPES = frozenset({
    "thinking",
    "status",
    "todos",
    "tool_call",
    "tool_result",
    "heartbeat",
})

FILE_EVENT_TYPES = (
    "workspace.file.uploaded",
    "workspace.file.updated",
    "workspace.file.deleted",
    "workspace.file.restored",
)


def _serialize_event(ev: EventRecord) -> dict:
    return {
        "id": ev.id,
        "type": ev.type,
        "source": ev.source,
        "target": ev.target,
        "payload": ev.payload,
        "metadata": ev.metadata_,
        "timestamp": ev.timestamp,
        "visibility": ev.visibility,
    }


def _serialize_file(record: FileRecord) -> dict:
    return {
        "id": record.id,
        "filename": record.filename,
        "content_type": record.content_type,
        "size": record.size,
        "uploaded_by": record.uploaded_by,
        "owner": record.owner,
        "channel_name": record.channel_name,
        "status": record.status,
        "visibility": record.visibility,
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }


@router.get("/collab/overview")
def get_collab_overview(
    network: str = Query(..., description="Network (workspace) ID or slug"),
    limit: int = Query(500, ge=1, le=2000, description="Maximum non-noise message events to return"),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Return workspace-wide collaboration activity visible to any workspace member."""
    workspace = _resolve_workspace(db, network)
    if not workspace:
        return json_response(ResponseCode.NOT_FOUND, "Network not found")

    if not _verify_workspace_access(workspace, x_workspace_token, authorization):
        return json_response(ResponseCode.UNAUTHORIZED, "Invalid workspace credentials")

    ws_id = str(workspace.id)

    # Fetch message events across all channels and DMs, excluding transient status/thinking noise.
    raw_msg_rows = (
        db.execute(
            select(EventRecord)
            .where(EventRecord.network_id == ws_id)
            .where(EventRecord.type == "workspace.message.posted")
            .order_by(EventRecord.timestamp.asc(), EventRecord.id.asc())
        )
        .scalars()
        .all()
    )
    msg_events = []
    for ev in raw_msg_rows:
        payload = ev.payload if isinstance(ev.payload, dict) else {}
        msg_type = str(payload.get("message_type") or "").lower()
        if msg_type in IGNORED_MESSAGE_TYPES:
            continue
        content = str(payload.get("content") or payload.get("text") or "").strip()
        if not content:
            continue
        msg_events.append(_serialize_event(ev))

    if len(msg_events) > limit:
        msg_events = msg_events[-limit:]

    file_event_rows = (
        db.execute(
            select(EventRecord)
            .where(EventRecord.network_id == ws_id)
            .where(EventRecord.type.in_(FILE_EVENT_TYPES))
            .order_by(EventRecord.timestamp.asc(), EventRecord.id.asc())
        )
        .scalars()
        .all()
    )
    file_events = [_serialize_event(ev) for ev in file_event_rows]

    file_rows = (
        db.execute(
            select(FileRecord)
            .where(FileRecord.workspace_id == ws_id)
            .where(FileRecord.status.in_(("active", "deleted")))
            .order_by(FileRecord.created_at.asc(), FileRecord.id.asc())
        )
        .scalars()
        .all()
    )
    files = [_serialize_file(f) for f in file_rows]

    return success_response({
        "events": msg_events,
        "file_events": file_events,
        "files": files,
    })


@router.get("/collab/files/{file_id}")
def download_collab_file(
    file_id: str,
    network: str = Query(..., description="Network (workspace) ID or slug"),
    token: Optional[str] = Query(None),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Read-only workspace-member download/preview for files referenced in global collaboration history."""
    workspace = _resolve_workspace(db, network)
    if not workspace:
        return json_response(ResponseCode.NOT_FOUND, "Network not found")

    effective_token = x_workspace_token or token
    if not _verify_workspace_access(workspace, effective_token, authorization):
        return json_response(ResponseCode.UNAUTHORIZED, "Invalid workspace credentials")

    record = db.execute(
        select(FileRecord).where(FileRecord.id == file_id)
    ).scalar_one_or_none()
    if (
        not record
        or str(record.workspace_id) != str(workspace.id)
        or record.status not in ("active", "deleted")
    ):
        return json_response(ResponseCode.NOT_FOUND, "File not found")

    store = get_file_store()
    try:
        data = store.read(record.storage_key)
    except FileNotFoundError:
        return json_response(ResponseCode.NOT_FOUND, "File data not found in storage")

    ct = (record.content_type or "").split(";")[0].strip().lower()
    disposition = "inline" if ct in INLINE_SAFE_CONTENT_TYPES else "attachment"

    filename = record.filename or "file"
    ascii_fallback = filename.encode("ascii", "replace").decode("ascii").replace("?", "_")
    ascii_fallback = ascii_fallback.replace("\\", "_").replace('"', "_")
    encoded = quote(filename, safe="")
    disposition_header = (
        f'{disposition}; filename="{ascii_fallback}"; '
        f"filename*=UTF-8''{encoded}"
    )

    return Response(
        content=data,
        media_type=record.content_type,
        headers={
            "Content-Disposition": disposition_header,
            "Content-Length": str(len(data)),
            "X-Content-Type-Options": "nosniff",
        },
    )
