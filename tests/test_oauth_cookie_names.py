from app.main import oauth_session_cookie_name, oauth_state_cookie_name, settings


def test_oauth_helper_cookie_names_are_scoped_to_session_cookie_name():
    assert oauth_state_cookie_name() == f"{settings.session_cookie_name}_oauth_state"
    assert oauth_session_cookie_name() == f"{settings.session_cookie_name}_oauth_session"
