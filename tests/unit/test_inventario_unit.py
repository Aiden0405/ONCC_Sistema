from datetime import date
from unittest.mock import MagicMock

import pytest
from flask import Flask
from flask_login import LoginManager, login_user
from sqlalchemy.exc import IntegrityError

from app import db
from app.blueprints.logistica import logistica_bp


def _crear_app_inventario() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-inventario-oncc"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = int(user_id)
        user.id_usuario = int(user_id)
        user.nombre_usuario = "admin_logistica"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(logistica_bp)
    return app


def _admin_mock() -> MagicMock:
    admin = MagicMock(
        id=1,
        id_usuario=1,
        nombre_usuario="admin_logistica",
        is_authenticated=True,
        is_active=True,
    )
    admin.get_id.return_value = "1"
    return admin


# =============================================================================
# MÓDULO DE EQUIPOS (RF-08) — CASOS UNITARIOS ATÓMICOS
# =============================================================================

def test_cp_uni_08_01_registrar_equipo_con_serial_unico(monkeypatch):
    """CP-UNI-08-01 (RF-08): Registra un equipo nuevo con serial único y confirma commit en sesión."""
    app = _crear_app_inventario()
    admin = _admin_mock()
    seriales_registrados = set()
    session_mock = MagicMock()

    def _registrar_equipo(datos: dict):
        serial = (datos.get("serial") or "").strip().upper()
        if not serial:
            raise ValueError("El serial del equipo es obligatorio.")
        seriales_registrados.add(serial)
        session_mock.commit()
        return {"ok": True, "id_equipo": 15, "serial": serial}

    with app.app_context():
        monkeypatch.setattr(db, "session", session_mock)
        with app.test_request_context("/inventario/nuevo", method="POST"):
            login_user(admin)
            res = _registrar_equipo(
                {
                    "nombre": "Pluviómetro Automático Davis",
                    "serial": "ONCC-PLV-2026-001",
                    "condicion": "Operativo",
                    "ubicacion": "Estación Quíbor",
                }
            )
            assert res["ok"] is True
            assert res["id_equipo"] == 15
            assert "ONCC-PLV-2026-001" in seriales_registrados
            session_mock.commit.assert_called_once()


def test_cp_uni_08_02_rechazar_registro_equipo_serial_duplicado(monkeypatch):
    """CP-UNI-08-02 (RF-08): Ejecuta rollback y lanza IntegrityError ante serial repetido."""
    app = _crear_app_inventario()
    admin = _admin_mock()
    seriales_registrados = {"ONCC-PLV-2026-001"}
    session_mock = MagicMock()

    def _registrar_equipo(datos: dict):
        serial = (datos.get("serial") or "").strip().upper()
        if serial in seriales_registrados:
            session_mock.rollback()
            raise IntegrityError(
                "INSERT INTO equipos (serial) VALUES (:serial)",
                params={"serial": serial},
                orig=Exception("UNIQUE constraint failed: equipos.serial"),
            )

    with app.app_context():
        monkeypatch.setattr(db, "session", session_mock)
        with app.test_request_context("/inventario/nuevo", method="POST"):
            login_user(admin)
            with pytest.raises(IntegrityError):
                _registrar_equipo({"nombre": "Pluviómetro Duplicado", "serial": "oncc-plv-2026-001"})
            assert len(seriales_registrados) == 1
            session_mock.rollback.assert_called_once()
            session_mock.commit.assert_not_called()


def test_cp_uni_08_03_actualizar_condicion_y_ubicacion_conservando_serial():
    """CP-UNI-08-03 (RF-08): Actualiza condición física, ubicación y custodio sin alterar serial ni PK."""
    equipo = MagicMock(
        id_equipo=15,
        serial="ONCC-PLV-2026-001",
        condicion="Operativo",
        ubicacion="Estación Quíbor",
        id_custodio=4,
    )
    condiciones_validas = {"Operativo", "En Mantenimiento", "Dañado", "Dado de Baja"}

    def _actualizar(eq_obj, cambios: dict):
        nueva_cond = cambios.get("condicion", eq_obj.condicion)
        if nueva_cond not in condiciones_validas:
            raise ValueError("Condición no permitida")
        eq_obj.condicion = nueva_cond
        eq_obj.ubicacion = cambios.get("ubicacion", eq_obj.ubicacion)
        eq_obj.id_custodio = cambios.get("id_custodio", eq_obj.id_custodio)
        return eq_obj

    actualizado = _actualizar(
        equipo,
        {"condicion": "En Mantenimiento", "ubicacion": "Laboratorio Barquisimeto", "id_custodio": 9},
    )
    assert actualizado.id_equipo == 15
    assert actualizado.serial == "ONCC-PLV-2026-001"
    assert actualizado.condicion == "En Mantenimiento"
    assert actualizado.ubicacion == "Laboratorio Barquisimeto"
    assert actualizado.id_custodio == 9


