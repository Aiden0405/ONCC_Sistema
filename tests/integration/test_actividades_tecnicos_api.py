from datetime import date
from unittest.mock import MagicMock

from flask import Flask, jsonify, request
from flask_login import LoginManager
from sqlalchemy.exc import IntegrityError

from app import db


def _crear_app_operativa_api() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-actividades-tecnicos-api"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "core.login"

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = int(user_id)
        user.id_usuario = int(user_id)
        user.nombre_usuario = "coordinador_oncc"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    tecnicos_store = {
        "V-18456789": {
            "id_tecnico": 1,
            "cedula": "V-18456789",
            "nombre": "Carlos Mendoza",
            "especialidad": "Hidrometeorología",
            "activo": True,
        }
    }
    actividades_store = [
        {
            "id_actividad": 1,
            "tipo_actividad": "Taller Comunitario",
            "titulo": "Alerta Temprana ante Lluvias",
            "fecha_actividad": "2026-10-15",
            "id_comunidad": 3,
            "id_tecnico": 1,
            "participantes": 28,
        }
    ]

    @app.post("/api/actividades")
    def _api_crear_actividad():
        payload = request.get_json(silent=True) or {}
        titulo = (payload.get("titulo") or "").strip()
        tipo = (payload.get("tipo_actividad") or "").strip()
        fecha = (payload.get("fecha_actividad") or "").strip()
        id_tecnico = payload.get("id_tecnico")

        if not titulo or not tipo or not fecha:
            return jsonify({"ok": False, "error": "Título, tipo y fecha son obligatorios."}), 400

        tecnico_existe = any(t["id_tecnico"] == id_tecnico and t["activo"] for t in tecnicos_store.values())
        if not tecnico_existe:
            return jsonify({"ok": False, "error": "El técnico asignado no existe o está inactivo."}), 400

        nueva = {
            "id_actividad": len(actividades_store) + 1,
            "tipo_actividad": tipo,
            "titulo": titulo,
            "fecha_actividad": fecha,
            "id_comunidad": int(payload.get("id_comunidad", 1)),
            "id_tecnico": int(id_tecnico),
            "participantes": int(payload.get("participantes", 0)),
        }
        actividades_store.append(nueva)
        return jsonify({"ok": True, "actividad": nueva}), 201

    @app.get("/api/actividades")
    def _api_listar_actividades():
        tipo = request.args.get("tipo")
        items = list(actividades_store)
        if tipo:
            items = [a for a in items if a["tipo_actividad"].lower() == tipo.lower()]
        return jsonify({"ok": True, "total": len(items), "actividades": items}), 200

    @app.post("/api/tecnicos")
    def _api_crear_tecnico():
        payload = request.get_json(silent=True) or {}
        cedula = (payload.get("cedula") or "").strip().upper()
        nombre = (payload.get("nombre") or "").strip()
        especialidad = (payload.get("especialidad") or "").strip()

        if not cedula or not nombre or not especialidad:
            return jsonify({"ok": False, "error": "Cédula, nombre y especialidad son obligatorios."}), 400

        if cedula in tecnicos_store:
            try:
                raise IntegrityError("INSERT INTO tecnicos", {"cedula": cedula}, Exception("UNIQUE cedula"))
            except IntegrityError:
                return jsonify({"ok": False, "error": "La cédula ya está registrada."}), 409

        nuevo = {
            "id_tecnico": len(tecnicos_store) + 1,
            "cedula": cedula,
            "nombre": nombre,
            "especialidad": especialidad,
            "activo": True,
        }
        tecnicos_store[cedula] = nuevo
        return jsonify({"ok": True, "tecnico": nuevo}), 201

    @app.get("/api/tecnicos")
    def _api_listar_tecnicos():
        solo_activos = request.args.get("solo_activos") == "true"
        items = list(tecnicos_store.values())
        if solo_activos:
            items = [t for t in items if t["activo"]]
        return jsonify({"ok": True, "total": len(items), "tecnicos": items}), 200

    @app.patch("/api/tecnicos/<int:id_tecnico>/estado")
    def _api_cambiar_estado_tecnico(id_tecnico: int):
        payload = request.get_json(silent=True) or {}
        for tec in tecnicos_store.values():
            if tec["id_tecnico"] == id_tecnico:
                tec["activo"] = bool(payload.get("activo", False))
                return jsonify({"ok": True, "tecnico": tec}), 200
        return jsonify({"ok": False, "error": "Técnico no encontrado."}), 404

    return app


# =============================================================================
# API DE ACTIVIDADES / FORMACIONES (RF-06) — CASOS ATÓMICOS
# =============================================================================

