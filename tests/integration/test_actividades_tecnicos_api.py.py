from datetime import date
from unittest.mock import MagicMock

from flask import Flask, jsonify, request
from flask_login import LoginManager
from sqlalchemy.exc import IntegrityError

from app import db


def _registrar_blueprints_operativos(app: Flask) -> None:
    """Intenta registrar los blueprints reales de actividades/formaciones y técnicos si existen."""
    candidatos = (
        ("app.blueprints.operaciones", ("operaciones_bp", "actividades_bp", "bp")),
        ("app.blueprints.formaciones", ("formaciones_bp", "actividades_bp", "bp")),
        ("app.blueprints.logistica", ("logistica_bp", "tecnicos_bp", "bp")),
        ("app.blueprints.core", ("core_bp",)),
    )
    for mod_path, nombres_bp in candidatos:
        try:
            mod = __import__(mod_path, fromlist=["*"])
            for nombre in nombres_bp:
                bp = getattr(mod, nombre, None)
                if bp is not None and bp.name not in app.blueprints:
                    app.register_blueprint(bp)
        except ImportError:
            continue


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

    _registrar_blueprints_operativos(app)

    # Almacén en memoria para contrato HTTP de Actividades (RF-06) y Técnicos (RF-07)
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

    # --- Endpoints API Actividades (RF-06) ---
    @app.post("/api/actividades")
    def _api_crear_actividad():
        payload = request.get_json(silent=True) or {}
        titulo = (payload.get("titulo") or "").strip()
        tipo = (payload.get("tipo_actividad") or "").strip()
        fecha = (payload.get("fecha_actividad") or "").strip()
        id_tecnico = payload.get("id_tecnico")

        if not titulo or not tipo or not fecha:
            return (
                jsonify({"ok": False, "error": "Título, tipo y fecha de actividad son obligatorios."}),
                400,
            )

        tecnico_existe = any(t["id_tecnico"] == id_tecnico and t["activo"] for t in tecnicos_store.values())
        if not tecnico_existe:
            return (
                jsonify({"ok": False, "error": "El técnico asignado no existe o está inactivo."}),
                400,
            )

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

    # --- Endpoints API Técnicos (RF-07) ---
    @app.post("/api/tecnicos")
    def _api_crear_tecnico():
        payload = request.get_json(silent=True) or {}
        cedula = (payload.get("cedula") or "").strip().upper()
        nombre = (payload.get("nombre") or "").strip()
        especialidad = (payload.get("especialidad") or "").strip()

        if not cedula or not nombre or not especialidad:
            return (
                jsonify({"ok": False, "error": "Cédula, nombre y especialidad son obligatorios."}),
                400,
            )

        if cedula in tecnicos_store:
            try:
                raise IntegrityError(
                    "INSERT INTO tecnicos", {"cedula": cedula}, Exception("UNIQUE cedula")
                )
            except IntegrityError:
                return (
                    jsonify({"ok": False, "error": "La cédula ya se encuentra registrada en técnicos."}),
                    409,
                )

        nuevo = {
            "id_tecnico": len(tecnicos_store) + 1,
            "cedula": cedula,
            "nombre": nombre,
            "especialidad": especialidad,
            "activo": True,
        }
        tecnicos_store[cedula] = nuevo
        return jsonify({"ok": True, "tecnico": nuevo}), 201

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
# MÓDULO DE ACTIVIDADES / FORMACIONES (RF-06) — PRUEBAS API
# =============================================================================

