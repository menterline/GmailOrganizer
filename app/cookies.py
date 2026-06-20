from app.config import Settings


def session_cookie_params(settings: Settings) -> dict[str, object]:
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": settings.google_oauth_redirect_uri.startswith("https://"),
    }


def oauth_state_cookie_name(settings: Settings) -> str:
    return f"{settings.session_cookie_name}_oauth_state"


def oauth_session_cookie_name(settings: Settings) -> str:
    return f"{settings.session_cookie_name}_oauth_session"
