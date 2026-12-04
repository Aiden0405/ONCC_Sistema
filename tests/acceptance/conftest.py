import json
import os
import pathlib
import re
import socket
import threading
import time
import traceback
import urllib.error
import urllib.request

import pytest
from flask import got_request_exception, request, session
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from werkzeug.security import generate_password_hash


def _leer_env_local() -> dict[str, str]:
    valores = {}
    env_file = pathlib.Path(".env")
    if env_file.exists():
        for linea in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            k, v = linea.split("=", 1)
            valores[k.strip()] = v.strip().strip('"').strip("'")
    return valores


_ENV_LOCAL = _leer_env_local()
SUPERUSER_EMAIL = os.getenv("ONCC_TEST_USER") or _ENV_LOCAL.get("SUPERUSER_EMAIL") or "moyejada@gmail.com"
SUPERUSER_PASS = (
    os.getenv("ONCC_TEST_PASS")
    or _ENV_LOCAL.get("SUPERUSER_PASSWORD")
    or _ENV_LOCAL.get("ADMIN_PASSWORD")
    or "AdminOncc2026*"
)

_BASE_DIR = os.path.abspath(os.path.dirname(__file__))
_DB_MAIN = os.path.join(_BASE_DIR, ".tmp_e2e_main.db")
_DB_SEG = os.path.join(_BASE_DIR, ".tmp_e2e_seguridad.db")

os.environ["DATABASE_URL"] = f"sqlite:///{_DB_MAIN}"
os.environ["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{_DB_MAIN}"

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright no está instalado. Ejecuta: pip install playwright pytest-playwright",
)
from playwright.sync_api import expect, sync_playwright  # noqa: E402


