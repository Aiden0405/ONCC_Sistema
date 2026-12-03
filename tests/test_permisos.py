from unittest.mock import MagicMock
from flask import Blueprint, Flask
from flask_login import LoginManager, login_user

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import roles as rol_ctrl
from app.models.role import ModuloPermiso, ModuloSistema, Permission, Permiso, UserPermissionOverride


def _crear_app_permisos() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-permisos-oncc"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_BINDS"] = {"seguridad": "sqlite:///:memory:"}

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "core.login"

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = int(user_id)
        user.id_usuario = int(user_id)
        user.nombre_usuario = "admin_oncc"
        user.rol = "Superusuario"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    dashboard_bp = Blueprint("dashboard", __name__)

    @dashboard_bp.route("/dashboard")
    def index():
        return "Dashboard ONCC"

    app.register_blueprint(core_bp)
    app.register_blueprint(dashboard_bp)
    return app


def _admin_mock() -> MagicMock:
    admin = MagicMock(
        id=1,
        id_usuario=1,
        nombre_usuario="admin_oncc",
        rol="Superusuario",
        is_authenticated=True,
        is_active=True,
    )
    admin.get_id.return_value = "1"
    return admin


def test_cp_uni_12_01_crear_permiso_slug_unico(monkeypatch):
    """CP-UNI-12-01 (RNF-SEG-03-01): Inserta permiso nuevo y bloquea creación si el slug ya existe."""
    app = _crear_app_permisos()
    admin = _admin_mock()

    modulo_obj = ModuloSistema(id_modulo_sistema=4, clave="reportes", nombre="Reportes")

    with app.app_context():
        monkeypatch.setattr(
            rol_ctrl.ModuloSistema,
            "query",
            MagicMock(
                get=MagicMock(return_value=modulo_obj),
                order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[modulo_obj]))),
            ),
        )

        slugs_existentes = {"ver_mapas"}
        query_perm = MagicMock()
        query_perm.filter_by.side_effect = lambda nombre_modulo: MagicMock(
            first=MagicMock(
                return_value=Permission(id_modulo=1, nombre=nombre_modulo)
                if nombre_modulo in slugs_existentes
                else None
            )
        )
        monkeypatch.setattr(rol_ctrl.Permission, "query", query_perm)

        agregados = []

        def _add_fake(obj):
            if isinstance(obj, Permission) and getattr(obj, "id_modulo", None) is None:
                obj.id_modulo = 45
                slugs_existentes.add(obj.nombre_modulo)
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
        monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl, "render_template", lambda tpl, **ctx: f"RENDER:{tpl}")

        # 1. Slug único -> se inserta correctamente
        with app.test_request_context(
            "/admin/permisos/nuevo",
            method="POST",
            data={
                "nombre": "exportar_boletin_pdf",
                "descripcion": "Permite exportar boletines climáticos en PDF",
                "id_modulo_sistema": "4",
                "accion": "reportes",
            },
        ):
            login_user(admin)
            resp_ok = rol_ctrl.permiso_nuevo()
            assert resp_ok.status_code == 302

        permisos_creados = [o for o in agregados if isinstance(o, Permission)]
        assert len(permisos_creados) == 1
        assert permisos_creados[0].nombre_modulo == "exportar_boletin_pdf"

        # 2. Slug duplicado -> rechaza y ejecuta rollback
        with app.test_request_context(
            "/admin/permisos/nuevo",
            method="POST",
            data={
                "nombre": "exportar_boletin_pdf",
                "descripcion": "Intento duplicado",
                "id_modulo_sistema": "4",
                "accion": "reportes",
            },
        ):
            login_user(admin)
            rol_ctrl.permiso_nuevo()
            session_mock.rollback.assert_called_once()


def test_cp_uni_12_03_editar_permiso_preserva_slug_tecnico(monkeypatch):
    """CP-UNI-12-03 (RNF-SEG-03-03): Actualiza descripción del permiso conservando nombre_modulo."""
    app = _crear_app_permisos()
    admin = _admin_mock()

    permiso_obj = Permission(
        id_modulo=12,
        nombre="aprobar_divulgaciones",
        descripcion="Descripción inicial",
    )

    with app.app_context():
        query_perm = MagicMock()
        query_perm.get_or_404.return_value = permiso_obj
        monkeypatch.setattr(rol_ctrl.Permission, "query", query_perm)
        monkeypatch.setattr(
            rol_ctrl.ModuloSistema,
            "query",
            MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
        )
        monkeypatch.setattr(
            rol_ctrl.ModuloPermiso,
            "query",
            MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
        )

        session_mock = MagicMock()
        monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
        monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

        with app.test_request_context(
            "/admin/permisos/12/editar",
            method="POST",
            data={
                "nombre": "slug_alterado_malicioso",
                "descripcion": "Permite aprobar y publicar alertas oficiales del ONCC",
            },
        ):
            login_user(admin)
            resp = rol_ctrl.permiso_editar(12)
            assert resp.status_code == 302
            assert permiso_obj.nombre_modulo == "aprobar_divulgaciones"
            assert permiso_obj.descripcion == "Permite aprobar y publicar alertas oficiales del ONCC"
            session_mock.commit.assert_called_once()


def test_cp_uni_12_04_eliminar_permiso_protege_integridad_catalogo(monkeypatch):
    """CP-UNI-12-04 (RNF-SEG-03-04): Bloquea borrado si está asignado a roles y permite baja si está libre."""
    app = _crear_app_permisos()
    admin = _admin_mock()

    permiso_custom = Permission(
        id_modulo=50,
        nombre="auditar_estacion_experimental",
        descripcion="Permiso personalizado de prueba",
    )

    with app.app_context():
        query_perm = MagicMock()
        query_perm.get_or_404.return_value = permiso_custom
        monkeypatch.setattr(rol_ctrl.Permission, "query", query_perm)

        session_mock = MagicMock()
        monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
        monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

        # 1. Asignado a un rol -> protege integridad y NO elimina
        monkeypatch.setattr(
            rol_ctrl.Permiso,
            "query",
            MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=Permiso(id_rol=2, id_modulo=50))))),
        )
        monkeypatch.setattr(
            rol_ctrl.UserPermissionOverride,
            "query",
            MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
        )

        with app.test_request_context("/admin/permisos/50/eliminar", method="POST"):
            login_user(admin)
            resp_bloqueado = rol_ctrl.permiso_eliminar(50)
            assert resp_bloqueado.status_code == 302
            session_mock.delete.assert_not_called()

        # 2. Sin roles ni excepciones activas -> ejecuta baja controlada del catálogo
        monkeypatch.setattr(
            rol_ctrl.Permiso,
            "query",
            MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
        )
        with app.test_request_context("/admin/permisos/50/eliminar", method="POST"):
            login_user(admin)
            resp_ok = rol_ctrl.permiso_eliminar(50)
            assert resp_ok.status_code == 302
            session_mock.delete.assert_called_once_with(permiso_custom)
            session_mock.commit.assert_called_once()