from unittest.mock import MagicMock
from flask import Blueprint, Flask
from flask_login import LoginManager

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import auth as auth_ctrl
from app.models.usuario import Usuario


def _crear_app_auth() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-auth-oncc"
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
        return None

    dashboard_bp = Blueprint("dashboard", __name__)

    @dashboard_bp.route("/dashboard")
    def index():
        return "Dashboard ONCC"

    app.register_blueprint(core_bp)
    app.register_blueprint(dashboard_bp)
    return app


def test_cp_ace_10_04_login_cuenta_inhabilitada_deniega_acceso(monkeypatch):
    """CP-ACE-10-04 (RNF-SEG-01-04): Deniega inicio de sesión a cuenta con estatus=False."""
    app = _crear_app_auth()

    usuario_inactivo = Usuario(
        id_usuario=18,
        nombre_usuario="Carlos Ruiz",
        correo="cruiz@oncc.gob.ve",
        id_rol=3,
        estatus=False,
    )
    usuario_inactivo.set_password("ClaveValida2026*")

    with app.app_context():
        query_usr = MagicMock()
        query_usr.filter_by.return_value.first.return_value = usuario_inactivo
        monkeypatch.setattr(auth_ctrl.Usuario, "query", query_usr)

        fallos = []
        inicios_sesion = []
        mensajes_flash = []

        monkeypatch.setattr(auth_ctrl.LoginSecurityService, "esta_limitado", lambda ip, correo: False)
        monkeypatch.setattr(auth_ctrl.LoginSecurityService, "registrar_fallo", lambda ip, correo: fallos.append((ip, correo)))
        monkeypatch.setattr(auth_ctrl.gestor, "iniciar_sesion", lambda u: inicios_sesion.append(u))
        monkeypatch.setattr(auth_ctrl, "flash", lambda msg, cat="message": mensajes_flash.append((cat, msg)))
        monkeypatch.setattr(auth_ctrl, "render_template", lambda tpl, **ctx: f"RENDER:{tpl}")

        client = app.test_client()
        resp = client.post(
            "/auth/login",
            data={"correo": "cruiz@oncc.gob.ve", "password": "ClaveValida2026*"},
            follow_redirects=False,
        )

        assert resp.status_code == 200
        assert resp.status_code in (200, 302)
        assert len(inicios_sesion) == 0
        assert len(fallos) == 1
        assert ("error", auth_ctrl.MENSAJE_LOGIN_INVALIDO) in mensajes_flash