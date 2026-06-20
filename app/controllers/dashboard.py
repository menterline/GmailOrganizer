from fastapi import APIRouter, Request

from app.app_context import templates
from app.dashboard_service import dashboard_context

router = APIRouter()


@router.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        dashboard_context(request),
    )


@router.get("/auth/status")
def auth_status(request: Request):
    return templates.TemplateResponse(
        request,
        "fragments/gmail_status.html",
        dashboard_context(request),
    )
