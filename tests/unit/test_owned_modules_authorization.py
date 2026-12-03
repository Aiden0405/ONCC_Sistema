from types import SimpleNamespace

import pytest
from flask import get_flashed_messages
from flask_login import login_user
from werkzeug.exceptions import Forbidden

pytestmark = [pytest.mark.unit, pytest.mark.security]

from app import create_app
from app.models.notificacion import Notificacion
from app.utils import authorization
from app.blueprints.core.controllers import divulgacion, roles, usuarios


class AuthenticatedUser:
    is_authenticated = True
    is_active = True
    id_usuario = 14
    id_rol = 4
    nombre_usuario = 'operator'
    rol = 'Operador'

    def get_id(self):
        return str(self.id_usuario)


def test_new_user_rejects_mismatched_password_confirmation(monkeypatch):
    app = create_app()
    monkeypatch.setattr(usuarios, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(usuarios, '_roles_asignables', lambda: [])
    monkeypatch.setattr(usuarios, 'render_template', lambda *_args, **_kwargs: 'form')
    monkeypatch.setattr(
        usuarios,
        'validate_new_password',
        lambda _password: pytest.fail('must reject mismatch before password policy'),
    )

    with app.test_request_context(
        '/admin/usuarios/nuevo',
        method='POST',
        data={
            'nombre_usuario': 'Nuevo Usuario',
            'correo': 'nuevo@example.org',
            'id_rol': '3',
            'password': 'ClaveSegura2026*',
            'password_confirm': 'ClaveSegura2026!',
        },
    ):
        login_user(AuthenticatedUser())
        response = usuarios.usuario_nuevo.__wrapped__()
        messages = get_flashed_messages(with_categories=True)

    assert response == 'form'
    assert ('error', 'Las contraseñas no coinciden.') in messages


def test_admin_user_edit_rejects_mismatched_password_confirmation(monkeypatch):
    app = create_app()
    target_user = SimpleNamespace(
        id_usuario=99,
        id_rol=3,
        estatus=True,
        nombre_usuario='Target User',
    )
    monkeypatch.setattr(usuarios, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(usuarios, 'is_superuser', lambda: False)
    monkeypatch.setattr(usuarios, '_usuario_gestionable', lambda _user: True)
    monkeypatch.setattr(
        usuarios,
        'Usuario',
        SimpleNamespace(
            query=SimpleNamespace(get_or_404=lambda _user_id: target_user)
        ),
    )

    with app.test_request_context(
        '/admin/usuarios/99/editar',
        method='POST',
        data={
            'nombre_usuario': 'Changed Target',
            'estatus': '0',
            'password': 'ClaveSegura2026*',
            'password_confirm': 'ClaveSegura2026!',
        },
    ):
        login_user(AuthenticatedUser())
        response = usuarios.usuario_editar.__wrapped__(99)
        messages = get_flashed_messages(with_categories=True)

    assert response.status_code == 302
    assert response.location.endswith('/admin/usuarios/99/editar')
    assert ('error', 'Las contraseñas no coinciden.') in messages
    assert target_user.nombre_usuario == 'Target User'
    assert target_user.estatus is True


def test_profile_password_change_rejects_mismatched_confirmation(monkeypatch):
    app = create_app()
    profile_user = SimpleNamespace(id_usuario=14, nombre_usuario='Current User')
    monkeypatch.setattr(
        usuarios,
        'Usuario',
        SimpleNamespace(
            query=SimpleNamespace(get_or_404=lambda _user_id: profile_user)
        ),
    )
    monkeypatch.setattr(usuarios, 'validate_person_text', lambda text, **_kwargs: text)

    with app.test_request_context(
        '/admin/usuarios/perfil',
        method='POST',
        data={
            'nombre_usuario': 'Changed Profile',
            'password': 'ClaveSegura2026*',
            'password_confirm': 'ClaveSegura2026!',
        },
    ):
        login_user(AuthenticatedUser())
        response = usuarios.usuario_perfil.__wrapped__()
        messages = get_flashed_messages(with_categories=True)

    assert response.status_code == 302
    assert response.location.endswith('/admin/usuarios/perfil')
    assert ('error', 'Las contraseñas no coinciden.') in messages
    assert profile_user.nombre_usuario == 'Current User'


@pytest.mark.parametrize(
    ('role_id', 'permissions', 'assignable'),
    [
        (900, {'ver_usuarios'}, True),
        (2, {'ver_usuarios', 'aprobar_divulgaciones'}, False),
    ],
)
def test_role_assignability_uses_permissions_not_role_ids(
    monkeypatch, role_id, permissions, assignable
):
    app = create_app()
    role = SimpleNamespace(
        id_rol=role_id,
        nombre_rol='Custom role',
        permissions=[SimpleNamespace(nombre_modulo=name) for name in permissions],
    )
    monkeypatch.setattr(usuarios, 'is_superuser', lambda: False)
    monkeypatch.setattr(usuarios, 'is_superuser_role', lambda _name: False)
    monkeypatch.setattr(usuarios, 'current_permission_names', lambda: ['ver_usuarios'])

    with app.app_context():
        assert usuarios._rol_asignable(role) is assignable


def test_user_with_privileged_base_role_is_not_managed_despite_denial_override(monkeypatch):
    app = create_app()
    user = SimpleNamespace(
        rol='Tecnico',
        permission_names=['ver_usuarios'],
        role=SimpleNamespace(
            permissions=[
                SimpleNamespace(nombre_modulo='aprobar_divulgaciones')
            ]
        ),
    )
    monkeypatch.setattr(authorization, 'is_superuser', lambda: False)
    monkeypatch.setattr(authorization, 'is_superuser_role', lambda _name: False)
    monkeypatch.setattr(
        authorization,
        'current_permission_names',
        lambda: ['ver_usuarios'],
    )

    with app.app_context():
        assert not authorization.usuario_gestionable(user)


def test_notification_read_error_does_not_expose_database_details(monkeypatch):
    app = create_app()

    class FailingQuery:
        def filter(self, *_criteria):
            raise RuntimeError('sensitive database detail')

    with app.app_context():
        monkeypatch.setattr(Notificacion, 'query', FailingQuery())
        monkeypatch.setattr(usuarios.db.session, 'rollback', lambda: None)

        with app.test_request_context('/admin/notificaciones/leer', method='POST'):
            login_user(AuthenticatedUser())
            response, status = usuarios.marcar_notificaciones_leidas()

    assert status == 500
    assert response['message'] == 'No se pudieron actualizar las notificaciones.'
    assert 'sensitive database detail' not in response['message']


@pytest.mark.parametrize(
    ('view', 'permission_name'),
    [
        (divulgacion.divulgacion_admin_editar, 'editar_divulgaciones'),
        (divulgacion.divulgacion_admin_eliminar, 'eliminar_divulgaciones'),
    ],
)
def test_non_approver_cannot_change_another_users_draft(
    monkeypatch, view, permission_name
):
    app = create_app()
    publication = SimpleNamespace(
        id_publicacion=22,
        id_usuario=99,
        estado_publicacion='borrador',
    )
    monkeypatch.setattr(divulgacion, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        divulgacion,
        'Publicacion',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: publication)),
    )
    monkeypatch.setattr(
        divulgacion,
        'has_permission',
        lambda name: name == permission_name,
    )
    monkeypatch.setattr(divulgacion, 'is_superuser', lambda: False)
    monkeypatch.setattr(divulgacion, 'current_permission_names', lambda: [permission_name])

    with app.test_request_context('/admin/divulgacion/22', method='POST'):
        login_user(AuthenticatedUser())
        with pytest.raises(Forbidden):
            view(22)


