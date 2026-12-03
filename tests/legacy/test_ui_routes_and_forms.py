from types import SimpleNamespace
import pytest
from flask import Flask
from flask_login import LoginManager, login_user


def _crear_app_ui():
    app = Flask(
        __name__,
        template_folder="../../app/templates",
        static_folder="../../app/static",
    )
    app.config["SECRET_KEY"] = "test-ui-secret"
    app.config["TESTING"] = True
    app.jinja_env.globals["csrf_token"] = lambda: "csrf-test-token"
    app.jinja_env.globals["is_superuser"] = lambda: True

    login_manager = LoginManager()
    login_manager.init_app(app)

    usuario = SimpleNamespace(
        id="1",
        id_usuario=1,
        id_rol=1,
        rol="Superusuario",
        nombre_usuario="admin_oncc",
        correo="admin@oncc.gob.ve",
        is_authenticated=True,
        is_active=True,
        has_permission=lambda *a, **kw: True,
        get_id=lambda: "1",
    )

    @login_manager.user_loader
    def load_user(uid):
        return usuario

    for rule, ep in [
        ("/dashboard", "dashboard"),
        ("/usuarios", "usuario.index"),
        ("/roles", "rol.index"),
        ("/formaciones", "formacion.index"),
        ("/geomatica/", "geomatica.index"),
        ("/geomatica/carga-ssbc", "geomatica.carga_ssbc"),
        ("/geomatica/procesar", "geomatica.procesar_archivo"),
        ("/geomatica/mapas-riesgo/reporte", "mapas.reporte_mapas_riesgo"),
        ("/catalogo/", "catalogo.index"),
        ("/mapas-climaticos", "mapas.mapas_climaticos_index"),
        ("/mapas-climaticos/reporte", "mapas.reporte_mapas_climaticos"),
        ("/actividades/", "actividad.index"),
        ("/tecnicos-campo", "logistica.tecnicos_campo_index"),
        ("/tecnicos-campo/equipos-json", "logistica.listar_equipos_json"),
        ("/inventario/", "inventario.index"),
        ("/", "public.home"),
        ("/auth/logout", "auth.logout"),
        ("/bitacora", "core.bitacora_index"),
        ("/catalogos", "core.catalogos_index"),
        ("/divulgacion", "core.divulgacion_admin_index"),
    ]:
        app.add_url_rule(rule, endpoint=ep, view_func=lambda: "")

    return app, usuario


@pytest.mark.interface
def test_ui_mapa_riesgo_y_climaticos_contienen_reportes_e_impresion():
    """Interfaz: Las vistas de mapas de riesgo y climáticos renderizan botones de reporte e impresión."""
    from flask import render_template

    app, usuario = _crear_app_ui()
    with app.app_context():
        with app.test_request_context("/geomatica/"):
            login_user(usuario)
            html_riesgo = render_template("geomatica/mapa_riesgo.html")
            assert "Reporte PDF" in html_riesgo
            assert "CSV" in html_riesgo
            assert "Imprimir" in html_riesgo

        with app.test_request_context("/mapas-climaticos"):
            login_user(usuario)
            html_clima = render_template("mapas/climaticos.html")
            assert "Reporte PDF" in html_clima
            assert "CSV" in html_clima
            assert "Imprimir Mapa Climático" in html_clima
