from app.gmail_client import GmailLabel
from app.gmail_client import GmailMessageMetadata
from app.ai_client import LabelProposal
from app.review_state import review_state


def message(message_id: str, subject: str = "Subject") -> GmailMessageMetadata:
    return GmailMessageMetadata(
        id=message_id,
        thread_id=None,
        label_ids=["INBOX"],
        internal_date=None,
        headers={
            "subject": subject,
            "from": "sender@example.com",
        },
    )


def test_review_state_defaults_proposed_labels_to_approved():
    run = review_state.create_run(
        [
            LabelProposal(
                message_id="m1",
                proposed_labels=["Accounts", "Receipts"],
                confidence=0.9,
                reason="Account receipt.",
            )
        ],
        {"m1": message("m1", subject="Account receipt")},
        [
            GmailLabel(id="Label_1", name="Finance", type="user"),
        ],
        session_id="session-id",
    )

    assert run is not None
    assert run.session_id == "session-id"
    assert run.items[0].approved is True
    assert run.items[0].selected_label == "Accounts"
    assert run.items[0].effective_label == "Accounts"
    assert run.items[0].subject == "Account receipt"
    assert run.items[0].sender == "sender@example.com"
    assert run.items[0].proposed_labels == ["Accounts", "Receipts"]
    assert run.items[0].count == 1


def test_review_state_can_select_existing_label_or_new_label():
    run = review_state.create_run(
        [
            LabelProposal(
                message_id="m1",
                proposed_labels=["Accounts"],
                confidence=0.9,
                reason="Account message.",
            )
        ],
        {"m1": message("m1")},
        [
            GmailLabel(id="Label_1", name="Finance", type="user"),
        ],
    )

    updated = review_state.update_item(
        run.id,
        run.items[0].id,
        approved=False,
        selected_label="Finance",
        new_label="Personal Finance",
    )

    assert updated is run
    assert run.items[0].approved is False
    assert run.items[0].selected_label == "Finance"
    assert run.items[0].new_label == "Personal Finance"
    assert run.items[0].effective_label == "Personal Finance"


def test_review_state_label_options_include_existing_and_proposed_labels():
    run = review_state.create_run(
        [
            LabelProposal(
                message_id="m1",
                proposed_labels=["Accounts", "Receipts"],
                confidence=0.9,
                reason="Account receipt.",
            ),
            LabelProposal(
                message_id="m2",
                proposed_labels=["Shipping"],
                confidence=0.8,
                reason="Shipping update.",
            ),
        ],
        {
            "m1": message("m1"),
            "m2": message("m2"),
        },
        [
            GmailLabel(id="Label_1", name="Finance", type="user"),
        ],
    )

    assert run.label_options == ["Accounts", "Finance", "Receipts", "Shipping"]


def test_review_state_clears_runs_for_session():
    run = review_state.create_run(
        [
            LabelProposal(
                message_id="m1",
                proposed_labels=["Accounts"],
                confidence=0.9,
                reason="Account message.",
            )
        ],
        {"m1": message("m1")},
        [],
        session_id="session-to-clear",
    )

    review_state.clear_session("session-to-clear")

    assert review_state.get_run(run.id) is None
