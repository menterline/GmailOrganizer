import httpx
from fastapi import Request

from app.app_context import settings
from app.gmail_auth import auth_service
from app.gmail_client import gmail_client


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
        "profile_error": None,
    }
    if token:
        try:
            profile = gmail_client.fetch_profile(token)
            context["account_email"] = profile.email_address
        except (httpx.HTTPError, KeyError, ValueError):
            context["profile_error"] = "Could not fetch Gmail profile."
    return context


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
            },
            {
                "title": "Did I miss anything?",
                "description": "Find messages that may need attention.",
                "enabled": gmail_connected,
            },
        ],
        **gmail_profile_context(session),
        **unread_count_context(session),
        **connection_context,
    }
