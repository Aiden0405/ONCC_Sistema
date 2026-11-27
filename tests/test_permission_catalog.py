import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask_login import login_user
from sqlalchemy import Column, Integer, MetaData, Table, func, inspect, or_

from app import create_app, db
from app.blueprints.core.controllers import roles


class AuthenticatedUser:
    is_authenticated = True
    is_active = True
    id_usuario = 14
    nombre_usuario = 'operator'

    def get_id(self):
        return str(self.id_usuario)


@pytest.mark.parametrize(
    'code',
    ['BAD-slug', '1invalid', 'ab', 'contains space', 'gestionar_usuarios'],
)
def test_permission_catalog_rejects_invalid_or_reserved_codes(code):
    with pytest.raises(ValueError):
        roles._normalizar_codigo_permiso(code)


def test_permission_catalog_normalizes_valid_code():
    assert roles._normalizar_codigo_permiso('  Consultar_Informes  ') == 'consultar_informes'


def test_module_name_generates_readable_key():
    assert roles._crear_clave_modulo('Mapa de riesgo') == 'mapa_de_riesgo'


def test_module_create_saves_plain_functional_name(monkeypatch):
    app = create_app()
    registered = []
    audit_events = []

    class FakeModule:
        nombre = 'nombre'
        clave = 'clave'
        id_modulo_sistema = 'id_modulo_sistema'
        query = SimpleNamespace(
            filter=lambda *_args: SimpleNamespace(first=lambda: None)
        )

        def __init__(self, **values):
            self.__dict__.update(values)
            self.id_modulo_sistema = None

    class FakeSession:
        def add(self, value):
            registered.append(value)

        def flush(self):
            registered[-1].id_modulo_sistema = 48

        def commit(self):
            pass

        def rollback(self):
            raise AssertionError('unexpected rollback')

    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(roles, 'ModuloSistema', FakeModule)
    monkeypatch.setattr(
        roles,
        'db',
        SimpleNamespace(func=func, session=FakeSession()),
    )
    monkeypatch.setattr(roles, 'or_', or_)
    monkeypatch.setattr(
        roles,
        'registrar_accion',
        lambda *args, **kwargs: audit_events.append((args, kwargs)),
    )

    with app.test_request_context(
        '/admin/modulos/nuevo',
        method='POST',
        data={
            'nombre': 'Mapa de riesgo',
            'descripcion': 'Gestión de mapas de riesgo.',
        },
    ):
        login_user(AuthenticatedUser())
        response = roles.modulo_nuevo()

    assert response.status_code == 302
    assert registered[0].nombre == 'Mapa de riesgo'
    assert registered[0].clave == 'mapa_de_riesgo'
    assert audit_events[0][0][2] == 'Crear'


def test_permission_catalog_protects_integrated_permissions():
    assert roles._permiso_sistema('ver_usuarios')
    assert roles._permiso_sistema('gestionar_usuarios')
    assert not roles._permiso_sistema('consultar_informes')


def test_custom_permission_is_available_in_role_assignment_matrix(monkeypatch):
    app = create_app()
    custom_permission = SimpleNamespace(
        id_modulo=900,
        nombre_modulo='consultar_informes',
    )
    module = SimpleNamespace(
        id_modulo_sistema=45,
        clave='informes',
        nombre='Informes',
    )
    module_permission = SimpleNamespace(
        id_modulo_sistema=45,
        id_modulo=900,
        accion='leer',
    )
    role = SimpleNamespace(
        id_rol=7,
        nombre_rol='Operador',
        permissions=[],
    )
    captured = {}
    permission_query = SimpleNamespace(
        order_by=lambda *_args: SimpleNamespace(all=lambda: [custom_permission])
    )
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(query=permission_query, nombre_modulo='nombre_modulo'),
    )
    monkeypatch.setattr(
        roles,
        'ModuloSistema',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(all=lambda: [module])
            ),
            nombre='nombre',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloPermiso',
        SimpleNamespace(query=SimpleNamespace(all=lambda: [module_permission])),
    )
    monkeypatch.setattr(
        roles,
        'Role',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: role)),
    )
    monkeypatch.setattr(roles, 'is_superuser_role', lambda _name: False)
    monkeypatch.setattr(
        roles,
        'render_template',
        lambda _template, **context: captured.update(context) or 'rendered',
    )

    with app.test_request_context('/admin/roles/7/permisos'):
        login_user(AuthenticatedUser())
        response = roles.rol_gestionar_permisos(7)

    assert response == 'rendered'
    assert captured['matriz'][0][0] == 'informes'
    assert captured['matriz'][0][2] == [('leer', custom_permission)]


