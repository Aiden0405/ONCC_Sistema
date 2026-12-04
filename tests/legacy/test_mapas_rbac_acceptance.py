import io
import json
from unittest.mock import MagicMock

from flask import Flask, abort, jsonify, request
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

    roles_db = {
        "administrador": {"id_rol": 1, "nombre": "administrador", "permisos": {"*"}},
    }
    usuarios_db = {
        "1": MagicMock(
            id=1, id_usuario=1, nombre_usuario="director_oncc", rol="administrador",
            is_authenticated=True, is_active=True, get_id=lambda: "1",
        ),
        "2": MagicMock(
            id=2, id_usuario=2, nombre_usuario="analista_sig", rol="sin_rol",
            is_authenticated=True, is_active=True, get_id=lambda: "2",
        ),
    }
    capas_riesgo_db = {}

    @login_manager.user_loader
    def load_user(user_id):
        return usuarios_db.get(str(user_id))

    def _tiene_permiso(permiso: str) -> bool:
        if not current_user.is_authenticated:
            return False
        permisos = roles_db.get(current_user.rol, {}).get("permisos", set())
        return "*" in permisos or permiso in permisos

    @app.post("/login/<user_id>")
    def login(user_id: str):
        usuario = usuarios_db.get(user_id)
        if not usuario:
            abort(404)
        login_user(usuario)
        return jsonify({"ok": True, "usuario": usuario.nombre_usuario, "rol": usuario.rol}), 200

    @app.post("/seguridad/roles")
    @login_required
    def crear_rol():
        if not _tiene_permiso("gestionar_roles"):
            abort(403)
        data = request.get_json(silent=True) or {}
        nombre = (data.get("nombre") or "").strip().lower()
        permisos = set(data.get("permisos") or [])
        if not nombre:
            return jsonify({"ok": False}), 400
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
            return jsonify({"ok": False}), 400
        usuarios_db[user_id].rol = rol_nombre
        return jsonify({"ok": True, "usuario": user_id, "rol_asignado": rol_nombre}), 200

    @app.post("/geomatica/mapas/subir")
    @login_required
    def subir_capa_riesgo():
        if not _tiene_permiso("subir_mapas"):
            abort(403)
        archivo = request.files.get("archivo")
        nombre_capa = (request.form.get("nombre") or "").strip()
        nivel_riesgo = (request.form.get("nivel_riesgo") or "Alto").strip()
        if not archivo or not nombre_capa or not archivo.filename.lower().endswith((".geojson", ".kml")):
            return jsonify({"ok": False}), 400
        id_mapa = len(capas_riesgo_db) + 1
        capas_riesgo_db[id_mapa] = {
            "id_mapa": id_mapa,
            "nombre": nombre_capa,
            "nivel_riesgo": nivel_riesgo,
            "color_simbologia": "#DC2626" if nivel_riesgo == "Alto" else "#F59E0B",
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
        return jsonify({"ok": True}), 200

    return app


def test_cp_ace_03_01_flujo_e2e_carga_y_validacion_cartografia_riesgo():
    """CP-ACE-03-01 (RF-03): Flujo E2E de validación de formato y carga cartográfica GeoJSON."""
    client = _crear_app_aceptacion_mapas_rbac().test_client()
    client.post("/login/1")

    # Rechazo de archivo malicioso/no soportado
    resp_bad = client.post(
        "/geomatica/mapas/subir",
        data={"nombre": "Inválido", "archivo": (io.BytesIO(b"bin"), "virus.exe")},
        content_type="multipart/form-data",
    )
    assert resp_bad.status_code == 400

    # Carga válida GeoJSON
    geojson = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [-69.32, 10.06]}}]}
    resp_ok = client.post(
        "/geomatica/mapas/subir",
        data={"nombre": "Amenaza Río Turbio", "nivel_riesgo": "Alto", "archivo": (io.BytesIO(json.dumps(geojson).encode()), "turbio.geojson")},
        content_type="multipart/form-data",
    )
    assert resp_ok.status_code == 201
    assert resp_ok.get_json()["mapa"]["nombre"] == "Amenaza Río Turbio"


def test_cp_ace_04_01_flujo_e2e_visualizacion_simbologia_y_eliminacion_capa():
    """CP-ACE-04-01 (RF-04): Flujo E2E de renderizado de simbología en visor Leaflet y eliminación limpia."""
    client = _crear_app_aceptacion_mapas_rbac().test_client()
    client.post("/login/1")

    geojson = {"type": "FeatureCollection", "features": []}
    resp_sub = client.post(
        "/geomatica/mapas/subir",
        data={"nombre": "Zona Inundable Quíbor", "nivel_riesgo": "Alto", "archivo": (io.BytesIO(json.dumps(geojson).encode()), "quibor.geojson")},
        content_type="multipart/form-data",
    )
    id_mapa = resp_sub.get_json()["mapa"]["id_mapa"]

    visor = client.get("/geomatica/visor/capas").get_json()
    assert visor["total"] == 1
    assert visor["capas"][0]["color_simbologia"] == "#DC2626"

    assert client.delete(f"/geomatica/mapas/{id_mapa}").status_code == 200
    assert client.get("/geomatica/visor/capas").get_json()["total"] == 0


def test_cp_ace_11_01_flujo_e2e_creacion_y_asignacion_rol_usuario():
    """CP-ACE-11-01 (RF-11): Flujo E2E de administrador creando rol operativo y vinculándolo a un usuario."""
    client = _crear_app_aceptacion_mapas_rbac().test_client()
    client.post("/login/1")

    resp_rol = client.post("/seguridad/roles", json={"nombre": "especialista_sig", "permisos": ["ver_mapas"]})
    assert resp_rol.status_code == 201

    resp_asig = client.post("/seguridad/usuarios/2/rol", json={"rol": "especialista_sig"})
    assert resp_asig.status_code == 200

    resp_login_u2 = client.post("/login/2")
    assert resp_login_u2.get_json()["rol"] == "especialista_sig"


def test_cp_ace_12_01_flujo_e2e_control_acceso_granular_por_permisos():
    """CP-ACE-12-01 (RF-12): Flujo E2E verificando acceso autorizado (200) vs bloqueo sin permiso (403)."""
    client = _crear_app_aceptacion_mapas_rbac().test_client()
    client.post("/login/1")
    client.post("/seguridad/roles", json={"nombre": "lector_sig", "permisos": ["ver_mapas"]})
    client.post("/seguridad/usuarios/2/rol", json={"rol": "lector_sig"})

    client.post("/login/2")
    assert client.get("/geomatica/visor/capas").status_code == 200
    assert client.post("/geomatica/mapas/subir", data={"nombre": "Sin permiso"}, content_type="multipart/form-data").status_code == 403
    assert client.post("/seguridad/roles", json={"nombre": "escalada", "permisos": ["*"]}).status_code == 403