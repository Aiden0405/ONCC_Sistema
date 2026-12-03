import io
import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock
from flask import Blueprint, Flask
from flask_login import LoginManager, login_user
from PIL import Image
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import FileStorage

from app import db
from app.models.geomatica import ElementosMapaRiesgo, MapaRiesgo, Simbologia

try:
    from app.blueprints.mapas.controllers import riesgo as riesgo_ctrl
except ImportError:
    from app.blueprints.mapas.controllers import riesgo as riesgo_ctrl


def _crear_app_mapas(tmp_path) -> Flask:
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config["SECRET_KEY"] = "test-secret-mapas-oncc"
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
        user.nombre_usuario = "tecnico_sig"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    geomatica_bp = Blueprint("geomatica", __name__)

    @geomatica_bp.route("/carga-ssbc")
    def carga_ssbc():
        return "Carga SSBC"

    @geomatica_bp.route("/dibujar/<int:mapa_id>")
    def dibujar_mapa(mapa_id):
        return f"Dibujar {mapa_id}"

    @geomatica_bp.route("/archivo/<int:mapa_id>/<tipo>")
    def archivo_mapa_riesgo(mapa_id, tipo):
        return f"Archivo {mapa_id} {tipo}"

    @geomatica_bp.route("/mapas/<int:mapa_id>/archivo/<tipo>")
    def archivo_mapa_riesgo_api(mapa_id, tipo):
        return f"Archivo {mapa_id} {tipo}"

    app.register_blueprint(geomatica_bp)
    return app


def _tecnico_mock() -> MagicMock:
    usr = MagicMock(
        id=2,
        id_usuario=2,
        nombre_usuario="tecnico_sig",
        is_authenticated=True,
        is_active=True,
    )
    usr.get_id.return_value = "2"
    return usr


def test_cp_uni_map_01_validar_archivo_mapa_y_extraer_poligono_kml(tmp_path):
    """CP-UNI-MAP-01: Valida formatos/tamaño de mapas y extrae poligonal 2D cerrada desde KML."""
    geojson_bytes = json.dumps({"type": "FeatureCollection", "features": []}).encode("utf-8")
    fs_ok = FileStorage(stream=io.BytesIO(geojson_bytes), filename="poligonal.geojson")
    ext, err = riesgo_ctrl._validar_archivo_mapa(fs_ok)
    assert ext == "geojson"
    assert err is None

    fs_ext_bad = FileStorage(stream=io.BytesIO(b"MZ"), filename="payload.exe")
    ext_bad, err_bad = riesgo_ctrl._validar_archivo_mapa(fs_ext_bad)
    assert ext_bad is None
    assert "Formato no soportado" in err_bad

    fs_big = FileStorage(stream=io.BytesIO(b"a" * (5 * 1024 * 1024 + 10)), filename="pesado.geojson")
    ext_big, err_big = riesgo_ctrl._validar_archivo_mapa(fs_big)
    assert ext_big is None
    assert "5MB" in err_big

    kml_contenido = """<?xml version="1.0" encoding="UTF-8"?>
    <kml xmlns="http://www.opengis.net/kml/2.2">
      <Document>
        <Placemark>
          <Polygon>
            <outerBoundaryIs>
              <LinearRing>
                <coordinates>
                  -69.6200,9.9300,450
                  -69.6100,9.9300,455
                  -69.6100,9.9400,460
                </coordinates>
              </LinearRing>
            </outerBoundaryIs>
          </Polygon>
        </Placemark>
      </Document>
    </kml>
    """
    kml_path = tmp_path / "comunidad_quibor.kml"
    kml_path.write_text(kml_contenido, encoding="utf-8")

    poligono = riesgo_ctrl.obtener_poligono_kml(str(kml_path))
    assert poligono is not None
    assert poligono["type"] == "Polygon"
    anillo = poligono["coordinates"][0]
    assert len(anillo) == 4
    assert anillo[0] == [-69.62, 9.93]
    assert anillo[-1] == [-69.62, 9.93]


