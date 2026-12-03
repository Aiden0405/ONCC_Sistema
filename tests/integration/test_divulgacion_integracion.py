import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask, get_flashed_messages
from flask_login import LoginManager, login_user

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import divulgacion as div_ctrl


class UsuarioFalso:
    is_active = True
    is_authenticated = True

    def __init__(self, id_usuario=1, rol="tecnico", permisos=(), correo="prueba@oncc.gob.ve"):
        self.id = str(id_usuario)
        self.id_usuario = id_usuario
        self.nombre_usuario = f"usuario_{id_usuario}"
        self.correo = correo
        self.rol = rol
        self.permission_names = list(permisos)

    def get_id(self):
        return str(self.id_usuario)

    def has_permission(self, *nombres):
        return any(nombre in self.permission_names for nombre in nombres)


class SesionFalsa:
    def __init__(self):
        self.added = []
        self.deleted = []
        self.commits = 0
        self.rollbacks = 0

    def add(self, objeto):
        self.added.append(objeto)

    def delete(self, objeto):
        self.deleted.append(objeto)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def flush(self):
        self.flushes = getattr(self, "flushes", 0) + 1

    def remove(self):
        return None

    def __call__(self):
        return self


_USUARIOS = {}


@pytest.fixture
def app():
    aplicacion = Flask("oncc_divulgacion_integracion")
    aplicacion.config.update(
        SECRET_KEY="clave-prueba-divulgacion",
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(aplicacion)

    gestor = LoginManager()
    gestor.init_app(aplicacion)

    @gestor.user_loader
    def cargar_usuario(user_id):
        return _USUARIOS.get(user_id)

    aplicacion.register_blueprint(core_bp)
    for endpoint in ("dashboard", "auth.login"):
        if endpoint not in aplicacion.view_functions:
            aplicacion.add_url_rule(
                f"/_stub/{endpoint.replace('.', '_')}",
                endpoint=endpoint,
                view_func=lambda: "stub",
            )

    _USUARIOS.clear()
    ctx = aplicacion.app_context()
    ctx.push()
    yield aplicacion
    _USUARIOS.clear()
    ctx.pop()


def _usuario(app, **kwargs):
    usuario = UsuarioFalso(**kwargs)
    _USUARIOS[usuario.get_id()] = usuario
    return usuario


def _publicacion(id_publicacion=1, **kwargs):
    valores = {
        "tipo": "boletin",
        "titulo_publicacion": "Publicación de prueba",
        "prioridad": 2,
        "estado_publicacion": "borrador",
        "divulgacion": None,
    }
    valores.update(kwargs)
    pub = MagicMock()
    pub.id_publicacion = id_publicacion
    pub.id = id_publicacion
    pub.titulo_publicacion = valores["titulo_publicacion"]
    pub.titulo = valores["titulo_publicacion"]
    for nombre, valor in valores.items():
        setattr(pub, nombre, valor)
    return pub


def _consulta(items=None, objeto=None):
    query = MagicMock()
    query.all.return_value = items or []
    query.filter_by.return_value.count.return_value = 0
    query.get_or_404.return_value = objeto
    query.filter.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    query.first_or_404.return_value = objeto
    return query


@contextmanager
def _ctx(app, usuario=None, ruta="/", metodo="GET", **kwargs):
    with app.app_context(), app.test_request_context(ruta, method=metodo, **kwargs):
        if usuario is not None:
            login_user(usuario)
        yield


def _formulario(**datos):
    valores = {
        "id_actividad": 7,
        "nombre_divulgacion": "Divulgación de prueba",
        "descripcion_divulgacion": "Descripción de prueba",
        "permiso_divulgacion": "Público",
        "tipo": "boletin",
        "titulo": "Título de prueba",
        "resumen": "Resumen de prueba",
        "contenido": "Contenido de prueba",
        "estado": "borrador",
        "prioridad": 3,
    }
    valores.update(datos)
    form = MagicMock()
    for nombre, valor in valores.items():
        setattr(form, nombre, SimpleNamespace(data=valor, choices=[]))
    form.validate_on_submit.return_value = True
    return form


def test_home_anonimo_restaura_publicados(app, monkeypatch):
    publicaciones = [_publicacion(1, estado_publicacion="publicado")]
    lista = MagicMock()
    lista.count.return_value = 1
    lista.order_by.return_value.limit.return_value.all.return_value = publicaciones
    query = MagicMock()
    query.filter_by.return_value = lista
    monkeypatch.setattr(div_ctrl.Publicacion, "query", query)
    monkeypatch.setattr(div_ctrl.MapaRiesgo, "query", MagicMock(count=lambda: 0))
    monkeypatch.setattr(div_ctrl, "_registrar_visita_mensual", lambda: 1)

    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app):
            div_ctrl.home()

    assert render.call_args.args[0] == "public/home.html"
    assert render.call_args.kwargs["cant_publicados"] == 1
    assert render.call_args.kwargs["publicaciones"] == publicaciones


