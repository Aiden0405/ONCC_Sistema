import pytest
from app import create_app


@pytest.mark.smoke
def test_smoke_app_boots_and_registers_core_routes():
    """Humo: La aplicación arranca y registra las rutas principales de todos los módulos."""
    app = create_app()
    app.config["TESTING"] = True

    reglas = {rule.rule for rule in app.url_map.iter_rules()}
    rutas_esperadas = {
        "/",
        "/auth/login",
        "/actividades/",
        "/geomatica/",
        "/geomatica/carga-ssbc",
        "/geomatica/mapas-riesgo/reporte",
        "/mapas-climaticos",
        "/mapas-climaticos/reporte",
        "/inventario/",
        "/tecnicos-campo",
        "/admin/usuarios/",
        "/admin/roles/",
    }
    faltantes = rutas_esperadas - reglas
    assert not faltantes, f"Rutas críticas faltantes: {faltantes}"


@pytest.mark.smoke
@pytest.mark.parametrize("ruta", ["/", "/auth/login", "/acerca", "/servicios", "/contacto"])
def test_smoke_public_routes_respond_without_500(ruta):
    """Humo: Las rutas públicas responden sin errores internos del servidor."""
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()
    resp = client.get(ruta, follow_redirects=False)
    assert resp.status_code < 500