def test_cp_api_map_02_procesar_archivo_vectorial_crea_mapa_riesgo(monkeypatch, tmp_path):
    """CP-API-MAP-02: Carga archivo GeoJSON, persiste MapaRiesgo y registra auditoría en bitácora."""
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()

    with app.app_context():
        agregados = []
        acciones_bitacora = []

        def _add_fake(obj):
            if isinstance(obj, MapaRiesgo) and getattr(obj, "id_mapa_riesgo", None) is None:
                obj.id_mapa_riesgo = 7
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl, "extraer_y_procesar_vectores", lambda ruta, mapa: None)
        monkeypatch.setattr(
            riesgo_ctrl.BitacoraService,
            "registrar",
            lambda mod, reg_id, acc, est, usr, det: acciones_bitacora.append((mod, reg_id, acc)),
        )
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        geojson_data = json.dumps({
            "type": "Polygon",
            "coordinates": [[[-69.62, 9.93], [-69.61, 9.93], [-69.61, 9.94], [-69.62, 9.93]]],
        }).encode("utf-8")
        archivo = FileStorage(
            stream=io.BytesIO(geojson_data),
            filename="sector_norte.geojson",
            content_type="application/geo+json",
        )

        with app.test_request_context(
            "/geomatica/procesar",
            method="POST",
            data={
                "nombre": "Mapa Riesgo Sector Norte",
                "descripcion": "Delimitación comunitaria",
                "id_actividad": "5",
                "archivo_mapa": archivo,
            },
            content_type="multipart/form-data",
        ):
            login_user(tecnico)
            resp = riesgo_ctrl.procesar_archivo()
            assert resp.status_code == 302
            assert "/dibujar/7" in resp.headers["Location"]

        mapas = [o for o in agregados if isinstance(o, MapaRiesgo)]
        assert len(mapas) == 1
        assert mapas[0].ruta_kml.startswith("privado/mapas/vectores/")
        assert ("geomatica", 7, "Crear") in acciones_bitacora
        assert ("geomatica", 7, "CargarArchivo") in acciones_bitacora
        session_mock.commit.assert_called_once()


def test_cp_api_map_03_registrar_y_actualizar_elemento_geografico_postgis(monkeypatch, tmp_path):
    """CP-API-MAP-03: Registra y actualiza elementos geográficos dibujados en Leaflet con geometría PostGIS."""
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()

    with app.app_context():
        agregados = []

        def _add_fake(obj):
            if isinstance(obj, ElementosMapaRiesgo) and getattr(obj, "id_elemento", None) is None:
                obj.id_elemento = 42
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", MagicMock(get=MagicMock(return_value=MapaRiesgo(id_mapa_riesgo=7))))
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)
        simbolo_creacion = Simbologia(
            id_simbologia=3,
            categoria="Riesgo",
            nombre_elemento="Punto de Inundación",
            tipo_geometria="Point",
            estilo_defecto={},
        )
        monkeypatch.setattr(riesgo_ctrl.Simbologia, "query", MagicMock(get=MagicMock(return_value=simbolo_creacion)))

        # 1. Payload incompleto -> HTTP 400
        with app.test_request_context("/geomatica/elementos", method="POST", json={"id_mapa_riesgo": 7}):
            login_user(tecnico)
            res_400 = riesgo_ctrl.crear_mapa()
            _, code_400 = res_400 if isinstance(res_400, tuple) else (res_400, res_400.status_code)
            assert code_400 == 400

        # 2. Registro válido -> HTTP 201
        payload_ok = {
            "id_mapa_riesgo": 7,
            "id_simbologia": 3,
            "nombre_propio": "Quebrada El Toro",
            "descripcion": "Zona susceptible a crecida",
            "geometria": {"type": "Point", "coordinates": [-69.62, 9.93]},
        }
        with app.test_request_context("/geomatica/elementos", method="POST", json=payload_ok):
            login_user(tecnico)
            res_201 = riesgo_ctrl.crear_mapa()
            resp_201, code_201 = res_201 if isinstance(res_201, tuple) else (res_201, res_201.status_code)
            assert code_201 == 201
            assert resp_201.get_json()["id_elemento"] == 42

        elemento_obj = [o for o in agregados if isinstance(o, ElementosMapaRiesgo)][0]

        # 3. Actualización del elemento -> HTTP 200
        query_el = MagicMock()
        query_el.get_or_404.return_value = elemento_obj
        monkeypatch.setattr(riesgo_ctrl.ElementosMapaRiesgo, "query", query_el)
        simbolo_obj = Simbologia(
            id_simbologia=4,
            categoria="Riesgo",
            nombre_elemento="Punto de Inundación",
            tipo_geometria="Point",
            estilo_defecto={},
        )
        monkeypatch.setattr(riesgo_ctrl.Simbologia, "query", MagicMock(get=MagicMock(return_value=simbolo_obj)))

        with app.test_request_context(
            "/geomatica/elementos/42",
            method="PUT",
            json={
                "id_simbologia": 4,
                "descripcion": "Zona crítica canalizada",
                "geometria": {"type": "Point", "coordinates": [-69.615, 9.932]},
            },
        ):
            login_user(tecnico)
            res_upd = riesgo_ctrl.actualizar_elemento(42)
            _, code_upd = res_upd if isinstance(res_upd, tuple) else (res_upd, res_upd.status_code)
            assert code_upd == 200
            assert elemento_obj.id_simbologia == 4
            assert elemento_obj.descripcion_especifica == "Zona crítica canalizada"

        riesgo_ctrl.Simbologia.query.get.return_value = None
        with app.test_request_context(
            "/geomatica/elementos/42",
            method="PUT",
            json={"id_simbologia": 999},
        ):
            login_user(tecnico)
            respuesta_invalida = riesgo_ctrl.actualizar_elemento(42)
            _, codigo_invalido = (
                respuesta_invalida
                if isinstance(respuesta_invalida, tuple)
                else (respuesta_invalida, respuesta_invalida.status_code)
            )
        assert codigo_invalido == 400
        assert session_mock.commit.call_count == 2


