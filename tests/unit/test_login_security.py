from types import SimpleNamespace

import pytest
from sqlalchemy import column

pytestmark = [pytest.mark.unit, pytest.mark.security]

from app import create_app
from app.services import login_security


def test_login_page_has_accessible_password_visibility_toggle():
    app = create_app()
    app.config['WTF_CSRF_ENABLED'] = False

    response = app.test_client().get('/auth/login')

    assert response.status_code == 200
    assert b'data-password-toggle="login-password"' in response.data
    assert b'aria-label="Mostrar contrase\xc3\xb1a"' in response.data
    assert b'class="hidden absolute inset-y-0 right-0' in response.data


class RecentAttemptsQuery:
    def __init__(self, counts):
        self.counts = iter(counts)

    def filter_by(self, **kwargs):
        return self

    def filter(self, *criteria):
        return self

    def count(self):
        return next(self.counts)


@pytest.mark.parametrize(
    ('counts', 'limited'),
    [
        ([19, 4], False),
        ([19, 5], True),
        ([20], True),
    ],
)
def test_login_limit_uses_ip_and_ip_account_attempt_counts(monkeypatch, counts, limited):
    app = create_app()
    fake_model = SimpleNamespace(
        query=RecentAttemptsQuery(counts),
        creado_en=column('creado_en'),
        detalle=column('detalle'),
    )
    monkeypatch.setattr(login_security, 'BitacoraTransaccion', fake_model)

    with app.app_context():
        assert login_security.LoginSecurityService.esta_limitado(
            '192.0.2.10', 'persona@example.org'
        ) is limited


def test_failed_login_audit_stores_only_hmac_fingerprints(monkeypatch):
    app = create_app()
    registros = []
    commits = []
    monkeypatch.setattr(
        login_security.BitacoraService,
        'registrar',
        lambda *args: registros.append(args),
    )
    monkeypatch.setattr(
        login_security.db.session,
        'commit',
        lambda: commits.append(True),
    )

    with app.app_context():
        login_security.LoginSecurityService.registrar_fallo(
            '192.0.2.10', 'persona@example.org'
        )

    assert len(registros) == 1
    assert registros[0][:5] == (
        'autenticacion', 0, 'login_fallido', None, 'Sistema'
    )
    assert '192.0.2.10' not in registros[0][5]
    assert 'persona@example.org' not in registros[0][5]
    assert commits == [True]