def test_approving_publication_also_requires_publish_permission(monkeypatch):
    app = create_app()
    requested_permissions = []
    monkeypatch.setattr(
        divulgacion,
        'verificar_permiso_dinamico',
        lambda name: requested_permissions.append(name),
    )
    monkeypatch.setattr(
        divulgacion,
        'has_permission',
        lambda name: name == 'aprobar_divulgaciones',
    )
    monkeypatch.setattr(divulgacion, 'is_superuser', lambda: False)

    with app.test_request_context('/admin/divulgacion/22/aprobar', method='POST'):
        login_user(AuthenticatedUser())
        with pytest.raises(Forbidden):
            divulgacion.divulgacion_admin_aprobar(22)

    assert requested_permissions == ['aprobar_divulgaciones']


def test_role_matrix_cannot_assign_permission_operator_does_not_have(monkeypatch):
    app = create_app()
    role = SimpleNamespace(id_rol=8, nombre_rol='Tecnico', permissions=[])
    permission = SimpleNamespace(id_modulo=12, nombre_modulo='aprobar_divulgaciones')
    permissions_query = SimpleNamespace(
        order_by=lambda *_args: SimpleNamespace(all=lambda: [permission])
    )
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Role',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: role)),
    )
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(query=permissions_query, nombre_modulo='nombre_modulo'),
    )
    monkeypatch.setattr(
        roles,
        'ModuloSistema',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(all=lambda: []),
            ),
            nombre='nombre',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloPermiso',
        SimpleNamespace(query=SimpleNamespace(all=lambda: [])),
    )
    monkeypatch.setattr(roles, 'has_permission', lambda _name: False)
    monkeypatch.setattr(roles, 'is_superuser_role', lambda _name: False)

    with app.test_request_context(
        '/admin/roles/8/permisos',
        method='POST',
        data={'permisos': ['12']},
    ):
        login_user(AuthenticatedUser())
        with pytest.raises(Forbidden):
            roles.rol_gestionar_permisos(8)