def test_cp_api_map_04_gestion_simbologia_y_eliminacion_mapa(monkeypatch, tmp_path):
    """CP-API-MAP-04: Crea simbología, bloquea borrado en uso (409) y elimina mapa de riesgo limpio."""
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()

    with app.app_context():
        agregados = []

        def _add_fake(obj):
            if isinstance(obj, Simbologia) and getattr(obj, "id_simbologia", None) is None:
                obj.id_simbologia = 9
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        # 1. Crear simbología -> HTTP 201
        datos_simb = json.dumps({
            "categoria": "Hidrología",
            "nombre_elemento": "Punto de Inundación",
            "tipo_geometria": "Point",
            "estilo_defecto": {"color": "#0055ff"},
        })
        with app.test_request_context("/geomatica/simbologia", method="POST", data={"datos": datos_simb}):
            login_user(tecnico)
            res_simb = riesgo_ctrl.crear_simbologia()
            _, code_simb = res_simb if isinstance(res_simb, tuple) else (res_simb, res_simb.status_code)
            assert code_simb == 201

        simbolo_obj = [o for o in agregados if isinstance(o, Simbologia)][0]

        # 2. Eliminar simbología en uso -> IntegrityError -> HTTP 409
        monkeypatch.setattr(riesgo_ctrl.Simbologia, "query", MagicMock(get=MagicMock(return_value=simbolo_obj)))
        session_mock.commit.side_effect = IntegrityError("DELETE FROM simbologia", {}, Exception("FK constraint"))

        with app.test_request_context("/geomatica/simbologia/9", method="DELETE"):
            login_user(tecnico)
            res_409 = riesgo_ctrl.eliminar_simbologia(9)
            _, code_409 = res_409 if isinstance(res_409, tuple) else (res_409, res_409.status_code)
            assert code_409 == 409
            session_mock.rollback.assert_called_once()

        # 3. Eliminar mapa de riesgo sin dependencias -> HTTP 200
        session_mock.commit.side_effect = None
        mapa_obj = MapaRiesgo(id_mapa_riesgo=7, nombre="Mapa Prueba", ruta_kml=None, ruta_imagen_mapa=None)
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", MagicMock(get=MagicMock(return_value=mapa_obj)))

        with app.test_request_context("/geomatica/mapas/7", method="DELETE"):
            login_user(tecnico)
            res_del_mapa = riesgo_ctrl.eliminar_mapa(7)
            _, code_del_mapa = res_del_mapa if isinstance(res_del_mapa, tuple) else (res_del_mapa, res_del_mapa.status_code)
            assert code_del_mapa == 200
            session_mock.delete.assert_called_with(mapa_obj)


