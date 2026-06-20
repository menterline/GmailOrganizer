from fastapi import APIRouter, Request
import httpx

from app.app_context import settings, templates
from app.gmail_auth import auth_service
from app.gmail_client import GmailLabel
from app.gmail_client import gmail_client
from app.review_state import review_state

router = APIRouter()


@router.post("/review/{run_id}/items/{item_id}")
async def update_review_item(
    request: Request,
    run_id: str,
    item_id: str,
):
    form = await request.form()
    run = review_state.update_item(
        run_id,
        item_id,
        approved=form.get("approved") == "on",
        selected_label=str(form.get("selected_label") or ""),
        new_label=str(form.get("new_label") or ""),
    )
    return templates.TemplateResponse(
        request,
        "fragments/review_labels.html",
        {
            "review_run": run,
            "review_error": None if run else "Review run was not found.",
        },
    )


@router.post("/review/{run_id}/apply")
def apply_review_labels(request: Request, run_id: str):
    session_id = request.cookies.get(settings.session_cookie_name)
    session = auth_service.get_session(session_id)
    token = auth_service.active_token(session)
    run = review_state.get_run(run_id)
    if run is None:
        context = {
            "review_run": None,
            "review_error": "Review run was not found.",
            "review_apply_result": None,
        }
    elif run.session_id and run.session_id != session_id:
        context = {
            "review_run": None,
            "review_error": "Review run does not belong to this session.",
            "review_apply_result": None,
        }
    elif not token:
        context = {
            "review_run": run,
            "review_error": "Reconnect Gmail before applying labels.",
            "review_apply_result": None,
        }
    else:
        context = {
            "review_run": run,
            "review_error": None,
            "review_apply_result": apply_labels(token, run),
        }
    return templates.TemplateResponse(
        request,
        "fragments/review_labels.html",
        context,
    )


def apply_labels(token, run) -> dict[str, object]:
    approved_items = run.approved_items
    if not approved_items:
        return {
            "applied_count": 0,
            "label_count": 0,
            "errors": ["No approved labels to apply."],
        }

    errors: list[str] = []
    labels_by_name = labels_by_name_from_gmail(token, errors)
    message_ids_by_label: dict[str, list[str]] = {}
    for item in approved_items:
        message_ids_by_label.setdefault(item.effective_label, []).append(item.message_id)

    applied_count = 0
    for label_name, message_ids in message_ids_by_label.items():
        label = labels_by_name.get(label_name)
        if label is None:
            label = create_label(token, label_name, errors)
            if label:
                labels_by_name[label.name] = label
        if label is None:
            continue
        try:
            gmail_client.batch_add_label(
                token,
                message_ids=message_ids,
                label_id=label.id,
            )
            applied_count += len(message_ids)
        except httpx.HTTPError as exc:
            errors.append(f"Could not apply {label_name}: {exc}")

    return {
        "applied_count": applied_count,
        "label_count": len(message_ids_by_label),
        "errors": errors,
    }


def labels_by_name_from_gmail(token, errors: list[str]) -> dict[str, GmailLabel]:
    try:
        return {
            label.name: label
            for label in gmail_client.fetch_labels(token)
        }
    except httpx.HTTPError as exc:
        errors.append(f"Could not refresh Gmail labels: {exc}")
        return {}


def create_label(token, label_name: str, errors: list[str]) -> GmailLabel | None:
    try:
        return gmail_client.create_label(token, label_name)
    except httpx.HTTPError as exc:
        errors.append(f"Could not create {label_name}: {exc}")
        return None
