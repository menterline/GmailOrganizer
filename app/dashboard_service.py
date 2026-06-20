import httpx
from fastapi import Request

from app.app_context import settings
from app.gmail_auth import auth_service
from app.gmail_client import gmail_client
from app.google_profile import google_profile_client


def oauth_is_configured() -> bool:
    return bool(settings.google_oauth_client_id and settings.google_oauth_client_secret)


def unread_count_context(session) -> dict[str, object]:
    token = auth_service.active_token(session)
    context: dict[str, object] = {
        "gmail_connected": bool(token),
        "unread_count": None,
        "unread_error": None,
    }
    if token:
        try:
            context["unread_count"] = gmail_client.fetch_unread_count(token)
        except (httpx.HTTPError, ValueError):
            context["unread_error"] = "Could not fetch unread count."
    return context


def gmail_profile_context(session) -> dict[str, object]:
    token = auth_service.active_token(session)
    context: dict[str, object] = {
        "account_email": None,
        "account_name": None,
        "account_picture_url": None,
        "profile_error": None,
    }
    if token:
        try:
            profile = gmail_client.fetch_profile(token)
            context["account_email"] = profile.email_address
        except (httpx.HTTPError, KeyError, ValueError):
            context["profile_error"] = "Could not fetch Gmail profile."
        if _token_has_google_profile_scope(token):
            try:
                google_profile = google_profile_client.fetch_profile(token)
                context["account_email"] = google_profile.email or context["account_email"]
                context["account_name"] = google_profile.name
                context["account_picture_url"] = google_profile.picture_url
            except (httpx.HTTPError, KeyError, ValueError):
                pass
    return context


def _token_has_google_profile_scope(token) -> bool:
    scopes = set((token.scope or "").split())
    return bool(scopes & {"openid", "profile", "email"})


def dashboard_context(request: Request) -> dict[str, object]:
    session = auth_service.get_session(
        request.cookies.get(settings.session_cookie_name),
    )
    connection_context = auth_service.connection_context(session, oauth_is_configured())
    gmail_connected = bool(connection_context["gmail_connected"])
    return {
        "app_name": settings.app_name,
        "actions": [
            {
                "title": "Organize inbox",
                "description": "Scan message metadata and review label suggestions.",
                "enabled": gmail_connected,
                "form_action": "/organize/inbox/start",
                "button_label": "Propose labels",
            },
            {
                "title": "Did I miss anything?",
                "description": "Find messages that may need attention.",
                "enabled": gmail_connected,
                "button_label": "Not ready",
            },
        ],
        **gmail_profile_context(session),
        **unread_count_context(session),
        **connection_context,
    }
