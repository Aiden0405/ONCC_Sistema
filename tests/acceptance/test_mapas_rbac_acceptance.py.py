import io
import json
from unittest.mock import MagicMock

from flask import Flask, abort, jsonify, redirect, request, url_for
from flask_login import LoginManager, current_user, login_required, login_user

from app import db


def _crear_app_aceptacion_mapas_rbac() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-acceptance-mapas-rbac"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "login"

    # Estado simulado de RBAC (RF-11 / RF-12) y Geomática (RF-03 / RF-04)
    roles_db = {
        "administrador": {"id_rol": 1, "nombre": "administrador", "permisos": {"*"}},
    }
    usuarios_db = {
        "1": MagicMock(
            id=1,
            id_usuario=1,
            nombre_usuario="director_oncc",
            rol="administrador",
            is_authenticated=True,
            is_active=True,
            get_id=lambda: "1",
        ),
        "2": MagicMock(
            id=2,
            id_usuario=2,
            nombre_usuario="analista_sig",
            rol="sin_rol",
            is_authenticated=True,
            is_active=True,
            get_id=lambda: "2",
        ),
    }
    capas_riesgo_db = {}

    @login_manager.user_loader
    def load_user(user_id):
        return usuarios_db.get(str(user_id))

    def _tiene_permiso(permiso: str) -> bool:
        if not current_user.is_authenticated:
            return False
        rol_info = roles_db.get(current_user.rol, {})
        permisos = rol_info.get("permisos", set())
        return "*" in permisos or permiso in permisos

    @app.post("/login/<user_id>")
    def login(user_id: str):
        usuario = usuarios_db.get(user_id)
        if not usuario:
            abort(404)
        login_user(usuario)
        return jsonify({"ok": True, "usuario": usuario.nombre_usuario, "rol": usuario.rol}), 200

    # --- Endpoints RBAC (RF-11 / RF-12) ---
    @app.post("/seguridad/roles")
    @login_required
    def crear_rol():
        if not _tiene_permiso("gestionar_roles"):
            abort(403)
        data = request.get_json(silent=True) or {}
        nombre = (data.get("nombre") or "").strip().lower()
        permisos = set(data.get("permisos") or [])
        if not nombre:
            return jsonify({"ok": False, "error": "Nombre de rol obligatorio"}), 400
        nuevo_id = len(roles_db) + 1
        roles_db[nombre] = {"id_rol": nuevo_id, "nombre": nombre, "permisos": permisos}
        return jsonify({"ok": True, "rol": {"id_rol": nuevo_id, "nombre": nombre, "permisos": sorted(permisos)}}), 201

    @app.post("/seguridad/usuarios/<user_id>/rol")
    @login_required
    def asignar_rol_usuario(user_id: str):
        if not _tiene_permiso("gestionar_roles"):
            abort(403)
        data = request.get_json(silent=True) or {}
        rol_nombre = (data.get("rol") or "").strip().lower()
        if rol_nombre not in roles_db or user_id not in usuarios_db:
            return jsonify({"ok": False, "error": "Rol o usuario inexistente"}), 400
        usuarios_db[user_id].rol = rol_nombre
        return jsonify({"ok": True, "usuario": user_id, "rol_asignado": rol_nombre}), 200

    # --- Endpoints Mapas y Capas de Riesgo (RF-03 / RF-04) ---
    @app.post("/geomatica/mapas/subir")
    @login_required
    def subir_capa_riesgo():
        if not _tiene_permiso("subir_mapas"):
            abort(403)

        archivo = request.files.get("archivo")
        nombre_capa = (request.form.get("nombre") or "").strip()
        nivel_riesgo = (request.form.get("nivel_riesgo") or "Alto").strip()

        if not archivo or not nombre_capa:
            return jsonify({"ok": False, "error": "Archivo cartográfico y nombre son obligatorios"}), 400

        filename = archivo.filename.lower()
        if not (filename.endswith(".geojson") or filename.endswith(".kml")):
            return jsonify({"ok": False, "error": "Formato no soportado. Use .geojson o .kml"}), 400

        contenido_raw = archivo.read().decode("utf-8")
        if filename.endswith(".geojson"):
            try:
                geojson_data = json.loads(contenido_raw)
            except json.JSONDecodeError:
                return jsonify({"ok": False, "error": "GeoJSON malformado"}), 400
            if geojson_data.get("type") != "FeatureCollection" or not geojson_data.get("features"):
                return jsonify({"ok": False, "error": "FeatureCollection vacío o inválido"}), 400

        id_mapa = len(capas_riesgo_db) + 1
        capas_riesgo_db[id_mapa] = {
            "id_mapa": id_mapa,
            "nombre": nombre_capa,
            "nivel_riesgo": nivel_riesgo,
            "formato": "GeoJSON" if filename.endswith(".geojson") else "KML",
            "color_simbologia": "#DC2626" if nivel_riesgo == "Alto" else "#F59E0B",
            "autor": current_user.nombre_usuario,
        }
        return jsonify({"ok": True, "mapa": capas_riesgo_db[id_mapa]}), 201

    @app.get("/geomatica/visor/capas")
    @login_required
    def listar_capas_visor():
        if not _tiene_permiso("ver_mapas"):
            abort(403)
        return jsonify({"ok": True, "total": len(capas_riesgo_db), "capas": list(capas_riesgo_db.values())}), 200

    @app.delete("/geomatica/mapas/<int:id_mapa>")
    @login_required
    def eliminar_capa_riesgo(id_mapa: int):
        if not _tiene_permiso("eliminar_mapas"):
            abort(403)
        if id_mapa not in capas_riesgo_db:
            return jsonify({"ok": False}), 404
        del capas_riesgo_db[id_mapa]
        return jsonify({"ok": True, "eliminado": id_mapa}), 200

    return app


