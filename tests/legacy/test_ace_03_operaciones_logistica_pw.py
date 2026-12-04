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
        palabras_ruta=("actividad", "formacion"),
        campos_formulario={
            "input[type='text']:visible": "Taller de Gesti?n de Riesgos Comunitarios",
            "input[type='date']:visible": "2026-12-03",
            "input[type='number']:visible": "35",
            "select:visible": "",
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_07_01_flujo_e2e_tecnicos_campo_playwright(pagina_autenticada):
    """CP-ACE-07-01 (RF-07): Flujo E2E con Playwright para alta y directorio de T?cnicos de Campo."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("tecnico",),
        campos_formulario={
            "input[name*='cedula']:visible": "V-18456789",
            "input[name*='nombre']:visible, input[type='text']:visible": "Carlos Mendoza",
            "select:visible": "",
        },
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
        palabras_ruta=("inventario",),
        campos_formulario={
            "input[name*='serial']:visible": "ONCC-PLV-2026-001",
            "input[name*='nombre']:visible, input[type='text']:visible": "Pluvi?metro Autom?tico Davis",
            "select:visible": "",
        },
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
        campos_formulario={
            "input[type='number']:visible": "5",
            "select:visible": "",
        },
    )
