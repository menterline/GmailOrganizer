from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from uuid import uuid4

from app.ai_client import LabelProposal
from app.gmail_client import GmailLabel
from app.gmail_client import GmailMessageMetadata


@dataclass
class ReviewItem:
    id: str
    message_id: str
    subject: str
    sender: str
    proposed_labels: list[str]
    selected_label: str
    approved: bool = True
    new_label: str = ""
    confidence: float = 0

    @property
    def count(self) -> int:
        return 1

    @property
    def effective_label(self) -> str:
        return self.new_label.strip() or self.selected_label

    @property
    def proposed_label(self) -> str:
        return self.proposed_labels[0] if self.proposed_labels else ""


@dataclass
class ReviewRun:
    id: str
    session_id: str | None
    items: list[ReviewItem]
    existing_labels: list[GmailLabel]
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def approved_items(self) -> list[ReviewItem]:
        return [
            item
            for item in self.items
            if item.approved and item.effective_label
        ]

    @property
    def label_options(self) -> list[str]:
        labels = {
            label.name
            for label in self.existing_labels
            if label.name
        }
        for item in self.items:
            labels.update(
                label
                for label in item.proposed_labels
                if label and label != "Needs Review"
            )
        return sorted(labels, key=str.lower)


class ReviewState:
    def __init__(self) -> None:
        self.runs: dict[str, ReviewRun] = {}
        self.lock = Lock()

    def create_run(
        self,
        proposals: list[LabelProposal],
        messages_by_id: dict[str, GmailMessageMetadata],
        existing_labels: list[GmailLabel],
        *,
        session_id: str | None = None,
    ) -> ReviewRun | None:
        if not proposals:
            return None
        run = ReviewRun(
            id=uuid4().hex,
            session_id=session_id,
            existing_labels=sorted(existing_labels, key=lambda label: label.name.lower()),
            items=[
                self._item_for_proposal(proposal, messages_by_id)
                for proposal in proposals
            ],
        )
        with self.lock:
            self.runs[run.id] = run
        return run

    def _item_for_proposal(
        self,
        proposal: LabelProposal,
        messages_by_id: dict[str, GmailMessageMetadata],
    ) -> ReviewItem:
        message = messages_by_id.get(proposal.message_id)
        proposed_labels = list(proposal.proposed_labels)
        selected_label = next(
            (label for label in proposed_labels if label != "Needs Review"),
            proposed_labels[0] if proposed_labels else "",
        )
        return ReviewItem(
            id=uuid4().hex,
            message_id=proposal.message_id,
            subject=message.subject if message else proposal.message_id,
            sender=message.sender if message else "",
            proposed_labels=proposed_labels,
            selected_label=selected_label,
            confidence=proposal.confidence,
        )

    def get_run(self, run_id: str) -> ReviewRun | None:
        with self.lock:
            return self.runs.get(run_id)

    def update_item(
        self,
        run_id: str,
        item_id: str,
        *,
        approved: bool,
        selected_label: str,
        new_label: str,
    ) -> ReviewRun | None:
        with self.lock:
            run = self.runs.get(run_id)
            if run is None:
                return None
            for item in run.items:
                if item.id == item_id:
                    item.approved = approved
                    item.selected_label = selected_label.strip() or item.selected_label
                    item.new_label = new_label.strip()
                    break
            return run

    def clear_run(self, run_id: str) -> None:
        with self.lock:
            self.runs.pop(run_id, None)

    def clear_session(self, session_id: str | None) -> None:
        if not session_id:
            return
        with self.lock:
            stale_run_ids = [
                run_id
                for run_id, run in self.runs.items()
                if run.session_id == session_id
            ]
            for run_id in stale_run_ids:
                self.runs.pop(run_id, None)


review_state = ReviewState()
