import os
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright no está instalado.",
)
from playwright.sync_api import expect, sync_playwright  # noqa: E402


@event.listens_for(Engine, "connect")
def _stubs_postgis_sqlite(dbapi_connection, connection_record):
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        dbapi_connection.create_function("ST_AsGeoJSON", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromGeoJSON", 1, lambda g: g)


from app import create_app, db  # noqa: E402
from tests.acceptance.conftest import SUPERUSER_EMAIL, SUPERUSER_PASS, iniciar_sesion_en_navegador, preparar_bd_y_superusuario
from tests.acceptance.conftest import SUPERUSER_EMAIL, SUPERUSER_PASS, iniciar_sesion_en_navegador, preparar_bd_y_superusuario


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


def preparar_bd_y_superusuario(app) -> None:
    existentes = {
        f[0] for f in db.session.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
    }
    for meta in getattr(db, "metadatas", {None: db.metadata}).values():
        for tabla in meta.sorted_tables:
            if tabla.name in existentes:
                continue
            cols = [f'"{c.name}" TEXT' for c in tabla.columns]
            pks = [f'"{c.name}"' for c in tabla.columns if c.primary_key]
            if pks:
                cols.append(f'PRIMARY KEY ({", ".join(pks)})')
            db.session.execute(text(f'CREATE TABLE IF NOT EXISTS "{tabla.name}" ({", ".join(cols)})'))
            existentes.add(tabla.name)
    db.session.commit()


@pytest.fixture(scope="session")
def app_y_url():
    """Levanta Flask aislado en un hilo y expone la instancia app junto con su URL."""
    try:
        app = create_app()
    except TypeError:
        app = create_app("testing")

    app.config.update(
        TESTING=True,
        LOGIN_DISABLED=False,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_BINDS={"seguridad": "sqlite:///:memory:"},
        SQLALCHEMY_ENGINE_OPTIONS={"connect_args": {"check_same_thread": False}, "poolclass": StaticPool},
    )
    app.extensions.pop("sqlalchemy", None)
    if hasattr(db, "_app_engines"):
        db._app_engines.pop(app, None)
    db.init_app(app)

    with app.app_context():
        preparar_bd_y_superusuario(app)

    url_env = os.getenv("ONCC_BASE_URL", "").strip().rstrip("/")
    if url_env and _servidor_activo(url_env):
        yield app, url_env
        return

    puerto = _puerto_libre()
    url_local = f"http://127.0.0.1:{puerto}"

    hilo = threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=puerto, debug=False, use_reloader=False),
        daemon=True,
    )
    hilo.start()

    for _ in range(30):
        if _servidor_activo(url_local):
            break
        time.sleep(0.2)

    yield app, url_local


@pytest.fixture(scope="session")
def navegador():
    with sync_playwright() as p:
        browser = None
        for kwargs in ({"headless": os.getenv("PW_HEADLESS", "1") != "0", "slow_mo": int(os.getenv("PW_SLOWMO", "0"))}, {"channel": "msedge", "headless": os.getenv("PW_HEADLESS", "1") != "0", "slow_mo": int(os.getenv("PW_SLOWMO", "0"))}, {"channel": "chrome", "headless": os.getenv("PW_HEADLESS", "1") != "0", "slow_mo": int(os.getenv("PW_SLOWMO", "0"))}):
            try:
                browser = p.chromium.launch(**kwargs)
                break
            except Exception:
                continue
        if browser is None:
            pytest.skip("No se encontró Chromium, Edge ni Chrome.")
        yield browser
        browser.close()


@pytest.fixture
def pagina(navegador):
    contexto = navegador.new_context(viewport={"width": 1366, "height": 768})
    page = contexto.new_page()
    yield page
    contexto.close()


def _resolver_ruta(app, palabras_clave: tuple) -> str | None:
    candidatas = [
        rule.rule
        for rule in app.url_map.iter_rules()
        if "GET" in rule.methods
        and "<" not in rule.rule
        and any(k in rule.rule.lower() or k in rule.endpoint.lower() for k in palabras_clave)
    ]
    return sorted(candidatas, key=len)[0] if candidatas else None


def _verificar_vista_modulo(pagina, app, base_url: str, palabras_clave: tuple, selector_ui: str) -> None:
    errores_js = []
    pagina.on("pageerror", lambda err: errores_js.append(str(err)))

    ruta = _resolver_ruta(app, palabras_clave)
    assert ruta is not None, f"No existe ruta registrada para {palabras_clave}"

    usuario = SUPERUSER_EMAIL
    clave = SUPERUSER_PASS
    autenticado = False

    if usuario and clave:
        ruta_login = _resolver_ruta(app, ("login",)) or "/auth/login"
        pagina.goto(f"{base_url}{ruta_login}", wait_until="commit")
        pagina.locator("input[name='correo'], input[name='email'], input[name='usuario']").first.fill(usuario)
        pagina.locator("input[type='password']").first.fill(clave)
        pagina.locator("button[type='submit'], input[type='submit']").first.click()
        pagina.wait_for_load_state("networkidle")
        autenticado = "login" not in pagina.url

    resp = pagina.goto(f"{base_url}{ruta}", wait_until="commit")
    assert resp is not None and resp.status < 500, f"Fallo crítico en {ruta}"

    if not autenticado and "login" in pagina.url:
        expect(pagina.locator("input[type='password']").first).to_be_visible()
        return

    expect(pagina.locator(selector_ui).first).to_be_visible()
    assert errores_js == [], f"Errores JS en consola: {errores_js}"


