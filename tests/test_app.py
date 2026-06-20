from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.app_context import settings
from app.gmail_auth import GMAIL_METADATA_SCOPE, GMAIL_MODIFY_SCOPE, GOOGLE_IDENTITY_SCOPES, OAuthToken
from app.gmail_auth import auth_service
from app.gmail_client import gmail_client
from app.main import app


@pytest.fixture
def client(monkeypatch):
    auth_service._sessions.clear()
    monkeypatch.setattr(settings, "google_oauth_client_id", None)
    monkeypatch.setattr(settings, "google_oauth_client_secret", None)
    monkeypatch.setattr(
        settings,
        "google_oauth_redirect_uri",
        "http://localhost:8000/auth/google/callback",
    )
    with TestClient(app) as test_client:
        yield test_client
    auth_service._sessions.clear()


def test_health_route_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_settings_include_google_oauth_fields():
    assert hasattr(settings, "google_oauth_client_id")
    assert hasattr(settings, "google_oauth_client_secret")
    assert hasattr(settings, "google_oauth_redirect_uri")


def test_dashboard_renders_initial_gmail_state(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "Gmail Organizer" in response.text
    assert "Disconnected" in response.text
    assert "Connect Gmail" in response.text
    assert "Organize inbox" in response.text
    assert "Did I miss anything?" in response.text


def test_dashboard_enables_google_login_when_oauth_is_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")

    response = client.get("/")

    assert response.status_code == 200
    assert 'href="/auth/google/start"' in response.text
    assert "requests Gmail label access and basic Google profile info" in response.text


def test_google_start_redirects_to_google_and_sets_session_cookie(client, monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")

    response = client.get("/auth/google/start", follow_redirects=False)

    assert response.status_code == 303
    assert settings.session_cookie_name in response.cookies

    location = response.headers["location"]
    parsed = urlparse(location)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["client-id"]
    assert query["redirect_uri"] == [settings.google_oauth_redirect_uri]
    assert query["response_type"] == ["code"]
    assert query["scope"] == [" ".join((GMAIL_MODIFY_SCOPE, *GOOGLE_IDENTITY_SCOPES))]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert query["state"][0]


def test_callback_stores_token_in_memory_and_never_in_response_cookie(
    client,
    monkeypatch,
):
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")
    start_response = client.get("/auth/google/start", follow_redirects=False)
    state = parse_qs(urlparse(start_response.headers["location"]).query)["state"][0]

    def fake_exchange_code(oauth_settings, code):
        assert oauth_settings.google_oauth_client_id == "client-id"
        assert code == "auth-code"
        return OAuthToken(
            access_token="access-token",
            refresh_token="refresh-token",
            scope=GMAIL_METADATA_SCOPE,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )

    monkeypatch.setattr(auth_service, "exchange_code", fake_exchange_code)
    monkeypatch.setattr(gmail_client, "fetch_unread_count", lambda token: 42)
    monkeypatch.setattr(
        gmail_client,
        "fetch_profile",
        lambda token: type("Profile", (), {"email_address": "me@example.com"})(),
    )

    callback_response = client.get(
        f"/auth/google/callback?code=auth-code&state={state}",
        follow_redirects=False,
    )
    dashboard_response = client.get("/")

    assert callback_response.status_code == 303
    assert "access-token" not in callback_response.headers.get("set-cookie", "")
    assert "Connected" in dashboard_response.text
    assert "Gmail label access is active" in dashboard_response.text
    assert "Disconnect" in dashboard_response.text
    assert ">42<" in dashboard_response.text
    assert "me@example.com" in dashboard_response.text


def test_callback_can_validate_state_from_oauth_cookie_if_session_was_lost(
    client,
    monkeypatch,
):
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")
    start_response = client.get("/auth/google/start", follow_redirects=False)
    state = parse_qs(urlparse(start_response.headers["location"]).query)["state"][0]
    auth_service._sessions.clear()

    monkeypatch.setattr(
        auth_service,
        "exchange_code",
        lambda oauth_settings, code: OAuthToken(
            access_token="access-token",
            scope=GMAIL_METADATA_SCOPE,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
    )
    monkeypatch.setattr(gmail_client, "fetch_unread_count", lambda token: 42)
    monkeypatch.setattr(
        gmail_client,
        "fetch_profile",
        lambda token: type("Profile", (), {"email_address": "me@example.com"})(),
    )

    callback_response = client.get(
        f"/auth/google/callback?code=auth-code&state={state}",
        follow_redirects=False,
    )
    dashboard_response = client.get("/")

    assert callback_response.status_code == 303
    assert "Connected" in dashboard_response.text


def test_unread_count_fetches_gmail_unread_label(client, monkeypatch):
    session_id, session = auth_service.create_session()
    session.token = OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    client.cookies.set(settings.session_cookie_name, session_id)
    monkeypatch.setattr(
        gmail_client,
        "fetch_unread_count",
        lambda token: 42,
    )

    response = client.get("/gmail/unread-count")

    assert response.status_code == 200
    assert "Unread email" in response.text
    assert ">42<" in response.text


def test_unread_count_requires_connected_gmail_session(client):
    response = client.get("/gmail/unread-count")

    assert response.status_code == 200
    assert "Unread email" in response.text
    assert ">--<" in response.text


def test_callback_rejects_state_mismatch(client, monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")
    client.get("/auth/google/start", follow_redirects=False)

    response = client.get(
        "/auth/google/callback?code=auth-code&state=wrong",
        follow_redirects=False,
    )
    dashboard_response = client.get("/")

    assert response.status_code == 303
    assert "Auth error" in dashboard_response.text
    assert "could not be verified" in dashboard_response.text


def test_logout_discards_in_memory_session(client, monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")
    start_response = client.get("/auth/google/start", follow_redirects=False)
    state = parse_qs(urlparse(start_response.headers["location"]).query)["state"][0]
    monkeypatch.setattr(
        auth_service,
        "exchange_code",
        lambda oauth_settings, code: OAuthToken(
            access_token="access-token",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
    )
    client.get(f"/auth/google/callback?code=auth-code&state={state}", follow_redirects=False)

    response = client.post("/auth/logout", follow_redirects=False)
    dashboard_response = client.get("/")

    assert response.status_code == 303
    assert "Disconnected" in dashboard_response.text
    assert "Gmail is not connected yet." in dashboard_response.text
