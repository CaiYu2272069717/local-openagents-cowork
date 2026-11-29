# -*- coding: utf-8 -*-
"""
Login-session endpoints for the workspace web app.

POST /v1/auth/session        Exchange an openagents.org login-handoff custom
                             token for a workspace-issued session JWT.
POST /v1/auth/apple-session  Exchange a native Sign in with Apple identity
                             token for the same kind of session JWT.
POST /v1/auth/session/renew  Trade a still-valid session for a fresh one.

Background: openagents.org logs the user in (Google/GitHub/Apple or our own
email+password accounts), mints a one-time Firebase custom token and redirects
to workspace.openagents.org/auth/callback?ct=... . Normally the browser calls
Firebase's signInWithCustomToken there, which needs Google's Identity Toolkit
— unreachable from mainland China, so those users could register but never
get into the workspace. This endpoint performs the same exchange server-side
(Railway can reach Google), verifies the resulting ID token with the Admin SDK
exactly as a browser-obtained token would be, and returns a session JWT the
client presents as `Authorization: Bearer` from then on. The rest of the API
already accepts that bearer via verify_identity_claims().

The custom token is short-lived (≤1h, single Firebase project) and is only
ever obtained by an already-authenticated openagents.org session, so no extra
proof is required here — the same token would be honoured by Firebase itself.
"""

import logging
import secrets
from datetime import datetime, timezone

from typing import Optional

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import get_or_create_user
from app.config import config
from app.database import get_db
from app.firebase_auth import (
    exchange_custom_token,
    verify_apple_claims,
    mint_workspace_session,
    renew_workspace_session,
    workspace_session_enabled,
)
from app.models import User
from app.response import ResponseCode, json_response, success_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/auth", tags=["Auth"])


class SessionRequest(BaseModel):
    custom_token: str = Field(..., min_length=1, max_length=4096)


@router.post("/session")
def create_session(body: SessionRequest):
    """Exchange a login-handoff custom token for a workspace session.

    Responses:
      200 {session_token, expires_at, email, display_name}
      401 the custom token was rejected (expired, wrong project, tampered)
      503 WORKSPACE_SESSION_SECRET is not configured on this deployment
    """
    if not workspace_session_enabled():
        return json_response(
            ResponseCode.INTERNAL_ERROR,
            "Workspace sessions are not enabled on this server",
            status_code=503,
        )

    claims = exchange_custom_token(body.custom_token)
    if not claims:
        return json_response(
            ResponseCode.UNAUTHORIZED,
            "Sign-in token was rejected. Please sign in again.",
        )

    token, exp = mint_workspace_session(claims)
    logger.info("auth: issued workspace session for %s", claims["email"])
    return success_response({
        "session_token": token,
        "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc).isoformat(),
        "email": claims["email"],
        "display_name": claims.get("display_name"),
    })


@router.post("/session/renew")
def renew_session(authorization: Optional[str] = Header(None)):
    """Trade a still-valid workspace session for a fresh one.

    A session lasts WORKSPACE_SESSION_TTL_DAYS and nothing on a device can
    extend it, so without this a client that signed in once is signed out the
    day it lapses — for Sign in with Apple, which has no other long-lived
    credential, back to the system sign-in sheet. A client presents the session
    it holds as its bearer while it is still valid and gets one with a full TTL
    back; the identity and the original sign-in time are carried over, and a
    session started more than WORKSPACE_SESSION_MAX_AGE_DAYS ago is refused.

    Responses:
      200 {session_token, expires_at, email, display_name}
      401 no bearer, not a workspace session, expired, or past its maximum age
      503 WORKSPACE_SESSION_SECRET is not configured on this deployment
    """
    if not workspace_session_enabled():
        return json_response(
            ResponseCode.INTERNAL_ERROR,
            "Workspace sessions are not enabled on this server",
            status_code=503,
        )

    bearer = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
    renewed = renew_workspace_session(bearer) if bearer else None
    if not renewed:
        return json_response(
            ResponseCode.UNAUTHORIZED,
            "Session can no longer be renewed. Please sign in again.",
        )

    token, exp, claims = renewed
    logger.info("auth: renewed workspace session for %s", claims["email"])
    return success_response({
        "session_token": token,
        "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc).isoformat(),
        "email": claims["email"],
        "display_name": claims.get("display_name"),
    })


class AppleSessionRequest(BaseModel):
    identity_token: str = Field(..., min_length=1, max_length=8192)


