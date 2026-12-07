from __future__ import annotations

import os
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
import httpx
from pydantic import BaseModel

from backend.db import (
    create_session,
    delete_session,
    get_user_by_token,
    upsert_google_user,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_STATE_TTL_SECONDS = 600
_OAUTH_STATES: dict[str, tuple[float, str]] = {}
_STATE_LOCK = threading.Lock()


class GoogleIdTokenRequest(BaseModel):
    id_token: str


def _google_config() -> tuple[str, str, str | None]:
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "").strip() or None
    return client_id, client_secret, redirect_uri


def _resolve_redirect_uri(request: Request, configured: str | None) -> str:
    if configured:
        return configured
    uri = str(request.url_for("google_callback"))
    # Google OAuth rejects 0.0.0.0 as a redirect_uri; normalize to localhost.
    return uri.replace("://0.0.0.0:", "://localhost:").replace("://0.0.0.0/", "://localhost/")


def _save_state(redirect_uri: str) -> str:
    state = secrets.token_urlsafe(24)
    now = time.time()
    with _STATE_LOCK:
        expired = [k for k, (ts, _) in _OAUTH_STATES.items() if now - ts > _STATE_TTL_SECONDS]
        for k in expired:
            _OAUTH_STATES.pop(k, None)
        _OAUTH_STATES[state] = (now, redirect_uri)
    return state


def _pop_state(state: str) -> str | None:
    with _STATE_LOCK:
        entry = _OAUTH_STATES.pop(state, None)
    if not entry:
        return None
    ts, redirect_uri = entry
    if time.time() - ts > _STATE_TTL_SECONDS:
        return None
    return redirect_uri


def _extract_token(request: Request, token_query: str | None = None) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    if token_query:
        return token_query.strip()
    return None


def get_current_user(
    request: Request,
    token: str | None = Query(default=None, include_in_schema=False),
) -> dict[str, Any]:
    """Authenticate a request via Authorization: Bearer <token> or ?token=<token>."""
    raw_token = _extract_token(request, token)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = get_user_by_token(raw_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _verify_google_id_token(raw_id_token: str, client_id: str) -> dict[str, Any]:
    try:
        info = google_id_token.verify_oauth2_token(
            raw_id_token,
            google_requests.Request(),
            client_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google ID token: {exc}",
        )
    if not info.get("sub") or not info.get("email"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token missing required subject or email.",
        )
    return info


@router.get("/config")
def auth_config() -> dict[str, Any]:
    client_id, client_secret, _ = _google_config()
    return {
        "google_configured": bool(client_id and client_secret),
        "google_client_id": client_id or None,
    }


@router.get("/google/login")
def google_login(request: Request) -> RedirectResponse:
    client_id, client_secret, configured_redirect = _google_config()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.",
        )

    redirect_uri = _resolve_redirect_uri(request, configured_redirect)
    state = _save_state(redirect_uri)
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "offline",
            "prompt": "select_account",
        }
    )
    return RedirectResponse(url=f"{GOOGLE_AUTH_URL}?{params}", status_code=302)


@router.get("/google/callback", name="google_callback")
def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    frontend_url = os.getenv("FRONTEND_URL", "/").rstrip("/") or "/"
    if error:
        return RedirectResponse(url=f"{frontend_url}#auth_error={error}", status_code=302)
    if not code or not state:
        return RedirectResponse(url=f"{frontend_url}#auth_error=missing_code_or_state", status_code=302)

    redirect_uri = _pop_state(state)
    if not redirect_uri:
        return RedirectResponse(url=f"{frontend_url}#auth_error=invalid_or_expired_state", status_code=302)

    client_id, client_secret, _ = _google_config()
    if not client_id or not client_secret:
        return RedirectResponse(url=f"{frontend_url}#auth_error=google_not_configured", status_code=302)

    with httpx.Client(timeout=15.0) as client:
        token_resp = client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
    if token_resp.status_code != 200:
        return RedirectResponse(url=f"{frontend_url}#auth_error=token_exchange_failed", status_code=302)

    raw_id_token = token_resp.json().get("id_token")
    if not raw_id_token:
        return RedirectResponse(url=f"{frontend_url}#auth_error=missing_id_token", status_code=302)

    info = _verify_google_id_token(raw_id_token, client_id)
    user = upsert_google_user(
        google_sub=info["sub"],
        email=info["email"],
        name=info.get("name"),
        picture=info.get("picture"),
    )
    bearer_token = create_session(user["id"])
    return RedirectResponse(url=f"{frontend_url}#access_token={bearer_token}", status_code=302)


@router.post("/google/token")
def exchange_google_id_token(payload: GoogleIdTokenRequest) -> dict[str, Any]:
    client_id, _, _ = _google_config()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GOOGLE_CLIENT_ID is not configured.",
        )
    info = _verify_google_id_token(payload.id_token, client_id)
    user = upsert_google_user(
        google_sub=info["sub"],
        email=info["email"],
        name=info.get("name"),
        picture=info.get("picture"),
    )
    bearer_token = create_session(user["id"])
    return {"access_token": bearer_token, "token_type": "bearer", "user": user}


@router.post("/guest")
def guest_login() -> dict[str, Any]:
    """Create an isolated guest user and issue a Bearer session token."""
    guest_id = f"guest_{uuid4().hex[:12]}"
    user = upsert_google_user(
        google_sub=guest_id,
        email=f"{guest_id}@guest.local",
        name="Guest",
        picture=None,
    )
    bearer_token = create_session(user["id"])
    return {"access_token": bearer_token, "token_type": "bearer", "user": user}


@router.get("/me")
def me(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return current_user


@router.post("/logout")
def logout(
    request: Request,
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
    token = _extract_token(request)
    if token:
        delete_session(token)
    return {"status": "logged_out"}