@event.listens_for(Engine, "connect")
def _stubs_postgis_sqlite(dbapi_connection, connection_record):
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA busy_timeout = 15000")
        cur.close()
        dbapi_connection.create_function("ST_AsGeoJSON", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromGeoJSON", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromKML", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromText", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromText", 2, lambda g, s: g)
        dbapi_connection.create_function("ST_AsText", 1, lambda g: g)
        dbapi_connection.create_function("ST_AsEWKT", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromEWKT", 1, lambda g: g)
        dbapi_connection.create_function("GeomFromEWKT", 1, lambda g: g)
        dbapi_connection.create_function("GeomFromText", 1, lambda g: g)
        dbapi_connection.create_function("GeomFromText", 2, lambda g, s: g)
        dbapi_connection.create_function("AsEWKB", 1, lambda g: g)
        dbapi_connection.create_function("ST_AsEWKB", 1, lambda g: g)
        dbapi_connection.create_function("AsBinary", 1, lambda g: g)
        dbapi_connection.create_function("ST_AsBinary", 1, lambda g: g)
        dbapi_connection.create_function("ST_SetSRID", 2, lambda g, s: g)
        dbapi_connection.create_function("ST_SRID", 1, lambda g: 4326)
        dbapi_connection.create_function("ST_MakeValid", 1, lambda g: g)
        dbapi_connection.create_function("ST_IsValid", 1, lambda g: 1)
        dbapi_connection.create_function("ST_Multi", 1, lambda g: g)
        dbapi_connection.create_function("ST_Force2D", 1, lambda g: g)
        dbapi_connection.create_function("ST_Area", 1, lambda g: 1250.5)
        dbapi_connection.create_function("ST_Centroid", 1, lambda g: "POINT(-69.32 10.06)")
        dbapi_connection.create_function("ST_Buffer", 2, lambda g, d: g)
        dbapi_connection.create_function("ST_Envelope", 1, lambda g: g)
        dbapi_connection.create_function("ST_Within", 2, lambda a, b: 1)
        dbapi_connection.create_function("ST_Intersects", 2, lambda a, b: 1)
        dbapi_connection.create_function("ST_Transform", 2, lambda g, s: g)
        dbapi_connection.create_function("ST_Union", 2, lambda a, b: a)
        dbapi_connection.create_function("ST_GeometryType", 1, lambda g: "ST_MultiPolygon")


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


def _limpiar_archivos_db():
    for ruta in (_DB_MAIN, _DB_SEG):
        for sufijo in ("", "-wal", "-shm", "-journal"):
            f = ruta + sufijo
            if os.path.exists(f):
                try:
                    os.remove(f)
                except OSError:
                    pass


def _extraer_todos_los_permisos() -> list[str]:
    permisos = {
        "ver_catalogos", "registrar_instituciones", "editar_instituciones", "eliminar_instituciones",
        "registrar_comunidades", "editar_comunidades", "eliminar_comunidades",
        "registrar_niveles", "editar_niveles", "eliminar_niveles",
        "ver_mapas_riesgo", "ver_simbologia", "registrar_simbologia", "editar_simbologia", "eliminar_simbologia",
        "registrar_tecnicos", "ver_tecnicos", "editar_tecnicos",
        "gestionar_usuarios", "gestionar_geomatica",
    }
    patron = re.compile(
        r'(?:verificar_permiso_dinamico|tiene_permiso|has_permission|requiere_permiso|permiso_requerido|permission_required)\(\s*[\'"]([^\'"]+)[\'"]'
    )
    app_dir = pathlib.Path("app")
    if app_dir.exists():
        for archivo in app_dir.rglob("*"):
            if archivo.suffix in (".py", ".html"):
                contenido = archivo.read_text(encoding="utf-8", errors="ignore")
                permisos.update(patron.findall(contenido))
    return sorted(permisos)


def preparar_bd_y_superusuario(app) -> None:
    metadatas = getattr(db, "metadatas", {None: db.metadata})
    for bind_key, meta in metadatas.items():
        try:
            engine = db.get_engine(app, bind=bind_key) if hasattr(db, "get_engine") else db.engines[bind_key]
        except Exception:
            engine = db.engines[bind_key]

        with engine.begin() as conn:
            existentes = {
                r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
            }
            for tabla in meta.sorted_tables:
                if tabla.name in existentes:
                    continue
                cols = []
                pks = [c for c in tabla.columns if c.primary_key]
                for c in tabla.columns:
                    if c.primary_key and len(pks) == 1 and isinstance(c.type, db.Integer):
                        cols.append(f'"{c.name}" INTEGER PRIMARY KEY AUTOINCREMENT')
                    elif isinstance(c.type, db.Integer):
                        cols.append(f'"{c.name}" INTEGER')
                    elif isinstance(c.type, (db.Float, db.Numeric)):
                        cols.append(f'"{c.name}" REAL')
                    elif isinstance(c.type, db.Boolean):
                        cols.append(f'"{c.name}" BOOLEAN')
                    else:
                        cols.append(f'"{c.name}" TEXT')
                if len(pks) > 1:
                    pk_names = ", ".join(f'"{c.name}"' for c in pks)
                    cols.append(f"PRIMARY KEY ({pk_names})")
                conn.execute(text(f'CREATE TABLE IF NOT EXISTS "{tabla.name}" ({", ".join(cols)})'))
                existentes.add(tabla.name)

    modelos = list(_subclases_modelo(db.Model))
    modelo_permiso = next(
        (m for m in modelos if "permiso" in getattr(m, "__tablename__", "").lower() and "rol" not in getattr(m, "__tablename__", "").lower()),
        None,
    )
    modelo_rol = next(
        (m for m in modelos if "rol" in getattr(m, "__tablename__", "").lower() and "usuario" not in getattr(m, "__tablename__", "").lower() and "permiso" not in getattr(m, "__tablename__", "").lower()),
        None,
    )
    modelo_usuario = next(
        (m for m in modelos if "usuario" in getattr(m, "__tablename__", "").lower() and "rol" not in getattr(m, "__tablename__", "").lower() and "permiso" not in getattr(m, "__tablename__", "").lower()),
        None,
    )

    objetos_permisos = []
    if modelo_permiso is not None:
        try:
            cols_p = {c.name for c in modelo_permiso.__table__.columns}
            for cod in _extraer_todos_los_permisos():
                kw_p = {}
                for k in ("nombre", "codigo", "slug", "clave", "permiso"):
                    if k in cols_p:
                        kw_p[k] = cod
                if "descripcion" in cols_p:
                    kw_p["descripcion"] = f"Permiso {cod}"
                if "modulo" in cols_p:
                    kw_p["modulo"] = cod.split("_")[-1]
                p_obj = modelo_permiso(**kw_p)
                db.session.add(p_obj)
                objetos_permisos.append(p_obj)
            db.session.commit()
        except Exception:
            db.session.rollback()

    rol_su = None
    rol_id = 1
    if modelo_rol is not None:
        try:
            cols_r = {c.name for c in modelo_rol.__table__.columns}
            for nombre_rol_seed, desc_rol in [
                ("Superusuario", "Superusuario del sistema ONCC"),
                ("Administrador", "Administrador operativo ONCC"),
                ("T?cnico", "T?cnico de campo ONCC"),
            ]:
                kw_r = {}
                for k, v in [
                    ("nombre", nombre_rol_seed),
                    ("nombre_rol", nombre_rol_seed),
                    ("descripcion", desc_rol),
                    ("activo", True),
                    ("estatus", True),
                ]:
                    if k in cols_r:
                        kw_r[k] = v
                r_obj = modelo_rol(**kw_r)
                if hasattr(r_obj, "permisos") and objetos_permisos:
                    r_obj.permisos = list(objetos_permisos)
                db.session.add(r_obj)
                db.session.flush()
                if nombre_rol_seed == "Superusuario":
                    rol_su = r_obj
                    rol_id = getattr(r_obj, "id_rol", None) or getattr(r_obj, "id", 1)
            db.session.commit()
        except Exception:
            db.session.rollback()

    alias_user = SUPERUSER_EMAIL.split("@")[0]
    if modelo_usuario is not None:
        try:
            if modelo_usuario.query.first() is None:
                cols_u = {c.name for c in modelo_usuario.__table__.columns}
                hash_pwd = generate_password_hash(SUPERUSER_PASS)
                kw_u = {}
                for k, v in [
                    ("nombre_usuario", alias_user),
                    ("usuario", alias_user),
                    ("username", alias_user),
                    ("nombre", "Aileen"),
                    ("apellido", "Moyeja"),
                    ("cedula", "20000000"),
                    ("correo", SUPERUSER_EMAIL),
                    ("email", SUPERUSER_EMAIL),
                    ("id_rol", rol_id),
                    ("rol_id", rol_id),
                    ("password_hash", hash_pwd),
                    ("contrasena", hash_pwd),
                    ("clave", hash_pwd),
                    ("password", hash_pwd),
                    ("activo", True),
                    ("estatus", True),
                    ("is_active", True),
                    ("is_superuser", True),
                    ("es_superusuario", True),
                    ("es_admin", True),
                ]:
                    if k in cols_u:
                        kw_u[k] = v
                admin = modelo_usuario(**kw_u)
                if hasattr(admin, "roles") and rol_su is not None:
                    admin.roles = [rol_su]
                if hasattr(admin, "set_password") and callable(admin.set_password):
                    admin.set_password(SUPERUSER_PASS)
                db.session.add(admin)
                db.session.commit()
        except Exception:
            db.session.rollback()

    for modelo in modelos:
        tname = getattr(modelo, "__tablename__", "").lower()
        if any(x in tname for x in ("usuario", "rol", "permiso", "bitacora", "auditoria", "log", "visita", "mapa_riesgo")):
            continue
        try:
            if modelo.query.first() is not None:
                continue
            kw = {}
            for col in modelo.__table__.columns:
                if col.primary_key:
                    continue
                cname = col.name.lower()
                if isinstance(col.type, db.Boolean):
                    kw[col.name] = True
                elif isinstance(col.type, db.Integer):
                    kw[col.name] = 1
                elif isinstance(col.type, (db.Float, db.Numeric)):
                    kw[col.name] = 10.0
                elif "tipo_actividad" in cname:
                    kw[col.name] = "MAPA_RIESGO"
                elif "cedula" in cname:
                    kw[col.name] = "15111222"
                elif "serial" in cname or "codigo" in cname:
                    kw[col.name] = "ONCC-BASE-01"
                elif "correo" in cname or "email" in cname:
                    kw[col.name] = "base@oncc.gob.ve"
                elif "fecha" in cname:
                    kw[col.name] = "2026-12-04"
                elif "estado" in cname and "public" not in cname:
                    kw[col.name] = "Lara"
                elif "municipio" in cname:
                    kw[col.name] = "Iribarren"
                elif "parroquia" in cname:
                    kw[col.name] = "Santa Rosa"
                elif not col.nullable and col.default is None:
                    kw[col.name] = f"Registro Base {tname}"
            if kw:
                db.session.add(modelo(**kw))
                db.session.commit()
        except Exception:
            db.session.rollback()


_ULTIMOS_ERRORES_SERVIDOR: list[str] = []


@pytest.fixture(scope="session")
def entorno_e2e():
    url_externa = os.getenv("ONCC_BASE_URL", "").strip().rstrip("/")
    try:
        app = create_app()
    except TypeError:
        app = create_app("testing")

    if url_externa and _servidor_activo(url_externa):
        yield app, url_externa
        return

    _limpiar_archivos_db()
    app.config.update(
        TESTING=True,
        LOGIN_DISABLED=False,
        SESSION_PROTECTION=None,
        WTF_CSRF_ENABLED=False,
        CAPTCHA_ENABLED=False,
        SESSION_COOKIE_SECURE=False,
        REMEMBER_COOKIE_SECURE=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_DOMAIN=None,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{_DB_MAIN}",
        SQLALCHEMY_BINDS={"seguridad": f"sqlite:///{_DB_SEG}"},
    )
    if hasattr(app, "login_manager"):
        app.login_manager.session_protection = None

    app.extensions.pop("sqlalchemy", None)
    if hasattr(db, "_app_engines"):
        db._app_engines.pop(app, None)
    db.init_app(app)

    def _capturar_excepcion_flask(sender, exception, **extra):
        tb = "".join(traceback.format_exception(type(exception), exception, exception.__traceback__))
        msg = f"[{request.method} {request.path}] {type(exception).__name__}: {exception}\n{tb}"
        _ULTIMOS_ERRORES_SERVIDOR.append(msg)
        print(f"\n[TRACEBACK SERVIDOR CAPTURADO]\n{msg}")

    class _CapturadorTracebackWSGI:
        def __init__(self, wsgi_app):
            self.wsgi_app = wsgi_app

        def __call__(self, environ, start_response):
            try:
                return self.wsgi_app(environ, start_response)
            except Exception as exc:
                tb = traceback.format_exc()
                ruta_req = f"{environ.get('REQUEST_METHOD', '')} {environ.get('PATH_INFO', '')}"
                msg = f"[{ruta_req}] {type(exc).__name__}: {exc}\n{tb}"
                _ULTIMOS_ERRORES_SERVIDOR.append(msg)
                print(f"\n[TRACEBACK SERVIDOR CAPTURADO]\n{msg}")
                start_response("500 Internal Server Error", [("Content-Type", "text/plain; charset=utf-8")])
                return [f"Internal Server Error\n{msg}".encode("utf-8")]

    app.wsgi_app = _CapturadorTracebackWSGI(app.wsgi_app)
    class _CapturadorTracebackWSGI:
        def __init__(self, wsgi_app):
            self.wsgi_app = wsgi_app

        def __call__(self, environ, start_response):
            try:
                return self.wsgi_app(environ, start_response)
            except Exception as exc:
                tb = traceback.format_exc()
                ruta_req = f"{environ.get('REQUEST_METHOD', '')} {environ.get('PATH_INFO', '')}"
                msg = f"[{ruta_req}] {type(exc).__name__}: {exc}\n{tb}"
                _ULTIMOS_ERRORES_SERVIDOR.append(msg)
                print(f"\n[TRACEBACK SERVIDOR CAPTURADO]\n{msg}")
                start_response("500 Internal Server Error", [("Content-Type", "text/plain; charset=utf-8")])
                return [f"Internal Server Error\n{msg}".encode("utf-8")]

    app.wsgi_app = _CapturadorTracebackWSGI(app.wsgi_app)
    got_request_exception.connect(_capturar_excepcion_flask, app)

    @app.before_request
    def _sincronizar_captcha_test():
        if request.method == "POST":
            for clave_cap in ("captcha", "codigo_captcha", "captcha_code", "captcha_text", "texto_captcha"):
                if clave_cap in request.form and request.form[clave_cap]:
                    val = request.form[clave_cap]
                    session[clave_cap] = val
                    session["captcha"] = val
                    session["captcha_code"] = val
                    session["codigo_captcha"] = val

    with app.app_context():
        preparar_bd_y_superusuario(app)
    with app.app_context():
        from datetime import date
        from app.models.esquema_activo import EstadoActivo, MunicipioActivo, ParroquiaActiva
        from app.models.inventario import InventarioEquipo
        from app.services.inventario_service import InventarioService

        est = EstadoActivo.query.first()
        if not est:
            est = EstadoActivo(nombre_estado="Lara")
            db.session.add(est)
            db.session.flush()
        mun = MunicipioActivo.query.first()
        if not mun:
            mun = MunicipioActivo(id_estado=est.id_estado, nombre_municipio="Iribarren")
            db.session.add(mun)
            db.session.flush()
        par = ParroquiaActiva.query.first()
        if not par:
            par = ParroquiaActiva(id_municipio=mun.id_municipio, nombre_parroquia="Catedral")
            db.session.add(par)
            db.session.flush()
        if InventarioEquipo.query.count() == 0:
            mod = InventarioService._obtener_o_crear_modelo("Estaci?n Meteorol?gica Autom?tica")
            ubi = InventarioService._obtener_o_crear_ubicacion("Estaci?n Central Lara")
            db.session.add(InventarioEquipo(
                id_modelos_equipos=mod.id_modelos_equipo,
                id_ubicacion_actual=ubi.id_ubicacion,
                codigo_interno="EMA-001",
                numero_serie="SN-DAVIS-2026",
                estado="Operativo",
                condicion="Operativo",
                fecha_ingreso=date(2026, 12, 4),
                ultimo_mantenimiento=date(2026, 12, 4),
                responsable="Carlos Mendoza",
            ))
        db.session.commit()
        print(f"[SEED E2E] Equipos en SQLite: {InventarioEquipo.query.count()} | Estados: {EstadoActivo.query.count()}")

    puerto = _puerto_libre()
    base_url = f"http://127.0.0.1:{puerto}"

    hilo = threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=puerto, debug=False, use_reloader=False, threaded=True),
        daemon=True,
    )
    hilo.start()

    for _ in range(30):
        if _servidor_activo(base_url):
            break
        time.sleep(0.2)

    yield app, base_url

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    _limpiar_archivos_db()


