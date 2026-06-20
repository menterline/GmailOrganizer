from datetime import UTC, datetime, timedelta

from app.gmail_auth import AuthSession, OAuthToken
from app.gmail_client import GmailMessageMetadata, GmailMessageRef, GmailSearchResult
from app.ai_client import LabelProposal
from app.app_context import templates
from app.dashboard_service import gmail_profile_context
from app.gmail_auth import auth_service
from app.gmail_client import gmail_client
from app.google_profile import GoogleProfile, google_profile_client
from app.workflows import organize_workflow, scan_workflow


def token() -> OAuthToken:
    return OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def test_inbox_scan_context_fetches_metadata_samples(monkeypatch):
    session = AuthSession(token=token())
    search_kwargs = {}

    def fake_search_messages(token, **kwargs):
        search_kwargs.update(kwargs)
        return GmailSearchResult(
            messages=[
                GmailMessageRef(id="m1", thread_id="t1"),
                GmailMessageRef(id="m2", thread_id="t2"),
            ],
            result_size_estimate=12,
        )

    monkeypatch.setattr(gmail_client, "search_messages", fake_search_messages)
    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: [
            GmailMessageMetadata(
                id="m1",
                thread_id="t1",
                label_ids=["INBOX"],
                internal_date=None,
                headers={
                    "from": "Sender <sender@example.com>",
                    "subject": "Hello",
                    "date": "Wed, 17 Jun 2026 12:00:00 -0400",
                },
            )
        ],
    )

    context = scan_workflow.inbox_context(session, days=7, limit=5)

    assert context["scan_error"] is None
    assert context["scan_result_size"] == 12
    assert len(context["scan_messages"]) == 1
    assert context["scan_messages"][0].subject == "Hello"
    assert search_kwargs["label_ids"] == ["INBOX"]
    assert search_kwargs["max_results"] == 5
    assert search_kwargs["after"]


def test_inbox_scan_context_requires_connected_session():
    context = scan_workflow.inbox_context(None)

    assert context["scan_error"] == "Connect Gmail before scanning the inbox."
    assert context["scan_messages"] == []


def test_inbox_scan_context_rejects_expired_token():
    session = AuthSession(
        token=OAuthToken(
            access_token="access-token",
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        ),
    )

    context = scan_workflow.inbox_context(session)

    assert context["scan_error"] == "Gmail access expired. Reconnect Gmail before scanning the inbox."
    assert context["scan_messages"] == []


def test_gmail_profile_context_includes_google_identity_when_scope_allows(monkeypatch):
    session = AuthSession(token=token())
    session.token.scope = "https://www.googleapis.com/auth/gmail.metadata openid profile email"
    monkeypatch.setattr(
        gmail_client,
        "fetch_profile",
        lambda token: type("Profile", (), {"email_address": "gmail@example.com"})(),
    )
    monkeypatch.setattr(
        google_profile_client,
        "fetch_profile",
        lambda token: GoogleProfile(
            email="me@example.com",
            name="Menter Line",
            picture_url="https://example.com/me.jpg",
        ),
    )

    context = gmail_profile_context(session)

    assert context["account_email"] == "me@example.com"
    assert context["account_name"] == "Menter Line"
    assert context["account_picture_url"] == "https://example.com/me.jpg"


def test_scan_job_runs_to_completed_context(monkeypatch):
    with scan_workflow.lock:
        scan_workflow.jobs.clear()
    auth_service._sessions.clear()
    session_id, session = auth_service.create_session()
    session.token = token()

    monkeypatch.setattr(
        gmail_client,
        "search_messages",
        lambda token, **kwargs: GmailSearchResult(
            messages=[GmailMessageRef(id="m1", thread_id="t1")],
            result_size_estimate=1,
        ),
    )
    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: [
            GmailMessageMetadata(
                id="m1",
                thread_id="t1",
                label_ids=["INBOX"],
                internal_date=None,
                headers={"subject": "Job result"},
            )
        ],
    )

    job = scan_workflow.create_job(session_id, days=7, limit=5)
    scan_workflow.run_job(job.id)

    assert scan_workflow.jobs[job.id].status == "completed"
    assert scan_workflow.jobs[job.id].context["scan_messages"][0].subject == "Job result"


