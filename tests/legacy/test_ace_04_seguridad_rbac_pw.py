import pytest
from playwright.sync_api import expect

from tests.acceptance.conftest import ejecutar_flujo_modulo_playwright, resolver_ruta


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_10_01_flujo_e2e_autenticacion_y_usuarios_playwright(pagina_anonima, entorno_e2e):
    """CP-ACE-10-01 (RF-10): Flujo E2E con Playwright probando rechazo inv?lido, login real y m?dulo Usuarios."""
    app, base_url = entorno_e2e
    page = pagina_anonima

    ruta_login = resolver_ruta(app, ("login",)) or "/auth/login"
    page.goto(f"{base_url}{ruta_login}", wait_until="domcontentloaded")

    campo_user = page.locator("input[name='correo'], input[name='email'], input[name='usuario'], input[type='text']").first
    campo_pass = page.locator("input[type='password']").first
    expect(campo_user).to_be_visible()
    expect(campo_pass).to_be_visible()

    # 1. Rechazo ante credenciales err?neas
    nombre_attr = (campo_user.get_attribute("name") or "").lower()
    identificador = "admin@oncc.gob.ve" if ("correo" in nombre_attr or "email" in nombre_attr) else "admin_oncc"
    campo_user.fill(identificador)
    campo_pass.fill("ClaveIncorrecta999*")
    page.locator("button[type='submit'], input[type='submit']").first.click()
    page.wait_for_load_state("domcontentloaded")
    assert "login" in page.url or page.locator("input[type='password']").count() > 0

    # 2. Inicio de sesi?n v?lido y verificaci?n de vista de Usuarios
    if page.locator("input[type='password']").count() > 0:
        page.locator("input[name='correo'], input[name='email'], input[name='usuario'], input[type='text']").first.fill(identificador)
        page.locator("input[type='password']").first.fill("AdminOncc2026*")
        page.locator("button[type='submit'], input[type='submit']").first.click()
        page.wait_for_load_state("domcontentloaded")

    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("usuario",),
        campos_formulario={
            "input[name*='nombre']:visible, input[type='text']:visible": "aileen_sig",
            "input[type='email']:visible": "aileen.moyeja@oncc.gob.ve",
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_11_01_flujo_e2e_gestion_roles_playwright(pagina_autenticada):
    """CP-ACE-11-01 (RF-11): Flujo E2E con Playwright para creaci?n y administraci?n de Roles."""
    page, app, base_url = pagina_autenticada
    ejecutar_flujo_modulo_playwright(
        page,
        app,
        base_url,
        palabras_ruta=("rol",),
        campos_formulario={
            "input[name*='nombre']:visible, input[type='text']:visible": "especialista_sig",
            "textarea:visible": "Rol operativo para gesti?n de cartograf?a y estaciones clim?ticas.",
        },
    )


@pytest.mark.acceptance
@pytest.mark.ui
def test_cp_ace_12_01_flujo_e2e_permisos_granulares_rbac_playwright(pagina_anonima, entorno_e2e):
    """CP-ACE-12-01 (RF-12): Flujo E2E con Playwright validando bloqueo de rutas protegidas sin privilegios."""
    app, base_url = entorno_e2e
    page = pagina_anonima

    ruta_protegida = resolver_ruta(app, ("usuario", "rol", "bitacora")) or "/admin/usuarios/"
    resp = page.goto(f"{base_url}{ruta_protegida}", wait_until="domcontentloaded")
    assert resp is not None

    # Sin privilegios/sesi?n debe interceptar mediante redirecci?n a login, 401/403 o formulario de autenticaci?n
    bloqueado = (
        resp.status in (401, 403)
        or "login" in page.url
        or page.locator("input[type='password']").count() > 0
    )
    assert bloqueado is True
