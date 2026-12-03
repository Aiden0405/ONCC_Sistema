from pathlib import Path
from unittest.mock import MagicMock
from flask import Blueprint, Flask
from flask_login import LoginManager, login_user

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import usuarios as usr_ctrl
from app.models.role import Role
from app.models.usuario import Usuario


def _crear_app_usuarios() -> Flask:
    templates_dir = Path(__file__).resolve().parents[1] / "app" / "templates"
    app = Flask(__name__, template_folder=str(templates_dir))
    app.config["SECRET_KEY"] = "test-secret-usuarios-oncc"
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
        user.correo = "admin@oncc.gob.ve"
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


def test_cp_api_10_02_listar_usuarios_sin_sesion_interceptado():
    """CP-API-10-02 (RNF-SEG-01-02): GET /admin/usuarios/ sin sesión activa redirige al login."""
    app = _crear_app_usuarios()
    client = app.test_client()

    resp = client.get("/admin/usuarios/", follow_redirects=False)

    assert resp.status_code in (302, 401)
    if resp.status_code == 302:
        assert "/auth/login" in resp.headers["Location"]


def test_cp_uni_10_03_editar_usuario_mantiene_pk(monkeypatch):
    """CP-UNI-10-03 (RNF-SEG-01-03): Actualiza nombre_usuario e id_rol conservando id_usuario."""
    app = _crear_app_usuarios()
    admin_mock = _admin_mock()

    usuario_objetivo = Usuario(
        id_usuario=14,
        nombre_usuario="Pedro Gomez",
        correo="pedro@oncc.gob.ve",
        clave="hash_existente",
        id_rol=3,
        estatus=True,
    )
    rol_nuevo = Role(id_rol=2, nombre="Coordinador")

    with app.app_context():
        query_usr = MagicMock()
        query_usr.get_or_404.return_value = usuario_objetivo
        monkeypatch.setattr(usr_ctrl.Usuario, "query", query_usr)

        query_rol = MagicMock()
        query_rol.get.return_value = rol_nuevo
        monkeypatch.setattr(usr_ctrl.Role, "query", query_rol)

        session_mock = MagicMock()
        monkeypatch.setattr(usr_ctrl.db, "session", session_mock)
        monkeypatch.setattr(usr_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl, "is_superuser", lambda: True)
        monkeypatch.setattr(usr_ctrl, "_usuario_gestionable", lambda u: True)
        monkeypatch.setattr(usr_ctrl, "_rol_asignable", lambda r: True)
        monkeypatch.setattr(usr_ctrl, "registrar_accion", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        with app.test_request_context(
            "/admin/usuarios/14/editar",
            method="POST",
            data={
                "nombre_usuario": "Pedro Antonio Gomez",
                "id_rol": "2",
                "estatus": "1",
            },
        ):
            login_user(admin_mock)
            resp = usr_ctrl.usuario_editar(14)

            assert resp.status_code == 302
            assert usuario_objetivo.id_usuario == 14
            assert usuario_objetivo.nombre_usuario == "Pedro Antonio Gomez"
            assert usuario_objetivo.id_rol == 2
            session_mock.commit.assert_called_once()


def test_cp_uni_10_04_baja_usuario_cambia_estatus_a_false(monkeypatch):
    """CP-UNI-10-04 (RNF-SEG-01-04): Ejecuta baja lógica cambiando estatus a False."""
    app = _crear_app_usuarios()
    admin_mock = _admin_mock()

    usuario_operario = Usuario(
        id_usuario=18,
        nombre_usuario="Carlos Ruiz",
        correo="cruiz@oncc.gob.ve",
        clave="hash_existente",
        id_rol=3,
        estatus=True,
    )

    with app.app_context():
        query_usr = MagicMock()
        query_usr.get_or_404.return_value = usuario_operario
        monkeypatch.setattr(usr_ctrl.Usuario, "query", query_usr)

        acciones_registradas = []
        session_mock = MagicMock()
        monkeypatch.setattr(usr_ctrl.db, "session", session_mock)
        monkeypatch.setattr(usr_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl, "is_superuser", lambda: True)
        monkeypatch.setattr(usr_ctrl, "_usuario_gestionable", lambda u: True)
        monkeypatch.setattr(
            usr_ctrl,
            "registrar_accion",
            lambda mod, reg_id, acc, usr, **kw: acciones_registradas.append((acc, kw.get("estado_nuevo"))),
        )
        monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        with app.test_request_context(
            "/admin/usuarios/18/editar",
            method="POST",
            data={"estatus": "0"},
        ):
            login_user(admin_mock)
            resp = usr_ctrl.usuario_editar(18)

            assert resp.status_code == 302
            assert usuario_operario.estatus is False
            assert ("ActualizarEstado", "Inactivo") in acciones_registradas
            session_mock.commit.assert_called_once()


def test_cp_uni_10_01_hashing_irreversible_werkzeug_al_crear_usuario(monkeypatch):
    """CP-UNI-10-01 (RNF-SEG-01-01): Verifica hashing irreversible con Werkzeug antes del INSERT."""
    app = _crear_app_usuarios()
    admin_mock = _admin_mock()
    clave_plana = "ClaveSegura2026*"

    rol_destino = Role(id_rol=3, nombre="Tecnico")

    with app.app_context():
        monkeypatch.setattr(usr_ctrl.Role, "query", MagicMock(get=MagicMock(return_value=rol_destino)))

        query_usr = MagicMock()
        query_usr.filter_by.return_value.first.return_value = None
        monkeypatch.setattr(usr_ctrl.Usuario, "query", query_usr)

        agregados = []

        def _add_fake(obj):
            if isinstance(obj, Usuario) and getattr(obj, "id_usuario", None) is None:
                obj.id_usuario = 25
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(usr_ctrl.db, "session", session_mock)
        monkeypatch.setattr(usr_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl, "_rol_asignable", lambda r: True)
        monkeypatch.setattr(usr_ctrl, "registrar_accion", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        with app.test_request_context(
            "/admin/usuarios/nuevo",
            method="POST",
            data={
                "nombre_usuario": "Maria Elena",
                "correo": "maria.elena@oncc.gob.ve",
                "id_rol": "3",
                "password": clave_plana,
                "estatus": "1",
            },
        ):
            login_user(admin_mock)
            resp = usr_ctrl.usuario_nuevo()
            assert resp.status_code == 302

    usuarios_insertados = [o for o in agregados if isinstance(o, Usuario)]
    assert len(usuarios_insertados) == 1
    nuevo = usuarios_insertados[0]

    assert nuevo.clave != clave_plana
    assert clave_plana not in nuevo.clave
    assert nuevo.clave.startswith(("scrypt:", "pbkdf2:sha256:"))
    assert nuevo.check_password(clave_plana) is True
    assert nuevo.check_password("ClaveIncorrecta") is False
    session_mock.commit.assert_called_once()