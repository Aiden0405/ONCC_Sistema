import pytest
from playwright.sync_api import expect

from tests.acceptance.conftest import ejecutar_flujo_modulo_playwright


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_01_01_flujo_e2e_divulgacion_y_portal_playwright(pagina_autenticada):
    """CP-ACE-01-01 (RF-01): Flujo E2E con Playwright verificando portal p?blico y gesti?n de Divulgaci?n."""
    page, app, base_url = pagina_autenticada

    # 1. Verificar portal ciudadano p?blico en Chromium
    resp_home = page.goto(f"{base_url}/", wait_until="domcontentloaded")
    assert resp_home is not None and resp_home.status < 500
    expect(page.locator("body")).to_be_visible()

    # 2. Interactuar con el panel administrativo de Divulgaci?n
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("divulgacion",),
        campos_formulario={
            "input[name*='titulo']:visible, input[type='text']:visible": "Bolet?n Hidrometeorol?gico Cuenca Turbio",
            "textarea:visible": "Reporte preventivo de precipitaciones emitido desde el ONCC.",
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_02_01_flujo_e2e_comunidades_territorio_playwright(pagina_autenticada):
    """CP-ACE-02-01 (RF-02): Flujo E2E con Playwright para registro y consulta de Comunidades territoriales."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("comunidad", "catalogo"),
        campos_formulario={
            "input[name*='nombre']:visible, input[type='text']:visible": "Comunidad El Cercado - Iribarren",
            "select:visible": "",
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_05_01_flujo_e2e_datos_climaticos_playwright(pagina_autenticada):
    """CP-ACE-05-01 (RF-05): Flujo E2E con Playwright para captura y visualizaci?n de Datos Clim?ticos."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("climatico",),
        campos_formulario={
            "input[type='number']:visible": "24.8",
            "input[type='date']:visible": "2026-12-03",
            "select:visible": "",
        },
    )