def test_scan_job_fragment_polls_until_result_is_ready():
    job = scan_workflow.create_job("session-id", days=7, limit=5)

    html = templates.env.get_template("fragments/scan_job.html").render(job=job)

    assert f'hx-get="/gmail/scan/status/{job.id}"' in html
    assert 'hx-trigger="load delay:1s"' in html
    assert "Starting metadata scan" in html


def test_scan_results_fragment_renders_metadata_only_samples():
    message = GmailMessageMetadata(
        id="m1",
        thread_id="t1",
        label_ids=["INBOX"],
        internal_date=None,
        headers={
            "from": "Sender <sender@example.com>",
            "subject": "Metadata sample",
            "date": "Wed, 17 Jun 2026 12:00:00 -0400",
        },
    )

    html = templates.env.get_template("fragments/scan_results.html").render(
        scan_error=None,
        scan_result_size=1,
        scan_days=7,
        scan_messages=[message],
    )

    assert "Metadata sample" in html
    assert "Sender &lt;sender@example.com&gt;" in html
    assert "metadata-only messages" in html


def test_organize_context_returns_label_proposals(monkeypatch):
    session = AuthSession(token=token())

    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: [
            GmailMessageMetadata(
                id="m1",
                thread_id="t1",
                label_ids=["INBOX"],
                internal_date=None,
                headers={"subject": "Receipt", "from": "store@example.com"},
            )
        ],
    )

    class FakeAIClient:
        def propose_labels(self, messages):
            return [
                LabelProposal(
                    message_id="m1",
                    proposed_labels=["Receipts"],
                    confidence=0.95,
                    reason="Store receipt.",
                    archive=True,
                )
            ]

    monkeypatch.setattr("app.workflows.build_ai_client", lambda settings: FakeAIClient())

    context = organize_workflow.organize_context(session, ["m1"])

    assert context["organize_error"] is None
    assert context["organize_proposals"][0].proposed_labels == ["Receipts"]
    assert context["organize_proposals"][0].archive is False
    assert context["auto_label_count"] == 1
    assert context["review_count"] == 0
    assert context["label_summary"][0].label == "Receipts"
    assert context["label_summary"][0].count == 1
    assert context["organize_messages"]["m1"].subject == "Receipt"


def test_organize_context_summarizes_only_high_confidence_labels(monkeypatch):
    session = AuthSession(token=token())
    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: [
            GmailMessageMetadata(
                id=message_id,
                thread_id=f"t{index}",
                label_ids=["INBOX"],
                internal_date=None,
                headers={"subject": f"Message {index}"},
            )
            for index, message_id in enumerate(message_ids, start=1)
        ],
    )

    class FakeAIClient:
        def propose_labels(self, messages):
            return [
                LabelProposal(
                    message_id="m1",
                    proposed_labels=["Accounts"],
                    confidence=0.91,
                    reason="Account alert.",
                    archive=False,
                ),
                LabelProposal(
                    message_id="m2",
                    proposed_labels=["Accounts", "Receipts"],
                    confidence=0.80,
                    reason="Account receipt.",
                    archive=True,
                ),
                LabelProposal(
                    message_id="m3",
                    proposed_labels=["Newsletters"],
                    confidence=0.70,
                    reason="Borderline newsletter.",
                    archive=True,
                ),
            ]

    monkeypatch.setattr("app.workflows.build_ai_client", lambda settings: FakeAIClient())

    context = organize_workflow.organize_context(session, ["m1", "m2", "m3"])

    assert context["auto_label_count"] == 2
    assert context["review_count"] == 1
    assert [(item.label, item.count) for item in context["label_summary"]] == [
        ("Accounts", 2),
        ("Receipts", 1),
    ]