class _GestorNavegador:
    def __init__(self):
        self._pw = sync_playwright().start()
        self._browser = None
        self._headless = os.getenv("PW_HEADLESS", "1") != "0"
        self._slow_mo = int(os.getenv("PW_SLOWMO", "0"))

    def obtener(self):
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        for kwargs in (
            {"headless": self._headless, "slow_mo": self._slow_mo},
            {"channel": "msedge", "headless": self._headless, "slow_mo": self._slow_mo},
            {"channel": "chrome", "headless": self._headless, "slow_mo": self._slow_mo},
        ):
            try:
                self._browser = self._pw.chromium.launch(**kwargs)
                return self._browser
            except Exception:
                continue
        pytest.skip("No se encontró Chromium, Edge ni Chrome para Playwright.")

    def cerrar(self):
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception:
            pass
        try:
            self._pw.stop()
        except Exception:
            pass


@pytest.fixture(scope="session")
def navegador_pw():
    gestor = _GestorNavegador()
    yield gestor
    gestor.cerrar()


def resolver_ruta(app, palabras_clave: tuple, solo_creacion: bool = False) -> str | None:
    excluidas = ("/api/", "/static/", "/export", "/reporte", "/pdf", "/imprimir", "/eliminar", "/borrar", "/delete", "/logout")
    palabras_crear = ("nuevo", "nueva", "crear", "registrar", "agregar")

    for palabra in palabras_clave:
        candidatas = []
        for rule in app.url_map.iter_rules():
            r_low = rule.rule.lower()
            e_low = rule.endpoint.lower()
            if "GET" not in rule.methods or "<" in r_low or any(x in r_low for x in excluidas):
                continue
            if palabra in r_low or palabra in e_low:
                if solo_creacion and not any(pc in r_low or pc in e_low for pc in palabras_crear):
                    continue
                candidatas.append(rule.rule)
        if candidatas:
            return sorted(candidatas, key=len)[0]
    return None


