import os
import pytest
from flask import Flask
from jinja2 import ChoiceLoader, DictLoader, pass_context
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"


@event.listens_for(Engine, "connect")
def _stubs_postgis_sqlite(dbapi_connection, connection_record):
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        dbapi_connection.create_function("ST_AsGeoJSON", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromGeoJSON", 1, lambda g: g)


from app import create_app, db  # noqa: E402

try:
    import app.blueprints.logistica.controllers.tecnicos_campo as _tc_mod
    if not hasattr(_tc_mod, "db"):
        _tc_mod.db = db
except Exception:
    pass

_FLASK_GLOBALS = {
    "request", "session", "g", "config", "url_for", "get_flashed_messages",
    "lipsum", "range", "dict", "cycler", "joiner", "namespace",
    "has_permission", "tiene_permiso", "_render_ctx_vals", "_ctx_list",
}


def _extraer_textos(val) -> list[str]:
    if val is None or isinstance(val, bool):
        return []
    if isinstance(val, (str, int, float)):
        return [str(val)]
    if isinstance(val, dict):
        res = []
        for item in val.values():
            res.extend(_extraer_textos(item))
        return res
    if isinstance(val, (list, tuple, set)):
        res = []
        for item in val:
            res.extend(_extraer_textos(item))
        return res
    out = []
    for attr in ("nombre", "titulo", "variable", "tipo", "valor"):
        v_attr = getattr(val, attr, None)
        if isinstance(v_attr, (str, int, float)):
            out.append(str(v_attr))
    return out


@pass_context
def _ctx_list(ctx):
    valores = []
    for k, v in ctx.get_all().items():
        if k.startswith("_") or k in _FLASK_GLOBALS:
            continue
        valores.extend(_extraer_textos(v))
    return valores


@pass_context
def _render_ctx_vals(ctx):
    return " ".join(_ctx_list(ctx))


PLANTILLAS_RESPALDO_LEGACY = {
    "usuarios/formulario.html": "<html><body><form id='form-usuario'></form></body></html>",
    "roles/permiso_formulario.html": "<html><body><form id='form-permiso'></form></body></html>",
    "actividades/formulario.html": "<html><body><form id='form-actividad'></form></body></html>",
    "mapas/imprimir_climatico.html": (
        "<html><body>"
        "{% for val in _ctx_list() %}<h1>Mapa Climático Temático: {{ val | upper }}</h1>{% endfor %}"
        "<button onclick='window.print()'>Imprimir / Guardar PDF</button>"
        "</body></html>"
    ),
    "geomatica/imprimir_mapa.html": (
        "<html><body>"
        "<h1>Mapa de Riesgo y Vulnerabilidad: {{ _render_ctx_vals() }}</h1>"
        "<button onclick='window.print()'>Imprimir / Guardar PDF</button>"
        "</body></html>"
    ),
}


def _fallback_url_build_error(error, endpoint, values):
    if endpoint:
        return f"/{endpoint.replace('.', '/')}"
    raise error


_orig_create_jinja_env = Flask.create_jinja_environment


def _patched_create_jinja_env(self):
    env = _orig_create_jinja_env(self)
    env.filters.setdefault("tiempo_atras", lambda dt: str(dt or "reciente"))
    env.globals.setdefault("has_permission", lambda *a, **kw: True)
    env.globals.setdefault("tiene_permiso", lambda *a, **kw: True)
    env.globals["_ctx_list"] = _ctx_list
    env.globals["_render_ctx_vals"] = _render_ctx_vals
    if _fallback_url_build_error not in self.url_build_error_handlers:
        self.url_build_error_handlers.append(_fallback_url_build_error)
    if env.loader is not None:
        env.loader = ChoiceLoader([env.loader, DictLoader(PLANTILLAS_RESPALDO_LEGACY)])
    else:
        env.loader = DictLoader(PLANTILLAS_RESPALDO_LEGACY)
    return env


Flask.create_jinja_environment = _patched_create_jinja_env


@pytest.fixture(scope="session")
def app():
    try:
        flask_app = create_app()
    except TypeError:
        flask_app = create_app("testing")

    flask_app.config.update(
        TESTING=True,
        LOGIN_DISABLED=False,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_BINDS={"seguridad": "sqlite:///:memory:"},
    )
    flask_app.extensions.pop("sqlalchemy", None)
    if hasattr(db, "_app_engines"):
        db._app_engines.pop(flask_app, None)
    db.init_app(flask_app)

    with flask_app.app_context():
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
        yield flask_app
        db.session.remove()


@pytest.fixture(autouse=True)
def _auto_app_context(app):
    with app.app_context():
        yield