def test_organize_context_sends_all_selected_messages(monkeypatch):
    session = AuthSession(token=token())
    seen_message_ids = []

    def fake_fetch_metadata(token, message_ids):
        seen_message_ids.extend(message_ids)
        return [
            GmailMessageMetadata(
                id=message_id,
                thread_id=f"t{index}",
                label_ids=["INBOX"],
                internal_date=None,
                headers={"subject": f"Message {index}"},
            )
            for index, message_id in enumerate(message_ids, start=1)
        ]

    monkeypatch.setattr(gmail_client, "fetch_messages_metadata", fake_fetch_metadata)
    monkeypatch.setattr(
        "app.workflows.build_ai_client",
        lambda settings: type(
            "FakeAIClient",
            (),
            {
                "propose_labels": lambda self, messages: [
                    LabelProposal(
                        message_id="m1",
                        proposed_labels=["Needs Review"],
                        confidence=0.7,
                        reason="Debug first message.",
                        archive=False,
                    )
                ]
            },
        )(),
    )

    organize_workflow.organize_context(session, ["m1", "m2", "m3"])

    assert seen_message_ids == ["m1", "m2", "m3"]


def test_organize_inbox_context_scans_then_proposes_labels(monkeypatch):
    session = AuthSession(token=token())
    search_kwargs = {}

    def fake_search_messages(token, **kwargs):
        search_kwargs.update(kwargs)
        return GmailSearchResult(
            messages=[
                GmailMessageRef(id="m1", thread_id="t1"),
                GmailMessageRef(id="m2", thread_id="t2"),
            ],
            result_size_estimate=2,
        )

    monkeypatch.setattr(gmail_client, "search_messages", fake_search_messages)
    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: [
            GmailMessageMetadata(
                id=message_id,
                thread_id=f"t{index}",
                label_ids=["INBOX"],
                internal_date=None,
                headers={"subject": f"Message {index}"},
            )
            for index, message_id in enumerate(message_ids, start=1)
        ],
    )

    class FakeAIClient:
        def propose_labels(self, messages):
            return [
                LabelProposal(
                    message_id=message.message_id,
                    proposed_labels=["Accounts"],
                    confidence=0.9,
                    reason="Account metadata.",
                    archive=False,
                )
                for message in messages
            ]

    monkeypatch.setattr("app.workflows.build_ai_client", lambda settings: FakeAIClient())

    context = organize_workflow.organize_inbox_context(session, days=14, limit=2)

    assert search_kwargs["label_ids"] == ["INBOX"]
    assert search_kwargs["max_results"] == 2
    assert context["auto_label_count"] == 2
    assert context["label_summary"][0].label == "Accounts"
    assert context["label_summary"][0].count == 2


def test_organize_context_shows_debug_error(monkeypatch):
    session = AuthSession(token=token())
    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: (_ for _ in ()).throw(ValueError("bad metadata")),
    )

    context = organize_workflow.organize_context(session, ["m1"])

    assert context["organize_error"] == (
        "Could not generate label proposals: ValueError: bad metadata"
    )


def test_organize_job_runs_to_completed_context(monkeypatch):
    with organize_workflow.lock:
        organize_workflow.jobs.clear()
    auth_service._sessions.clear()
    session_id, session = auth_service.create_session()
    session.token = token()
    monkeypatch.setattr(
        organize_workflow,
        "organize_context",
        lambda session, message_ids: {
            "organize_error": None,
            "organize_proposals": [
                LabelProposal(
                    message_id="m1",
                    proposed_labels=["Work"],
                    confidence=0.9,
                    reason="Work sender.",
                    archive=False,
                )
            ],
            "organize_messages": {},
        },
    )

    job = organize_workflow.create_job(session_id, message_ids=["m1"])
    organize_workflow.run_job(job.id)

    assert organize_workflow.jobs[job.id].status == "completed"
    assert organize_workflow.jobs[job.id].context["organize_proposals"][0].proposed_labels == ["Work"]