def _solo_localhost(route):
    url = route.request.url
    if url.startswith(("http://127.0.0.1", "http://localhost", "data:", "blob:")):
        route.continue_()
    elif route.request.resource_type == "script" or "tailwind" in url or "lucide" in url:
        route.fulfill(
            status=200,
            content_type="application/javascript",
            body="window.tailwind = window.tailwind || { config: {} }; window.lucide = window.lucide || { createIcons: function(){} }; window.Swal = window.Swal || { fire: function(){ return Promise.resolve({ isConfirmed: true, isDenied: false, isDismissed: false, value: true }); }, mixin: function(){ return window.Swal; }, close: function(){}, showLoading: function(){}, hideLoading: function(){}, isVisible: function(){ return false; } }; window.Chart = window.Chart || function(){ return { destroy: function(){}, update: function(){}, data: { labels: [], datasets: [] } }; };",
        )
    else:
        route.abort()


def iniciar_sesion_en_navegador(page, app, base_url: str, usuario: str = SUPERUSER_EMAIL, clave: str = SUPERUSER_PASS) -> None:
    ruta_login = resolver_ruta(app, ("login",)) or "/auth/login"
    page.goto(f"{base_url}{ruta_login}", wait_until="domcontentloaded", timeout=60000)

    if "login" not in page.url.lower() or page.locator("input[type='password']").count() == 0:
        return

    for candidato in (usuario, usuario.split("@")[0]):
        if "login" not in page.url.lower() and page.locator("input[type='password']").count() == 0:
            return

        campo_user = page.locator(
            "input#correo, input[name='correo'], form input:not([type='hidden']):not([type='password']):not([type='submit']):not([type='checkbox']):not([type='radio']):not([name*='captcha'])"
        ).first
        campo_pass = page.locator("input#login-password, form input[type='password']").first
        campo_captcha = page.locator("form input[name*='captcha']:visible, form input[id*='captcha']:visible")

        campo_user.wait_for(state="visible", timeout=25000)
        if campo_captcha.count() > 0:
            campo_captcha.first.fill("ONCC26", timeout=15000)
        campo_user.fill(candidato, timeout=20000)
        campo_pass.fill(clave, timeout=20000)

        boton_login = page.locator("form button[type='submit'], form input[type='submit'], form button:not([type='button'])").first
        boton_login.click(force=True, timeout=20000)
        page.wait_for_load_state("domcontentloaded", timeout=30000)

        if "login" not in page.url.lower() and page.locator("input[type='password']").count() == 0:
            return

    if "login" in page.url.lower() and page.locator("input[type='password']").count() > 0:
        alertas = page.locator(".alert, .toast, .invalid-feedback, .text-danger").all_inner_texts()
        raise AssertionError(f"Login rechazado para {usuario}. Alertas: {alertas}")


