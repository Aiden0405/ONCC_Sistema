from types import SimpleNamespace

from flask_login import login_user

import pytest

from app import create_app, db
from app.blueprints.comunitario.controllers import formaciones

pytestmark = pytest.mark.unit


class AuthenticatedUser:
    is_authenticated = True
    is_active = True
    nombre_usuario = 'test-user'

    def get_id(self):
        return 'test-user'


def test_legacy_formacion_estado_route_accepts_controller_parameter(monkeypatch):
    app = create_app()
    app.config.update({
        'TESTING': True,
        'WTF_CSRF_ENABLED': False,
    })
    monkeypatch.setattr(formaciones, 'verificar_permiso_dinamico', lambda _: None)
    monkeypatch.setattr(
        formaciones,
        'Formacion',
        SimpleNamespace(
            query=SimpleNamespace(
                get_or_404=lambda _id: SimpleNamespace(
                    id_formacion=_id, tipo_actividad='FORMACION'
                )
            )
        ),
    )
    monkeypatch.setattr(formaciones.BitacoraService, 'registrar', lambda *_args: None)
    monkeypatch.setattr(db.session, 'commit', lambda: None)

    with app.test_request_context(
        '/formaciones/42/estado',
        method='POST',
        data={'estado': 'aprobado'},
    ):
        login_user(AuthenticatedUser())
        response = app.full_dispatch_request()

    assert response.status_code == 302
    assert response.location.endswith('/formaciones')
