from fastapi import APIRouter, BackgroundTasks, Query, Request

from app.app_context import settings, templates
from app.gmail_auth import auth_service
from app.workflows import organize_workflow

router = APIRouter()


def organizer_job_context(job) -> dict[str, object]:
    return {
        "job": job,
        "mock_labeler": settings.use_mock_labeler or settings.ai_provider == "mock",
    }


@router.get("/organize/inbox/start")
def organize_inbox_start(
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
            "fragments/organizer_results.html",
            organize_workflow.organize_inbox_context(
                session,
                days=days,
                limit=limit,
                session_id=session_id,
            ),
        )

    job = organize_workflow.create_inbox_job(session_id, days=days, limit=limit)
    background_tasks.add_task(organize_workflow.run_job, job.id)
    return templates.TemplateResponse(
        request,
        "fragments/organizer_job.html",
        organizer_job_context(job),
    )


@router.get("/organize/start")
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
            organize_workflow.organize_context(
                session,
                message_ids,
                session_id=session_id,
            ),
        )

    job = organize_workflow.create_job(session_id, message_ids=message_ids)
    background_tasks.add_task(organize_workflow.run_job, job.id)
    return templates.TemplateResponse(
        request,
        "fragments/organizer_job.html",
        organizer_job_context(job),
    )


@router.get("/organize/status/{job_id}")
def organize_status(request: Request, job_id: str):
    job = organize_workflow.get_job(job_id)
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
        organizer_job_context(job),
    )
