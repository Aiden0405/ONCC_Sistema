from unittest.mock import MagicMock
from flask import Blueprint, Flask, abort
from flask_login import LoginManager, login_user
from sqlalchemy.exc import IntegrityError

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import roles as rol_ctrl
from app.models.role import ModuloPermiso, ModuloSistema, Permission, Permiso, Role


def _crear_app_roles() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-roles-oncc"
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


def test_cp_uni_11_01_crear_rol_y_tabla_pivot_permisos(monkeypatch):
    """CP-UNI-11-01 (RNF-SEG-02-01): Crea un nuevo Rol e inserta registros en la tabla pívot permisos."""
    app = _crear_app_roles()
    admin = _admin_mock()

    with app.app_context():
        query_role = MagicMock()
        query_role.filter.return_value.first.return_value = None
        monkeypatch.setattr(rol_ctrl.Role, "query", query_role)

        objetos_guardados = []

        def _add_fake(obj):
            if isinstance(obj, Role) and getattr(obj, "id_rol", None) is None:
                obj.id_rol = 6
            objetos_guardados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
        monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl, "is_superuser_role", lambda r: False)
        monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        with app.test_request_context(
            "/admin/roles/nuevo",
            method="POST",
            data={"nombre": "Analista Hidrometeorologico"},
        ):
            login_user(admin)
            resp_rol = rol_ctrl.rol_nuevo()
            assert resp_rol.status_code == 302

        roles_creados = [o for o in objetos_guardados if isinstance(o, Role)]
        assert len(roles_creados) == 1
        rol_creado = roles_creados[0]

        perm_leer = Permission(id_modulo=10, nombre="ver_climaticos", descripcion="Ver mapas climáticos")
        perm_crear = Permission(id_modulo=11, nombre="registrar_climaticos", descripcion="Registrar lecturas")
        modulo_clima = ModuloSistema(id_modulo_sistema=3, clave="climaticos", nombre="Mapas Climáticos")
        rel_1 = ModuloPermiso(id_modulo_sistema=3, id_modulo=10, accion="leer")
        rel_2 = ModuloPermiso(id_modulo_sistema=3, id_modulo=11, accion="crear")

        query_role.get_or_404.return_value = rol_creado
        monkeypatch.setattr(rol_ctrl.Permission, "query", MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[perm_leer, perm_crear])))))
        monkeypatch.setattr(rol_ctrl.ModuloSistema, "query", MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[modulo_clima])))))
        monkeypatch.setattr(rol_ctrl.ModuloPermiso, "query", MagicMock(all=MagicMock(return_value=[rel_1, rel_2])))
        monkeypatch.setattr(rol_ctrl.Permiso, "query", MagicMock(filter_by=MagicMock(return_value=MagicMock(delete=MagicMock()))))
        monkeypatch.setattr(rol_ctrl, "has_permission", lambda p: True)

        with app.test_request_context(
            "/admin/roles/6/permisos",
            method="POST",
            data={"permisos": ["10", "11"]},
        ):
            login_user(admin)
            resp_perm = rol_ctrl.rol_gestionar_permisos(6)
            assert resp_perm.status_code == 302

        pivots = [o for o in objetos_guardados if isinstance(o, Permiso)]
        assert len(pivots) == 2
        assert {(p.id_rol, p.id_modulo) for p in pivots} == {(6, 10), (6, 11)}


def test_cp_uni_11_04_eliminar_rol_con_usuarios_activos_rechazado(monkeypatch):
    """CP-UNI-11-04 (RNF-SEG-02-04): Bloquea eliminación de rol con usuarios activos o restricción FK."""
    app = _crear_app_roles()
    admin = _admin_mock()

    rol_con_usuarios = MagicMock()
    rol_con_usuarios.id_rol = 3
    rol_con_usuarios.nombre_rol = "Tecnico"
    rol_con_usuarios.usuarios = [MagicMock(id_usuario=10)]

    with app.app_context():
        query_role = MagicMock()
        query_role.get_or_404.return_value = rol_con_usuarios
        monkeypatch.setattr(rol_ctrl.Role, "query", query_role)

        session_mock = MagicMock()
        monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
        monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(rol_ctrl, "is_superuser_role", lambda r: False)

        # 1. Detección relacional de usuarios vinculados impide el delete
        with app.test_request_context("/admin/roles/3/eliminar", method="POST"):
            login_user(admin)
            resp = rol_ctrl.rol_eliminar(3)
            assert resp.status_code == 302
            session_mock.delete.assert_not_called()

        # 2. Violación de IntegrityError en commit -> ejecuta rollback
        rol_con_usuarios.usuarios = []
        session_mock.commit.side_effect = IntegrityError(
            "DELETE FROM rol WHERE id_rol = 3",
            {},
            Exception('violates foreign key constraint "usuario_id_rol_fkey"'),
        )
        monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

        with app.test_request_context("/admin/roles/3/eliminar", method="POST"):
            login_user(admin)
            resp_fk = rol_ctrl.rol_eliminar(3)
            assert resp_fk.status_code == 302
            session_mock.rollback.assert_called_once()


def test_cp_api_rnf_02_post_admin_sin_privilegios_retorna_403(monkeypatch):
    """CP-API-RNF-02 (RNF-02): Usuario sin privilegios recibe HTTP 403 Forbidden al hacer POST admin."""
    app = _crear_app_roles()

    def _denegar_permiso(permiso_requerido):
        abort(403)

    session_mock = MagicMock()
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", _denegar_permiso)

    client = app.test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = "9"
        sess["_fresh"] = True

    resp = client.post(
        "/admin/roles/nuevo",
        data={"nombre": "Rol No Autorizado"},
        follow_redirects=False,
    )

    assert resp.status_code == 403
    session_mock.add.assert_not_called()
    session_mock.commit.assert_not_called()