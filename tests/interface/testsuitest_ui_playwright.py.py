import os
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright no está instalado. Ejecuta: pip install playwright pytest-playwright && python -m playwright install chromium",
)
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from app import create_app


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _servidor_activo(url: str, timeout: float = 1.5) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def base_url_oncc():
    """Usa ONCC_BASE_URL si el servidor ya corre, o levanta Flask en un hilo local."""
    url_env = os.getenv("ONCC_BASE_URL", "").strip().rstrip("/")
    if url_env and _servidor_activo(url_env):
        yield url_env
        return

    puerto = _puerto_libre()
    url_local = f"http://127.0.0.1:{puerto}"

    try:
        app = create_app()
    except TypeError:
        app = create_app("testing")

    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)

    hilo = threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=puerto, debug=False, use_reloader=False),
        daemon=True,
    )
    hilo.start()

    for _ in range(30):
        if _servidor_activo(url_local):
            break
        time.sleep(0.2)

    yield url_local


@pytest.fixture(scope="session")
def navegador():
    """Inicia Chromium headless una sola vez para toda la sesión UI."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def pagina(navegador):
    """Contexto aislado por prueba (cookies y almacenamiento limpios)."""
    contexto = navegador.new_context(viewport={"width": 1366, "height": 768})
    page = contexto.new_page()
    yield page
    contexto.close()


def _iniciar_sesion_si_hay_credenciales(page, base_url: str) -> bool:
    """Inicia sesión en el navegador real usando ONCC_TEST_USER y ONCC_TEST_PASS."""
    usuario = os.getenv("ONCC_TEST_USER", "").strip()
    clave = os.getenv("ONCC_TEST_PASS", "").strip()
    if not usuario or not clave:
        return False

    login_url = os.getenv("ONCC_LOGIN_URL", f"{base_url}/auth/login")
    page.goto(login_url, wait_until="domcontentloaded")

    # Soporta input name="correo", name="email" o name="usuario"
    campo_user = page.locator("input[name='correo'], input[name='email'], input[name='usuario']").first
    campo_pass = page.locator("input[type='password']").first
    boton_submit = page.locator("button[type='submit'], input[type='submit']").first

    campo_user.fill(usuario)
    campo_pass.fill(clave)
    boton_submit.click()
    page.wait_for_load_state("networkidle")
    return "/login" not in page.url


# =============================================================================
# 1. PORTAL PÚBLICO Y LOGIN EN NAVEGADOR REAL (RF-01 y RF-10)
# =============================================================================

@pytest.mark.ui
def test_cp_ui_pw_01_portal_publico_y_navegacion(pagina, base_url_oncc):
    """CP-UI-PW-01 (RF-01): Renderiza el portal público en Chromium con menú de navegación visible."""
    pagina.goto(f"{base_url_oncc}/", wait_until="networkidle")
    expect(pagina.locator("body")).to_be_visible()
    assert pagina.title() != "" or pagina.locator("nav, header").count() > 0


@pytest.mark.ui
def test_cp_ui_pw_10_formulario_login_interactivo(pagina, base_url_oncc):
    """CP-UI-PW-10 (RF-10): Verifica inputs visibles, escritura y validación en pantalla de login."""
    pagina.goto(f"{base_url_oncc}/auth/login", wait_until="domcontentloaded")
    if pagina.locator("input[type='password']").count() == 0:
        pagina.goto(f"{base_url_oncc}/login", wait_until="domcontentloaded")

    campo_user = pagina.locator("input[name='correo'], input[name='email'], input[name='usuario']").first
    campo_pass = pagina.locator("input[type='password']").first
    boton = pagina.locator("button[type='submit'], input[type='submit']").first

    expect(campo_user).to_be_visible()
    expect(campo_pass).to_be_visible()
    expect(boton).to_be_visible()

    campo_user.fill("prueba@oncc.gob.ve")
    campo_pass.fill("ClaveIncorrecta123*")
    assert campo_user.input_value() == "prueba@oncc.gob.ve"


# =============================================================================
# 2. RECORRIDO E2E DE INTERFAZ POR TODOS LOS MÓDULOS (RF-01 a RF-12)
# =============================================================================

@pytest.mark.ui
@pytest.mark.parametrize(
    "modulo, rutas_posibles, selector_ui",
    [
        ("RF-01 Divulgación", ("/admin/divulgacion/",), "table, .card, h1, h2"),
        ("RF-02 Comunidades", ("/comunidades/", "/admin/catalogos"), "table, form, h1, h2"),
        ("RF-03/04 Mapas y Visor Leaflet", ("/geomatica/mapas", "/mapas/riesgo"), "#map, .leaflet-container, table, h1, h2"),
        ("RF-05 Datos Climáticos", ("/climaticos/", "/mapas/climaticos"), "table, canvas, h1, h2"),
        ("RF-06 Actividades / Formaciones", ("/actividades/", "/formaciones/"), "table, form, h1, h2"),
        ("RF-07 Técnicos", ("/tecnicos/", "/logistica/tecnicos"), "table, form, h1, h2"),
        ("RF-08/09 Inventario", ("/inventario/",), "table, h1, h2"),
        ("RF-10 Usuarios", ("/admin/usuarios/",), "table, h1, h2"),
        ("RF-11/12 Roles y Permisos", ("/admin/roles/", "/seguridad/roles", "/bitacora"), "table, h1, h2"),
    ],
)
def test_cp_ui_pw_modulos_renderizan_en_chromium(
    pagina, base_url_oncc, modulo: str, rutas_posibles: tuple, selector_ui: str
):
    """CP-UI-PW-MOD: Navega en Chromium a cada módulo y verifica componentes DOM visibles sin errores JS."""
    errores_js = []
    pagina.on("pageerror", lambda err: errores_js.append(str(err)))

    autenticado = _iniciar_sesion_si_hay_credenciales(pagina, base_url_oncc)

    respuesta = None
    for ruta in rutas_posibles:
        resp = pagina.goto(f"{base_url_oncc}{ruta}", wait_until="domcontentloaded")
        if resp is not None and resp.status < 400:
            respuesta = resp
            break

    assert respuesta is not None, f"[{modulo}] Ninguna ruta respondió (<400): {rutas_posibles}"

    # Si no hubo credenciales configuradas, verifica que redirija limpiamente al login sin error 500
    if not autenticado and "/login" in pagina.url:
        expect(pagina.locator("input[type='password']").first).to_be_visible()
        return

    expect(pagina.locator(selector_ui).first).to_be_visible()
    assert errores_js == [], f"[{modulo}] Errores JavaScript en consola del navegador: {errores_js}"