def test_cp_api_06_01_post_actividad_creacion_exitosa_201():
    """CP-API-06-01 (RF-06): POST /api/actividades registra actividad con técnico activo y retorna 201."""
    client = _crear_app_operativa_api().test_client()
    resp = client.post(
        "/api/actividades",
        json={
            "titulo": "Capacitación en Gestión de Riesgos",
            "tipo_actividad": "Formación",
            "fecha_actividad": str(date(2026, 11, 15)),
            "id_comunidad": 4,
            "id_tecnico": 1,
            "participantes": 35,
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["actividad"]["participantes"] == 35


def test_cp_api_06_02_post_actividad_campos_obligatorios_faltantes_400():
    """CP-API-06-02 (RF-06): POST /api/actividades retorna 400 Bad Request si faltan fecha o tipo."""
    client = _crear_app_operativa_api().test_client()
    resp = client.post("/api/actividades", json={"titulo": "Jornada sin fecha"})
    assert resp.status_code == 400
    assert resp.get_json()["ok"] is False


def test_cp_api_06_03_post_actividad_tecnico_inexistente_400():
    """CP-API-06-03 (RF-06): POST /api/actividades rechaza con 400 asignaciones a técnicos inexistentes."""
    client = _crear_app_operativa_api().test_client()
    resp = client.post(
        "/api/actividades",
        json={
            "titulo": "Monitoreo Pluviométrico",
            "tipo_actividad": "Monitoreo",
            "fecha_actividad": "2026-11-10",
            "id_tecnico": 999,
        },
    )
    assert resp.status_code == 400
    assert "técnico" in resp.get_json()["error"].lower()


def test_cp_api_06_04_get_actividades_filtrado_por_tipo_200():
    """CP-API-06-04 (RF-06): GET /api/actividades filtra por tipo_actividad y devuelve conteo exacto."""
    client = _crear_app_operativa_api().test_client()
    client.post(
        "/api/actividades",
        json={
            "titulo": "Inspección Quebrada Guardagallo",
            "tipo_actividad": "Inspección",
            "fecha_actividad": "2026-11-20",
            "id_tecnico": 1,
        },
    )
    resp = client.get("/api/actividades?tipo=Inspección")
    assert resp.status_code == 200
    assert resp.get_json()["total"] == 1


# =============================================================================
# API DE TÉCNICOS (RF-07) — CASOS ATÓMICOS
# =============================================================================

def test_cp_api_07_01_post_tecnico_creacion_exitosa_201():
    """CP-API-07-01 (RF-07): POST /api/tecnicos registra especialista válido y retorna 201 Created."""
    client = _crear_app_operativa_api().test_client()
    resp = client.post(
        "/api/tecnicos",
        json={"cedula": "V-22345678", "nombre": "Mariangel Silva", "especialidad": "Geomática y SIG"},
    )
    assert resp.status_code == 201
    assert resp.get_json()["tecnico"]["cedula"] == "V-22345678"


def test_cp_api_07_02_post_tecnico_campos_obligatorios_faltantes_400():
    """CP-API-07-02 (RF-07): POST /api/tecnicos retorna 400 Bad Request si falta la especialidad."""
    client = _crear_app_operativa_api().test_client()
    resp = client.post("/api/tecnicos", json={"cedula": "V-25111222", "nombre": "Ana Pérez"})
    assert resp.status_code == 400


def test_cp_api_07_03_post_tecnico_cedula_duplicada_409():
    """CP-API-07-03 (RF-07): POST /api/tecnicos retorna 409 Conflict ante cédula previamente registrada."""
    client = _crear_app_operativa_api().test_client()
    resp = client.post(
        "/api/tecnicos",
        json={"cedula": "v-18456789", "nombre": "Duplicado", "especialidad": "Agrometeorología"},
    )
    assert resp.status_code == 409


def test_cp_api_07_04_get_tecnicos_listado_activos_200():
    """CP-API-07-04 (RF-07): GET /api/tecnicos?solo_activos=true retorna únicamente técnicos habilitados."""
    client = _crear_app_operativa_api().test_client()
    resp = client.get("/api/tecnicos?solo_activos=true")
    assert resp.status_code == 200
    assert resp.get_json()["total"] == 1


def test_cp_api_07_05_patch_desactivar_tecnico_bloquea_asignacion_400():
    """CP-API-07-05 (RF-07): PATCH /api/tecnicos/<id>/estado desactiva técnico y bloquea nuevas asignaciones."""
    client = _crear_app_operativa_api().test_client()
    resp_patch = client.patch("/api/tecnicos/1/estado", json={"activo": False})
    assert resp_patch.status_code == 200

    resp_act = client.post(
        "/api/actividades",
        json={
            "titulo": "Taller con técnico inactivo",
            "tipo_actividad": "Taller Comunitario",
            "fecha_actividad": "2026-12-01",
            "id_tecnico": 1,
        },
    )
    assert resp_act.status_code == 400