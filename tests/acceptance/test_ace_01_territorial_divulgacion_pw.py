import pytest
from playwright.sync_api import expect

from tests.acceptance.conftest import ejecutar_flujo_modulo_playwright


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_01_01_flujo_e2e_divulgacion_y_portal_playwright(pagina_autenticada):
    """CP-ACE-01-01 (RF-01): Flujo E2E con Playwright verificando portal público y gestión de Divulgación."""
    page, app, base_url = pagina_autenticada

    resp_home = page.goto(f"{base_url}/", wait_until="commit")
    page.wait_for_timeout(250)
    assert resp_home is not None and resp_home.status < 500
    expect(page.locator("body")).to_be_visible()

    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("divulgacion", "publicacion", "boletin"),
        campos_formulario={
            "titulo": "Boletín Hidrometeorológico Cuenca Turbio",
            "contenido": "Reporte preventivo de precipitaciones emitido desde el ONCC.",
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
        palabras_ruta=("catalogos", "comunidad"),
        campos_formulario={
            "nombre_comunidad": "Comunidad El Cercado - Iribarren",
            "habitantes": "1350",
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_05_01_flujo_e2e_datos_climaticos_playwright(pagina_autenticada):
    """CP-ACE-05-01 (RF-05): Flujo E2E con Playwright para captura y visualización de Datos Climáticos."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("climatico", "clima", "estacion", "meteorolog"),
        campos_formulario={
            "temperatura": "26.4",
            "precipitacion": "18.2",
        },
    )
