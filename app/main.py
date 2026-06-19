from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from uuid import uuid4

import httpx
from fastapi import BackgroundTasks, FastAPI, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.ai_client import AIClientError, build_ai_client
from app.gmail_client import gmail_client
from app.gmail_auth import auth_service
from app.organizer_agent import propose_organization

settings = get_settings()
templates = Jinja2Templates(directory=str(settings.templates_dir))

app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")


@dataclass
class ScanJob:
    id: str
    session_id: str
    days: int
    limit: int
    status: str = "pending"
    context: dict[str, object] | None = None
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class OrganizeJob:
    id: str
    session_id: str
    message_ids: list[str]
    status: str = "pending"
    context: dict[str, object] | None = None
    created_at: datetime = field(default_factory=datetime.now)


scan_jobs: dict[str, ScanJob] = {}
scan_jobs_lock = Lock()
organize_jobs: dict[str, OrganizeJob] = {}
organize_jobs_lock = Lock()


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


def oauth_session_cookie_name() -> str:
    return f"{settings.session_cookie_name}_oauth_session"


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


def inbox_scan_context(session, *, days: int = 7, limit: int = 5) -> dict[str, object]:
    token = auth_service.active_token(session)
    context: dict[str, object] = {
        "gmail_connected": bool(token),
        "scan_days": days,
        "scan_limit": limit,
        "scan_error": None,
        "scan_result_size": None,
        "scan_messages": [],
    }
    if not token:
        context["scan_error"] = (
            "Gmail access expired. Reconnect Gmail before scanning the inbox."
            if session and session.token
            else "Connect Gmail before scanning the inbox."
        )
        return context

    try:
        search_result = gmail_client.search_messages(
            token,
            label_ids=["INBOX"],
            max_results=limit,
        )
        context["scan_result_size"] = search_result.result_size_estimate
        context["scan_messages"] = gmail_client.fetch_messages_metadata(
            token,
            [message.id for message in search_result.messages],
        )
    except (httpx.HTTPError, KeyError, ValueError):
        context["scan_error"] = "Could not scan inbox metadata."
    return context


def create_scan_job(session_id: str, *, days: int, limit: int) -> ScanJob:
    job = ScanJob(
        id=uuid4().hex,
        session_id=session_id,
        days=days,
        limit=limit,
    )
    with scan_jobs_lock:
        scan_jobs[job.id] = job
    return job


def run_scan_job(job_id: str) -> None:
    with scan_jobs_lock:
        job = scan_jobs.get(job_id)
        if job is None:
            return
        job.status = "running"

    session = auth_service.get_session(job.session_id)
    context = inbox_scan_context(session, days=job.days, limit=job.limit)

    with scan_jobs_lock:
        job = scan_jobs.get(job_id)
        if job is None:
            return
        job.context = context
        job.status = "error" if context.get("scan_error") else "completed"


def organize_context(session, message_ids: list[str]) -> dict[str, object]:
    token = auth_service.active_token(session)
    context: dict[str, object] = {
        "organize_error": None,
        "organize_proposals": [],
        "organize_messages": {},
    }
    if not token:
        context["organize_error"] = (
            "Gmail access expired. Reconnect Gmail before organizing messages."
            if session and session.token
            else "Connect Gmail before organizing messages."
        )
        return context
    if not message_ids:
        context["organize_error"] = "Scan the inbox before organizing messages."
        return context

    try:
        messages = gmail_client.fetch_messages_metadata(token, message_ids)
        proposals = propose_organization(build_ai_client(settings), messages)
    except (AIClientError, httpx.HTTPError, KeyError, ValueError) as exc:
        context["organize_error"] = (
            f"Could not generate label proposals: {type(exc).__name__}: {exc}"
        )
        return context

    context["organize_proposals"] = proposals
    context["organize_messages"] = {message.id: message for message in messages}
    return context


def create_organize_job(session_id: str, *, message_ids: list[str]) -> OrganizeJob:
    job = OrganizeJob(
        id=uuid4().hex,
        session_id=session_id,
        message_ids=message_ids,
    )
    with organize_jobs_lock:
        organize_jobs[job.id] = job
    return job


def run_organize_job(job_id: str) -> None:
    with organize_jobs_lock:
        job = organize_jobs.get(job_id)
        if job is None:
            return
        job.status = "running"

    session = auth_service.get_session(job.session_id)
    context = organize_context(session, job.message_ids)

    with organize_jobs_lock:
        job = organize_jobs.get(job_id)
        if job is None:
            return
        job.context = context
        job.status = "error" if context.get("organize_error") else "completed"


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


