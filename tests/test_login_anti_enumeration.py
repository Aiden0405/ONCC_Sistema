from types import SimpleNamespace

import pytest

from app import create_app
from app.blueprints.core.controllers import auth as auth_controller
from app.services.login_security import LoginSecurityService


class LoginQuery:
    def __init__(self, usuario):
        self.usuario = usuario

    def filter_by(self, **kwargs):
        return self

    def first(self):
        return self.usuario


class UsuarioActivo:
    estatus = True

    def check_password(self, password):
        return False


class UsuarioInactivo:
    estatus = False


@pytest.mark.parametrize(
    'usuario',
    [None, UsuarioActivo(), UsuarioInactivo()],
    ids=['correo-desconocido', 'clave-incorrecta', 'cuenta-inactiva'],
)
def test_login_failures_use_same_generic_message(monkeypatch, usuario):
    app = create_app()
    app.config.update({
        'TESTING': True,
        'WTF_CSRF_ENABLED': False,
    })
    monkeypatch.setattr(
        auth_controller,
        'Usuario',
        SimpleNamespace(query=LoginQuery(usuario)),
    )
    intentos_registrados = []
    monkeypatch.setattr(LoginSecurityService, 'esta_limitado', lambda *_: False)
    monkeypatch.setattr(
        LoginSecurityService,
        'registrar_fallo',
        lambda ip, correo: intentos_registrados.append((ip, correo)),
    )

    response = app.test_client().post('/auth/login', data={
        'correo': 'persona@example.org',
        'password': 'AdminONCC2024*',
    })

    assert response.status_code == 200
    assert b'Credenciales inv\xc3\xa1lidas. Verifique correo y contrase\xc3\xb1a.' in response.data
    assert b'no est\xc3\xa1 registrado' not in response.data
    assert b'inactivo' not in response.data
    assert b'contrase\xc3\xb1a es incorrecta' not in response.data
    assert intentos_registrados == [('127.0.0.1', 'persona@example.org')]


def test_login_rate_limit_returns_429_before_recaptcha(monkeypatch):
    app = create_app()
    app.config.update({
        'TESTING': True,
        'WTF_CSRF_ENABLED': False,
    })
    monkeypatch.setattr(LoginSecurityService, 'esta_limitado', lambda *_: True)
    monkeypatch.setattr(
        auth_controller,
        '_recaptcha_valido',
        lambda: pytest.fail('reCAPTCHA should not run after the login limit is reached'),
    )

    response = app.test_client().post('/auth/login', data={
        'correo': 'persona@example.org',
        'password': 'AdminONCC2024*',
    })

    assert response.status_code == 429
    assert 'Demasiados intentos' in response.get_data(as_text=True)
