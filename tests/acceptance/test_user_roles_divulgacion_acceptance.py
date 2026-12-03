from datetime import date

import pytest

from app import create_app, db
from app.models.divulgacion import Publicacion
from app.models.notificacion import Notificacion
from app.models.role import (
    ModuloPermiso,
    ModuloSistema,
    Permiso,
    Permission,
    Role,
    UserPermissionOverride,
)
from app.models.usuario import Usuario

pytestmark = [pytest.mark.acceptance, pytest.mark.integration]


class IsolatedConfig:
    SECRET_KEY = 'acceptance-test-secret'
    SQLALCHEMY_DATABASE_URI = 'sqlite://'
    SQLALCHEMY_BINDS = {'seguridad': 'sqlite://'}
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    TESTING = True


@pytest.fixture
def app(monkeypatch):
    app = create_app(IsolatedConfig)
    with app.app_context():
        for model in (
            Role,
            Permission,
            Usuario,
            Permiso,
            UserPermissionOverride,
            ModuloSistema,
            ModuloPermiso,
            Notificacion,
        ):
            model.__table__.create(bind=db.engines['seguridad'])
        Publicacion.__table__.create(bind=db.engines[None])

        from app.blueprints.core.controllers import roles, usuarios
        from app.services.login_security import LoginSecurityService

        monkeypatch.setattr(LoginSecurityService, 'esta_limitado', lambda *_args: False)
        monkeypatch.setattr(LoginSecurityService, 'registrar_fallo', lambda *_args: None)
        monkeypatch.setattr(roles, 'registrar_accion', lambda *args, **kwargs: None)
        monkeypatch.setattr(usuarios, 'registrar_accion', lambda *args, **kwargs: None)
        monkeypatch.setattr(
            roles.ServicioNotificacion,
            'notificar_por_permiso',
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            roles.ServicioNotificacion,
            'crear_aviso',
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            usuarios.ServicioNotificacion,
            'notificar_por_permiso',
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            usuarios.ServicioNotificacion,
            'crear_aviso',
            lambda *args, **kwargs: None,
        )
        yield app
        db.session.remove()
        db.engines[None].dispose()
        db.engines['seguridad'].dispose()


def create_operator(app, permissions):
    with app.app_context():
        role = Role(nombre='Evaluador')
        db.session.add(role)
        db.session.flush()

        usuario = Usuario(
            nombre_usuario='Evaluador ONCC',
            correo='evaluador@example.org',
            id_rol=role.id_rol,
            estatus=True,
        )
        usuario.set_password('ClaveSegura2026*')
        db.session.add(usuario)

        for name in permissions:
            permission = Permission(nombre_modulo=name)
            db.session.add(permission)
            db.session.flush()
            db.session.add(
                Permiso(id_rol=role.id_rol, id_modulo=permission.id_modulo)
            )

        db.session.commit()
        return usuario.id_usuario


def login_client(client):
    response = client.post(
        '/auth/login',
        data={
            'correo': 'evaluador@example.org',
            'password': 'ClaveSegura2026*',
        },
    )
    assert response.status_code == 302


def test_acceptance_operator_can_create_role_and_user(app):
    create_operator(
        app,
        {
            'registrar_roles',
            'registrar_usuarios',
            'ver_roles',
            'ver_usuarios',
        },
    )
    client = app.test_client()
    login_client(client)

    role_response = client.post(
        '/admin/roles/nuevo',
        data={'nombre': 'Analista de divulgación'},
        follow_redirects=False,
    )
    user_response = client.post(
        '/admin/usuarios/nuevo',
        data={
            'nombre_usuario': 'Usuario de aceptación',
            'correo': 'nuevo.usuario@example.org',
            'id_rol': '2',
            'password': 'ClaveSegura2026*',
            'password_confirm': 'ClaveSegura2026*',
            'estatus': '1',
        },
        follow_redirects=False,
    )

    assert role_response.status_code == 302
    assert role_response.location.endswith('/admin/roles/2/permisos')
    assert user_response.status_code == 302
    assert user_response.location.endswith('/admin/usuarios/')
    with app.app_context():
        assert Role.query.filter_by(nombre_rol='Analista de divulgación').first()
        created_user = Usuario.query.filter_by(
            correo='nuevo.usuario@example.org'
        ).first()
        assert created_user is not None
        assert created_user.check_password('ClaveSegura2026*')


def test_acceptance_admin_pages_render_and_admin_routes_require_login(app):
    create_operator(
        app,
        {
            'ver_roles',
            'ver_usuarios',
            'ver_divulgaciones',
            'ver_permisos',
        },
    )
    client = app.test_client()

    for path in ('/admin/roles/', '/admin/usuarios/', '/admin/permisos/'):
        response = client.get(path)
        assert response.status_code == 302
        assert '/auth/login' in response.location

    login_client(client)
    for path in ('/admin/roles/', '/admin/usuarios/', '/admin/divulgacion/'):
        response = client.get(path)
        assert response.status_code == 200, f'{path} redirigió a {response.location}'


def test_acceptance_operator_assigns_role_permissions(app):
    create_operator(
        app,
        {
            'asignar_permisos_roles',
            'ver_informes',
            'consultar_informes',
        },
    )
    with app.app_context():
        target_role = Role(nombre='Analista')
        module = ModuloSistema(clave='informes', nombre='Informes')
        db.session.add_all((target_role, module))
        db.session.flush()
        permissions = {
            permission.nombre_modulo: permission
            for permission in Permission.query.all()
        }
        db.session.add_all(
            (
                ModuloPermiso(
                    id_modulo_sistema=module.id_modulo_sistema,
                    id_modulo=permissions['ver_informes'].id_modulo,
                    accion='leer',
                ),
                ModuloPermiso(
                    id_modulo_sistema=module.id_modulo_sistema,
                    id_modulo=permissions['consultar_informes'].id_modulo,
                    accion='reportes',
                ),
            )
        )
        target_role_id = target_role.id_rol
        permission_ids = {
            name: permission.id_modulo
            for name, permission in permissions.items()
        }
        db.session.commit()

    client = app.test_client()
    login_client(client)
    response = client.post(
        f'/admin/roles/{target_role_id}/permisos',
        data={
            'permisos': [
                str(permission_ids['ver_informes']),
                str(permission_ids['consultar_informes']),
            ]
        },
    )

    assert response.status_code == 302
    with app.app_context():
        assigned_ids = {
            relation.id_modulo
            for relation in Permiso.query.filter_by(id_rol=target_role_id).all()
        }
        assert assigned_ids == {
            permission_ids['ver_informes'],
            permission_ids['consultar_informes'],
        }, f'{path} redirigió a {response.location}'


def test_public_portal_shows_published_publication_only(app):
    with app.app_context():
        published = Publicacion(
            id_usuario=1,
            tipo='Boletín',
            titulo_publicacion='Aviso público de aceptación',
            estado_publicacion='publicado',
            fecha_publicacion=date(2026, 11, 30),
        )
        draft = Publicacion(
            id_usuario=1,
            tipo='Boletín',
            titulo_publicacion='Borrador interno de aceptación',
            estado_publicacion='borrador',
            fecha_publicacion=date(2026, 11, 30),
        )
        db.session.add_all((published, draft))
        db.session.commit()
        published_id = published.id_publicacion
        draft_id = draft.id_publicacion

    client = app.test_client()

    published_response = client.get(f'/publicaciones/{published_id}')
    draft_response = client.get(f'/publicaciones/{draft_id}')

    assert published_response.status_code == 200
    assert 'Aviso público de aceptación'.encode() in published_response.data
    assert draft_response.status_code == 404
