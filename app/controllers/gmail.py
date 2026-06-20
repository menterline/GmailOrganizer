from fastapi import APIRouter, BackgroundTasks, Query, Request

from app.app_context import settings, templates
from app.dashboard_service import unread_count_context
from app.gmail_auth import auth_service
from app.workflows import scan_workflow

router = APIRouter()


@router.get("/gmail/unread-count")
def unread_count(request: Request):
    session = auth_service.get_session(
        request.cookies.get(settings.session_cookie_name),
    )
    return templates.TemplateResponse(
        request,
        "fragments/unread_count.html",
        unread_count_context(session),
    )


@router.get("/gmail/scan")
def gmail_scan(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=50, ge=1, le=200),
):
    session = auth_service.get_session(
        request.cookies.get(settings.session_cookie_name),
    )
    return templates.TemplateResponse(
        request,
        "fragments/scan_results.html",
        scan_workflow.inbox_context(session, days=days, limit=limit),
    )


@router.get("/gmail/scan/start")
def gmail_scan_start(
    request: Request,
    background_tasks: BackgroundTasks,
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=50, ge=1, le=200),
):
    session_id = request.cookies.get(settings.session_cookie_name)
    session = auth_service.get_session(session_id)
    if not session_id or not auth_service.active_token(session):
        return templates.TemplateResponse(
            request,
            "fragments/scan_results.html",
            scan_workflow.inbox_context(session, days=days, limit=limit),
        )

    job = scan_workflow.create_job(session_id, days=days, limit=limit)
    background_tasks.add_task(scan_workflow.run_job, job.id)
    return templates.TemplateResponse(
        request,
        "fragments/scan_job.html",
        {"job": job},
    )


@router.get("/gmail/scan/status/{job_id}")
def gmail_scan_status(request: Request, job_id: str):
    job = scan_workflow.get_job(job_id)
    if job is None:
        return templates.TemplateResponse(
            request,
            "fragments/scan_results.html",
            {
                "gmail_connected": False,
                "scan_days": 7,
                "scan_limit": 50,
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
