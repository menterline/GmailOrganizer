from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.app_context import settings
from app.cookies import (
    oauth_session_cookie_name,
    oauth_state_cookie_name,
    session_cookie_params,
)
from app.dashboard_service import oauth_is_configured
from app.gmail_auth import auth_service
from app.review_state import review_state

router = APIRouter()


@router.get("/auth/google/start")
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
        **session_cookie_params(settings),
    )
    if auth_session.csrf_state:
        response.set_cookie(
            oauth_state_cookie_name(settings),
            auth_session.csrf_state,
            max_age=600,
            **session_cookie_params(settings),
        )
        response.set_cookie(
            oauth_session_cookie_name(settings),
            session_id,
            max_age=600,
            **session_cookie_params(settings),
        )
    return response


@router.get("/auth/google/callback")
def google_auth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
):
    callback_session_id = (
        request.cookies.get(oauth_session_cookie_name(settings))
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
            fallback_state=request.cookies.get(oauth_state_cookie_name(settings)),
        )
    else:
        auth_session.error = "Google did not return an authorization code."

    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        settings.session_cookie_name,
        session_id,
        **session_cookie_params(settings),
    )
    response.delete_cookie(oauth_state_cookie_name(settings))
    response.delete_cookie(oauth_session_cookie_name(settings))
    return response


@router.post("/auth/logout")
def logout(request: Request):
    session_id = request.cookies.get(settings.session_cookie_name)
    review_state.clear_session(session_id)
    auth_service.discard_session(session_id)
    response: Response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(settings.session_cookie_name)
    response.delete_cookie(oauth_state_cookie_name(settings))
    response.delete_cookie(oauth_session_cookie_name(settings))
    return response
