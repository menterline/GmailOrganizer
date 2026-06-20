from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings

GMAIL_METADATA_SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
GMAIL_MODIFY_SCOPE = "https://www.googleapis.com/auth/gmail.modify"
GOOGLE_IDENTITY_SCOPES = ("openid", "profile", "email")
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


@dataclass
class OAuthToken:
    access_token: str
    expires_at: datetime
    refresh_token: str | None = None
    scope: str | None = None
    token_type: str = "Bearer"

    def is_expired(self, *, skew_seconds: int = 60) -> bool:
        expires_at = self.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        return expires_at <= datetime.now(UTC) + timedelta(seconds=skew_seconds)


@dataclass
class AuthSession:
    csrf_state: str | None = None
    token: OAuthToken | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuthService:
    def __init__(self) -> None:
        self._sessions: dict[str, AuthSession] = {}
        self._oauth_states: dict[str, str] = {}

    def create_session(self) -> tuple[str, AuthSession]:
        session_id = secrets.token_urlsafe(32)
        session = AuthSession()
        self._sessions[session_id] = session
        return session_id, session

    def get_session(self, session_id: str | None) -> AuthSession | None:
        if not session_id:
            return None
        return self._sessions.get(session_id)

    def get_or_create_session(self, session_id: str | None) -> tuple[str, AuthSession]:
        session = self.get_session(session_id)
        if session is not None:
            return session_id or "", session
        return self.create_session()

    def discard_session(self, session_id: str | None) -> None:
        if session_id:
            self._sessions.pop(session_id, None)

    def active_token(self, session: AuthSession | None) -> OAuthToken | None:
        if not session or not session.token or session.token.is_expired():
            return None
        return session.token

    def start_authorization(
        self,
        settings: Settings,
        session_id: str,
        session: AuthSession,
    ) -> str:
        session.csrf_state = secrets.token_urlsafe(32)
        self._oauth_states[session.csrf_state] = session_id
        session.error = None
        params = {
            "client_id": settings.google_oauth_client_id,
            "redirect_uri": settings.google_oauth_redirect_uri,
            "response_type": "code",
            "scope": " ".join((GMAIL_MODIFY_SCOPE, *GOOGLE_IDENTITY_SCOPES)),
            "state": session.csrf_state,
            "access_type": "offline",
            "prompt": "consent",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def session_id_for_state(self, state: str | None) -> str | None:
        if not state:
            return None
        return self._oauth_states.get(state)

    def complete_authorization(
        self,
        settings: Settings,
        session: AuthSession,
        *,
        code: str,
        state: str,
        fallback_state: str | None = None,
    ) -> None:
        valid_state = bool(
            (session.csrf_state and secrets.compare_digest(session.csrf_state, state))
            or (fallback_state and secrets.compare_digest(fallback_state, state))
        )
        if not valid_state:
            session.error = "Google sign-in could not be verified. Please try again."
            return

        try:
            session.token = self.exchange_code(settings, code)
            session.error = None
        except (httpx.HTTPError, KeyError, ValueError):
            session.error = "Google token exchange failed. Please try again."
        finally:
            if session.csrf_state:
                self._oauth_states.pop(session.csrf_state, None)
            session.csrf_state = None

    def exchange_code(self, settings: Settings, code: str) -> OAuthToken:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_oauth_client_id,
                "client_secret": settings.google_oauth_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": settings.google_oauth_redirect_uri,
            },
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        expires_in = int(payload.get("expires_in", 3600))
        return OAuthToken(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            scope=payload.get("scope"),
            token_type=payload.get("token_type", "Bearer"),
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in),
        )

    def connection_context(self, session: AuthSession | None, configured: bool) -> dict[str, Any]:
        if not configured:
            return {
                "gmail_connected": False,
                "gmail_configured": False,
                "connection_state": "disconnected",
                "connection_title": "Disconnected",
                "connection_message": "Add Google OAuth client settings to enable Gmail login.",
            }
        if session and session.error:
            return {
                "gmail_connected": False,
                "gmail_configured": True,
                "connection_state": "error",
                "connection_title": "Auth error",
                "connection_message": session.error,
            }
        if session and session.token and session.token.is_expired():
            return {
                "gmail_connected": False,
                "gmail_configured": True,
                "connection_state": "error",
                "connection_title": "Reconnect Gmail",
                "connection_message": "Gmail access expired. Connect Gmail again to continue.",
            }
        if session and session.token:
            return {
                "gmail_connected": True,
                "gmail_configured": True,
                "connection_state": "connected",
                "connection_title": "Connected",
                "connection_message": "Gmail label access is active for this browser session.",
            }
        return {
            "gmail_connected": False,
            "gmail_configured": True,
            "connection_state": "disconnected",
            "connection_title": "Disconnected",
            "connection_message": "Gmail is not connected yet.",
        }


auth_service = AuthService()
