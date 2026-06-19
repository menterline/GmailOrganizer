from datetime import UTC, datetime, timedelta

from app.gmail_auth import AuthSession, OAuthToken
from app.gmail_client import GmailMessageMetadata, GmailMessageRef, GmailSearchResult
from app.ai_client import LabelProposal
from app.main import (
    auth_service,
    create_scan_job,
    create_organize_job,
    gmail_client,
    inbox_scan_context,
    organize_context,
    run_scan_job,
    run_organize_job,
    scan_jobs,
    scan_jobs_lock,
    organize_jobs,
    organize_jobs_lock,
    templates,
)


def token() -> OAuthToken:
    return OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def test_inbox_scan_context_fetches_metadata_samples(monkeypatch):
    session = AuthSession(token=token())

    monkeypatch.setattr(
        gmail_client,
        "search_messages",
        lambda token, **kwargs: GmailSearchResult(
            messages=[
                GmailMessageRef(id="m1", thread_id="t1"),
                GmailMessageRef(id="m2", thread_id="t2"),
            ],
            result_size_estimate=12,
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
                headers={
                    "from": "Sender <sender@example.com>",
                    "subject": "Hello",
                    "date": "Wed, 17 Jun 2026 12:00:00 -0400",
                },
            )
        ],
    )

    context = inbox_scan_context(session, days=7, limit=5)

    assert context["scan_error"] is None
    assert context["scan_result_size"] == 12
    assert len(context["scan_messages"]) == 1
    assert context["scan_messages"][0].subject == "Hello"


def test_inbox_scan_context_requires_connected_session():
    context = inbox_scan_context(None)

    assert context["scan_error"] == "Connect Gmail before scanning the inbox."
    assert context["scan_messages"] == []


def test_inbox_scan_context_rejects_expired_token():
    session = AuthSession(
        token=OAuthToken(
            access_token="access-token",
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        ),
    )

    context = inbox_scan_context(session)

    assert context["scan_error"] == "Gmail access expired. Reconnect Gmail before scanning the inbox."
    assert context["scan_messages"] == []


def test_scan_job_runs_to_completed_context(monkeypatch):
    with scan_jobs_lock:
        scan_jobs.clear()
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

    job = create_scan_job(session_id, days=7, limit=5)
    run_scan_job(job.id)

    assert scan_jobs[job.id].status == "completed"
    assert scan_jobs[job.id].context["scan_messages"][0].subject == "Job result"


def test_scan_job_fragment_polls_until_result_is_ready():
    job = create_scan_job("session-id", days=7, limit=5)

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
    assert "metadata-only samples" in html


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

    monkeypatch.setattr("app.main.build_ai_client", lambda settings: FakeAIClient())

    context = organize_context(session, ["m1"])

    assert context["organize_error"] is None
    assert context["organize_proposals"][0].proposed_labels == ["Receipts"]
    assert context["organize_messages"]["m1"].subject == "Receipt"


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
        "app.main.build_ai_client",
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

    organize_context(session, ["m1", "m2", "m3"])

    assert seen_message_ids == ["m1", "m2", "m3"]


def test_organize_context_shows_debug_error(monkeypatch):
    session = AuthSession(token=token())
    monkeypatch.setattr(
        gmail_client,
        "fetch_messages_metadata",
        lambda token, message_ids: (_ for _ in ()).throw(ValueError("bad metadata")),
    )

    context = organize_context(session, ["m1"])

    assert context["organize_error"] == (
        "Could not generate label proposals: ValueError: bad metadata"
    )


def test_organize_job_runs_to_completed_context(monkeypatch):
    with organize_jobs_lock:
        organize_jobs.clear()
    auth_service._sessions.clear()
    session_id, session = auth_service.create_session()
    session.token = token()
    monkeypatch.setattr(
        "app.main.organize_context",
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

    job = create_organize_job(session_id, message_ids=["m1"])
    run_organize_job(job.id)

    assert organize_jobs[job.id].status == "completed"
    assert organize_jobs[job.id].context["organize_proposals"][0].proposed_labels == ["Work"]
