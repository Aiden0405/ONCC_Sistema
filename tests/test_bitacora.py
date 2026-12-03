from unittest.mock import MagicMock
from flask import Flask
from flask_login import LoginManager

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import bitacora as bit_ctrl


def _crear_app_bitacora() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-bitacora-oncc"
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
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(core_bp)
    return app


def test_cp_api_bit_01_consultar_bitacora_paginada_y_filtrada(monkeypatch):
    """CP-API-BIT-01: Filtra registros de bitácora por módulo y pagina a 15 registros por página."""
    app = _crear_app_bitacora()

    with app.app_context():
        reg_1 = MagicMock(id=31, modulo="geomatica", accion="Crear")
        reg_2 = MagicMock(id=30, modulo="geomatica", accion="CargarArchivo")
        paginacion_mock = MagicMock(items=[reg_1, reg_2], page=2, pages=3, total=32)

        query_mock = MagicMock()
        query_mock.filter.return_value = query_mock
        query_mock.order_by.return_value = query_mock
        query_mock.paginate.return_value = paginacion_mock

        monkeypatch.setattr(bit_ctrl.BitacoraTransaccion, "query", query_mock)
        monkeypatch.setattr(bit_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)

        render_ctx = {}

        def _fake_render(tpl, **ctx):
            render_ctx["template"] = tpl
            render_ctx.update(ctx)
            return "HTML_BITACORA_FILTRADA"

        monkeypatch.setattr(bit_ctrl, "render_template", _fake_render)

        client = app.test_client()
        with client.session_transaction() as sess:
            sess["_user_id"] = "1"
            sess["_fresh"] = True

        resp = client.get("/bitacora?page=2&modulo=geomatica")

        assert resp.status_code == 200
        query_mock.filter.assert_called_once()
        query_mock.paginate.assert_called_once_with(page=2, per_page=15, error_out=False)
        assert render_ctx["template"] == "parametrizacion/bitacora.html"
        assert render_ctx["modulo_actual"] == "geomatica"
        assert len(render_ctx["registros"]) == 2


def test_cp_api_bit_02_consultar_bitacora_sin_filtro_retorna_listado_general(monkeypatch):
    """CP-API-BIT-02: Consulta la bitácora general en página 1 cuando no se especifica filtro de módulo."""
    app = _crear_app_bitacora()

    with app.app_context():
        paginacion_mock = MagicMock(items=[MagicMock(id=10)], page=1, pages=1, total=1)

        query_mock = MagicMock()
        query_mock.order_by.return_value = query_mock
        query_mock.paginate.return_value = paginacion_mock

        monkeypatch.setattr(bit_ctrl.BitacoraTransaccion, "query", query_mock)
        monkeypatch.setattr(bit_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)

        render_ctx = {}

        def _fake_render(tpl, **ctx):
            render_ctx.update(ctx)
            return "HTML_BITACORA_GENERAL"

        monkeypatch.setattr(bit_ctrl, "render_template", _fake_render)

        client = app.test_client()
        with client.session_transaction() as sess:
            sess["_user_id"] = "1"
            sess["_fresh"] = True

        resp = client.get("/bitacora")

        assert resp.status_code == 200
        query_mock.filter.assert_not_called()
        query_mock.paginate.assert_called_once_with(page=1, per_page=15, error_out=False)
        assert render_ctx["modulo_actual"] == ""
        assert len(render_ctx["registros"]) == 1