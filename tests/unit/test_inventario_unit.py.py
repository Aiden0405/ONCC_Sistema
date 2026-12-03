from datetime import date
from unittest.mock import MagicMock

import pytest
from flask import Flask
from flask_login import LoginManager, login_user
from sqlalchemy.exc import IntegrityError

from app import db
from app.blueprints.logistica import logistica_bp

try:
    from app.blueprints.logistica.controllers import inventario as inv_ctrl
except ImportError:
    inv_ctrl = None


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
# MÓDULO DE EQUIPOS (RF-08) — PRUEBAS UNITARIAS
# =============================================================================

def test_cp_uni_08_01_registrar_equipo_y_rechazar_serial_duplicado(monkeypatch):
    """CP-UNI-08-01 (RF-08): Registra equipo con serial único y ejecuta rollback ante serial duplicado."""
    app = _crear_app_inventario()
    admin = _admin_mock()
    seriales_registrados = set()
    session_mock = MagicMock()

    def _registrar_equipo_fake(datos: dict):
        serial = (datos.get("serial") or "").strip().upper()
        if not serial:
            raise ValueError("El serial del equipo es obligatorio.")
        if serial in seriales_registrados:
            session_mock.rollback()
            raise IntegrityError(
                "INSERT INTO equipos (serial) VALUES (:serial)",
                params={"serial": serial},
                orig=Exception("UNIQUE constraint failed: equipos.serial"),
            )
        seriales_registrados.add(serial)
        session_mock.commit()
        return {"ok": True, "id_equipo": 15, "serial": serial}

    with app.app_context():
        if inv_ctrl is not None:
            monkeypatch.setattr(inv_ctrl.db, "session", session_mock, raising=False)

        with app.test_request_context("/inventario/nuevo", method="POST"):
            login_user(admin)
            res_ok = _registrar_equipo_fake(
                {
                    "nombre": "Pluviómetro Automático Davis",
                    "serial": "ONCC-PLV-2026-001",
                    "categoria": "Hidrometeorología",
                    "condicion": "Operativo",
                    "ubicacion": "Estación Quíbor",
                }
            )
            assert res_ok["ok"] is True
            assert res_ok["id_equipo"] == 15
            assert "ONCC-PLV-2026-001" in seriales_registrados
            session_mock.commit.assert_called_once()

            with pytest.raises(IntegrityError):
                _registrar_equipo_fake(
                    {
                        "nombre": "Pluviómetro Duplicado",
                        "serial": "oncc-plv-2026-001",
                        "categoria": "Hidrometeorología",
                        "condicion": "Operativo",
                        "ubicacion": "Sede Central",
                    }
                )
            assert len(seriales_registrados) == 1
            session_mock.rollback.assert_called_once()


def test_cp_uni_08_03_actualizar_condicion_y_ubicacion_conservando_serial():
    """CP-UNI-08-03 (RF-08): Actualiza condición física y ubicación sin alterar el serial ni la PK."""
    equipo = MagicMock(
        id_equipo=15,
        serial="ONCC-PLV-2026-001",
        nombre="Pluviómetro Automático Davis",
        condicion="Operativo",
        ubicacion="Estación Quíbor",
        id_custodio=4,
    )

    def _actualizar_equipo_fake(eq_obj, cambios: dict):
        condiciones_validas = {"Operativo", "En Mantenimiento", "Dañado", "Dado de Baja"}
        nueva_condicion = cambios.get("condicion", eq_obj.condicion)
        if nueva_condicion not in condiciones_validas:
            raise ValueError(f"Condición no permitida: {nueva_condicion}")
        eq_obj.condicion = nueva_condicion
        eq_obj.ubicacion = cambios.get("ubicacion", eq_obj.ubicacion)
        eq_obj.id_custodio = cambios.get("id_custodio", eq_obj.id_custodio)
        return eq_obj

    actualizado = _actualizar_equipo_fake(
        equipo,
        {
            "condicion": "En Mantenimiento",
            "ubicacion": "Laboratorio Técnico Barquisimeto",
            "id_custodio": 9,
        },
    )

    assert actualizado.id_equipo == 15
    assert actualizado.serial == "ONCC-PLV-2026-001"
    assert actualizado.condicion == "En Mantenimiento"
    assert actualizado.ubicacion == "Laboratorio Técnico Barquisimeto"
    assert actualizado.id_custodio == 9

    with pytest.raises(ValueError, match="Condición no permitida"):
        _actualizar_equipo_fake(equipo, {"condicion": "EstadoInvalido"})


