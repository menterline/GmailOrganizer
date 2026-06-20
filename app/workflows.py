from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from uuid import uuid4

import httpx

from app.ai_client import AIClientError, build_ai_client
from app.app_context import settings
from app.gmail_auth import auth_service
from app.gmail_client import gmail_client
from app.organizer_agent import propose_organization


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


class ScanWorkflow:
    def __init__(self) -> None:
        self.jobs: dict[str, ScanJob] = {}
        self.lock = Lock()

    def inbox_context(self, session, *, days: int = 7, limit: int = 5) -> dict[str, object]:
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

    def create_job(self, session_id: str, *, days: int, limit: int) -> ScanJob:
        job = ScanJob(
            id=uuid4().hex,
            session_id=session_id,
            days=days,
            limit=limit,
        )
        with self.lock:
            self.jobs[job.id] = job
        return job

    def get_job(self, job_id: str) -> ScanJob | None:
        with self.lock:
            return self.jobs.get(job_id)

    def run_job(self, job_id: str) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            job.status = "running"

        session = auth_service.get_session(job.session_id)
        context = self.inbox_context(session, days=job.days, limit=job.limit)

        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            job.context = context
            job.status = "error" if context.get("scan_error") else "completed"


class OrganizeWorkflow:
    def __init__(self) -> None:
        self.jobs: dict[str, OrganizeJob] = {}
        self.lock = Lock()

    def organize_context(self, session, message_ids: list[str]) -> dict[str, object]:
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

    def create_job(self, session_id: str, *, message_ids: list[str]) -> OrganizeJob:
        job = OrganizeJob(
            id=uuid4().hex,
            session_id=session_id,
            message_ids=message_ids,
        )
        with self.lock:
            self.jobs[job.id] = job
        return job

    def get_job(self, job_id: str) -> OrganizeJob | None:
        with self.lock:
            return self.jobs.get(job_id)

    def run_job(self, job_id: str) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            job.status = "running"

        session = auth_service.get_session(job.session_id)
        context = self.organize_context(session, job.message_ids)

        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            job.context = context
            job.status = "error" if context.get("organize_error") else "completed"


scan_workflow = ScanWorkflow()
organize_workflow = OrganizeWorkflow()