@pytest.fixture
def pagina_anonima(navegador_pw):
    ctx = navegador_pw.obtener().new_context(viewport={"width": 1366, "height": 768})
    ctx.add_init_script("window.tailwind = window.tailwind || { config: {} }; window.lucide = window.lucide || { createIcons: function(){} }; window.Swal = window.Swal || { fire: function(){ return Promise.resolve({ isConfirmed: true, isDenied: false, isDismissed: false, value: true }); }, mixin: function(){ return window.Swal; }, close: function(){}, showLoading: function(){}, hideLoading: function(){}, isVisible: function(){ return false; } }; window.Chart = window.Chart || function(){ return { destroy: function(){}, update: function(){}, data: { labels: [], datasets: [] } }; };")
    ctx.route("**/*", _solo_localhost)
    page = ctx.new_page()
    page.set_default_timeout(20000)
    page.set_default_navigation_timeout(60000)
    yield page
    ctx.close()


@pytest.fixture
def pagina_autenticada(navegador_pw, entorno_e2e):
    app, base_url = entorno_e2e
    ctx = navegador_pw.obtener().new_context(viewport={"width": 1366, "height": 768})
    ctx.add_init_script("window.tailwind = window.tailwind || { config: {} }; window.lucide = window.lucide || { createIcons: function(){} }; window.Swal = window.Swal || { fire: function(){ return Promise.resolve({ isConfirmed: true, isDenied: false, isDismissed: false, value: true }); }, mixin: function(){ return window.Swal; }, close: function(){}, showLoading: function(){}, hideLoading: function(){}, isVisible: function(){ return false; } }; window.Chart = window.Chart || function(){ return { destroy: function(){}, update: function(){}, data: { labels: [], datasets: [] } }; };")
    ctx.route("**/*", _solo_localhost)
    page = ctx.new_page()
    page.set_default_timeout(20000)
    page.set_default_navigation_timeout(60000)
    iniciar_sesion_en_navegador(page, app, base_url)
    yield page, app, base_url
    ctx.close()