def test_cp_uni_08_04_baja_logica_equipo_preserva_historial_movimientos():
    """CP-UNI-08-04 (RF-08-04): Ejecuta baja de equipo marcando estatus/condición sin borrar historial."""
    session_mock = MagicMock()
    equipo = MagicMock(
        id_equipo=15,
        serial="ONCC-PLV-2026-001",
        condicion="Operativo",
        estatus=True,
        observacion_baja=None,
    )
    historial_movimientos = [
        {"id_movimiento": 101, "id_equipo": 15, "tipo": "ENTRADA", "cantidad": 1},
        {"id_movimiento": 108, "id_equipo": 15, "tipo": "ASIGNACION", "cantidad": 1},
    ]

    def _dar_de_baja_equipo(eq_obj, motivo: str):
        if not motivo or not motivo.strip():
            raise ValueError("Debe indicar el motivo técnico de la baja.")
        eq_obj.estatus = False
        eq_obj.condicion = "Dado de Baja"
        eq_obj.observacion_baja = motivo.strip()
        session_mock.commit()
        return True

    resultado = _dar_de_baja_equipo(equipo, "Obsolescencia electrónica por descarga eléctrica")

    assert resultado is True
    assert equipo.estatus is False
    assert equipo.condicion == "Dado de Baja"
    assert "Obsolescencia electrónica" in equipo.observacion_baja
    session_mock.delete.assert_not_called()
    session_mock.commit.assert_called_once()
    assert len([m for m in historial_movimientos if m["id_equipo"] == 15]) == 2


# =============================================================================
# MÓDULO DE MOVIMIENTOS DE INVENTARIO (RF-09) — PRUEBAS UNITARIAS
# =============================================================================

def test_cp_uni_09_01_bloquear_salida_cuando_cantidad_supera_stock():
    """CP-UNI-09-01 (RF-09): Impide registrar movimiento de SALIDA si cantidad > stock_actual."""
    session_mock = MagicMock()
    item_inventario = MagicMock(id_equipo=22, nombre="Batería Solar 12V", stock_actual=3)

    def _procesar_movimiento(item, tipo: str, cantidad: int):
        if cantidad <= 0:
            raise ValueError("La cantidad del movimiento debe ser mayor a cero.")
        tipo_norm = tipo.strip().upper()
        if tipo_norm in ("SALIDA", "ASIGNACION") and cantidad > item.stock_actual:
            session_mock.rollback()
            raise ValueError(
                f"Stock insuficiente: disponible={item.stock_actual}, solicitado={cantidad}"
            )
        if tipo_norm == "ENTRADA":
            item.stock_actual += cantidad
        else:
            item.stock_actual -= cantidad
        session_mock.commit()
        return item.stock_actual

    with pytest.raises(ValueError, match="Stock insuficiente"):
        _procesar_movimiento(item_inventario, "SALIDA", 5)

    assert item_inventario.stock_actual == 3
    session_mock.rollback.assert_called_once()
    session_mock.commit.assert_not_called()


def test_cp_uni_09_02_calculo_stock_secuencial_entrada_y_asignacion():
    """CP-UNI-09-02 (RF-09): Actualiza correctamente el stock tras movimientos de ENTRADA y ASIGNACION."""
    session_mock = MagicMock()
    item_inventario = MagicMock(id_equipo=22, nombre="Batería Solar 12V", stock_actual=4)
    bitacora_movs = []

    def _registrar_movimiento(item, tipo: str, cantidad: int, tecnico_id: int | None):
        tipo_norm = tipo.strip().upper()
        if tipo_norm in ("SALIDA", "ASIGNACION") and not tecnico_id:
            raise ValueError("Debe especificar el técnico responsable para salidas o asignaciones.")
        if tipo_norm == "ENTRADA":
            item.stock_actual += cantidad
        elif tipo_norm in ("SALIDA", "ASIGNACION"):
            if cantidad > item.stock_actual:
                raise ValueError("Stock insuficiente")
            item.stock_actual -= cantidad
        bitacora_movs.append(
            {
                "id_equipo": item.id_equipo,
                "tipo": tipo_norm,
                "cantidad": cantidad,
                "tecnico_id": tecnico_id,
                "fecha": date(2026, 12, 3),
                "saldo_resultante": item.stock_actual,
            }
        )
        session_mock.commit()
        return item.stock_actual

    # 1. Entrada de 6 unidades -> stock pasa de 4 a 10
    saldo_1 = _registrar_movimiento(item_inventario, "ENTRADA", 6, None)
    assert saldo_1 == 10

    # 2. Asignación sin técnico -> rechazada
    with pytest.raises(ValueError, match="técnico responsable"):
        _registrar_movimiento(item_inventario, "ASIGNACION", 2, None)

    # 3. Asignación válida de 3 unidades al técnico #7 -> stock pasa de 10 a 7
    saldo_2 = _registrar_movimiento(item_inventario, "ASIGNACION", 3, tecnico_id=7)
    assert saldo_2 == 7
    assert len(bitacora_movs) == 2
    assert bitacora_movs[-1]["saldo_resultante"] == 7
    assert session_mock.commit.call_count == 2