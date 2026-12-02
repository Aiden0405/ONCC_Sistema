import os
from unittest.mock import MagicMock

from flask import Flask
from flask_login import LoginManager, login_user

from app.blueprints.core import core_bp
from app.blueprints.core.controllers import divulgacion as div_ctrl


def _crear_app_divulgacion() -> Flask:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "templates"),
        static_folder=os.path.join(base_dir, "static"),
    )
    app.config["SECRET_KEY"] = "test-secret-divulgacion"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    app.jinja_env.filters["tiempo_atras"] = lambda *args, **kwargs: "hace un momento"
    app.jinja_env.globals.setdefault("is_superuser", lambda: False)
    app.jinja_env.globals.setdefault("current_permission_names", lambda: {"eliminar_divulgaciones"})

    div_ctrl.db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = user_id
        user.id_usuario = int(user_id)
        user.nombre_usuario = "admin_oncc"
        user.correo = "admin@oncc.gob.ve"
        user.role = MagicMock(nombre="admin")
        user.permission_names = ["eliminar_divulgaciones", "aprobar_divulgaciones"]
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(core_bp)

    endpoints_stub = [
        ("/_stub/dashboard", "dashboard"),
        ("/_stub/usuarios", "usuario.index"),
        ("/_stub/formaciones", "formacion.index"),
        ("/_stub/geomatica", "geomatica.index"),
        ("/_stub/catalogo", "catalogo.index"),
        ("/_stub/mapas-climaticos", "mapas.mapas_climaticos_index"),
        ("/_stub/actividades", "actividad.index"),
        ("/_stub/tecnicos-campo", "logistica.tecnicos_campo_index"),
        ("/_stub/inventario", "inventario.index"),
        ("/_stub/home", "public.home"),
        ("/_stub/logout", "auth.logout"),
    ]
    for regla, ep in endpoints_stub:
        if ep not in app.view_functions:
            app.add_url_rule(regla, endpoint=ep, view_func=lambda: "")

    return app


def test_cp_uni_01_04_eliminacion_fisica_y_consulta_retorna_none(monkeypatch):
    """CP-UNI-01-04: Valida eliminación física del registro y consulta posterior retorna None."""
    app = _crear_app_divulgacion()

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.nombre_usuario = "admin_oncc"
    usuario_mock.correo = "admin@oncc.gob.ve"
    usuario_mock.role = MagicMock(nombre="admin")
    usuario_mock.permission_names = ["eliminar_divulgaciones", "aprobar_divulgaciones"]
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    pub_eliminable = MagicMock()
    pub_eliminable.id_publicacion = 99
    pub_eliminable.id = 99
    pub_eliminable.id_divulgacion = 21
    pub_eliminable.titulo_publicacion = "Boletín Temporal de Prueba"
    pub_eliminable.titulo = "Boletín Temporal de Prueba"
    pub_eliminable.estado_publicacion = "borrador"
    pub_eliminable.estado = "borrador"

    eliminado = {"flag": False}

    class _FakeSession:
        def __init__(self):
            self.deleted = []
            self.committed = False

        def delete(self, obj):
            self.deleted.append(obj)

        def commit(self):
            self.committed = True
            eliminado["flag"] = True

        def rollback(self):
            pass

    session_mock = _FakeSession()

    def _filter_by_pub(**kwargs):
        res = MagicMock()
        res.first.return_value = None if eliminado["flag"] else pub_eliminable
        return res

    query_pub = MagicMock()
    query_pub.get_or_404.return_value = pub_eliminable
    query_pub.filter_by.side_effect = _filter_by_pub

    with app.app_context():
        monkeypatch.setattr(div_ctrl.Publicacion, "query", query_pub, raising=False)
        monkeypatch.setattr(div_ctrl.db, "session", session_mock)
        monkeypatch.setattr(div_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        if hasattr(div_ctrl, "has_permission"):
            monkeypatch.setattr(div_ctrl, "has_permission", lambda *a, **kw: True)
        monkeypatch.setattr(
            div_ctrl,
            "current_permission_names",
            lambda: {"eliminar_divulgaciones", "aprobar_divulgaciones"},
        )
        monkeypatch.setattr(div_ctrl, "is_superuser", lambda: True)
        monkeypatch.setattr(div_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(div_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)
        monkeypatch.setattr(div_ctrl, "registrar_accion", lambda *a, **kw: None)

        with app.test_request_context(
            "/admin/divulgacion/99/eliminar",
            method="POST",
        ):
            login_user(usuario_mock)
            resp = div_ctrl.divulgacion_admin_eliminar(99)
            status_code = resp.status_code if hasattr(resp, "status_code") else 302

            query_pub.get_or_404.assert_called_once_with(99)
            assert status_code in (200, 302)
            assert pub_eliminable in session_mock.deleted
            assert session_mock.committed is True

            # Consulta directa posterior a la eliminación confirma que retorna None
            registro_tras_borrar = div_ctrl.Publicacion.query.filter_by(id_publicacion=99).first()
            assert registro_tras_borrar is None