def test_imagen_guia_se_valida_y_se_guarda_sin_perder_layout(monkeypatch, tmp_path):
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()

    image_bytes = io.BytesIO()
    Image.new("RGB", (4, 4), color="blue").save(image_bytes, format="PNG")
    png = image_bytes.getvalue()
    archivo = FileStorage(stream=io.BytesIO(png), filename="referencia.png", content_type="image/png")
    error = riesgo_ctrl._validar_archivo_icono(archivo)
    assert error is None

    archivo_malicioso = FileStorage(stream=io.BytesIO(png), filename="referencia.svg")
    assert riesgo_ctrl._validar_archivo_icono(archivo_malicioso)
    archivo_ext_mal = FileStorage(stream=io.BytesIO(png), filename="referencia.jpg")
    assert "no coincide" in riesgo_ctrl._validar_archivo_icono(archivo_ext_mal)

    mapa = MapaRiesgo(id_mapa_riesgo=7, nombre="Mapa prueba", ruta_imagen_mapa=None)
    mapa.limites_layout = [[9.93, -69.62], [9.94, -69.61]]

    with app.app_context():
        session_mock = MagicMock()
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", MagicMock(get_or_404=MagicMock(return_value=mapa)))
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)

        with app.test_request_context(
            "/geomatica/mapas/7/imagen-guia",
            method="POST",
            data={"imagen_guia": FileStorage(stream=io.BytesIO(png), filename="referencia.png")},
            content_type="multipart/form-data",
        ):
            login_user(tecnico)
            respuesta, codigo = riesgo_ctrl.subir_imagen_guia(7)

        assert codigo == 201
        assert respuesta.get_json()["status"] == "success"
        assert mapa.ruta_imagen_mapa.startswith("privado/mapas/imagenes/")
        assert mapa.limites_layout == [[9.93, -69.62], [9.94, -69.61]]
        assert mapa.limites_imagen is None
        assert session_mock.commit.call_count == 1
        assert list((tmp_path / "uploads" / "mapas" / "imagenes").glob("*.png"))

        ruta_relativa_windows = mapa.ruta_imagen_mapa[len("privado/"):].replace("/", "\\")
        monkeypatch.setattr(
            riesgo_ctrl,
            "os",
            SimpleNamespace(path=SimpleNamespace(
                join=os.path.join,
                basename=os.path.basename,
                isfile=os.path.isfile,
                relpath=lambda *args: ruta_relativa_windows,
            )),
        )
        send_original = riesgo_ctrl.send_from_directory

        def enviar_archivo_con_separadores_normalizados(directorio, ruta, **kwargs):
            assert "\\" not in ruta
            return send_original(directorio, ruta, **kwargs)

        monkeypatch.setattr(
            riesgo_ctrl,
            "send_from_directory",
            enviar_archivo_con_separadores_normalizados,
        )
        with app.test_request_context("/geomatica/mapas/7/archivo/imagen"):
            login_user(tecnico)
            respuesta_imagen = riesgo_ctrl.archivo_mapa_riesgo(7, "imagen")

        assert respuesta_imagen.status_code == 200
        respuesta_imagen.direct_passthrough = False
        assert respuesta_imagen.get_data() == png


def test_obtener_mapa_informa_si_la_imagen_guia_no_existe(monkeypatch, tmp_path):
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()
    mapa = MapaRiesgo(
        id_mapa_riesgo=7,
        nombre="Mapa prueba",
        ruta_imagen_mapa="privado/mapas/imagenes/imagen-ausente.png",
    )

    with app.app_context():
        session_mock = MagicMock()
        session_mock.query.return_value.join.return_value.filter.return_value.all.return_value = []
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", MagicMock(get=MagicMock(return_value=mapa)))
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)

        with app.test_request_context("/geomatica/mapas/7"):
            login_user(tecnico)
            respuesta, codigo = riesgo_ctrl.obtener_mapa(7)

        assert codigo == 200
        datos = respuesta.get_json()
        assert datos["ruta_imagen_mapa"] is None
        assert datos["imagen_guia_no_disponible"] is True