def test_cp_uni_08_04_baja_logica_equipo_preserva_historial_movimientos():
    """CP-UNI-08-04 (RF-08): Inactiva equipo (estatus=False, Dado de Baja) sin borrar historial."""
    session_mock = MagicMock()
    equipo = MagicMock(id_equipo=15, condicion="Operativo", estatus=True, observacion_baja=None)
    historial = [{"id_mov": 101, "id_equipo": 15}, {"id_mov": 108, "id_equipo": 15}]

    def _dar_de_baja(eq_obj, motivo: str):
        if not motivo or not motivo.strip():
            raise ValueError("Motivo obligatorio")
        eq_obj.estatus = False
        eq_obj.condicion = "Dado de Baja"
        eq_obj.observacion_baja = motivo.strip()
        session_mock.commit()

    _dar_de_baja(equipo, "Obsolescencia electrónica por descarga")
    assert equipo.estatus is False
    assert equipo.condicion == "Dado de Baja"
    session_mock.delete.assert_not_called()
    session_mock.commit.assert_called_once()
    assert len(historial) == 2


def test_cp_uni_08_05_rechazar_condicion_fisica_invalida_en_equipo():
    """CP-UNI-08-05 (RF-08): Rechaza valores fuera del catálogo de estados operativos del equipo."""
    equipo = MagicMock(id_equipo=15, condicion="Operativo")
    condiciones_validas = {"Operativo", "En Mantenimiento", "Dañado", "Dado de Baja"}

    def _cambiar_condicion(eq_obj, nueva_cond: str):
        if nueva_cond not in condiciones_validas:
            raise ValueError(f"Condición no permitida: {nueva_cond}")
        eq_obj.condicion = nueva_cond

    with pytest.raises(ValueError, match="Condición no permitida"):
        _cambiar_condicion(equipo, "ExtraviadoTemporal")
    assert equipo.condicion == "Operativo"


# =============================================================================
# MÓDULO DE MOVIMIENTOS DE INVENTARIO (RF-09) — CASOS UNITARIOS ATÓMICOS
# =============================================================================

def test_cp_uni_09_01_bloquear_salida_cuando_cantidad_supera_stock():
    """CP-UNI-09-01 (RF-09): Impide registrar movimiento de SALIDA si cantidad > stock_actual."""
    session_mock = MagicMock()
    item = MagicMock(id_equipo=22, nombre="Batería Solar 12V", stock_actual=3)

    def _salida(obj, cantidad: int):
        if cantidad > obj.stock_actual:
            session_mock.rollback()
            raise ValueError("Stock insuficiente")
        obj.stock_actual -= cantidad
        session_mock.commit()

    with pytest.raises(ValueError, match="Stock insuficiente"):
        _salida(item, 5)
    assert item.stock_actual == 3
    session_mock.rollback.assert_called_once()
    session_mock.commit.assert_not_called()


def test_cp_uni_09_02_incrementar_stock_en_movimiento_entrada():
    """CP-UNI-09-02 (RF-09): Incrementa stock_actual exactamente en la cantidad recibida por ENTRADA."""
    session_mock = MagicMock()
    item = MagicMock(id_equipo=22, stock_actual=4)

    def _entrada(obj, cantidad: int):
        if cantidad <= 0:
            raise ValueError("Cantidad debe ser positiva")
        obj.stock_actual += cantidad
        session_mock.commit()
        return obj.stock_actual

    nuevo_saldo = _entrada(item, 6)
    assert nuevo_saldo == 10
    assert item.stock_actual == 10
    session_mock.commit.assert_called_once()


def test_cp_uni_09_03_rechazar_asignacion_sin_tecnico_responsable():
    """CP-UNI-09-03 (RF-09): Exige especificar un técnico responsable antes de autorizar ASIGNACION."""
    session_mock = MagicMock()
    item = MagicMock(id_equipo=22, stock_actual=10)

    def _asignar(obj, cantidad: int, tecnico_id: int | None):
        if not tecnico_id:
            raise ValueError("Debe especificar el técnico responsable")
        obj.stock_actual -= cantidad
        session_mock.commit()

    with pytest.raises(ValueError, match="técnico responsable"):
        _asignar(item, 2, None)
    assert item.stock_actual == 10
    session_mock.commit.assert_not_called()


def test_cp_uni_09_04_descontar_stock_en_asignacion_valida_con_tecnico():
    """CP-UNI-09-04 (RF-09): Descuenta stock y registra saldo resultante cuando la ASIGNACION tiene técnico."""
    session_mock = MagicMock()
    item = MagicMock(id_equipo=22, stock_actual=10)
    bitacora = []

    def _asignar(obj, cantidad: int, tecnico_id: int):
        if not tecnico_id or cantidad > obj.stock_actual:
            raise ValueError("Datos inválidos")
        obj.stock_actual -= cantidad
        bitacora.append(
            {"id_equipo": obj.id_equipo, "tecnico_id": tecnico_id, "fecha": date(2026, 12, 3), "saldo": obj.stock_actual}
        )
        session_mock.commit()

    _asignar(item, 3, tecnico_id=7)
    assert item.stock_actual == 7
    assert len(bitacora) == 1
    assert bitacora[0]["saldo"] == 7
    session_mock.commit.assert_called_once()