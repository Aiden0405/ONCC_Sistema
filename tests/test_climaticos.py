from unittest.mock import MagicMock

from flask import Flask
from flask_login import LoginManager, login_user

from app.blueprints.mapas.controllers import climaticos as clim_ctrl


def test_cp_uni_05_04_eliminar_lectura_anomala_pluviometro(monkeypatch):
    """CP-UNI-05-04: Elimina lectura/rango anómalo del pluviómetro y confirma en BD."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-climatico"
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    clim_ctrl.db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = user_id
        user.id_usuario = int(user_id)
        user.email = "operador@oncc.gob.ve"
        user.nombre_usuario = "operador_oncc"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.email = "operador@oncc.gob.ve"
    usuario_mock.nombre_usuario = "operador_oncc"
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    filter_mock = MagicMock()
    filter_mock.count.return_value = 31
    filter_mock.delete.return_value = 31

    query_mock = MagicMock()
    query_mock.filter.return_value = filter_mock

    session_mock = MagicMock()

    with app.app_context():
        monkeypatch.setattr(clim_ctrl.RegistroClimatico, "query", query_mock, raising=False)
        monkeypatch.setattr(clim_ctrl.db, "session", session_mock)

        with app.test_request_context(
            "/eliminar-mes-climatico?id_equipo=7&anio=2025&mes=8",
            method="DELETE",
        ):
            login_user(usuario_mock)
            resp = clim_ctrl.eliminar_mes_climatico()
            if isinstance(resp, tuple):
                response_obj, status_code = resp
            else:
                response_obj, status_code = resp, 200

            payload = response_obj.get_json()

            assert status_code == 200
            assert payload["status"] == "success"
            assert "31" in payload["message"]

            query_mock.filter.assert_called_once()
            filter_mock.delete.assert_called_once_with(synchronize_session=False)
            session_mock.commit.assert_called_once()
            session_mock.rollback.assert_not_called()