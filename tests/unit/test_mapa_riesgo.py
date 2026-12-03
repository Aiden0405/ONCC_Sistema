from pathlib import Path
from unittest.mock import MagicMock
from flask import Flask
from flask_login import LoginManager, login_user

from app.blueprints.mapas.controllers import riesgo as riesgo_ctrl


def _crear_app_con_login(tmp_path: Path) -> Flask:
    app = Flask(__name__, root_path=str(tmp_path))
    app.config["SECRET_KEY"] = "test-secret-oncc"
    app.config["TESTING"] = True
    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = user_id
        user.get_id.return_value = str(user_id)
        user.id_usuario = 1
        user.is_authenticated = True
        user.is_active = True
        return user

    return app


def _crear_usuario_mock() -> MagicMock:
    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.get_id.return_value = "1"
    usuario_mock.id_usuario = 1
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True
    return usuario_mock


def test_cp_uni_03_04_eliminar_mapa_y_archivos_fisicos(monkeypatch, tmp_path: Path):
    """CP-UNI-03-04: Elimina el registro en BD y remueve KML e imagen del File System."""
    app = _crear_app_con_login(tmp_path)

    static_dir = tmp_path / "static"
    kml_rel = "uploads/mapas/vectores/comunidad_prueba.kml"
    img_rel = "uploads/mapas/imagenes/plano_prueba.jpg"

    archivo_kml = static_dir / kml_rel
    archivo_img = static_dir / img_rel
    archivo_kml.parent.mkdir(parents=True, exist_ok=True)
    archivo_img.parent.mkdir(parents=True, exist_ok=True)
    archivo_kml.write_text("<kml></kml>", encoding="utf-8")
    archivo_img.write_bytes(b"imagen_simulada")

    assert archivo_kml.exists()
    assert archivo_img.exists()

    mapa_obj = riesgo_ctrl.MapaRiesgo(
        id_mapa_riesgo=55,
        nombre="Mapa a Eliminar",
        descripcion="Prueba de eliminación física",
        id_actividad=10,
        tipo_actividad="MAPA_RIESGO",
        ruta_kml=kml_rel,
        ruta_imagen_mapa=img_rel,
    )

    usuario_mock = _crear_usuario_mock()
    notif_mock = MagicMock()
    query_mock = MagicMock()
    query_mock.get.return_value = mapa_obj
    session_mock = MagicMock()

    monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *args, **kwargs: None)
    monkeypatch.setattr(riesgo_ctrl, "ServicioNotificacion", notif_mock)
    monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)

    with app.app_context():
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", query_mock)

        with app.test_request_context("/eliminar-mapa/55", method="DELETE"):
            login_user(usuario_mock)
            resp, status_code = riesgo_ctrl.eliminar_mapa(55)
            payload = resp.get_json()

            assert status_code == 200
            assert payload["status"] == "success"

            session_mock.delete.assert_called_once_with(mapa_obj)
            session_mock.commit.assert_called_once()
            notif_mock.notificar_por_permiso.assert_called_once()
            notif_mock.crear_aviso.assert_called_once()

            assert not archivo_kml.exists()
            assert not archivo_img.exists()


def test_cp_uni_03_04_mapa_inexistente_retorna_404(monkeypatch, tmp_path: Path):
    """CP-UNI-03-04: Retorna 404 si el mapa a eliminar no existe."""
    app = _crear_app_con_login(tmp_path)

    usuario_mock = _crear_usuario_mock()
    query_mock = MagicMock()
    query_mock.get.return_value = None
    session_mock = MagicMock()

    monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *args, **kwargs: None)
    monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)

    with app.app_context():
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", query_mock)

        with app.test_request_context("/eliminar-mapa/9999", method="DELETE"):
            login_user(usuario_mock)
            resp, status_code = riesgo_ctrl.eliminar_mapa(9999)
            payload = resp.get_json()

            assert status_code == 404
            assert payload["status"] == "error"
            session_mock.delete.assert_not_called()