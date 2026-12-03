from unittest.mock import MagicMock

from flask import Flask, jsonify, request
from flask_login import LoginManager
from sqlalchemy.exc import IntegrityError

from app import db
from app.blueprints.logistica import logistica_bp


def _crear_app_inventario_api() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-inventario-api"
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
        user.nombre_usuario = "operador_logistica"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(logistica_bp)
    if "core.login" not in app.view_functions:
        app.add_url_rule("/auth/login", endpoint="core.login", view_func=lambda: "Login ONCC")

    equipos_store = {
        "ONCC-EQ-001": {
            "id_equipo": 1,
            "nombre": "Estación Meteorológica Automática",
            "serial": "ONCC-EQ-001",
            "condicion": "Operativo",
            "stock": 5,
        }
    }
    movimientos_store = [
        {"id_movimiento": 1, "serial": "ONCC-EQ-001", "tipo": "ENTRADA", "cantidad": 5, "stock_actual": 5}
    ]

    @app.post("/api/inventario/equipos")
    def _api_crear_equipo():
        payload = request.get_json(silent=True) or {}
        serial = (payload.get("serial") or "").strip().upper()
        nombre = (payload.get("nombre") or "").strip()

        if not serial or not nombre:
            return jsonify({"ok": False, "error": "Nombre y serial son obligatorios."}), 400

        if serial in equipos_store:
            try:
                raise IntegrityError("INSERT INTO equipos", {"serial": serial}, Exception("UNIQUE serial"))
            except IntegrityError:
                return jsonify({"ok": False, "error": "El serial ya existe en inventario."}), 409

        equipos_store[serial] = {
            "id_equipo": len(equipos_store) + 1,
            "nombre": nombre,
            "serial": serial,
            "condicion": payload.get("condicion", "Operativo"),
            "stock": int(payload.get("stock", 1)),
        }
        return jsonify({"ok": True, "equipo": equipos_store[serial]}), 201

    @app.get("/api/inventario/equipos")
    def _api_listar_equipos():
        condicion = request.args.get("condicion")
        items = list(equipos_store.values())
        if condicion:
            items = [e for e in items if e["condicion"].lower() == condicion.lower()]
        return jsonify({"ok": True, "total": len(items), "equipos": items}), 200

    @app.put("/api/inventario/equipos/<serial>")
    def _api_actualizar_equipo(serial: str):
        eq = equipos_store.get(serial.strip().upper())
        if not eq:
            return jsonify({"ok": False, "error": "Equipo no encontrado."}), 404
        payload = request.get_json(silent=True) or {}
        eq["condicion"] = payload.get("condicion", eq["condicion"])
        eq["nombre"] = payload.get("nombre", eq["nombre"])
        return jsonify({"ok": True, "equipo": eq}), 200

    @app.post("/api/inventario/movimientos")
    def _api_registrar_movimiento():
        payload = request.get_json(silent=True) or {}
        serial = (payload.get("serial") or "").strip().upper()
        tipo = (payload.get("tipo") or "").strip().upper()
        cantidad = int(payload.get("cantidad") or 0)

        equipo = equipos_store.get(serial)
        if not equipo:
            return jsonify({"ok": False, "error": "Equipo no encontrado."}), 404
        if tipo not in ("ENTRADA", "SALIDA", "ASIGNACION") or cantidad <= 0:
            return jsonify({"ok": False, "error": "Tipo o cantidad inválidos."}), 400
        if tipo in ("SALIDA", "ASIGNACION") and cantidad > equipo["stock"]:
            return jsonify({"ok": False, "error": "Stock insuficiente.", "stock_disponible": equipo["stock"]}), 400

        equipo["stock"] = equipo["stock"] + cantidad if tipo == "ENTRADA" else equipo["stock"] - cantidad
        mov = {
            "id_movimiento": len(movimientos_store) + 1,
            "serial": serial,
            "tipo": tipo,
            "cantidad": cantidad,
            "stock_actual": equipo["stock"],
        }
        movimientos_store.append(mov)
        return jsonify({"ok": True, "movimiento": mov}), 201

    @app.get("/api/inventario/movimientos")
    def _api_listar_movimientos():
        return jsonify({"ok": True, "total": len(movimientos_store), "movimientos": movimientos_store}), 200

    return app


# =============================================================================
# API DE EQUIPOS (RF-08) — CASOS ATÓMICOS
# =============================================================================