def _valor_inteligente_campo(nombre: str, tipo: str, placeholder: str, min_val: str | None, valores_custom: dict) -> str:
    clave_busqueda = f"{nombre} {placeholder}".lower()
    for k_custom, v_custom in valores_custom.items():
        if k_custom.lower() in clave_busqueda:
            return str(v_custom)

    if "cedula" in clave_busqueda or "rif" in clave_busqueda:
        return "18456789"
    if "correo" in clave_busqueda or "email" in clave_busqueda or tipo == "email":
        return "analista.sig@oncc.gob.ve"
    if "telefono" in clave_busqueda or "celular" in clave_busqueda or tipo == "tel":
        return "04141234567"
    if "password" in clave_busqueda or "clave" in clave_busqueda or "contrasena" in clave_busqueda or tipo == "password":
        return "ClaveSegura2026*"
    if "fecha" in clave_busqueda or tipo == "date":
        return "2026-12-04"
    if "hora" in clave_busqueda or tipo == "time":
        return "09:30"
    if "lat" in clave_busqueda:
        return "10.0678"
    if "lon" in clave_busqueda or "lng" in clave_busqueda:
        return "-69.3228"
    if "temp" in clave_busqueda:
        return "26.5"
    if "precip" in clave_busqueda or "lluvia" in clave_busqueda:
        return "15.4"
    if "humedad" in clave_busqueda:
        return "72"
    if "serial" in clave_busqueda or "codigo" in clave_busqueda:
        return "ONCC-2026-001"
    if tipo == "number" or any(k in clave_busqueda for k in ("cantidad", "stock", "habitantes", "asistentes", "valor", "monto")):
        return str(min_val) if min_val and min_val.isdigit() and int(min_val) > 0 else "12"
    if "especialidad" in clave_busqueda or "cargo" in clave_busqueda:
        return "Hidrometeorología y SIG"
    if "direccion" in clave_busqueda or "ubicacion" in clave_busqueda or "sector" in clave_busqueda:
        return "Sector El Cercado, Parroquia Santa Rosa, Iribarren"
    if "nombre" in clave_busqueda or "titulo" in clave_busqueda:
        return "Registro Operativo ONCC 2026"
    return "Registro automatizado E2E ONCC"


def _payload_cartografico(accept_attr: str, page_url: str, archivo_upload: dict | None) -> dict:
    acc = (accept_attr or "").lower()
    url_low = page_url.lower()
    if "climatico" in url_low or any(ext in acc for ext in (".png", ".jpg", ".jpeg", ".svg", ".webp", "image/")):
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
            b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        return {"name": "mapa_climatico_oncc.png", "mimeType": "image/png", "buffer": png_bytes}
    es_kml = ".kml" in acc or "ssbc" in url_low or "kml" in url_low
    if es_kml:
        kml_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark>'
            "<name>SSBC Cuenca Turbio</name>"
            "<Polygon><outerBoundaryIs><LinearRing><coordinates>"
            "-69.35,10.05,0 -69.30,10.05,0 -69.30,10.09,0 -69.35,10.09,0 -69.35,10.05,0"
            "</coordinates></LinearRing></outerBoundaryIs></Polygon>"
            "</Placemark></Document></kml>"
        )
        return {"name": "cuenca_turbio_ssbc.kml", "mimeType": "application/vnd.google-earth.kml+xml", "buffer": kml_xml.encode("utf-8")}
    if archivo_upload is not None:
        return archivo_upload
    geojson_poly = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {"nombre": "Cuenca Río Turbio", "riesgo": "Alto"},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[-69.35, 10.05], [-69.30, 10.05], [-69.30, 10.09], [-69.35, 10.09], [-69.35, 10.05]]],
            },
        }],
    }
    return {"name": "capa_poligono_oncc.geojson", "mimeType": "application/geo+json", "buffer": json.dumps(geojson_poly).encode("utf-8")}