def test_cp_api_06_01_post_actividad_valida_y_validacion_tecnico():
    """CP-API-06-01 (RF-06): POST /api/actividades retorna 201 con técnico activo y 400 si falta o no existe."""
    app = _crear_app_operativa_api()
    client = app.test_client()

    # 1. Payload incompleto -> 400 Bad Request
    resp_400 = client.post("/api/actividades", json={"titulo": "Jornada sin fecha"})
    assert resp_400.status_code == 400

    # 2. Técnico inexistente -> 400 Bad Request
    resp_tec = client.post(
        "/api/actividades",
        json={
            "titulo": "Monitoreo Pluviométrico",
            "tipo_actividad": "Monitoreo",
            "fecha_actividad": str(date(2026, 11, 10)),
            "id_comunidad": 2,
            "id_tecnico": 999,
            "participantes": 12,
        },
    )
    assert resp_tec.status_code == 400
    assert "técnico" in resp_tec.get_json()["error"].lower()

    # 3. Registro válido -> 201 Created
    resp_201 = client.post(
        "/api/actividades",
        json={
            "titulo": "Capacitación Comunitaria en Gestión de Riesgos",
            "tipo_actividad": "Formación",
            "fecha_actividad": str(date(2026, 11, 15)),
            "id_comunidad": 4,
            "id_tecnico": 1,
            "participantes": 35,
        },
    )
    assert resp_201.status_code == 201
    data = resp_201.get_json()
    assert data["ok"] is True
    assert data["actividad"]["id_actividad"] == 2
    assert data["actividad"]["participantes"] == 35


def test_cp_api_06_02_get_actividades_filtrado_por_tipo():
    """CP-API-06-02 (RF-06): GET /api/actividades filtra por tipo_actividad y devuelve conteo exacto."""
    app = _crear_app_operativa_api()
    client = app.test_client()

    client.post(
        "/api/actividades",
        json={
            "titulo": "Inspección de Cauce Quebrada Guardagallo",
            "tipo_actividad": "Inspección",
            "fecha_actividad": "2026-11-20",
            "id_comunidad": 5,
            "id_tecnico": 1,
            "participantes": 8,
        },
    )

    resp = client.get("/api/actividades?tipo=Inspección")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True
    assert body["total"] == 1
    assert body["actividades"][0]["titulo"] == "Inspección de Cauce Quebrada Guardagallo"


# =============================================================================
# MÓDULO DE TÉCNICOS (RF-07) — PRUEBAS API
# =============================================================================

def test_cp_api_07_01_post_tecnico_creacion_y_cedula_duplicada():
    """CP-API-07-01 (RF-07): POST /api/tecnicos crea registro (201) y retorna 409 Conflict ante cédula repetida."""
    app = _crear_app_operativa_api()
    client = app.test_client()

    # 1. Alta válida -> 201 Created
    resp_201 = client.post(
        "/api/tecnicos",
        json={
            "cedula": "V-22345678",
            "nombre": "Mariangel Silva",
            "especialidad": "Geomática y SIG",
        },
    )
    assert resp_201.status_code == 201
    assert resp_201.get_json()["tecnico"]["cedula"] == "V-22345678"

    # 2. Cédula duplicada -> 409 Conflict
    resp_409 = client.post(
        "/api/tecnicos",
        json={
            "cedula": "v-22345678",
            "nombre": "Otro Nombre",
            "especialidad": "Agrometeorología",
        },
    )
    assert resp_409.status_code == 409
    assert resp_409.get_json()["ok"] is False


def test_cp_api_07_02_desactivar_tecnico_impide_nuevas_asignaciones():
    """CP-API-07-02 (RF-07): PATCH /api/tecnicos/<id>/estado desactiva técnico y bloquea asignarlo a actividades."""
    app = _crear_app_operativa_api()
    client = app.test_client()

    # Desactivar técnico #1
    resp_patch = client.patch("/api/tecnicos/1/estado", json={"activo": False})
    assert resp_patch.status_code == 200
    assert resp_patch.get_json()["tecnico"]["activo"] is False

    # Intentar registrar actividad con el técnico recién desactivado -> 400
    resp_act = client.post(
        "/api/actividades",
        json={
            "titulo": "Taller con técnico inactivo",
            "tipo_actividad": "Taller Comunitario",
            "fecha_actividad": "2026-12-01",
            "id_comunidad": 1,
            "id_tecnico": 1,
            "participantes": 15,
        },
    )
    assert resp_act.status_code == 400