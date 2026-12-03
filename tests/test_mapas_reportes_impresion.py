from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from flask import Flask
from flask_login import LoginManager, login_user

from app.blueprints.mapas.controllers import climaticos as clim_ctrl
from app.blueprints.mapas.controllers import riesgo as riesgo_ctrl


def _crear_app_prueba(monkeypatch):
    app = Flask(
        __name__,
        template_folder="../app/templates",
        static_folder="../app/static",
    )
    app.config["SECRET_KEY"] = "test-secret-mapas"
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    riesgo_ctrl.db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    usuario = SimpleNamespace(
        id="1",
        id_usuario=1,
        correo="admin@oncc.gob.ve",
        nombre_usuario="admin_oncc",
        is_authenticated=True,
        is_active=True,
        get_id=lambda: "1",
    )

    @login_manager.user_loader
    def load_user(user_id):
        return usuario

    app.add_url_rule(
        "/geomatica/dibujar/<int:mapa_id>",
        endpoint="geomatica.dibujar_mapa",
        view_func=lambda mapa_id: f"dibujar-{mapa_id}",
    )
    app.add_url_rule(
        "/geomatica/mapas/<int:mapa_id>/archivo/<tipo>",
        endpoint="geomatica.archivo_mapa_riesgo",
        view_func=lambda mapa_id, tipo: f"archivo-{mapa_id}-{tipo}",
    )
    app.add_url_rule(
        "/mapas-climaticos",
        endpoint="mapas.mapas_climaticos_index",
        view_func=lambda: "climaticos",
    )

    monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(clim_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    return app, usuario


def test_reporte_mapas_riesgo_pdf_y_csv(monkeypatch):
    app, usuario = _crear_app_prueba(monkeypatch)
    mapa = SimpleNamespace(
        id_mapa_riesgo=10,
        nombre="Mapa Quebrada La Ruezga",
        fecha_creacion=datetime(2026, 11, 20, 10, 30),
        id_actividad=5,
        tipo_actividad="MAPA_RIESGO",
        elementos=[1, 2, 3],
        ruta_kml="privado/mapas/vectores/test.kml",
        ruta_imagen_mapa=None,
    )
    actividad = SimpleNamespace(id_actividad=5, fecha_actividad=date(2026, 11, 20))
    comunidad = SimpleNamespace(nombre_comunidad="La Ruezga")
    municipio = SimpleNamespace(nombre_municipio="Iribarren")

    monkeypatch.setattr(
        riesgo_ctrl,
        "_consultar_mapas_riesgo_filtrados",
        lambda **kwargs: [(mapa, actividad, comunidad, municipio)],
    )

    with app.app_context():
        with app.test_request_context("/geomatica/mapas-riesgo/reporte?formato=pdf"):
            login_user(usuario)
            resp_pdf = riesgo_ctrl.reporte_mapas_riesgo()
            assert resp_pdf.status_code == 200
            assert resp_pdf.mimetype == "application/pdf"
            assert resp_pdf.get_data().startswith(b"%PDF-")

        with app.test_request_context("/geomatica/mapas-riesgo/reporte?formato=csv"):
            login_user(usuario)
            resp_csv = riesgo_ctrl.reporte_mapas_riesgo()
            assert resp_csv.status_code == 200
            assert "text/csv" in resp_csv.mimetype
            cuerpo = resp_csv.get_data(as_text=True)
            assert "Mapa Quebrada La Ruezga" in cuerpo
            assert "La Ruezga (Iribarren)" in cuerpo


def test_reporte_mapas_climaticos_pdf_y_csv(monkeypatch):
    app, usuario = _crear_app_prueba(monkeypatch)
    mapa = SimpleNamespace(
        id_mapa_climatico=7,
        id_estado=13,
        tipo_de_mapa="temperatura",
        url_mapa="uploads/mapas/climaticos/isoterma_lara.png",
        fecha_creacion=date(2026, 11, 21),
    )

    query_mapa = MagicMock()
    query_mapa.order_by.return_value.all.return_value = [mapa]
    session_mock = MagicMock()
    session_mock.query.return_value.group_by.return_value.all.return_value = [
        (7, 15, 28.5, 42.0, 65.0)
    ]

    with app.app_context():
        monkeypatch.setattr(clim_ctrl.MapaClimatico, "query", query_mapa, raising=False)
        monkeypatch.setattr(clim_ctrl, "_obtener_mapa_estados", lambda: {13: "Lara"})
        monkeypatch.setattr(clim_ctrl.db, "session", session_mock)
        with app.test_request_context("/mapas-climaticos/reporte?formato=pdf"):
            login_user(usuario)
            resp_pdf = clim_ctrl.reporte_mapas_climaticos()
            assert resp_pdf.status_code == 200
            assert resp_pdf.mimetype == "application/pdf"
            assert resp_pdf.get_data().startswith(b"%PDF-")

        with app.test_request_context("/mapas-climaticos/reporte?formato=csv"):
            login_user(usuario)
            resp_csv = clim_ctrl.reporte_mapas_climaticos()
            assert resp_csv.status_code == 200
            cuerpo = resp_csv.get_data(as_text=True)
            assert "Lara" in cuerpo
            assert "TEMPERATURA" in cuerpo
            assert "28.5 °C" in cuerpo


def test_imprimir_mapa_climatico_renderiza_hoja(monkeypatch):
    app, usuario = _crear_app_prueba(monkeypatch)
    mapa = SimpleNamespace(
        id_mapa_climatico=7,
        id_estado=13,
        tipo_de_mapa="precipitacion",
        url_mapa="uploads/mapas/climaticos/isoyeta_lara.png",
        fecha_creacion=date(2026, 11, 21),
    )
    registro = SimpleNamespace(
        fecha_registro=date(2026, 11, 21),
        temperatura=26.4,
        precipitaciones=12.5,
        vientos=8.2,
        humedad=72.0,
    )

    query_mapa = MagicMock()
    query_mapa.get_or_404.return_value = mapa
    query_reg = MagicMock()
    query_reg.filter_by.return_value.order_by.return_value.limit.return_value.all.return_value = [registro]

    with app.app_context():
        monkeypatch.setattr(clim_ctrl.MapaClimatico, "query", query_mapa, raising=False)
        monkeypatch.setattr(clim_ctrl, "_obtener_mapa_estados", lambda: {13: "Lara"})
        monkeypatch.setattr(clim_ctrl.RegistroClimatico, "query", query_reg, raising=False)
        with app.test_request_context("/mapas-climaticos/7/imprimir"):
            login_user(usuario)
            html = clim_ctrl.imprimir_mapa_climatico(7)
            assert "Mapa Climático Temático: PRECIPITACION" in html
            assert "Lara" in html
            assert "Imprimir / Guardar PDF" in html


def test_imprimir_mapa_riesgo_renderiza_hoja(monkeypatch):
    app, usuario = _crear_app_prueba(monkeypatch)
    mapa = SimpleNamespace(
        id_mapa_riesgo=10,
        nombre="Mapa Riesgo Centro",
        descripcion="Zona vulnerable",
        id_actividad=5,
        poligonal_comunidad=None,
        ruta_imagen_mapa=None,
    )
    comunidad = SimpleNamespace(nombre_comunidad="Centro")
    actividad = SimpleNamespace(id_actividad=5, fecha_actividad=date(2026, 11, 20), comunidad=comunidad)

    query_mapa = MagicMock()
    query_mapa.get_or_404.return_value = mapa
    query_act = MagicMock()
    query_act.get.return_value = actividad
    session_mock = MagicMock()
    session_mock.query.return_value.join.return_value.filter.return_value.all.return_value = []

    with app.app_context():
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", query_mapa, raising=False)
        monkeypatch.setattr(riesgo_ctrl.Actividad, "query", query_act, raising=False)
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl, "_resolver_archivo_mapa", lambda *a, **kw: (None, None))
        with app.test_request_context("/geomatica/mapas/10/imprimir"):
            login_user(usuario)
            html = riesgo_ctrl.imprimir_mapa_riesgo(10)
            assert "Mapa de Riesgo y Vulnerabilidad: Mapa Riesgo Centro" in html
            assert "Centro" in html
            assert "Imprimir / Guardar PDF" in html