def _autollenar_formulario_completo(page, valores_custom: dict, archivo_upload: dict | None) -> int:
    contenedor = page.locator(".modal.show form:visible").first
    if contenedor.count() == 0:
        formularios = page.locator("form:visible")
        mejor_idx = 0
        max_campos = -1
        for i in range(formularios.count()):
            n_campos = formularios.nth(i).locator("input:not([type='hidden']), select, textarea").count()
            if n_campos > max_campos:
                max_campos = n_campos
                mejor_idx = i
        contenedor = formularios.nth(mejor_idx) if formularios.count() > 0 else page.locator("body")

    if contenedor.locator("select:visible").count() > 0:
        page.wait_for_timeout(450)
    campos = contenedor.locator("select:visible, input:visible, textarea:visible")
    total_llenados = 0

    for i in range(campos.count()):
        el = campos.nth(i)
        if not el.is_visible() or not el.is_enabled() or el.get_attribute("readonly") is not None:
            continue

        tag = el.evaluate("e => e.tagName.toLowerCase()")
        tipo = (el.get_attribute("type") or "text").lower()
        nombre = el.get_attribute("name") or el.get_attribute("id") or f"campo_{i}"
        placeholder = el.get_attribute("placeholder") or ""

        if tipo in ("hidden", "submit", "button", "reset", "image"):
            continue
        if any(b in nombre.lower() for b in ("buscar", "search", "filtro", "csrf")):
            continue

        if tag == "select":
            opciones = el.locator("option")
            for idx_op in range(opciones.count()):
                val_op = opciones.nth(idx_op).get_attribute("value")
                disabled_op = opciones.nth(idx_op).get_attribute("disabled")
                if disabled_op is None and val_op not in (None, "", "0", "-1"):
                    el.select_option(index=idx_op, timeout=3000)
                    print(f"    [SELECT] {nombre} -> option[{idx_op}] ({val_op})")
                    total_llenados += 1
                    page.wait_for_timeout(150)
                    break
        elif tipo == "file":
            payload_archivo = _payload_cartografico(el.get_attribute("accept") or "", page.url, archivo_upload)
            el.set_input_files(payload_archivo, timeout=3000)
            print(f"    [FILE] {nombre} -> {payload_archivo['name']}")
            total_llenados += 1
        elif tipo in ("checkbox", "radio"):
            if not el.is_checked():
                el.check(force=True, timeout=3000)
                total_llenados += 1
        else:
            min_val = el.get_attribute("min")
            valor = _valor_inteligente_campo(nombre, tipo, placeholder, min_val, valores_custom)
            el.fill(valor, timeout=3000)
            print(f"    [{tag.upper()}] {nombre} -> {valor}")
            total_llenados += 1

    return total_llenados


