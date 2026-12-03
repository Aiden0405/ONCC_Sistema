import hashlib
from types import SimpleNamespace

import pytest

from app import create_app, db
from app.services import gestor_sesion

pytestmark = [pytest.mark.unit, pytest.mark.security]


class ResetQuery:
    def __init__(self, result=None):
        self.result = result
        self.filters = []

    def filter_by(self, **filters):
        self.filters.append(filters)
        return self

    def delete(self):
        return 0

    def first(self):
        return self.result


def test_password_reset_stores_only_a_hash_of_the_returned_token(monkeypatch):
    app = create_app()
    user = SimpleNamespace(id=12, id_usuario=12)
    stored_records = []
    reset_query = ResetQuery()

    class ResetRecord:
        query = reset_query

        def __init__(self, **values):
            self.values = values

    monkeypatch.setattr(
        gestor_sesion,
        'Usuario',
        SimpleNamespace(
            query=ResetQuery(user),
        ),
    )
    monkeypatch.setattr(gestor_sesion, 'PasswordReset', ResetRecord)
    monkeypatch.setattr(db.session, 'add', stored_records.append)
    monkeypatch.setattr(db.session, 'commit', lambda: None)
    monkeypatch.setattr(gestor_sesion.BitacoraService, 'registrar', lambda *_args: None)

    with app.app_context():
        token = gestor_sesion.GestorSesion().solicitar_recuperacion(
            'persona@example.org'
        )

    assert token
    assert stored_records[0].values['token'] == hashlib.sha256(
        token.encode('utf-8')
    ).hexdigest()
    assert stored_records[0].values['token'] != token


def test_password_reset_lookup_hashes_token_before_querying(monkeypatch):
    app = create_app()
    user = SimpleNamespace(
        id_usuario=12,
        set_password=lambda password: setattr(user, 'password', password)
    )
    reset = SimpleNamespace(usuario=user, usado=False, is_valid=lambda: True)
    reset_query = ResetQuery(reset)

    class ResetRecord:
        query = reset_query

    monkeypatch.setattr(gestor_sesion, 'PasswordReset', ResetRecord)
    monkeypatch.setattr(db.session, 'commit', lambda: None)
    monkeypatch.setattr(gestor_sesion.BitacoraService, 'registrar', lambda *_args: None)
    token = 'random-recovery-token'

    with app.app_context():
        assert gestor_sesion.GestorSesion().confirmar_restauracion(
            token,
            'ClaveNuevaSegura2026*',
        )

    assert reset_query.filters == [{
        'token': hashlib.sha256(token.encode('utf-8')).hexdigest()
    }]
    assert reset.usado is True
    assert user.password == 'ClaveNuevaSegura2026*'
