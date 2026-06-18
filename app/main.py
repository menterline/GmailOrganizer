import httpx
from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.gmail_auth import auth_service

settings = get_settings()
templates = Jinja2Templates(directory=str(settings.templates_dir))

app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")


def oauth_is_configured() -> bool:
    return bool(settings.google_oauth_client_id and settings.google_oauth_client_secret)


def session_cookie_params() -> dict[str, object]:
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": settings.google_oauth_redirect_uri.startswith("https://"),
    }


def oauth_state_cookie_name() -> str:
    return f"{settings.session_cookie_name}_oauth_state"


def unread_count_context(session) -> dict[str, object]:
    context: dict[str, object] = {
        "gmail_connected": bool(session and session.token),
        "unread_count": None,
        "unread_error": None,
    }
    if session and session.token:
        try:
            context["unread_count"] = auth_service.fetch_unread_count(session.token)
        except (httpx.HTTPError, ValueError):
            context["unread_error"] = "Could not fetch unread count."
    return context


def dashboard_context(request: Request) -> dict[str, object]:
    session = auth_service.get_session(
        request.cookies.get(settings.session_cookie_name),
    )
    connection_context = auth_service.connection_context(session, oauth_is_configured())
    gmail_connected = bool(connection_context["gmail_connected"])
    return {
        "app_name": settings.app_name,
        "account_email": None,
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
        **unread_count_context(session),
        **connection_context,
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        dashboard_context(request),
    )


@app.get("/auth/status")
def auth_status(request: Request):
    return templates.TemplateResponse(
        request,
        "fragments/gmail_status.html",
        dashboard_context(request),
    )


@app.get("/gmail/unread-count")
def unread_count(request: Request):
    session = auth_service.get_session(
        request.cookies.get(settings.session_cookie_name),
    )
    return templates.TemplateResponse(
        request,
        "fragments/unread_count.html",
        unread_count_context(session),
    )


@app.get("/auth/google/start")
def google_auth_start(request: Request):
    if not oauth_is_configured():
        return RedirectResponse(url="/", status_code=303)

    session_id, auth_session = auth_service.get_or_create_session(
        request.cookies.get(settings.session_cookie_name),
    )
    authorization_url = auth_service.start_authorization(settings, auth_session)
    response = RedirectResponse(url=authorization_url, status_code=303)
    response.set_cookie(
        settings.session_cookie_name,
        session_id,
        **session_cookie_params(),
    )
    if auth_session.csrf_state:
        response.set_cookie(
            oauth_state_cookie_name(),
            auth_session.csrf_state,
            max_age=600,
            **session_cookie_params(),
        )
    return response


@app.get("/auth/google/callback")
def google_auth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
):
    session_id, auth_session = auth_service.get_or_create_session(
        request.cookies.get(settings.session_cookie_name),
    )
    if error:
        auth_session.error = f"Google authorization failed: {error}."
    elif code and state:
        auth_service.complete_authorization(
            settings,
            auth_session,
            code=code,
            state=state,
            fallback_state=request.cookies.get(oauth_state_cookie_name()),
        )
    else:
        auth_session.error = "Google did not return an authorization code."

    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        settings.session_cookie_name,
        session_id,
        **session_cookie_params(),
    )
    response.delete_cookie(oauth_state_cookie_name())
    return response


@app.post("/auth/logout")
def logout(request: Request):
    auth_service.discard_session(request.cookies.get(settings.session_cookie_name))
    response: Response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(settings.session_cookie_name)
    response.delete_cookie(oauth_state_cookie_name())
    return response