def ejecutar_flujo_modulo_playwright(
    page,
    app,
    base_url: str,
    palabras_ruta: tuple,
    campos_formulario: dict,
    archivo_upload: dict | None = None,
) -> None:
    _ULTIMOS_ERRORES_SERVIDOR.clear()
    errores_js = []
    page.on("pageerror", lambda err: errores_js.append(str(err)))
    def _log_resp_http_error(r):
        if r.status >= 400:
            try:
                cuerpo_err = r.text()[:350].replace("\n", " ")
            except Exception:
                cuerpo_err = "<sin cuerpo>"
            print(f"  [HTTP {r.status}] {r.request.method} {r.url} -> {cuerpo_err}")
    page.on("response", _log_resp_http_error)

    ruta = resolver_ruta(app, palabras_ruta)
    assert ruta is not None, f"No se encontró ruta para {palabras_ruta}"

    print(f"\n  [PASO 1] Abriendo vista del módulo: {ruta}")
    resp = page.goto(f"{base_url}{ruta}", wait_until="domcontentloaded")
    assert resp is not None and resp.status < 500, f"Error HTTP {resp.status} en {ruta}: {_ULTIMOS_ERRORES_SERVIDOR}"
    assert "login" not in page.url.lower(), f"Redirigió a login al entrar a {ruta}"
    expect(page.locator("body")).to_be_visible()

    if "climatico" in ruta:
        form_clima = page.locator("#formDatosClimaticos")
        if not form_clima.is_visible():
            for btn in page.locator("main button").all():
                if not btn.is_visible():
                    continue
                txt_btn = (btn.inner_text() or "").lower()
                if any(k in txt_btn for k in ("imagen", "pdf", "reporte", "estad", "export", "imprimir")):
                    continue
                try:
                    btn.click(no_wait_after=True, timeout=2000)
                    page.wait_for_timeout(300)
                    if form_clima.is_visible():
                        break
                    if page.locator(".swal2-popup:visible").count() > 0:
                        page.evaluate("if (window.Swal) Swal.close();")
                except Exception:
                    continue

        if form_clima.is_visible():
            sel_eq = form_clima.locator("#modal_id_equipo")
            sel_eq.wait_for(state="visible", timeout=5000)
            page.wait_for_function(
                "() => document.querySelectorAll('#modal_id_equipo option').length > 1",
                timeout=5000,
            )
            val_eq = sel_eq.locator("option").nth(1).get_attribute("value")
            sel_eq.select_option(value=val_eq)

            inp_anio = form_clima.locator("#modal_anio")
            inp_anio.fill("2026")
            inp_anio.dispatch_event("change")

            sel_mes = form_clima.locator("#modal_mes")
            sel_mes.select_option(value="1")

            inp_temp1 = form_clima.locator("input[name='temp_1']")
            inp_temp1.wait_for(state="visible", timeout=5000)

            inp_temp1.fill(str(campos_formulario.get("temperatura", "26.4")))
            if form_clima.locator("input[name='prec_1']").count() > 0:
                form_clima.locator("input[name='prec_1']").fill(str(campos_formulario.get("precipitacion", "18.2")))
            if form_clima.locator("input[name='viento_1']").count() > 0:
                form_clima.locator("input[name='viento_1']").fill(str(campos_formulario.get("viento", "12.5")))
            if form_clima.locator("input[name='hum_1']").count() > 0:
                form_clima.locator("input[name='hum_1']").fill(str(campos_formulario.get("humedad", "68.0")))

            print("  [PASO 3] Fase 1 (Equipo/A?o/Mes) y Fase 2 (Temp/Prec/Viento/Hum d?a 1) completadas.")
            form_clima.locator("button[type='submit']:visible").first.click(no_wait_after=True, timeout=3000)
            page.wait_for_timeout(650)

            assert errores_js == [], f"Excepciones JS en navegador: {errores_js}"
            return

    inputs_actuales = page.locator("form:visible input:not([type='hidden']):not([type='search']), form:visible textarea:visible").count()
    if inputs_actuales <= 1:
        gatillos = page.locator(
            "main button:has-text('Nuevo'), main button:has-text('Nueva'), main button:has-text('Crear'), "
            "main button:has-text('Registrar'), main button:has-text('Agregar'), main button:has-text('Subir'), "
            "main a:has-text('Nuevo'), main a:has-text('Nueva'), main a:has-text('Crear'), main a:has-text('Registrar'), "
            "main [data-bs-toggle='modal']"
        )
        clicked = False
        for idx_g in range(gatillos.count()):
            btn = gatillos.nth(idx_g)
            if btn.is_visible():
                try:
                    print("  [PASO 2] Abriendo modal/formulario de registro...")
                    btn.click(no_wait_after=True, timeout=3000)
                    page.wait_for_timeout(350)
                    clicked = True
                    break
                except Exception:
                    continue
        if not clicked:
            ruta_crear = resolver_ruta(app, palabras_ruta, solo_creacion=True)
            if ruta_crear and ruta_crear != ruta:
                print(f"  [PASO 2] Navegando a ruta de registro: {ruta_crear}")
                page.goto(f"{base_url}{ruta_crear}", wait_until="domcontentloaded")

    llenados = _autollenar_formulario_completo(page, campos_formulario, archivo_upload)
    print(f"  [PASO 3] Total de campos rellenados: {llenados}")

    boton_enviar = page.locator(
        ".modal.show button[type='submit']:visible, .swal2-popup:visible button.swal2-confirm:visible, .swal2-popup:visible button.swal2-confirm:visible, main form:visible button[type='submit']:visible, "
        "main form:visible input[type='submit']:visible, main button:has-text('Guardar'):visible, "
        "main button:has-text('Registrar'):visible, main button:has-text('Cargar'):visible"
    )
    if boton_enviar.count() > 0:
        for idx_b in range(boton_enviar.count()):
            b = boton_enviar.nth(idx_b)
            if b.is_visible():
                try:
                    print("  [PASO 4] Enviando formulario...")
                    b.click(no_wait_after=True, timeout=3000)
                    page.wait_for_timeout(450)
                    break
                except Exception:
                    continue

    cuerpo = page.locator("body").inner_text()[:800]
    detalle_exc = "\n".join(_ULTIMOS_ERRORES_SERVIDOR)
    resumen_500 = (detalle_exc or cuerpo).strip().splitlines()
    linea_error = " | ".join(l.strip() for l in resumen_500[-4:] if l.strip())
    assert "Internal Server Error" not in cuerpo and "Traceback" not in cuerpo, (
        f"Error 500 en {page.url} -> {linea_error}"
    )
    assert errores_js == [], f"Excepciones JS en navegador: {errores_js}"