def test_role_matrix_cannot_modify_role_with_permissions_operator_lacks(monkeypatch):
    app = create_app()
    privileged_permission = SimpleNamespace(
        id_modulo=12,
        nombre_modulo='aprobar_divulgaciones',
    )
    role = SimpleNamespace(
        id_rol=8,
        nombre_rol='Tecnico',
        permissions=[privileged_permission],
    )
    permissions_query = SimpleNamespace(
        order_by=lambda *_args: SimpleNamespace(all=lambda: [privileged_permission])
    )
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Role',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: role)),
    )
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(query=permissions_query, nombre_modulo='nombre_modulo'),
    )
    monkeypatch.setattr(
        roles,
        'ModuloSistema',
        SimpleNamespace(
            query=SimpleNamespace(
                order_by=lambda *_args: SimpleNamespace(all=lambda: []),
            ),
            nombre='nombre',
        ),
    )
    monkeypatch.setattr(
        roles,
        'ModuloPermiso',
        SimpleNamespace(query=SimpleNamespace(all=lambda: [])),
    )
    monkeypatch.setattr(roles, 'has_permission', lambda _name: False)
    monkeypatch.setattr(roles, 'is_superuser_role', lambda _name: False)

    with app.test_request_context(
        '/admin/roles/8/permisos',
        method='POST',
        data={'permisos': []},
    ):
        login_user(AuthenticatedUser())
        with pytest.raises(Forbidden):
            roles.rol_gestionar_permisos(8)


def test_role_permission_exception_cannot_grant_privilege_operator_lacks(monkeypatch):
    app = create_app()
    target_user = SimpleNamespace(
        id_usuario=33,
        rol='Tecnico',
        role=None,
        permission_names=[],
    )
    permission = SimpleNamespace(id_modulo=12, nombre_modulo='aprobar_divulgaciones')
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Usuario',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: target_user)),
    )
    monkeypatch.setattr(
        roles,
        'Permission',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: permission)),
    )
    monkeypatch.setattr(roles, 'has_permission', lambda _name: False)
    monkeypatch.setattr(roles, 'is_superuser_role', lambda _name: False)

    with app.test_request_context(
        '/admin/usuarios/33/permisos-excepciones',
        method='POST',
        data={'permiso_id': '12', 'efecto': 'conceder'},
    ):
        login_user(AuthenticatedUser())
        response = roles.usuario_permiso_excepcion(33)

    assert response.status_code == 302
    assert response.location.endswith('/admin/usuarios/')


def test_role_permission_exception_cannot_modify_unmanageable_user(monkeypatch):
    app = create_app()
    target_user = SimpleNamespace(
        id_usuario=34,
        rol='Tecnico',
        role=None,
        permission_names=['aprobar_divulgaciones'],
    )
    monkeypatch.setattr(roles, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        roles,
        'Usuario',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: target_user)),
    )
    monkeypatch.setattr(roles, 'usuario_gestionable', lambda _user: False)

    with app.test_request_context(
        '/admin/usuarios/34/permisos-excepciones',
        method='POST',
        data={'permiso_id': '12', 'efecto': 'revocar'},
    ):
        login_user(AuthenticatedUser())
        with pytest.raises(Forbidden):
            roles.usuario_permiso_excepcion(34)
