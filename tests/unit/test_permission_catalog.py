from types import SimpleNamespace

import pytest
from flask_login import login_user
from markupsafe import escape
from sqlalchemy import func, or_

from app import create_app, db
from app.blueprints.core.controllers import roles

pytestmark = pytest.mark.unit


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


def test_formaciones_and_sensibilizaciones_share_one_role_matrix_section(monkeypatch):
    app = create_app()
    modules = [
        SimpleNamespace(id_modulo_sistema=45, clave='formaciones', nombre='Formaciones'),
        SimpleNamespace(id_modulo_sistema=46, clave='sensibilizaciones', nombre='Sensibilizaciones'),
    ]
    module_actions = {
        'formaciones': {
            'leer': 'ver_formaciones',
            'crear': 'registrar_formaciones',
            'actualizar': 'editar_formaciones',
            'eliminar': 'eliminar_formaciones',
            'cambiar_estado': 'cambiar_estado_formaciones',
            'reportes': 'reportes_formaciones',
        },
        'sensibilizaciones': {
            'leer': 'ver_sensibilizaciones',
            'crear': 'registrar_sensibilizaciones',
            'actualizar': 'editar_sensibilizaciones',
            'eliminar': 'eliminar_sensibilizaciones',
            'cambiar_estado': 'cambiar_estado_sensibilizaciones',
            'reportes': 'reportes_sensibilizaciones',
        },
    }
    permissions = []
    module_permissions = []
    permission_id = 900
    for module in modules:
        for action, permission_name in module_actions[module.clave].items():
            permission = SimpleNamespace(
                id_modulo=permission_id,
                nombre_modulo=permission_name,
            )
            permissions.append(permission)
            module_permissions.append(SimpleNamespace(
                id_modulo_sistema=module.id_modulo_sistema,
                id_modulo=permission_id,
                accion=action,
            ))
            permission_id += 1

    role = SimpleNamespace(id_rol=7, nombre_rol='Operador', permissions=[])
    captured = {}
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(all=lambda: permissions)
            ),
            nombre_modulo='nombre_modulo',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloSistema',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(all=lambda: modules)
            ),
            nombre='nombre',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloPermiso',
        SimpleNamespace(query=SimpleNamespace(all=lambda: module_permissions)),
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
    assert len(captured['matriz']) == 1
    module_key, module, assigned_permissions = captured['matriz'][0]
    assert module_key == 'formaciones_sensibilizaciones'
    assert module['label'] == 'Formaciones y sensibilizaciones'
    assert {permission.nombre_modulo for _, permission in assigned_permissions} == {
        name
        for permissions_by_action in module_actions.values()
        for name in permissions_by_action.values()
    }
    assert {action for action, _ in assigned_permissions} == {
        f'{module_name}_{action}'
        for module_name, permissions_by_action in module_actions.items()
        for action in permissions_by_action
    }


def test_legacy_generic_maps_module_is_not_shown_in_role_matrix(monkeypatch):
    app = create_app()
    legacy_permissions = [
        SimpleNamespace(id_modulo=901, nombre_modulo='ver_mapas'),
        SimpleNamespace(id_modulo=902, nombre_modulo='gestionar_geomatica'),
        SimpleNamespace(id_modulo=903, nombre_modulo='ver_mapas_riesgo'),
    ]
    modules = [
        SimpleNamespace(id_modulo_sistema=47, clave='mapas', nombre='Mapas'),
        SimpleNamespace(
            id_modulo_sistema=48,
            clave='mapas_riesgo',
            nombre='Mapas de Riesgo',
        ),
    ]
    module_permissions = [
        SimpleNamespace(id_modulo_sistema=47, id_modulo=901, accion='leer'),
        SimpleNamespace(id_modulo_sistema=47, id_modulo=902, accion='administrar'),
        SimpleNamespace(id_modulo_sistema=47, id_modulo=903, accion='leer'),
        SimpleNamespace(id_modulo_sistema=48, id_modulo=903, accion='leer'),
    ]
    role = SimpleNamespace(id_rol=7, nombre_rol='Operador', permissions=[])
    captured = {}

    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(
                    all=lambda: legacy_permissions
                )
            ),
            nombre_modulo='nombre_modulo',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloSistema',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(all=lambda: modules)
            ),
            nombre='nombre',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloPermiso',
        SimpleNamespace(query=SimpleNamespace(all=lambda: module_permissions)),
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
    assert all(module_key != 'mapas' for module_key, _, _ in captured['matriz'])
    assert any(module_key == 'mapas_riesgo' for module_key, _, _ in captured['matriz'])


def test_missing_read_permission_message_is_shown_on_matrix_response(monkeypatch):
    app = create_app()
    read_permission = SimpleNamespace(id_modulo=901, nombre_modulo='ver_informes')
    create_permission = SimpleNamespace(id_modulo=902, nombre_modulo='crear_informes')
    module = SimpleNamespace(
        id_modulo_sistema=47,
        clave='informes',
        nombre='Informes',
    )
    module_permissions = [
        SimpleNamespace(id_modulo_sistema=47, id_modulo=901, accion='leer'),
        SimpleNamespace(id_modulo_sistema=47, id_modulo=902, accion='crear'),
    ]
    role = SimpleNamespace(id_rol=7, nombre_rol='Operador', permissions=[])
    user = SimpleNamespace(rol='Operador', nombre_usuario='operator', id_usuario=14)

    monkeypatch.setattr(roles, 'current_user', user)
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(roles, 'is_superuser_role', lambda _name: False)
    monkeypatch.setattr(roles, 'has_permission', lambda _name: True)
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(
                    all=lambda: [read_permission, create_permission]
                )
            ),
            nombre_modulo='nombre_modulo',
        ),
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
        SimpleNamespace(query=SimpleNamespace(all=lambda: module_permissions)),
    )
    monkeypatch.setattr(
        roles,
        'Role',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: role)),
    )

    with app.test_request_context(
        '/admin/roles/7/permisos',
        method='POST',
        data={'permisos': str(create_permission.id_modulo)},
    ):
        response = roles.rol_gestionar_permisos.__wrapped__(7)

    message = "En el módulo 'Informes' debe seleccionar primero 'Leer / Acceso'"
    assert str(escape(message)) in response
    assert f'value="{create_permission.id_modulo}" checked' in response
    assert f'value="{read_permission.id_modulo}" checked' not in response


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
