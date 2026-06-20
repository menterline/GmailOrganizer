from datetime import UTC, date, datetime, timedelta

import httpx

from app.gmail_auth import OAuthToken
from app.gmail_client import GmailClient, GMAIL_API_URL


def response(status_code, *, json, url):
    return httpx.Response(
        status_code,
        json=json,
        request=httpx.Request("GET", url),
    )


def post_response(status_code, *, json, url):
    return httpx.Response(
        status_code,
        json=json,
        request=httpx.Request("POST", url),
    )


def token() -> OAuthToken:
    return OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def test_fetch_profile_reads_connected_email(monkeypatch):
    def fake_get(url, **kwargs):
        assert url == f"{GMAIL_API_URL}/users/me/profile"
        assert kwargs["headers"]["Authorization"] == "Bearer access-token"
        return response(
            200,
            json={
                "emailAddress": "me@example.com",
                "messagesTotal": 100,
                "threadsTotal": 80,
            },
            url=url,
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    profile = GmailClient().fetch_profile(token())

    assert profile.email_address == "me@example.com"
    assert profile.messages_total == 100
    assert profile.threads_total == 80


def test_fetch_labels_reads_existing_gmail_labels(monkeypatch):
    def fake_get(url, **kwargs):
        assert url == f"{GMAIL_API_URL}/users/me/labels"
        assert kwargs["params"] == {"fields": "labels(id,name,type)"}
        return response(
            200,
            json={
                "labels": [
                    {"id": "Label_1", "name": "Receipts", "type": "user"},
                    {"id": "INBOX", "name": "INBOX", "type": "system"},
                ],
            },
            url=url,
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    labels = GmailClient().fetch_labels(token())

    assert [label.name for label in labels] == ["Receipts", "INBOX"]


def test_create_label_posts_gmail_label(monkeypatch):
    def fake_post(url, **kwargs):
        assert url == f"{GMAIL_API_URL}/users/me/labels"
        assert kwargs["json"]["name"] == "Receipts"
        assert kwargs["params"] == {"fields": "id,name,type"}
        return post_response(
            200,
            json={"id": "Label_1", "name": "Receipts", "type": "user"},
            url=url,
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    label = GmailClient().create_label(token(), "Receipts")

    assert label.id == "Label_1"
    assert label.name == "Receipts"


def test_batch_add_label_modifies_messages(monkeypatch):
    def fake_post(url, **kwargs):
        assert url == f"{GMAIL_API_URL}/users/me/messages/batchModify"
        assert kwargs["json"] == {
            "ids": ["m1", "m2"],
            "addLabelIds": ["Label_1"],
        }
        return post_response(204, json={}, url=url)

    monkeypatch.setattr(httpx, "post", fake_post)

    GmailClient().batch_add_label(
        token(),
        message_ids=["m1", "m2"],
        label_id="Label_1",
    )


def test_fetch_unread_count_reads_unread_label(monkeypatch):
    def fake_get(url, **kwargs):
        assert url == f"{GMAIL_API_URL}/users/me/labels/UNREAD"
        assert kwargs["params"] == {"fields": "messagesUnread"}
        return response(200, json={"messagesUnread": 42}, url=url)

    monkeypatch.setattr(httpx, "get", fake_get)

    assert GmailClient().fetch_unread_count(token()) == 42


def test_search_messages_paginates_and_applies_time_range(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs["params"])
        assert url == f"{GMAIL_API_URL}/users/me/messages"
        if len(calls) == 1:
            return response(
                200,
                json={
                    "messages": [{"id": "m1", "threadId": "t1"}],
                    "nextPageToken": "next-page",
                    "resultSizeEstimate": 3,
                },
                url=url,
            )
        return response(
            200,
            json={
                "messages": [
                    {"id": "m2", "threadId": "t2"},
                    {"id": "m3", "threadId": "t3"},
                ],
                "resultSizeEstimate": 3,
            },
            url=url,
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    result = GmailClient().search_messages(
        token(),
        after=date(2026, 6, 1),
        before=date(2026, 6, 18),
        max_results=3,
    )

    assert [message.id for message in result.messages] == ["m1", "m2", "m3"]
    assert result.result_size_estimate == 3
    assert calls[0]["q"] == "after:2026/06/01 before:2026/06/18"
    assert calls[0]["maxResults"] == 3
    assert calls[1]["pageToken"] == "next-page"
    assert calls[1]["maxResults"] == 2


def test_search_messages_can_filter_by_label_without_gmail_query(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs["params"])
        assert url == f"{GMAIL_API_URL}/users/me/messages"
        return response(
            200,
            json={
                "messages": [{"id": "m1", "threadId": "t1"}],
                "resultSizeEstimate": 1,
            },
            url=url,
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    result = GmailClient().search_messages(
        token(),
        label_ids=["INBOX"],
        max_results=5,
    )

    assert [message.id for message in result.messages] == ["m1"]
    assert calls[0]["labelIds"] == ["INBOX"]
    assert "q" not in calls[0]


def test_search_messages_omits_query_for_metadata_only_scope(monkeypatch):
    calls = []
    metadata_token = token()
    metadata_token.scope = "https://www.googleapis.com/auth/gmail.metadata"

    def fake_get(url, **kwargs):
        calls.append(kwargs["params"])
        return response(
            200,
            json={"messages": [{"id": "m1", "threadId": "t1"}]},
            url=url,
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    GmailClient().search_messages(
        metadata_token,
        query="in:inbox after:2026/06/01",
        label_ids=["INBOX"],
        max_results=1,
    )

    assert calls[0]["labelIds"] == ["INBOX"]
    assert "q" not in calls[0]


def test_fetch_message_metadata_requests_headers_without_body_or_snippet(monkeypatch):
    def fake_get(url, **kwargs):
        assert url == f"{GMAIL_API_URL}/users/me/messages/message-id"
        assert kwargs["params"]["format"] == "metadata"
        assert kwargs["params"]["metadataHeaders"] == ["From", "To", "Subject", "Date"]
        assert "snippet" not in kwargs["params"]["fields"]
        assert "body" not in kwargs["params"]["fields"]
        return response(
            200,
            json={
                "id": "message-id",
                "threadId": "thread-id",
                "labelIds": ["INBOX", "UNREAD"],
                "internalDate": "1781740800000",
                "payload": {
                    "headers": [
                        {"name": "From", "value": "Sender <sender@example.com>"},
                        {"name": "Subject", "value": "Hello"},
                        {"name": "Date", "value": "Wed, 17 Jun 2026 12:00:00 -0400"},
                    ],
                },
            },
            url=url,
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    metadata = GmailClient().fetch_message_metadata(token(), "message-id")

    assert metadata.id == "message-id"
    assert metadata.thread_id == "thread-id"
    assert metadata.label_ids == ["INBOX", "UNREAD"]
    assert metadata.sender == "Sender <sender@example.com>"
    assert metadata.subject == "Hello"
    assert metadata.sent_at == "Wed, 17 Jun 2026 12:00:00 -0400"
