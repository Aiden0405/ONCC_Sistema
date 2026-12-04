import json
import pytest
from playwright.sync_api import expect

from tests.acceptance.conftest import ejecutar_flujo_modulo_playwright, resolver_ruta


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_03_01_flujo_e2e_carga_capa_cartografica_playwright(pagina_autenticada):
    """CP-ACE-03-01 (RF-03): Flujo E2E con Playwright para carga de capas espaciales Poligono/KML."""
    page, app, base_url = pagina_autenticada
    geojson_lara = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"nombre": "Cuenca Río Turbio", "riesgo": "Alto"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[-69.35, 10.05], [-69.30, 10.05], [-69.30, 10.09], [-69.35, 10.09], [-69.35, 10.05]]],
                },
            }
        ],
    }

    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("carga-ssbc",),
        campos_formulario={"nombre": "Mapa de Amenaza Río Turbio"},
        archivo_upload={
            "name": "amenaza_rio_turbio.geojson",
            "mimeType": "application/geo+json",
            "buffer": json.dumps(geojson_lara).encode("utf-8"),
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_04_01_flujo_e2e_visor_leaflet_simbologia_playwright(pagina_autenticada):
    """CP-ACE-04-01 (RF-04): Flujo E2E con Playwright verificando renderizado e interacción del visor Leaflet."""
    page, app, base_url = pagina_autenticada
    errores_js = []
    page.on("pageerror", lambda err: errores_js.append(str(err)))

    ruta = resolver_ruta(app, ("geomatica", "mapa", "visor"))
    assert ruta is not None
    resp = page.goto(f"{base_url}{ruta}", wait_until="commit")
    page.wait_for_timeout(300)
    assert resp is not None and resp.status < 500
    expect(page.locator("body")).to_be_visible()

    visor = page.locator("#map, .leaflet-container")
    if visor.count() > 0 and visor.first.is_visible():
        caja = visor.first.bounding_box()
        assert caja is not None and caja["width"] > 0 and caja["height"] > 0
        zoom_in = page.locator(".leaflet-control-zoom-in")
        if zoom_in.count() > 0 and zoom_in.first.is_visible():
            zoom_in.first.click()

    assert errores_js == []
