from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from threading import Lock
from uuid import uuid4

import httpx

from app.ai_client import AIClientError, build_ai_client
from app.app_context import settings
from app.gmail_auth import auth_service
from app.gmail_client import gmail_client
from app.organizer_agent import propose_organization
from app.review_state import review_state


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
    message_ids: list[str] = field(default_factory=list)
    days: int | None = None
    limit: int | None = None
    status: str = "pending"
    context: dict[str, object] | None = None
    created_at: datetime = field(default_factory=datetime.now)


@dataclass(frozen=True)
class LabelSummary:
    label: str
    count: int
    message_ids: list[str]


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
            after = date.today() - timedelta(days=days)
            search_result = gmail_client.search_messages(
                token,
                label_ids=["INBOX"],
                after=after,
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
    auto_label_confidence_threshold = 0.70

    def __init__(self) -> None:
        self.jobs: dict[str, OrganizeJob] = {}
        self.lock = Lock()

    def organize_inbox_context(
        self,
        session,
        *,
        days: int = 7,
        limit: int = 50,
        session_id: str | None = None,
    ) -> dict[str, object]:
        scan_context = scan_workflow.inbox_context(session, days=days, limit=limit)
        if scan_context.get("scan_error"):
            return self.empty_context(
                organize_error=str(scan_context["scan_error"]),
            )

        messages = list(scan_context.get("scan_messages") or [])
        if not messages:
            return self.empty_context(
                organize_error="No matching inbox messages found.",
            )

        token = auth_service.active_token(session)
        return self.propose_context(messages, token=token, session_id=session_id)

    def organize_context(
        self,
        session,
        message_ids: list[str],
        *,
        session_id: str | None = None,
    ) -> dict[str, object]:
        token = auth_service.active_token(session)
        if not token:
            return self.empty_context(
                organize_error=(
                "Gmail access expired. Reconnect Gmail before organizing messages."
                if session and session.token
                else "Connect Gmail before organizing messages."
                )
            )
        if not message_ids:
            return self.empty_context(
                organize_error="Scan the inbox before organizing messages.",
            )

        try:
            messages = gmail_client.fetch_messages_metadata(token, message_ids)
        except (AIClientError, httpx.HTTPError, KeyError, ValueError) as exc:
            return self.empty_context(
                organize_error=(
                    f"Could not generate label proposals: {type(exc).__name__}: {exc}"
                )
            )

        return self.propose_context(messages, token=token, session_id=session_id)

    def propose_context(
        self,
        messages,
        *,
        token=None,
        session_id: str | None = None,
    ) -> dict[str, object]:
        context = self.empty_context()
        try:
            proposals = propose_organization(build_ai_client(settings), messages)
        except (AIClientError, httpx.HTTPError, KeyError, ValueError) as exc:
            return self.empty_context(
                organize_error=(
                    f"Could not generate label proposals: {type(exc).__name__}: {exc}"
                )
            )

        auto_label_proposals = [
            proposal
            for proposal in proposals
            if proposal.confidence > self.auto_label_confidence_threshold
        ]
        review_proposals = [
            proposal
            for proposal in proposals
            if proposal.confidence <= self.auto_label_confidence_threshold
        ]

        context["organize_proposals"] = proposals
        context["auto_label_proposals"] = auto_label_proposals
        context["review_proposals"] = review_proposals
        context["label_summary"] = summarize_labels(auto_label_proposals)
        context["auto_label_count"] = len(auto_label_proposals)
        context["review_count"] = len(review_proposals)
        messages_by_id = {message.id: message for message in messages}
        context["organize_messages"] = messages_by_id
        context["review_run"] = review_state.create_run(
            proposals,
            messages_by_id,
            self.fetch_existing_labels(token),
            session_id=session_id,
        )
        return context

    def fetch_existing_labels(self, token) -> list:
        if not token or not token.scope:
            return []
        try:
            return gmail_client.fetch_labels(token)
        except (httpx.HTTPError, KeyError, ValueError):
            return []

    def empty_context(self, *, organize_error: str | None = None) -> dict[str, object]:
        return {
            "organize_error": organize_error,
            "organize_proposals": [],
            "auto_label_proposals": [],
            "review_proposals": [],
            "label_summary": [],
            "auto_label_count": 0,
            "review_count": 0,
            "confidence_threshold": self.auto_label_confidence_threshold,
            "organize_messages": {},
            "review_run": None,
        }

    def create_job(self, session_id: str, *, message_ids: list[str]) -> OrganizeJob:
        job = OrganizeJob(
            id=uuid4().hex,
            session_id=session_id,
            message_ids=message_ids,
        )
        with self.lock:
            self.jobs[job.id] = job
        return job

    def create_inbox_job(self, session_id: str, *, days: int, limit: int) -> OrganizeJob:
        job = OrganizeJob(
            id=uuid4().hex,
            session_id=session_id,
            days=days,
            limit=limit,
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
        if job.days is not None and job.limit is not None:
            context = self.organize_inbox_context(
                session,
                days=job.days,
                limit=job.limit,
                session_id=job.session_id,
            )
        else:
            context = self.organize_context(
                session,
                job.message_ids,
                session_id=job.session_id,
            )

        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            job.context = context
            job.status = "error" if context.get("organize_error") else "completed"


scan_workflow = ScanWorkflow()
organize_workflow = OrganizeWorkflow()


def summarize_labels(proposals) -> list[LabelSummary]:
    grouped: dict[str, set[str]] = {}
    for proposal in proposals:
        for label in proposal.proposed_labels:
            if label == "Needs Review":
                continue
            grouped.setdefault(label, set()).add(proposal.message_id)

    return [
        LabelSummary(
            label=label,
            count=len(message_ids),
            message_ids=sorted(message_ids),
        )
        for label, message_ids in sorted(
            grouped.items(),
            key=lambda item: (-len(item[1]), item[0].lower()),
        )
    ]