@router.post("/apple-session")
def create_apple_session(body: AppleSessionRequest):
    """Exchange a native Sign in with Apple identity token for a workspace session.

    The mobile app's Apple sign-in has no other long-lived credential: Apple's
    identity token expires in ~10 minutes and cannot be refreshed silently, so
    holding it as the bearer meant every cold start re-prompted the system
    sign-in sheet. The token is verified exactly as when it is presented as a
    bearer (Apple JWKS, issuer, audience in APPLE_CLIENT_IDS) and traded for
    the same session JWT /session issues — so the account resolves by email,
    as it already does for an Apple bearer.

    Responses:
      200 {session_token, expires_at, email, display_name}
      401 the identity token was rejected (expired, wrong audience, no email)
      503 WORKSPACE_SESSION_SECRET is not configured on this deployment
    """
    if not workspace_session_enabled():
        return json_response(
            ResponseCode.INTERNAL_ERROR,
            "Workspace sessions are not enabled on this server",
            status_code=503,
        )

    claims = verify_apple_claims(body.identity_token)
    if not claims:
        return json_response(
            ResponseCode.UNAUTHORIZED,
            "Sign in with Apple token was rejected. Please sign in again.",
        )

    # Accounts are keyed by lowercase email; normalise before it is minted
    # into the session and echoed back to the client.
    claims = {**claims, "email": claims["email"].strip().lower()}
    token, exp = mint_workspace_session(claims)
    logger.info("auth: issued workspace session for %s (apple)", claims["email"])
    return success_response({
        "session_token": token,
        "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc).isoformat(),
        "email": claims["email"],
        "display_name": claims.get("display_name"),
    })


class LocalLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    display_name: Optional[str] = Field(None, max_length=120)
    passcode: Optional[str] = Field(None, max_length=256)


@router.post("/local-login")
def local_login(body: LocalLoginRequest, db: Session = Depends(get_db)):
    """Mint a local offline workspace session JWT without Firebase or openagents.org.

    Only active when LOCAL_AUTH_ENABLED=true and WORKSPACE_SESSION_SECRET is set.
    Optionally protected by LOCAL_AUTH_SHARED_PASSCODE for LAN demos.
    """
    if not config.LOCAL_AUTH_ENABLED:
        return json_response(
            ResponseCode.FORBIDDEN,
            "Local login is disabled on this server",
            status_code=403,
        )
    if not workspace_session_enabled():
        return json_response(
            ResponseCode.INTERNAL_ERROR,
            "Workspace sessions are not enabled on this server (set WORKSPACE_SESSION_SECRET)",
            status_code=503,
        )
    expected_pass = config.LOCAL_AUTH_SHARED_PASSCODE.strip()
    if expected_pass:
        provided = (body.passcode or "").strip()
        if not provided or not secrets.compare_digest(provided, expected_pass):
            return json_response(
                ResponseCode.FORBIDDEN,
                "Invalid local login passcode",
                status_code=403,
            )

    email = body.email.strip().lower()
    if "@" not in email or " " in email or email.startswith("@") or email.endswith("@") or email.endswith("@guest.invalid"):
        return json_response(
            ResponseCode.BAD_REQUEST,
            "Please provide a valid email address",
            status_code=400,
        )

    display_name = (body.display_name or "").strip() or email.partition("@")[0]
    claims = {
        "email": email,
        "display_name": display_name,
        "email_verified": True,
    }
    user = get_or_create_user(db, claims)
    if user is None:
        return json_response(ResponseCode.BAD_REQUEST, "Could not resolve local user", status_code=400)
    if (body.display_name or "").strip():
        user.display_name = display_name
    db.commit()

    claims["display_name"] = user.display_name or display_name
    token, exp = mint_workspace_session(claims)
    logger.info("auth: issued local workspace session for %s", email)
    return success_response({
        "session_token": token,
        "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc).isoformat(),
        "email": email,
        "display_name": claims["display_name"],
    })


@router.get("/local-accounts")
def list_local_accounts(db: Session = Depends(get_db)):
    """Return existing local user accounts for quick demo switching when LOCAL_AUTH_ENABLED=true."""
    if not config.LOCAL_AUTH_ENABLED:
        return success_response({"enabled": False, "passcode_required": False, "accounts": []})

    rows = db.execute(
        select(User)
        .where(~User.email.like("%@guest.invalid"))
        .order_by(User.last_login_at.desc().nullslast(), User.created_at.desc())
        .limit(20)
    ).scalars().all()
    accounts = [
        {
            "email": u.email,
            "display_name": u.display_name or u.email.partition("@")[0],
        }
        for u in rows
    ]
    return success_response({
        "enabled": True,
        "passcode_required": bool(config.LOCAL_AUTH_SHARED_PASSCODE.strip()),
        "accounts": accounts,
    })
