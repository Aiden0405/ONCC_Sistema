from types import SimpleNamespace

import pytest
from flask import get_flashed_messages
from sqlalchemy import column

pytestmark = [pytest.mark.unit, pytest.mark.security]

from app import create_app
from app.blueprints.core.controllers import auth as auth_controller
from app.services.login_security import LoginSecurityService


class LoginQuery:
    def __init__(self, usuario):
        self.usuario = usuario

    def filter_by(self, **kwargs):
        return self

    def filter(self, *_criteria):
        return self

    def first(self):
        return self.usuario


def test_reset_base_url_uses_canonical_host_in_production():
    app = create_app()
    app.config.update({
        'APP_ENV': 'production',
        'PUBLIC_BASE_URL': 'https://oncc.example.org',
        'TESTING': False,
    })

    with app.test_request_context('/', base_url='https://attacker.example'):
        assert auth_controller._url_base_publica() == 'https://oncc.example.org/'


def test_reset_base_url_fails_closed_without_production_configuration():
    app = create_app()
    app.config.update({
        'APP_ENV': 'production',
        'PUBLIC_BASE_URL': None,
        'TESTING': False,
    })

    with app.test_request_context('/', base_url='https://attacker.example'):
        assert auth_controller._url_base_publica() is None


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
        SimpleNamespace(query=LoginQuery(usuario), correo=column('correo')),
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


def test_recaptcha_rejects_non_object_json_response(monkeypatch):
    app = create_app()
    app.config.update({
        'TESTING': True,
        'RECAPTCHA_SECRET_KEY': 'test-secret',
        'RECAPTCHA_VERIFY_URL': 'https://captcha.example/verify',
    })
    monkeypatch.setattr(
        auth_controller.requests,
        'post',
        lambda *_args, **_kwargs: SimpleNamespace(
            ok=True,
            json=lambda: [],
        ),
    )

    with app.test_request_context(
        '/auth/login',
        method='POST',
        data={'g-recaptcha-response': 'test-response'},
    ):
        assert auth_controller._recaptcha_valido() is False


def test_password_reset_mail_failure_keeps_generic_response(monkeypatch):
    app = create_app()
    app.config.update({
        'TESTING': True,
        'WTF_CSRF_ENABLED': False,
    })
    usuario = SimpleNamespace(
        correo='persona@example.org',
        nombre_usuario='Persona',
    )
    monkeypatch.setattr(
        auth_controller,
        'Usuario',
        SimpleNamespace(query=LoginQuery(usuario), correo=column('correo')),
    )
    monkeypatch.setattr(
        auth_controller.gestor,
        'solicitar_recuperacion',
        lambda _correo: 'reset-token',
    )
    monkeypatch.setattr(
        auth_controller,
        'render_template',
        lambda template, **_kwargs: (
            'email body'
            if template == 'auth/correo_recuperacion.html'
            else ' '.join(get_flashed_messages())
        ),
    )

    def fail_sending(_message):
        raise OSError('mail unavailable')

    monkeypatch.setattr(auth_controller.mail, 'send', fail_sending)
    response = app.test_client().post(
        '/auth/recuperar',
        data={'correo': usuario.correo},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert 'Si el correo institucional se encuentra registrado' in response.get_data(
        as_text=True
    )
    assert 'inconveniente' not in response.get_data(as_text=True)
