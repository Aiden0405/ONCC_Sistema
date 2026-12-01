import pytest
from flask_login import login_user
from werkzeug.exceptions import Forbidden

pytestmark = [pytest.mark.unit, pytest.mark.security]

from app import create_app
from app.blueprints.core.controllers.roles import _normalizar_nombre_rol
from app.blueprints.mapas.controllers import climaticos


class AuthenticatedUser:
    is_authenticated = True
    is_active = True

    def get_id(self):
        return 'test-user'


@pytest.mark.parametrize(
    'nombre',
    ['Director Regional', 'Superusuario', 'Super Usuario', ' SUPERUSUARIO '],
)
def test_reserved_superuser_names_cannot_be_assigned_to_roles(nombre):
    app = create_app()
    with app.app_context():
        with pytest.raises(ValueError, match='reservado'):
            _normalizar_nombre_rol(nombre)


def test_climatic_record_routes_require_action_permissions(monkeypatch):
    app = create_app()
    app.config.update({
        'TESTING': True,
        'WTF_CSRF_ENABLED': False,
    })
    requested_permissions = []

    def deny_permission(permission):
        requested_permissions.append(permission)
        raise Forbidden()

    monkeypatch.setattr(climaticos, 'verificar_permiso_dinamico', deny_permission)
    routes = [
        ('/mapas-climaticos/registrar-mes', 'POST', 'registrar_mapas_climaticos'),
        ('/mapas-climaticos/cargar-mes', 'GET', 'ver_mapas_climaticos'),
        ('/mapas-climaticos/actualizar-mes', 'POST', 'editar_mapas_climaticos'),
        ('/mapas-climaticos/eliminar-mes', 'POST', 'eliminar_mapas_climaticos'),
    ]

    for path, method, expected_permission in routes:
        with app.test_request_context(path, method=method):
            login_user(AuthenticatedUser())
            response = app.full_dispatch_request()

        assert response.status_code == 403
        assert requested_permissions[-1] == expected_permission

    assert requested_permissions == [permission for _, _, permission in routes]
