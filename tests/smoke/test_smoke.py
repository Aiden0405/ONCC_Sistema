import os
import pytest
from flask import Flask
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"


@event.listens_for(Engine, "connect")
def _registrar_funciones_espaciales_sqlite(dbapi_connection, connection_record):
    """Registra stubs de funciones PostGIS básicas si la conexión es SQLite."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        dbapi_connection.create_function("ST_AsGeoJSON", 1, lambda g: g)
        dbapi_connection.create_function("ST_GeomFromGeoJSON", 1, lambda g: g)


from app import create_app, db


def _crear_esquema_sqlite_compatible() -> None:
    """Crea todas las tablas (incluyendo binds y PKs compuestas) en SQLite en memoria."""
    existentes = {
        fila[0]
        for fila in db.session.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'")
        ).fetchall()
    }

    metadatas = getattr(db, "metadatas", {None: db.metadata}).values()
    for meta in metadatas:
        for tabla in meta.sorted_tables:
            if tabla.name in existentes:
                continue

            columnas = [f'"{col.name}" TEXT' for col in tabla.columns]
            pk_cols = [f'"{col.name}"' for col in tabla.columns if col.primary_key]
            if pk_cols:
                columnas.append(f'PRIMARY KEY ({", ".join(pk_cols)})')

            ddl = f'CREATE TABLE IF NOT EXISTS "{tabla.name}" ({", ".join(columnas)})'
            db.session.execute(text(ddl))
            existentes.add(tabla.name)

    db.session.commit()


@pytest.fixture(scope="module")
def app_humo():
    """Instancia limpia de ONCC_Sistema forzada a SQLite en memoria sin tocar PostgreSQL."""
    try:
        app = create_app()
    except TypeError:
        app = create_app("testing")

    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_BINDS={"seguridad": "sqlite:///:memory:"},
    )

    app.extensions.pop("sqlalchemy", None)
    if hasattr(db, "_app_engines"):
        db._app_engines.pop(app, None)
    db.init_app(app)

    with app.app_context():
        _crear_esquema_sqlite_compatible()
        yield app


def test_cp_humo_01_aplicacion_y_blueprints_cargados(app_humo: Flask):
    """CP-HUMO-01: Verifica que Flask instancie correctamente y registre los blueprints principales."""
    assert app_humo is not None
    assert len(app_humo.blueprints) >= 1
    rutas = {rule.rule for rule in app_humo.url_map.iter_rules()}
    assert "/" in rutas


def test_cp_humo_02_conexion_base_de_datos_operativa(app_humo: Flask):
    """CP-HUMO-02: Verifica conectividad básica con SQLAlchemy ejecutando SELECT 1."""
    resultado = db.session.execute(text("SELECT 1")).scalar()
    assert resultado == 1

def test_cp_humo_03_portal_publico_responde_sin_error_500(app_humo: Flask):
    """CP-HUMO-03: Comprueba que el portal público principal responda sin fallos de servidor (500)."""
    client = app_humo.test_client()
    resp = client.get("/")
    assert resp.status_code == 200, f"Fallo crítico en portal público (/): {resp.status_code}"
    
def test_cp_humo_04_pantalla_login_accesible(app_humo: Flask):
    """CP-HUMO-04: Verifica que la ruta de autenticación responda correctamente."""
    client = app_humo.test_client()
    rutas_login = [
        rule.rule for rule in app_humo.url_map.iter_rules() if "login" in rule.rule
    ]
    assert len(rutas_login) >= 1
    resp = client.get(rutas_login[0])
    assert resp.status_code in (200, 302)


def test_cp_humo_05_rutas_administrativas_protegidas(app_humo: Flask):
    """CP-HUMO-05: Confirma que los módulos administrativos bloqueen el acceso anónimo."""
    client = app_humo.test_client()
    for ruta_protegida in ("/admin/divulgacion/", "/inventario/", "/climaticos/"):
        resp = client.get(ruta_protegida, follow_redirects=False)
        assert resp.status_code in (302, 401, 403, 404)