def test_limites_geograficos_y_compatibilidad_de_jsonb_legacy():
    assert riesgo_ctrl._validar_limites_geograficos([[9.93, -69.62], [9.94, -69.61]])
    assert not riesgo_ctrl._validar_limites_geograficos([[9.94, -69.62], [9.93, -69.61]])
    assert not riesgo_ctrl._validar_limites_geograficos([[float("nan"), -69.62], [9.94, -69.61]])
    assert not riesgo_ctrl._validar_limites_geograficos([[True, -69.62], [9.94, -69.61]])
    assert riesgo_ctrl._validar_geometria_elemento({"type": "Point", "coordinates": [-69.62, 9.93]})
    assert riesgo_ctrl._validar_geometria_elemento({
        "type": "LineString",
        "coordinates": [[-69.62, 9.93], [-69.61, 9.94]],
    })
    assert riesgo_ctrl._validar_geometria_elemento({
        "type": "Polygon",
        "coordinates": [[[-69.62, 9.93], [-69.61, 9.93], [-69.61, 9.94], [-69.62, 9.93]]],
    })
    assert not riesgo_ctrl._validar_geometria_elemento({"type": "Point", "coordinates": [181, 9.93]})
    assert not riesgo_ctrl._validar_geometria_elemento({"type": "LineString", "coordinates": [[0, 0]]})
    assert not riesgo_ctrl._validar_geometria_elemento({
        "type": "Polygon",
        "coordinates": [[[-69.62, 9.93], [-69.61, 9.93], [-69.61, 9.94], [-69.62, 9.94]]],
    })

    legacy_layout = [[9.93, -69.62], [9.94, -69.61]]
    mapa = MapaRiesgo()
    mapa._limites_configuracion = legacy_layout
    assert mapa.limites_layout == legacy_layout
    assert mapa.limites_imagen is None

    imagen_layout = [[9.92, -69.63], [9.95, -69.60]]
    mapa.limites_imagen = imagen_layout
    assert mapa.limites_layout == legacy_layout
    assert mapa.limites_imagen == imagen_layout
    mapa.limites_layout = None
    assert mapa.limites_layout is None
    assert mapa.limites_imagen == imagen_layout


def test_actualizar_mapa_guarda_ambos_limites_y_rechaza_coordenadas_invalidas(monkeypatch, tmp_path):
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()
    mapa = MapaRiesgo(id_mapa_riesgo=7, nombre="Mapa prueba")
    mapa.limites_layout = [[9.93, -69.62], [9.94, -69.61]]

    with app.app_context():
        session_mock = MagicMock()
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", MagicMock(get=MagicMock(return_value=mapa)))
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)
        limites_imagen = [[9.92, -69.63], [9.95, -69.60]]

        with app.test_request_context("/geomatica/mapas/7", method="PUT", json={"limites_imagen": limites_imagen}):
            login_user(tecnico)
            respuesta, codigo = riesgo_ctrl.actualizar_mapa(7)
        assert codigo == 200
        assert mapa.limites_layout == [[9.93, -69.62], [9.94, -69.61]]
        assert mapa.limites_imagen == limites_imagen

        with app.test_request_context("/geomatica/mapas/7", method="PUT", json={"limites_imagen": [[91, 0], [92, 1]]}):
            login_user(tecnico)
            respuesta_invalida, codigo_invalido = riesgo_ctrl.actualizar_mapa(7)
        assert codigo_invalido == 400
        assert session_mock.commit.call_count == 1


def test_actualizar_mapa_valida_y_guarda_geometria_comunitaria(monkeypatch, tmp_path):
    app = _crear_app_mapas(tmp_path)
    tecnico = _tecnico_mock()
    mapa = MapaRiesgo(id_mapa_riesgo=7, nombre="Mapa prueba")

    with app.app_context():
        session_mock = MagicMock()
        monkeypatch.setattr(riesgo_ctrl.db, "session", session_mock)
        monkeypatch.setattr(riesgo_ctrl.MapaRiesgo, "query", MagicMock(get=MagicMock(return_value=mapa)))
        monkeypatch.setattr(riesgo_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(riesgo_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        with app.test_request_context(
            "/geomatica/mapas/7",
            method="PUT",
            json={"geometria_comunidad": "not geojson"},
        ):
            login_user(tecnico)
            _, codigo_invalido = riesgo_ctrl.actualizar_mapa(7)
        assert codigo_invalido == 400
        assert session_mock.commit.call_count == 0

        multipoligono = {
            "type": "MultiPolygon",
            "coordinates": [[[
                [-69.62, 9.93], [-69.61, 9.93], [-69.61, 9.94],
                [-69.62, 9.94], [-69.62, 9.93],
            ]]],
        }
        with app.test_request_context(
            "/geomatica/mapas/7",
            method="PUT",
            json={"geometria_comunidad": multipoligono},
        ):
            login_user(tecnico)
            _, codigo_valido = riesgo_ctrl.actualizar_mapa(7)
        assert codigo_valido == 200
        assert mapa.poligonal_comunidad is not None
        assert session_mock.commit.call_count == 1

        with app.test_request_context(
            "/geomatica/mapas/7",
            method="PUT",
            json={"geometria_comunidad": None},
        ):
            login_user(tecnico)
            _, codigo_eliminacion = riesgo_ctrl.actualizar_mapa(7)
        assert codigo_eliminacion == 200
        assert mapa.poligonal_comunidad is None
        assert session_mock.commit.call_count == 2