def test_admin_index_listado(app, monkeypatch):
    pub = _publicacion(1)
    query = MagicMock()
    query.filter_by.side_effect = [
        MagicMock(count=lambda: 2),
        MagicMock(count=lambda: 3),
    ]
    query.filter.return_value.order_by.return_value.all.return_value = [pub]
    monkeypatch.setattr(div_ctrl.Publicacion, "query", query)

    usuario = _usuario(app, id_usuario=4, permisos=["ver_divulgaciones"])
    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/"):
            div_ctrl.divulgacion_admin_index()

    contexto = render.call_args.kwargs
    assert contexto["publicaciones"] == [pub]
    assert contexto["cant_borradores"] == 2
    assert contexto["cant_publicados"] == 3


def test_detalle_publico(app, monkeypatch):
    pub = _publicacion(1, estado_publicacion="publicado")
    query = MagicMock()
    query.filter_by.return_value.first_or_404.return_value = pub
    monkeypatch.setattr(div_ctrl.Publicacion, "query", query)

    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, ruta="/publicaciones/1"):
            div_ctrl.divulgacion_detalle(1)

    query.filter_by.assert_called_once_with(id_publicacion=1, estado_publicacion="publicado")
    assert render.call_args.args[0] == "public/divulgacion_detalle.html"
    assert render.call_args.kwargs["publicacion"] is pub


def test_reporte_pdf(app, monkeypatch):
    pub = _publicacion(1, estado_publicacion="publicado")
    monkeypatch.setattr(div_ctrl.Publicacion, "query", _consulta(items=[pub]))
    usuario = _usuario(app, permisos=["reportes_divulgaciones"])

    with patch.object(div_ctrl, "Table"), patch.object(div_ctrl, "SimpleDocTemplate"):
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/reporte"):
            respuesta = div_ctrl.divulgacion_reporte()

    assert respuesta.status_code == 200
    assert respuesta.mimetype == "application/pdf"


def test_crear_divulgacion_valido(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    actividad = _publicacion(1, titulo_publicacion="Actividad")
    divulgacion = SimpleNamespace(id_divulgacion=5)
    pub = _publicacion(10, estado_publicacion="borrador")
    form = _formulario()
    usuario = _usuario(app, id_usuario=9, permisos=["registrar_divulgaciones"])

    with patch.object(div_ctrl, "PublicacionForm", return_value=form), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ), patch.object(
        div_ctrl, "_crear_cascada_divulgacion", return_value=(actividad, divulgacion, pub)
    ), patch.object(div_ctrl.ServicioNotificacion, "notificar_por_permiso"), patch.object(
        div_ctrl.ServicioNotificacion, "crear_aviso"
    ), patch.object(div_ctrl, "registrar_accion"):
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/nuevo", metodo="POST"):
            respuesta = div_ctrl.divulgacion_admin_nuevo()
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert sesion.commits == 1
    assert mensajes == ["Publicación guardada de forma exitosa."]


def test_eliminar_divulgacion_valido(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(99, titulo_publicacion="Boletín temporal")
    query = MagicMock()
    query.get_or_404.return_value = pub
    query.filter_by.return_value.first.return_value = None
    monkeypatch.setattr(div_ctrl.Publicacion, "query", query)
    usuario = _usuario(app, id_usuario=9, permisos=["eliminar_divulgaciones"])

    with patch.object(div_ctrl.ServicioNotificacion, "notificar_por_permiso"), patch.object(
        div_ctrl.ServicioNotificacion, "crear_aviso"
    ), patch.object(div_ctrl, "registrar_accion"):
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/99/eliminar", metodo="POST"):
            respuesta = div_ctrl.divulgacion_admin_eliminar(99)
            mensajes = get_flashed_messages()
            consulta_post = div_ctrl.Publicacion.query.filter_by(id_publicacion=99).first()

    assert respuesta.status_code == 302
    assert pub in sesion.deleted
    assert sesion.commits == 1
    assert consulta_post is None
    assert mensajes == ["Publicación removida con éxito de la base de datos."]
