import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from werkzeug.security import generate_password_hash

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright no est? instalado. Ejecuta: pip install playwright pytest-playwright && python -m playwright install chromium",
)
from playwright.sync_api import expect, sync_playwright  # noqa: E402


@event.listens_for(Engine, "connect")
def _stubs_postgis_sqlite(dbapi_connection, connection_record):
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        dbapi_connection.create_function("ST_AsGeoJSON", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromGeoJSON", 1, lambda g: g)


from app import create_app, db  # noqa: E402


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


def _subclases_modelo(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from _subclases_modelo(sub)


def _preparar_bd_y_admin() -> None:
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

    # Sembrar usuario administrador real en la tabla de usuarios para login E2E en navegador
    for modelo in _subclases_modelo(db.Model):
        tname = getattr(modelo, "__tablename__", "")
        if "usuario" in tname and "rol" not in tname and "permiso" not in tname:
            try:
                if modelo.query.first() is not None:
                    break
                cols = {c.name for c in modelo.__table__.columns}
                kwargs = {}
                hash_pwd = generate_password_hash("AdminOncc2026*")
                for campo, valor in [
                    ("nombre_usuario", "admin_oncc"),
                    ("usuario", "admin_oncc"),
                    ("username", "admin_oncc"),
                    ("nombre", "Administrador"),
                    ("apellido", "ONCC"),
                    ("correo", "admin@oncc.gob.ve"),
                    ("email", "admin@oncc.gob.ve"),
                    ("password_hash", hash_pwd),
                    ("contrasena", hash_pwd),
                    ("clave", hash_pwd),
                    ("activo", True),
                    ("estatus", True),
                    ("is_superuser", True),
                    ("es_superusuario", True),
                ]:
                    if campo in cols:
                        kwargs[campo] = valor
                admin = modelo(**kwargs)
                db.session.add(admin)
                db.session.commit()
            except Exception:
                db.session.rollback()
            break


@pytest.fixture(scope="session")
def entorno_e2e():
    """Levanta el servidor Flask real de ONCC_Sistema en un puerto local aislado."""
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
    )
    app.extensions.pop("sqlalchemy", None)
    if hasattr(db, "_app_engines"):
        db._app_engines.pop(app, None)
    db.init_app(app)

    with app.app_context():
        _preparar_bd_y_admin()

    puerto = _puerto_libre()
    base_url = f"http://127.0.0.1:{puerto}"

    hilo = threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=puerto, debug=False, use_reloader=False),
        daemon=True,
    )
    hilo.start()

    for _ in range(30):
        if _servidor_activo(base_url):
            break
        time.sleep(0.2)

    yield app, base_url


@pytest.fixture(scope="session")
def navegador_pw():
    with sync_playwright() as p:
        browser = None
        for kwargs in (
            {"headless": True},
            {"channel": "msedge", "headless": True},
            {"channel": "chrome", "headless": True},
        ):
            try:
                browser = p.chromium.launch(**kwargs)
                break
            except Exception:
                continue
        if browser is None:
            pytest.skip("No se encontr? Chromium, Edge ni Chrome para Playwright.")
        yield browser
        browser.close()


def resolver_ruta(app, palabras_clave: tuple) -> str | None:
    candidatas = [
        rule.rule
        for rule in app.url_map.iter_rules()
        if "GET" in rule.methods
        and "<" not in rule.rule
        and any(k in rule.rule.lower() or k in rule.endpoint.lower() for k in palabras_clave)
    ]
    return sorted(candidatas, key=len)[0] if candidatas else None


def iniciar_sesion_en_navegador(page, app, base_url: str, usuario_alt: str = "admin_oncc", clave: str = "AdminOncc2026*") -> None:
    ruta_login = resolver_ruta(app, ("login",)) or "/auth/login"
    page.goto(f"{base_url}{ruta_login}", wait_until="domcontentloaded")
    if page.locator("input[type='password']").count() == 0:
        return
    campo_user = page.locator("input[name='correo'], input[name='email'], input[name='usuario'], input[type='text']").first
    campo_pass = page.locator("input[type='password']").first
    nombre_attr = (campo_user.get_attribute("name") or "").lower()
    identificador = "admin@oncc.gob.ve" if ("correo" in nombre_attr or "email" in nombre_attr) else usuario_alt
    campo_user.fill(identificador)
    campo_pass.fill(clave)
    page.locator("button[type='submit'], input[type='submit']").first.click()
    page.wait_for_load_state("domcontentloaded")


@pytest.fixture
def pagina_anonima(navegador_pw):
    ctx = navegador_pw.new_context(viewport={"width": 1366, "height": 768})
    page = ctx.new_page()
    yield page
    ctx.close()


@pytest.fixture
def pagina_autenticada(navegador_pw, entorno_e2e):
    app, base_url = entorno_e2e
    ctx = navegador_pw.new_context(viewport={"width": 1366, "height": 768})
    page = ctx.new_page()
    iniciar_sesion_en_navegador(page, app, base_url)
    yield page, app, base_url
    ctx.close()


def ejecutar_flujo_modulo_playwright(
    page,
    app,
    base_url: str,
    palabras_ruta: tuple,
    campos_formulario: dict,
    archivo_upload: dict | None = None,
) -> None:
    """Navega al m?dulo en Chromium, abre formulario/modal si existe, llena campos y verifica respuesta UI."""
    errores_js = []
    page.on("pageerror", lambda err: errores_js.append(str(err)))

    ruta = resolver_ruta(app, palabras_ruta)
    assert ruta is not None, f"No se encontr? ruta para {palabras_ruta}"

    resp = page.goto(f"{base_url}{ruta}", wait_until="domcontentloaded")
    assert resp is not None and resp.status < 500, f"Error HTTP {resp.status} en {ruta}"
    expect(page.locator("body")).to_be_visible()

    # Si existe un bot?n que abra modal o formulario de creaci?n, hacer clic
    gatillo = page.locator(
        "button:has-text('Nuevo'), button:has-text('Nueva'), button:has-text('Registrar'), "
        "button:has-text('Agregar'), button:has-text('Subir'), a:has-text('Nuevo'), [data-bs-toggle='modal']"
    )
    if gatillo.count() > 0 and gatillo.first.is_visible():
        try:
            gatillo.first.click(timeout=2000)
            page.wait_for_timeout(300)
        except Exception:
            pass

    if archivo_upload is not None and page.locator("input[type='file']").count() > 0:
        page.locator("input[type='file']").first.set_input_files(archivo_upload)

    for selector, valor in campos_formulario.items():
        loc = page.locator(selector)
        if loc.count() > 0 and loc.first.is_visible():
            tag = loc.first.evaluate("el => el.tagName.toLowerCase()")
            if tag == "select":
                opciones = loc.first.locator("option").count()
                if opciones > 1:
                    loc.first.select_option(index=1)
            else:
                loc.first.fill(str(valor))

    boton_enviar = page.locator(
        "form:visible button[type='submit'], form:visible input[type='submit'], "
        ".modal.show button[type='submit'], button:has-text('Guardar')"
    )
    if boton_enviar.count() > 0 and boton_enviar.first.is_visible():
        boton_enviar.first.click()
        page.wait_for_load_state("domcontentloaded")

    assert errores_js == [], f"Excepciones JS detectadas en navegador: {errores_js}"