@app.get("/gmail/scan")
def gmail_scan(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=5, ge=1, le=25),
):
    session = auth_service.get_session(
        request.cookies.get(settings.session_cookie_name),
    )
    return templates.TemplateResponse(
        request,
        "fragments/scan_results.html",
        inbox_scan_context(session, days=days, limit=limit),
    )


@app.get("/gmail/scan/start")
def gmail_scan_start(
    request: Request,
    background_tasks: BackgroundTasks,
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=5, ge=1, le=25),
):
    session_id = request.cookies.get(settings.session_cookie_name)
    session = auth_service.get_session(session_id)
    if not session_id or not auth_service.active_token(session):
        return templates.TemplateResponse(
            request,
            "fragments/scan_results.html",
            inbox_scan_context(session, days=days, limit=limit),
        )

    job = create_scan_job(session_id, days=days, limit=limit)
    background_tasks.add_task(run_scan_job, job.id)
    return templates.TemplateResponse(
        request,
        "fragments/scan_job.html",
        {"job": job},
    )


@app.get("/gmail/scan/status/{job_id}")
def gmail_scan_status(request: Request, job_id: str):
    with scan_jobs_lock:
        job = scan_jobs.get(job_id)
    if job is None:
        return templates.TemplateResponse(
            request,
            "fragments/scan_results.html",
            {
                "gmail_connected": False,
                "scan_days": 7,
                "scan_limit": 5,
                "scan_error": "Scan job was not found.",
                "scan_result_size": None,
                "scan_messages": [],
            },
        )
    if job.status in {"completed", "error"} and job.context:
        return templates.TemplateResponse(
            request,
            "fragments/scan_results.html",
            job.context,
        )
    return templates.TemplateResponse(
        request,
        "fragments/scan_job.html",
        {"job": job},
    )


@app.get("/organize/start")
def organize_start(
    request: Request,
    background_tasks: BackgroundTasks,
    message_ids: list[str] = Query(default=[]),
):
    session_id = request.cookies.get(settings.session_cookie_name)
    session = auth_service.get_session(session_id)
    if not session_id or not auth_service.active_token(session):
        return templates.TemplateResponse(
            request,
            "fragments/organizer_results.html",
            organize_context(session, message_ids),
        )

    job = create_organize_job(session_id, message_ids=message_ids)
    background_tasks.add_task(run_organize_job, job.id)
    return templates.TemplateResponse(
        request,
        "fragments/organizer_job.html",
        {"job": job},
    )


@app.get("/organize/status/{job_id}")
def organize_status(request: Request, job_id: str):
    with organize_jobs_lock:
        job = organize_jobs.get(job_id)
    if job is None:
        return templates.TemplateResponse(
            request,
            "fragments/organizer_results.html",
            {
                "organize_error": "Organizer job was not found.",
                "organize_proposals": [],
                "organize_messages": {},
            },
        )
    if job.status in {"completed", "error"} and job.context:
        return templates.TemplateResponse(
            request,
            "fragments/organizer_results.html",
            job.context,
        )
    return templates.TemplateResponse(
        request,
        "fragments/organizer_job.html",
        {"job": job},
    )


@app.get("/auth/google/start")
def google_auth_start(request: Request):
    if not oauth_is_configured():
        return RedirectResponse(url="/", status_code=303)

    session_id, auth_session = auth_service.get_or_create_session(
        request.cookies.get(settings.session_cookie_name),
    )
    authorization_url = auth_service.start_authorization(
        settings,
        session_id,
        auth_session,
    )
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
        response.set_cookie(
            oauth_session_cookie_name(),
            session_id,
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
    callback_session_id = (
        request.cookies.get(oauth_session_cookie_name())
        or request.cookies.get(settings.session_cookie_name)
        or auth_service.session_id_for_state(state)
    )
    session_id, auth_session = auth_service.get_or_create_session(callback_session_id)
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
    response.delete_cookie(oauth_session_cookie_name())
    return response


@app.post("/auth/logout")
def logout(request: Request):
    auth_service.discard_session(request.cookies.get(settings.session_cookie_name))
    response: Response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(settings.session_cookie_name)
    response.delete_cookie(oauth_state_cookie_name())
    response.delete_cookie(oauth_session_cookie_name())
    return response
