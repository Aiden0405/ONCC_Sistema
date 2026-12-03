import pytest

from app import create_app

pytestmark = [pytest.mark.smoke, pytest.mark.security]


def test_logout_is_post_only_and_requires_csrf_token():
    app = create_app()
    app.config['TESTING'] = True
    client = app.test_client()

    assert client.get('/auth/logout').status_code == 405
    assert client.post('/auth/logout').status_code == 400