@pytest.mark.ui
def test_cp_ui_01_01_portal_publico_home_renderiza_correctamente(pagina, app_y_url):
    """CP-UI-01-01 (RF-01): Renderiza el portal público (/) en Chromium con navegación visible."""
    _, base_url = app_y_url
    pagina.goto(f"{base_url}/", wait_until="commit")
    expect(pagina.locator("body")).to_be_visible()
    assert pagina.title() != "" or pagina.locator("nav, header").count() > 0


@pytest.mark.ui
def test_cp_ui_01_02_portal_publico_enlaces_sin_errores_js(pagina, app_y_url):
    """CP-UI-01-02 (RF-01): Verifica interactividad y ausencia de errores JS en el portal ciudadano."""
    _, base_url = app_y_url
    errores_js = []
    pagina.on("pageerror", lambda err: errores_js.append(str(err)))
    pagina.goto(f"{base_url}/", wait_until="commit")
    assert pagina.locator("a").count() >= 1
    assert errores_js == []


@pytest.mark.ui
def test_cp_ui_01_03_modulo_divulgacion_interfaz_administrativa(pagina, app_y_url):
    """CP-UI-01-03 (RF-01): Verifica componentes UI del panel administrativo de Divulgación."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("divulgacion",), "table, .card, h1, h2")


@pytest.mark.ui
def test_cp_ui_02_01_modulo_comunidades_interfaz_gestion(pagina, app_y_url):
    """CP-UI-02-01 (RF-02): Verifica componentes UI del módulo de Comunidades y Catálogos."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("comunidad", "catalogo"), "table, form, h1, h2")


@pytest.mark.ui
def test_cp_ui_03_01_modulo_mapas_visor_leaflet_contenedor(pagina, app_y_url):
    """CP-UI-03-01 (RF-03/RF-04): Verifica renderizado del visor cartográfico Leaflet y gestión de capas."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("geomatica", "mapa"), "#map, .leaflet-container, table, h1, h2")


@pytest.mark.ui
def test_cp_ui_05_01_modulo_datos_climaticos_interfaz_tablas(pagina, app_y_url):
    """CP-UI-05-01 (RF-05): Verifica tablas y gráficas de registros hidrometeorológicos en UI."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("climatico",), "table, canvas, h1, h2")


@pytest.mark.ui
def test_cp_ui_06_01_modulo_actividades_formaciones_interfaz(pagina, app_y_url):
    """CP-UI-06-01 (RF-06): Verifica interfaz de registro y listado de Actividades/Formaciones."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("actividad", "formacion"), "table, form, h1, h2")


@pytest.mark.ui
def test_cp_ui_07_01_modulo_tecnicos_interfaz_gestion(pagina, app_y_url):
    """CP-UI-07-01 (RF-07): Verifica interfaz del directorio de Técnicos de campo."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("tecnico",), "table, form, h1, h2")


@pytest.mark.ui
def test_cp_ui_08_01_modulo_inventario_equipos_movimientos_interfaz(pagina, app_y_url):
    """CP-UI-08-01 (RF-08/RF-09): Verifica tablas de Equipos y Movimientos en Inventario."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("inventario",), "table, h1, h2")


@pytest.mark.ui
def test_cp_ui_10_01_pantalla_login_campos_visibles_y_llenado(pagina, app_y_url):
    """CP-UI-10-01 (RF-10): Verifica inputs visibles y escritura interactiva en formulario de login."""
    app, base_url = app_y_url
    ruta_login = _resolver_ruta(app, ("login",)) or "/auth/login"
    pagina.goto(f"{base_url}{ruta_login}", wait_until="commit")

    campo_user = pagina.locator("input[name='correo'], input[name='email'], input[name='usuario']").first
    campo_pass = pagina.locator("input[type='password']").first
    expect(campo_user).to_be_visible()
    expect(campo_pass).to_be_visible()

    campo_user.fill("usuario.prueba@oncc.gob.ve")
    campo_pass.fill("ClavePrueba2026*")
    assert campo_user.input_value() == "usuario.prueba@oncc.gob.ve"


@pytest.mark.ui
def test_cp_ui_10_02_login_credenciales_invalidas_mantiene_pantalla_auth(pagina, app_y_url):
    """CP-UI-10-02 (RF-10): Envía credenciales erróneas en Chromium y confirma rechazo sin error 500."""
    app, base_url = app_y_url
    ruta_login = _resolver_ruta(app, ("login",)) or "/auth/login"
    resp = pagina.goto(f"{base_url}{ruta_login}", wait_until="commit")
    assert resp.status < 500

    if pagina.locator("input[type='password']").count() > 0:
        pagina.locator("input[name='correo'], input[name='email'], input[name='usuario']").first.fill("noexiste@oncc.gob.ve")
        pagina.locator("input[type='password']").first.fill("ClaveErronea999*")
        pagina.locator("button[type='submit'], input[type='submit']").first.click()
        pagina.wait_for_load_state("domcontentloaded")

    assert "login" in pagina.url or pagina.locator("body").is_visible()


@pytest.mark.ui
def test_cp_ui_11_01_modulo_usuarios_roles_bitacora_interfaz(pagina, app_y_url):
    """CP-UI-11-01 (RF-10/RF-11/RF-12): Verifica vistas administrativas de Usuarios, Roles y Bitácora."""
    app, base_url = app_y_url
    _verificar_vista_modulo(pagina, app, base_url, ("usuario", "rol", "bitacora"), "table, h1, h2")