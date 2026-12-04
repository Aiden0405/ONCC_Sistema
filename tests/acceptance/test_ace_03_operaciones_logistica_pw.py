import pytest

from tests.acceptance.conftest import ejecutar_flujo_modulo_playwright


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_06_01_flujo_e2e_actividades_formaciones_playwright(pagina_autenticada):
    """CP-ACE-06-01 (RF-06): Flujo E2E con Playwright para registro de Actividades y Formaciones."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("actividad", "formacion", "taller"),
        campos_formulario={"titulo": "Taller de Gestión de Riesgos Comunitarios", "asistentes": "35"},
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_07_01_flujo_e2e_tecnicos_campo_playwright(pagina_autenticada):
    """CP-ACE-07-01 (RF-07): Flujo E2E con Playwright para alta y directorio de Técnicos de Campo."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("tecnico", "personal"),
        campos_formulario={"nacionalidad": "V", "cedula": "18456789", "nombre": "Carlos", "apellido": "Mendoza", "telefono": "04141234567", "correo": "carlos.mendoza@oncc.gob.ve", "especialidad": "Hidrometeorología"},
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_08_01_flujo_e2e_equipos_instrumentacion_playwright(pagina_autenticada):
    """CP-ACE-08-01 (RF-08): Flujo E2E con Playwright para registro y control de Equipos en Inventario."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("inventario", "equipo"),
        campos_formulario={"serial": "ONCC-PLV-2026-001", "nombre": "Pluviómetro Automático Davis"},
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_09_01_flujo_e2e_movimientos_inventario_playwright(pagina_autenticada):
    """CP-ACE-09-01 (RF-09): Flujo E2E con Playwright para trazabilidad de Movimientos de Inventario."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("movimiento", "inventario"),
        campos_formulario={"cantidad": "5"},
    )