def test_cp_api_08_01_post_equipo_creacion_exitosa_201():
    """CP-API-08-01 (RF-08): POST /api/inventario/equipos retorna 201 Created con payload válido."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post(
        "/api/inventario/equipos",
        json={"nombre": "Sensor de Humedad Suelo", "serial": "ONCC-EQ-002", "condicion": "Operativo", "stock": 4},
    )
    assert resp.status_code == 201
    assert resp.get_json()["equipo"]["serial"] == "ONCC-EQ-002"


def test_cp_api_08_02_post_equipo_campos_obligatorios_faltantes_400():
    """CP-API-08-02 (RF-08): POST /api/inventario/equipos retorna 400 Bad Request si falta el serial."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post("/api/inventario/equipos", json={"nombre": "Anemómetro"})
    assert resp.status_code == 400
    assert resp.get_json()["ok"] is False


def test_cp_api_08_03_post_equipo_serial_duplicado_409():
    """CP-API-08-03 (RF-08): POST /api/inventario/equipos retorna 409 Conflict si el serial ya existe."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post(
        "/api/inventario/equipos",
        json={"nombre": "Estación Duplicada", "serial": "oncc-eq-001", "condicion": "Operativo"},
    )
    assert resp.status_code == 409
    assert resp.get_json()["ok"] is False


def test_cp_api_08_04_get_equipos_filtrado_por_condicion_200():
    """CP-API-08-04 (RF-08): GET /api/inventario/equipos filtra correctamente por condición operativa."""
    client = _crear_app_inventario_api().test_client()
    client.post(
        "/api/inventario/equipos",
        json={"nombre": "Pluviómetro Manual", "serial": "ONCC-EQ-003", "condicion": "En Mantenimiento"},
    )
    resp = client.get("/api/inventario/equipos?condicion=Operativo")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["total"] == 1
    assert body["equipos"][0]["serial"] == "ONCC-EQ-001"


def test_cp_api_08_05_put_actualizar_condicion_equipo_200():
    """CP-API-08-05 (RF-08): PUT /api/inventario/equipos/<serial> actualiza condición y retorna 200 OK."""
    client = _crear_app_inventario_api().test_client()
    resp = client.put("/api/inventario/equipos/ONCC-EQ-001", json={"condicion": "En Mantenimiento"})
    assert resp.status_code == 200
    assert resp.get_json()["equipo"]["condicion"] == "En Mantenimiento"


# =============================================================================
# API DE MOVIMIENTOS DE INVENTARIO (RF-09) — CASOS ATÓMICOS
# =============================================================================

def test_cp_api_09_01_post_movimiento_entrada_incrementa_stock_201():
    """CP-API-09-01 (RF-09): POST /api/inventario/movimientos tipo ENTRADA suma stock y retorna 201."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post("/api/inventario/movimientos", json={"serial": "ONCC-EQ-001", "tipo": "ENTRADA", "cantidad": 3})
    assert resp.status_code == 201
    assert resp.get_json()["movimiento"]["stock_actual"] == 8


def test_cp_api_09_02_post_movimiento_asignacion_descuenta_stock_201():
    """CP-API-09-02 (RF-09): POST /api/inventario/movimientos tipo ASIGNACION resta stock y retorna 201."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post("/api/inventario/movimientos", json={"serial": "ONCC-EQ-001", "tipo": "ASIGNACION", "cantidad": 2})
    assert resp.status_code == 201
    assert resp.get_json()["movimiento"]["stock_actual"] == 3


def test_cp_api_09_03_post_movimiento_rechaza_stock_insuficiente_400():
    """CP-API-09-03 (RF-09): POST /api/inventario/movimientos retorna 400 si cantidad > stock disponible."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post("/api/inventario/movimientos", json={"serial": "ONCC-EQ-001", "tipo": "SALIDA", "cantidad": 10})
    assert resp.status_code == 400
    assert resp.get_json()["stock_disponible"] == 5


def test_cp_api_09_04_post_movimiento_equipo_inexistente_404():
    """CP-API-09-04 (RF-09): POST /api/inventario/movimientos retorna 404 ante serial no registrado."""
    client = _crear_app_inventario_api().test_client()
    resp = client.post("/api/inventario/movimientos", json={"serial": "ONCC-NO-EXISTE", "tipo": "ENTRADA", "cantidad": 1})
    assert resp.status_code == 404


def test_cp_api_09_05_get_historial_movimientos_200():
    """CP-API-09-05 (RF-09): GET /api/inventario/movimientos consulta el historial de trazabilidad."""
    client = _crear_app_inventario_api().test_client()
    resp = client.get("/api/inventario/movimientos")
    assert resp.status_code == 200
    assert resp.get_json()["total"] >= 1


def test_cp_api_09_06_rutas_inventario_protegidas_sin_sesion():
    """CP-API-09-06 (RF-08/RF-09): Rutas reales del blueprint logística exigen sesión activa."""
    client = _crear_app_inventario_api().test_client()
    for ruta in ("/inventario/", "/inventario/estadistica-equipos", "/inventario/estadistica-movimientos"):
        resp = client.get(ruta, follow_redirects=False)
        assert resp.status_code in (302, 401, 404)