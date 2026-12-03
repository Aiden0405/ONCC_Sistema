import pytest
from flask import Flask
from sqlalchemy import text

from app import create_app, db


@pytest.fixture(scope="module")
def app_humo():
    """Instancia limpia de la aplicación ONCC_Sistema para verificación rápida de arranque."""
    try:
        app = create_app()
    except TypeError:
        app = create_app("testing")

    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
    )
    with app.app_context():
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
    """CP-HUMO-03: Comprueba que las vistas públicas críticas respondan sin fallos de servidor (500)."""
    client = app_humo.test_client()
    for ruta in ("/", "/acerca", "/servicios", "/contacto"):
        resp = client.get(ruta)
        assert resp.status_code in (200, 302, 404), f"Fallo crítico en {ruta}: {resp.status_code}"
        assert resp.status_code < 500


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