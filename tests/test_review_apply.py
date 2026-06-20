from datetime import UTC, datetime, timedelta

from app.ai_client import LabelProposal
from app.controllers import review
from app.gmail_auth import OAuthToken
from app.gmail_client import GmailLabel, GmailMessageMetadata
from app.review_state import review_state


def token() -> OAuthToken:
    return OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def message(message_id: str) -> GmailMessageMetadata:
    return GmailMessageMetadata(
        id=message_id,
        thread_id=None,
        label_ids=["INBOX"],
        internal_date=None,
        headers={"subject": "Message"},
    )


def test_apply_labels_creates_missing_label_and_applies_to_approved_messages(monkeypatch):
    run = review_state.create_run(
        [
            LabelProposal(
                message_id="m1",
                proposed_labels=["Receipts"],
                confidence=0.9,
                reason="Receipt.",
            )
        ],
        {"m1": message("m1")},
        [],
    )
    calls = []

    monkeypatch.setattr(review.gmail_client, "fetch_labels", lambda token: [])
    monkeypatch.setattr(
        review.gmail_client,
        "create_label",
        lambda token, name: GmailLabel(id="Label_1", name=name, type="user"),
    )

    def fake_batch_add_label(token, *, message_ids, label_id):
        calls.append((message_ids, label_id))

    monkeypatch.setattr(review.gmail_client, "batch_add_label", fake_batch_add_label)

    result = review.apply_labels(token(), run)

    assert result["applied_count"] == 1
    assert result["label_count"] == 1
    assert result["errors"] == []
    assert calls == [(["m1"], "Label_1")]


def test_apply_labels_skips_unapproved_messages(monkeypatch):
    run = review_state.create_run(
        [
            LabelProposal(
                message_id="m1",
                proposed_labels=["Receipts"],
                confidence=0.9,
                reason="Receipt.",
            )
        ],
        {"m1": message("m1")},
        [],
    )
    run.items[0].approved = False

    result = review.apply_labels(token(), run)

    assert result["applied_count"] == 0
    assert result["errors"] == ["No approved labels to apply."]