def test_permission_create_registers_auditable_custom_code(monkeypatch):
    app = create_app()
    registered = []
    audit_events = []

    class FakePermission:
        query = SimpleNamespace(
            filter_by=lambda **_filters: SimpleNamespace(first=lambda: None)
        )

        def __init__(self, nombre, descripcion):
            self.id_modulo = 901
            self.nombre_modulo = nombre
            self.descripcion_modulo = descripcion

    module = SimpleNamespace(id_modulo_sistema=47, nombre='Informes')

    class FakeModulePermission:
        def __init__(self, **values):
            self.values = values

    class FakeSession:
        def add(self, permission):
            registered.append(permission)

        def flush(self):
            pass

        def commit(self):
            pass

        def rollback(self):
            raise AssertionError('unexpected rollback')

    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(roles, 'Permission', FakePermission)
    monkeypatch.setattr(
        roles,
        'ModuloSistema',
        SimpleNamespace(query=SimpleNamespace(get=lambda _id: module)),
    )
    monkeypatch.setattr(roles, 'ModuloPermiso', FakeModulePermission)
    monkeypatch.setattr(roles, 'db', SimpleNamespace(session=FakeSession()))
    monkeypatch.setattr(
        roles,
        'registrar_accion',
        lambda *args, **kwargs: audit_events.append((args, kwargs)),
    )

    with app.test_request_context(
        '/admin/permisos/nuevo',
        method='POST',
        data={
            'nombre': 'consultar_informes',
            'descripcion': 'Permite consultar informes institucionales.',
            'id_modulo_sistema': '47',
            'accion': 'leer',
        },
    ):
        login_user(AuthenticatedUser())
        response = roles.permiso_nuevo()

    assert response.status_code == 302
    assert registered[0].nombre_modulo == 'consultar_informes'
    assert registered[1].values == {
        'id_modulo_sistema': 47,
        'id_modulo': 901,
        'accion': 'leer',
    }
    assert audit_events[0][0][2] == 'Crear'


@pytest.mark.parametrize(
    ('name', 'role_reference', 'override_reference', 'can_delete'),
    [
        ('ver_usuarios', None, None, False),
        ('consultar_informes', object(), None, False),
        ('consultar_informes', None, None, True),
    ],
)
def test_permission_delete_protects_integrated_or_assigned_entries(
    monkeypatch, name, role_reference, override_reference, can_delete
):
    app = create_app()
    permission = SimpleNamespace(id_modulo=902, nombre_modulo=name)
    deleted = []

    class FakeSession:
        def delete(self, value):
            deleted.append(value)

        def commit(self):
            pass

        def rollback(self):
            raise AssertionError('unexpected rollback')

    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(
            query=SimpleNamespace(get_or_404=lambda _id: permission)
        ),
    )
    monkeypatch.setattr(
        roles,
        'Permiso',
        SimpleNamespace(
            query=SimpleNamespace(
                filter_by=lambda **_filters: SimpleNamespace(
                    first=lambda: role_reference
                )
            )
        ),
    )
    monkeypatch.setattr(
        roles,
        'UserPermissionOverride',
        SimpleNamespace(
            query=SimpleNamespace(
                filter_by=lambda **_filters: SimpleNamespace(
                    first=lambda: override_reference
                )
            )
        ),
    )
    monkeypatch.setattr(roles, 'db', SimpleNamespace(session=FakeSession()))
    monkeypatch.setattr(roles, 'registrar_accion', lambda *_args, **_kwargs: None)

    with app.test_request_context(
        '/admin/permisos/902/eliminar',
        method='POST',
    ):
        login_user(AuthenticatedUser())
        response = roles.permiso_eliminar(902)

    assert response.status_code == 302
    assert bool(deleted) is can_delete


def test_catalog_migration_creates_tables_in_security_bind():
    class IsolatedConfig:
        SECRET_KEY = 'test-secret-key'
        SQLALCHEMY_DATABASE_URI = 'sqlite://'
        SQLALCHEMY_BINDS = {'seguridad': 'sqlite://'}
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        WTF_CSRF_ENABLED = False

    app = create_app(IsolatedConfig)
    migration_path = (
        Path(__file__).parents[1]
        / 'migrations'
        / 'versions'
        / 'd6e7f8a9b0c1_catalogo_modulos_sistema.py'
    )
    spec = importlib.util.spec_from_file_location('module_catalog_migration', migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        security_engine = db.engines['seguridad']
        Table(
            'modulos',
            MetaData(),
            Column('id_modulo', Integer, primary_key=True),
        ).create(security_engine)

        migration.upgrade()

        table_names = set(inspect(security_engine).get_table_names())
        assert {'modulos_sistema', 'modulo_permiso'} <= table_names
