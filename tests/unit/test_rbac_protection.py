import pytest
from flask_login import login_user
from werkzeug.exceptions import Forbidden

pytestmark = [pytest.mark.unit, pytest.mark.security]

from app import create_app
from app.blueprints.core.controllers.roles import _normalizar_nombre_rol
from app.blueprints.mapas.controllers import climaticos, riesgo
from app.models.notificacion import Notificacion
from app.utils import authorization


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


@pytest.mark.parametrize(
    ('permission_name', 'expected'),
    [
        ('ver_mapas_riesgo', True),
        ('ver_mapas_climaticos', True),
        ('registrar_mapas_riesgo', False),
        ('editar_mapas_riesgo', False),
        ('eliminar_mapas_riesgo', False),
        ('registrar_mapas_climaticos', False),
        ('editar_mapas_climaticos', False),
        ('eliminar_mapas_climaticos', False),
        ('eliminar_elementos_mapa', False),
    ],
)
def test_legacy_geomatics_permission_is_read_only(permission_name, expected):
    app = create_app()

    class LegacyGeomaticsUser:
        is_authenticated = True
        is_active = True
        rol = 'Tecnico'
        permission_names = ['gestionar_geomatica']

        def get_id(self):
            return 'legacy-user'

        def has_permission(self, *permission_names):
            return bool(set(permission_names).intersection(self.permission_names))

    with app.test_request_context('/'):
        login_user(LegacyGeomaticsUser())
        assert authorization.has_permission(permission_name) is expected


@pytest.mark.parametrize(
    ('path', 'method'),
    [
        ('/geomatica/procesar', 'POST'),
        ('/geomatica/crear_mapa', 'POST'),
        ('/geomatica/mapas/7', 'DELETE'),
        ('/geomatica/mapas/7', 'PUT'),
        ('/geomatica/elementos/7', 'PUT'),
        ('/geomatica/elementos/7', 'DELETE'),
        ('/catalogo/crear', 'POST'),
        ('/catalogo/7', 'PUT'),
        ('/catalogo/7', 'DELETE'),
        ('/mapas-climaticos/procesar', 'POST'),
        ('/mapas-climaticos/7', 'DELETE'),
        ('/mapas-climaticos/7/actualizar', 'PUT'),
        ('/mapas-climaticos/registrar-mes', 'POST'),
        ('/mapas-climaticos/actualizar-mes', 'POST'),
        ('/mapas-climaticos/eliminar-mes', 'POST'),
    ],
)
def test_legacy_geomatics_permission_cannot_mutate_map_resources(path, method):
    app = create_app()
    app.config.update({'TESTING': True, 'WTF_CSRF_ENABLED': False})

    class LegacyGeomaticsUser:
        is_authenticated = True
        is_active = True
        rol = 'Tecnico'
        permission_names = ['gestionar_geomatica']

        def get_id(self):
            return 'legacy-user'

        def has_permission(self, *permission_names):
            return bool(set(permission_names).intersection(self.permission_names))

    with app.test_request_context(path, method=method):
        login_user(LegacyGeomaticsUser())
        response = app.full_dispatch_request()

    assert response.status_code == 403


@pytest.mark.parametrize(
    ('path', 'controller'),
    [
        ('/mapas-climaticos', climaticos),
        ('/geomatica/', riesgo),
    ],
)
def test_map_pages_render_for_read_only_role(monkeypatch, path, controller):
    app = create_app()

    class ReadOnlyMapUser:
        is_authenticated = True
        is_active = True
        id_usuario = 14
        id_rol = 4
        nombre_usuario = 'map-reader'
        rol = 'Tecnico'
        role = type('Role', (), {'nombre_rol': 'Tecnico'})()
        permission_names = ['ver_mapas_climaticos', 'ver_mapas_riesgo']

        def get_id(self):
            return str(self.id_usuario)

        def has_permission(self, *permission_names):
            return bool(set(permission_names).intersection(self.permission_names))

    class EmptyQuery:
        def filter(self, *_args, **_kwargs):
            return self

        def order_by(self, *_args, **_kwargs):
            return self

        def limit(self, *_args, **_kwargs):
            return self

        def all(self):
            return []

        def count(self):
            return 0

    monkeypatch.setattr(controller, 'verificar_permiso_dinamico', lambda _name: True)
    with app.app_context():
        monkeypatch.setattr(Notificacion, 'query', EmptyQuery())
        with app.test_request_context(path):
            login_user(ReadOnlyMapUser())
            response = app.full_dispatch_request()

    assert response.status_code == 200
