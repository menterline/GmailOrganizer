from datetime import UTC, datetime, timedelta

from app.gmail_auth import AuthService, AuthSession, OAuthToken


def test_oauth_token_reports_expired_with_clock_skew():
    token = OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(seconds=30),
    )

    assert token.is_expired()


def test_oauth_token_reports_active_beyond_clock_skew():
    token = OAuthToken(
        access_token="access-token",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )

    assert not token.is_expired()


def test_auth_service_connection_context_requires_reconnect_for_expired_token():
    session = AuthSession(
        token=OAuthToken(
            access_token="access-token",
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        ),
    )

    context = AuthService().connection_context(session, configured=True)

    assert context["gmail_connected"] is False
    assert context["connection_title"] == "Reconnect Gmail"