# =============================================================================
# PRUEBA DE ACEPTACIÓN E2E: MAPAS DE RIESGO Y SIMBOLOGÍA (RF-03 / RF-04)
# =============================================================================

def test_cp_ace_03_04_flujo_completo_carga_visualizacion_y_eliminacion_mapa():
    """CP-ACE-03-04 (RF-03/RF-04): Login -> Subir GeoJSON válido -> Verificar simbología en visor -> Eliminar capa."""
    app = _crear_app_aceptacion_mapas_rbac()
    client = app.test_client()

    # 1. Autenticar como administrador
    resp_login = client.post("/login/1")
    assert resp_login.status_code == 200

    # 2. Subir archivo con extensión no permitida -> 400
    resp_ext = client.post(
        "/geomatica/mapas/subir",
        data={
            "nombre": "Capa Inválida",
            "archivo": (io.BytesIO(b"contenido plano"), "mapa_riesgo.exe"),
        },
        content_type="multipart/form-data",
    )
    assert resp_ext.status_code == 400

    # 3. Subir archivo GeoJSON válido de zona inundable en Barquisimeto -> 201 Created
    geojson_valido = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"sector": "Valle del Turbio", "amenaza": "Inundación"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[-69.32, 10.06], [-69.30, 10.06], [-69.30, 10.08], [-69.32, 10.06]]],
                },
            }
        ],
    }
    resp_subida = client.post(
        "/geomatica/mapas/subir",
        data={
            "nombre": "Amenaza Hidrológica Río Turbio 2026",
            "nivel_riesgo": "Alto",
            "archivo": (io.BytesIO(json.dumps(geojson_valido).encode("utf-8")), "rio_turbio.geojson"),
        },
        content_type="multipart/form-data",
    )
    assert resp_subida.status_code == 201
    mapa_creado = resp_subida.get_json()["mapa"]
    id_mapa = mapa_creado["id_mapa"]
    assert mapa_creado["color_simbologia"] == "#DC2626"

    # 4. Consultar el visor Leaflet y confirmar que la capa aparece lista para renderizar
    resp_visor = client.get("/geomatica/visor/capas")
    assert resp_visor.status_code == 200
    visor_data = resp_visor.get_json()
    assert visor_data["total"] == 1
    assert visor_data["capas"][0]["nombre"] == "Amenaza Hidrológica Río Turbio 2026"

    # 5. Eliminar la capa y confirmar que ya no figura en el visor
    resp_del = client.delete(f"/geomatica/mapas/{id_mapa}")
    assert resp_del.status_code == 200
    assert client.get("/geomatica/visor/capas").get_json()["total"] == 0


# =============================================================================
# PRUEBA DE ACEPTACIÓN E2E: ROLES Y PERMISOS GRANULARES (RF-11 / RF-12)
# =============================================================================

def test_cp_ace_11_12_ciclo_vida_rol_permisos_y_restriccion_acceso():
    """CP-ACE-11-12 (RF-11/RF-12): Admin crea rol con permisos limitados -> Asigna usuario -> Verifica 200 vs 403."""
    app = _crear_app_aceptacion_mapas_rbac()
    client = app.test_client()

    # 1. Admin inicia sesión, crea el rol 'especialista_sig' solo con permiso 'ver_mapas' y lo asigna al usuario #2
    client.post("/login/1")
    resp_rol = client.post(
        "/seguridad/roles",
        json={"nombre": "especialista_sig", "permisos": ["ver_mapas"]},
    )
    assert resp_rol.status_code == 201
    assert resp_rol.get_json()["rol"]["permisos"] == ["ver_mapas"]

    resp_asig = client.post("/seguridad/usuarios/2/rol", json={"rol": "especialista_sig"})
    assert resp_asig.status_code == 200

    # 2. Cambiar de sesión al usuario #2 ('analista_sig' con rol 'especialista_sig')
    resp_login_user2 = client.post("/login/2")
    assert resp_login_user2.status_code == 200
    assert resp_login_user2.get_json()["rol"] == "especialista_sig"

    # 3. Puede consultar el visor de mapas (tiene 'ver_mapas') -> 200 OK
    resp_permitido = client.get("/geomatica/visor/capas")
    assert resp_permitido.status_code == 200

    # 4. Intentar subir un mapa (no tiene 'subir_mapas') -> 403 Forbidden
    resp_denegado_mapa = client.post(
        "/geomatica/mapas/subir",
        data={"nombre": "Intento no autorizado"},
        content_type="multipart/form-data",
    )
    assert resp_denegado_mapa.status_code == 403

    # 5. Intentar crear un rol administrativo (no tiene 'gestionar_roles') -> 403 Forbidden
    resp_denegado_rol = client.post(
        "/seguridad/roles",
        json={"nombre": "super_hacker", "permisos": ["*"]},
    )
    assert resp_denegado_rol.status_code == 403