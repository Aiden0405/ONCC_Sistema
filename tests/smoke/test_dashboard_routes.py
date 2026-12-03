import pytest

from app import create_app

pytestmark = pytest.mark.smoke


def test_dashboard_urls_remain_registered_and_require_login():
    app = create_app()
    client = app.test_client()

    dashboard_routes = {
        rule.rule: rule.endpoint
        for rule in app.url_map.iter_rules()
        if rule.endpoint == 'dashboard.index'
    }

    assert set(dashboard_routes) == {'/sistema', '/dashboard', '/monitoreo'}
    assert 'dashboard' in app.blueprints
    for path in dashboard_routes:
        response = client.get(path)
        assert response.status_code == 302
        assert '/auth/login' in response.location
