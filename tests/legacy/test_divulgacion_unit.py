from app import db
import app.services.auditoria as _auditoria_mod
if not hasattr(_auditoria_mod, "db"):
    _auditoria_mod.db = db

import sys
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
from flask import Flask, get_flashed_messages, session
from flask_login import LoginManager, login_user
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import Forbidden

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app import db
from app.blueprints.core import core_bp
from app.blueprints.core.controllers import divulgacion as div_ctrl
from app.blueprints.core.forms import PublicacionForm
from app.models.actividad import Actividad
from app.models.divulgacion import Divulgacion, Publicacion
from app.models.geomatica import MapaRiesgo
from app.models.visita_portal import VisitaPortal
from app.services import auditoria as serv_aud
from app.services import notificacion as serv_notif
from app.services.auditoria import registrar_accion
from app.services.notificacion import ServicioNotificacion
from app.utils import authorization as auth

_USUARIOS = {}


class UsuarioFalso:
    is_active = True
    is_authenticated = True

    def __init__(self, id_usuario=1, rol="tecnico", id_rol=3, permisos=(), correo="prueba@oncc.gob.ve"):
        self.id = str(id_usuario)
        self.id_usuario = id_usuario
        self.nombre_usuario = f"usuario_{id_usuario}"
        self.correo = correo
        self.rol = rol
        self.id_rol = id_rol
        self.permission_names = list(permisos)

    def get_id(self):
        return str(self.id_usuario)

    def has_permission(self, *nombres):
        return any(nombre in self.permission_names for nombre in nombres)

    def has_role(self, nombre):
        return self.rol == nombre


class SesionFalsa:
    def __init__(self):
        self.added = []
        self.deleted = []
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0

    def add(self, objeto):
        self.added.append(objeto)

    def delete(self, objeto):
        self.deleted.append(objeto)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def flush(self):
        self.flushes += 1

    def remove(self):
        return None

    def __call__(self):
        return self


@pytest.fixture
def app():
    aplicacion = Flask(
        "oncc_prueba_divulgacion",
        template_folder=str(RAIZ / "app" / "templates"),
        static_folder=str(RAIZ / "app" / "static"),
    )
    aplicacion.config.update(
        SECRET_KEY="clave-prueba-divulgacion",
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SUPER_ROLE_NAME="Director Regional",
    )
    aplicacion.jinja_env.filters["tiempo_atras"] = lambda *args, **kwargs: "hace un momento"

    db.init_app(aplicacion)
    gestor_login = LoginManager()
    gestor_login.init_app(aplicacion)

    @gestor_login.user_loader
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

    contexto = aplicacion.app_context()
    contexto.push()
    _USUARIOS.clear()
    yield aplicacion
    _USUARIOS.clear()
    contexto.pop()


def _usuario(app, **kwargs):
    usuario = UsuarioFalso(**kwargs)
    _USUARIOS[usuario.get_id()] = usuario
    return usuario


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


def _publicacion(id_publicacion=1, **kwargs):
    valores = {
        "tipo": "boletin",
        "titulo_publicacion": "Publicación de prueba",
        "prioridad": 2,
        "estado_publicacion": "borrador",
        "creado_en": datetime(2026, 1, 15, 10, 30),
        "autor": None,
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


def _consulta(items=None, contadores=None, objeto=None):
    query = MagicMock()
    query.all.return_value = items or []
    if contadores:
        query.filter_by.side_effect = lambda **kwargs: SimpleNamespace(
            count=lambda: contadores.get(kwargs, 0)
        )
    else:
        query.filter_by.return_value.count.return_value = 0
    query.get_or_404.return_value = objeto
    query.filter.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    query.first_or_404.return_value = objeto
    return query


DATOS_VALIDOS = {
    "id_actividad": "7",
    "nombre_divulgacion": "Divulgación ONCC",
    "descripcion_divulgacion": "Descripción institucional",
    "permiso_divulgacion": "Público",
    "tipo": "boletin",
    "titulo": "Boletín oficial",
    "resumen": "Resumen ejecutivo",
    "contenido": "Contenido completo",
    "estado": "borrador",
    "prioridad": "4",
}


def test_cp_uni_01_01_modelos_divulgacion_sinonimos_y_repr():
    divulgacion = Divulgacion(
        id_actividad=7,
        nombre_divulgacion="Divulgación institucional",
        descripcion_divulgacion="Descripción",
        permiso_divulgacion="Público",
    )
    divulgacion.id_divulgacion = 12

    assert divulgacion.id == 12
    assert divulgacion.nombre == "Divulgación institucional"
    assert divulgacion.descripcion == "Descripción"
    assert divulgacion.permiso == "Público"
    assert repr(divulgacion) == "<Divulgacion Divulgación institucional>"
    assert Divulgacion.__tablename__ == "divulgacion"


def test_cp_uni_01_02_modelo_publicacion_sinonimos_y_repr():
    publicacion = Publicacion(
        titulo_publicacion="Boletín institucional",
        estado_publicacion="publicado",
        prioridad=5,
    )
    publicacion.id = 20

    assert publicacion.id_publicacion == 20
    assert publicacion.titulo == "Boletín institucional"
    assert publicacion.estado == "publicado"
    assert repr(publicacion) == "<Publicacion Boletín institucional>"
    assert Publicacion.__tablename__ == "publicaciones"
    assert "publicado_en" in Publicacion.__table__.columns


def test_cp_uni_01_03_formulario_publicacion_acepta_datos_validos(app):
    with _ctx(app, ruta="/admin/divulgacion/nuevo", metodo="POST", data=DATOS_VALIDOS):
        form = PublicacionForm()
        form.id_actividad.choices = [(7, "Actividad #7")]
        assert form.validate() is True
        assert form.id_actividad.data == 7
        assert form.estado.data == "borrador"


@pytest.mark.parametrize(
    "campo, valor, mensaje",
    [
        ("id_actividad", "", "Debe seleccionar una actividad de origen."),
        ("nombre_divulgacion", "", "El nombre de la divulgación es obligatorio."),
        ("descripcion_divulgacion", "", "La descripción de la divulgación es obligatoria."),
        ("permiso_divulgacion", "", "Debe indicar el permiso de la divulgación."),
        ("titulo", "", "El título es obligatorio."),
        ("contenido", "", "El contenido es obligatorio."),
        ("tipo", "invalido", "Not a valid choice."),
        ("estado", "invalido", "Not a valid choice."),
        ("prioridad", "11", "Number must be between 1 and 10."),
    ],
)
def test_cp_uni_01_04_formulario_rechaza_datos_invalidos(app, campo, valor, mensaje):
    datos = dict(DATOS_VALIDOS)
    datos[campo] = valor
    with _ctx(app, ruta="/admin/divulgacion/nuevo", metodo="POST", data=datos):
        form = PublicacionForm()
        form.id_actividad.choices = [(7, "Actividad #7")]
        assert form.validate() is False
        assert any(mensaje in error for error in form.errors.get(campo, []))


def test_cp_uni_01_05_cargar_formulario_con_actividades(app, monkeypatch):
    actividad = SimpleNamespace(
        id_actividad=7,
        tipo_actividad="Monitoreo",
        fecha_actividad=date(2026, 3, 10),
    )
    query = MagicMock()
    query.order_by.return_value.all.return_value = [actividad]
    monkeypatch.setattr(Actividad, "query", query)

    form = _formulario()
    with app.app_context():
        div_ctrl._cargar_formulario_divulgacion(form)

    query.order_by.assert_called_once()
    assert form.id_actividad.choices == [
        (7, "Actividad #7 - Monitoreo (2026-03-10)")
    ]


def test_cp_uni_01_06_cargar_formulario_sin_actividades(app, monkeypatch):
    query = MagicMock()
    query.order_by.return_value.all.return_value = []
    monkeypatch.setattr(Actividad, "query", query)

    form = _formulario()
    with app.app_context():
        div_ctrl._cargar_formulario_divulgacion(form)

    assert form.id_actividad.choices == [(0, "No hay actividades registradas en la BD")]


@pytest.mark.parametrize(
    "estado, permisos, superusuario, estado_esperado",
    [
        ("publicado", ["aprobar_divulgaciones"], False, "publicado"),
        ("archivado", ["aprobar_divulgaciones"], False, "archivado"),
        ("publicado", [], True, "publicado"),
    ],
)
def test_cp_uni_01_07_cascada_con_aprobador(
    app, monkeypatch, estado, permisos, superusuario, estado_esperado
):
    actividad = SimpleNamespace(id_actividad=7, fecha_actividad=date(2026, 3, 10))
    query = MagicMock()
    query.get_or_404.return_value = actividad
    monkeypatch.setattr(Actividad, "query", query)
    monkeypatch.setattr(div_ctrl, "is_superuser", lambda: superusuario)

    sesion = SesionFalsa()
    form = _formulario(estado=estado, prioridad=6)
    monkeypatch.setattr(div_ctrl.db, "session", sesion)

    with app.app_context():
        padre, divulgacion, pub = div_ctrl._crear_cascada_divulgacion(form, 9, permisos)

    assert padre is actividad
    query.get_or_404.assert_called_once_with(7)
    assert sesion.flushes == 1
    assert divulgacion in sesion.added
    assert pub in sesion.added
    assert divulgacion.id_actividad == 7
    assert pub.id_usuario == 9
    assert pub.prioridad == 6
    assert pub.fecha_publicacion == date(2026, 3, 10)
    assert pub.estado_publicacion == estado_esperado
    assert (pub.publicado_en is not None) is (estado_esperado == "publicado")


def test_cp_uni_01_08_cascada_fuerza_borrador_sin_aprobacion(app, monkeypatch):
    actividad = SimpleNamespace(id_actividad=7, fecha_actividad=date(2026, 3, 10))
    query = MagicMock()
    query.get_or_404.return_value = actividad
    monkeypatch.setattr(Actividad, "query", query)
    monkeypatch.setattr(div_ctrl, "is_superuser", lambda: False)

    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    form = _formulario(estado="publicado")

    with app.app_context():
        _, _, pub = div_ctrl._crear_cascada_divulgacion(form, 9, [])

    assert pub.estado_publicacion == "borrador"
    assert pub.publicado_en is None


def test_cp_uni_01_09_cascada_prioridad_por_defecto(app, monkeypatch):
    actividad = SimpleNamespace(id_actividad=7, fecha_actividad=date(2026, 3, 10))
    query = MagicMock()
    query.get_or_404.return_value = actividad
    monkeypatch.setattr(Actividad, "query", query)
    monkeypatch.setattr(div_ctrl, "is_superuser", lambda: False)

    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)

    with app.app_context():
        _, _, pub = div_ctrl._crear_cascada_divulgacion(
            _formulario(prioridad=0), 9, ["aprobar_divulgaciones"]
        )

    assert pub.prioridad == 1


def test_cp_uni_01_10_registrar_visita_mensual_nuevo_mes(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    query = MagicMock()
    query.filter_by.return_value.count.return_value = 3
    monkeypatch.setattr(VisitaPortal, "query", query)
    fecha = datetime(2026, 5, 1, 8, 0)
    reloj = MagicMock()
    reloj.utcnow.return_value = fecha
    monkeypatch.setattr(div_ctrl, "datetime", reloj)

    with _ctx(app):
        total = div_ctrl._registrar_visita_mensual()
        assert session["public_visit_month"] == "2026-05"

    assert total == 3
    assert isinstance(sesion.added[0], VisitaPortal)
    assert sesion.added[0].mes == "2026-05"
    assert sesion.commits == 1
    query.filter_by.assert_called_once_with(mes="2026-05")


def test_cp_uni_01_11_registrar_visita_mensual_mismo_mes(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    query = MagicMock()
    query.filter_by.return_value.count.return_value = 8
    monkeypatch.setattr(VisitaPortal, "query", query)
    reloj = MagicMock()
    reloj.utcnow.return_value = datetime(2026, 5, 20, 8, 0)
    monkeypatch.setattr(div_ctrl, "datetime", reloj)

    with _ctx(app):
        session["public_visit_month"] = "2026-05"
        total = div_ctrl._registrar_visita_mensual()

    assert total == 8
    assert sesion.added == []
    assert sesion.commits == 0


def test_cp_uni_01_12_home_anonimo_solo_publicados(app, monkeypatch):
    publicaciones = [_publicacion(1, estado_publicacion="publicado")]
    query_pub = MagicMock()
    respuesta = MagicMock()
    respuesta.count.return_value = 5
    respuesta.order_by.return_value.limit.return_value.all.return_value = publicaciones
    query_pub.filter_by.return_value = respuesta
    monkeypatch.setattr(Publicacion, "query", query_pub)

    query_mapas = MagicMock()
    query_mapas.count.return_value = 2
    monkeypatch.setattr(MapaRiesgo, "query", query_mapas)
    monkeypatch.setattr(div_ctrl, "_registrar_visita_mensual", lambda: 11)

    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app):
            div_ctrl.home()

    contexto = render.call_args.kwargs
    assert render.call_args.args[0] == "public/home.html"
    assert contexto["visitas_mensuales"] == 11
    assert contexto["mapas_registrados"] == 2
    assert contexto["cant_publicados"] == 5
    assert contexto["cant_borradores"] == 0
    assert contexto["publicaciones"] == publicaciones
    assert len(contexto["monitoreo"]) == 3


def test_cp_uni_01_13_home_operativo_filtra_por_usuario(app, monkeypatch):
    query_pub = MagicMock()
    respuesta_borrador = MagicMock()
    respuesta_borrador.count.return_value = 1
    respuesta_publicado = MagicMock()
    respuesta_publicado.count.return_value = 4
    respuesta_lista = MagicMock()
    respuesta_lista.order_by.return_value.limit.return_value.all.return_value = []
    query_pub.filter_by.side_effect = [
        respuesta_borrador,
        respuesta_publicado,
        respuesta_lista,
    ]
    monkeypatch.setattr(Publicacion, "query", query_pub)
    monkeypatch.setattr(MapaRiesgo, "query", MagicMock(count=lambda: 0))
    monkeypatch.setattr(div_ctrl, "_registrar_visita_mensual", lambda: 1)

    usuario = _usuario(app, id_usuario=9, id_rol=3, rol="operativo")
    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, usuario=usuario):
            div_ctrl.home()

    assert query_pub.filter_by.call_args_list[0] == call(
        id_usuario=9, estado_publicacion="borrador"
    )
    assert query_pub.filter_by.call_args_list[1] == call(
        id_usuario=9, estado_publicacion="publicado"
    )
    assert render.call_args.kwargs["cant_borradores"] == 1
    assert render.call_args.kwargs["cant_publicados"] == 4


@pytest.mark.parametrize("id_rol", [1, 2, 4])
def test_cp_uni_01_14_home_otro_rol_cuenta_global(app, monkeypatch, id_rol):
    query_pub = MagicMock()
    respuesta_borrador = MagicMock()
    respuesta_borrador.count.return_value = 6
    respuesta_publicado = MagicMock()
    respuesta_publicado.count.return_value = 7
    respuesta_lista = MagicMock()
    respuesta_lista.order_by.return_value.limit.return_value.all.return_value = []
    query_pub.filter_by.side_effect = [
        respuesta_borrador,
        respuesta_publicado,
        respuesta_lista,
    ]
    monkeypatch.setattr(Publicacion, "query", query_pub)
    monkeypatch.setattr(MapaRiesgo, "query", MagicMock(count=lambda: 0))
    monkeypatch.setattr(div_ctrl, "_registrar_visita_mensual", lambda: 1)

    usuario = _usuario(app, id_usuario=9, id_rol=id_rol, rol="tecnico")
    with patch.object(div_ctrl, "render_template"):
        with _ctx(app, usuario=usuario):
            div_ctrl.home()

    assert query_pub.filter_by.call_args_list[0] == call(estado_publicacion="borrador")
    assert query_pub.filter_by.call_args_list[1] == call(estado_publicacion="publicado")


def test_cp_uni_01_15_home_rollback_en_operationalerror(app, monkeypatch):
    query_pub = MagicMock()
    respuesta_publicados = MagicMock()
    respuesta_publicados.count.return_value = 0
    query_pub.filter_by.side_effect = [
        respuesta_publicados,
        OperationalError("SELECT", {}, Exception("DB caída")),
    ]
    monkeypatch.setattr(Publicacion, "query", query_pub)
    monkeypatch.setattr(MapaRiesgo, "query", MagicMock(count=lambda: 0))
    monkeypatch.setattr(div_ctrl, "_registrar_visita_mensual", lambda: 1)
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)

    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app):
            div_ctrl.home()

    assert sesion.rollbacks == 1
    assert render.call_args.kwargs["publicaciones"] == []


@pytest.mark.parametrize("con_actividad", [True, False])
def test_cp_uni_01_16_detalle_publicacion(app, monkeypatch, con_actividad):
    actividad = SimpleNamespace(id_actividad=7) if con_actividad else None
    divulgacion = SimpleNamespace(actividad=actividad) if con_actividad else None
    pub = _publicacion(1, divulgacion=divulgacion)
    query = MagicMock()
    query.filter_by.return_value.first_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)

    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, ruta="/publicaciones/1"):
            div_ctrl.divulgacion_detalle(1)

    query.filter_by.assert_called_once_with(
        id_publicacion=1, estado_publicacion="publicado"
    )
    assert render.call_args.args[0] == "public/divulgacion_detalle.html"
    assert render.call_args.kwargs["publicacion"] is pub
    assert render.call_args.kwargs["actividad_vinculada"] is actividad


@pytest.mark.parametrize(
    "nombre_vista, plantilla",
    [
        ("acerca", "public/acerca.html"),
        ("servicios", "public/servicios.html"),
        ("contacto", "public/contacto.html"),
    ],
)
def test_cp_uni_01_17_paginas_publicas_renderizan_plantilla(app, nombre_vista, plantilla):
    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app):
            getattr(div_ctrl, nombre_vista)()

    render.assert_called_once_with(plantilla)


def test_cp_uni_01_18_admin_index_usuario_sin_aprobacion(app, monkeypatch):
    pub = _publicacion(1)
    query = MagicMock()
    respuesta_borrador = MagicMock()
    respuesta_borrador.count.return_value = 2
    respuesta_publicado = MagicMock()
    respuesta_publicado.count.return_value = 3
    query.filter_by.side_effect = [respuesta_borrador, respuesta_publicado]
    query.filter.return_value.order_by.return_value.all.return_value = [pub]
    monkeypatch.setattr(Publicacion, "query", query)

    usuario = _usuario(app, id_usuario=4, permisos=["ver_divulgaciones"])
    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/"):
            div_ctrl.divulgacion_admin_index()

    assert query.filter_by.call_args_list[0] == call(
        id_usuario=4, estado_publicacion="borrador"
    )
    query.filter.assert_called_once()
    contexto = render.call_args.kwargs
    assert contexto["publicaciones"] == [pub]
    assert contexto["cant_borradores"] == 2
    assert contexto["cant_publicados"] == 3
    assert contexto["permisos_activos"] == ["ver_divulgaciones"]


def test_cp_uni_01_19_admin_index_aprobador_global(app, monkeypatch):
    pub = _publicacion(1)
    query = MagicMock()
    respuesta_borrador = MagicMock()
    respuesta_borrador.count.return_value = 5
    respuesta_publicado = MagicMock()
    respuesta_publicado.count.return_value = 9
    query.filter_by.side_effect = [respuesta_borrador, respuesta_publicado]
    query.order_by.return_value.all.return_value = [pub]
    monkeypatch.setattr(Publicacion, "query", query)

    usuario = _usuario(
        app, id_usuario=4, permisos=["ver_divulgaciones", "aprobar_divulgaciones"]
    )
    with patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/"):
            div_ctrl.divulgacion_admin_index()

    query.filter.assert_not_called()
    assert render.call_args.kwargs["cant_borradores"] == 5
    assert render.call_args.kwargs["cant_publicados"] == 9


@pytest.mark.parametrize(
    "query_string, esperados",
    [
        ({}, [1, 2, 3]),
        ({"ids": "1,3,xyz"}, [1, 3]),
        ({"tipo": "alerta"}, [3]),
        ({"prioridad": "9"}, [3]),
        ({"estado": "publicado"}, [2]),
        ({"desde": "2026-02-01"}, [2, 3]),
        ({"hasta": "2026-01-31"}, [1]),
        ({"desde": "2026-01-01", "hasta": "2026-01-31"}, [1]),
        ({"desde": "fecha-invalida"}, [1, 2, 3]),
    ],
)
@patch.object(div_ctrl, "Table")
@patch.object(div_ctrl, "SimpleDocTemplate")
def test_cp_uni_01_20_reporte_filtros_parametrizados(
    doc_mock, tabla_mock, app, monkeypatch, query_string, esperados
):
    pubs = [
        _publicacion(1, tipo="boletin", prioridad=2, estado_publicacion="borrador",
                     creado_en=datetime(2026, 1, 10)),
        _publicacion(2, tipo="informe", prioridad=5, estado_publicacion="publicado",
                     creado_en=datetime(2026, 2, 10)),
        _publicacion(3, tipo="alerta", prioridad=9, estado_publicacion="borrador",
                     creado_en=datetime(2026, 3, 10)),
    ]
    monkeypatch.setattr(Publicacion, "query", _consulta(items=pubs))
    usuario = _usuario(app, permisos=["reportes_divulgaciones"])

    with _ctx(
        app,
        usuario=usuario,
        ruta="/admin/divulgacion/reporte",
        query_string=query_string,
    ):
        respuesta = div_ctrl.divulgacion_reporte()

    filas = tabla_mock.call_args.args[0]
    ids = [fila[0].text for fila in filas[1:]]
    assert ids == [f"#{id_publicacion}" for id_publicacion in esperados]
    doc_mock.return_value.build.assert_called_once()
    assert respuesta.mimetype == "application/pdf"
    assert respuesta.headers["Content-Disposition"] == "inline; filename=reporte_divulgaciones.pdf"


def test_cp_uni_01_21_reporte_pdf_real(app, monkeypatch):
    pub = _publicacion(
        1,
        titulo_publicacion="Boletín real",
        autor=SimpleNamespace(nombre_usuario="Maria"),
        creado_en=datetime(2026, 4, 2),
    )
    monkeypatch.setattr(Publicacion, "query", _consulta(items=[pub]))
    usuario = _usuario(app, permisos=["reportes_divulgaciones"])

    with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/reporte"):
        respuesta = div_ctrl.divulgacion_reporte()

    assert respuesta.status_code == 200
    assert respuesta.mimetype == "application/pdf"
    assert respuesta.get_data().startswith(b"%PDF")


def test_cp_uni_01_22_nuevo_post_valido(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    actividad = _publicacion(1, titulo_publicacion="Actividad")
    divulgacion = SimpleNamespace(id_divulgacion=5)
    pub = _publicacion(10, titulo_publicacion="Boletín creado", estado_publicacion="borrador")
    form = _formulario()

    usuario = _usuario(app, id_usuario=9, permisos=["registrar_divulgaciones"])
    with patch.object(div_ctrl, "PublicacionForm", return_value=form), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ) as cargar, patch.object(
        div_ctrl,
        "_crear_cascada_divulgacion",
        return_value=(actividad, divulgacion, pub),
    ) as crear, patch.object(
        ServicioNotificacion, "notificar_por_permiso"
    ) as notificar, patch.object(
        ServicioNotificacion, "crear_aviso"
    ) as aviso, patch.object(
        div_ctrl, "registrar_accion"
    ) as auditar:
        with _ctx(
            app,
            usuario=usuario,
            ruta="/admin/divulgacion/nuevo",
            metodo="POST",
            data=DATOS_VALIDOS,
        ):
            respuesta = div_ctrl.divulgacion_admin_nuevo()
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert "/admin/divulgacion/" in respuesta.headers["Location"]
    cargar.assert_called_once_with(form)
    crear.assert_called_once_with(form, 9, ["registrar_divulgaciones"])
    assert sesion.commits == 1
    notificar.assert_called_once()
    aviso.assert_called_once_with(
        id_usuario=9,
        mensaje="Se registró la divulgación 'Boletín creado'.",
        categoria="Divulgación",
    )
    assert auditar.call_args.args == (
        "Divulgación", 10, "Crear", "usuario_9"
    )
    assert mensajes == ["Publicación guardada de forma exitosa."]


def test_cp_uni_01_23_nuevo_post_invalido(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    form = _formulario()
    form.validate_on_submit.return_value = False
    usuario = _usuario(app, permisos=["registrar_divulgaciones"])

    with patch.object(div_ctrl, "PublicacionForm", return_value=form), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ), patch.object(div_ctrl, "_crear_cascada_divulgacion") as crear, patch.object(
        div_ctrl, "render_template"
    ) as render:
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/nuevo", metodo="POST"):
            respuesta = div_ctrl.divulgacion_admin_nuevo()

    crear.assert_not_called()
    assert sesion.commits == 0
    assert render.call_args.args[0] == "divulgacion/admin_form.html"
    assert render.call_args.kwargs["es_edicion"] is False
    assert respuesta is not None


def test_cp_uni_01_24_nuevo_post_error_hace_rollback(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    usuario = _usuario(app, permisos=["registrar_divulgaciones"])

    with patch.object(div_ctrl, "PublicacionForm", return_value=_formulario()), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ), patch.object(
        div_ctrl, "_crear_cascada_divulgacion", side_effect=Exception("FalloBD")
    ), patch.object(
        div_ctrl, "render_template"
    ):
        with _ctx(
            app,
            usuario=usuario,
            ruta="/admin/divulgacion/nuevo",
            metodo="POST",
            data=DATOS_VALIDOS,
        ):
            div_ctrl.divulgacion_admin_nuevo()
            mensajes = get_flashed_messages()

    assert sesion.rollbacks == 1
    assert mensajes == ["Error al registrar la divulgación: FalloBD"]


def test_cp_uni_01_25_editar_get_precarga(app, monkeypatch):
    divulgacion = SimpleNamespace(
        id_actividad=7,
        nombre_divulgacion="Divulgación previa",
        descripcion_divulgacion="Descripción previa",
        permiso_divulgacion="Interno",
    )
    pub = _publicacion(10, divulgacion=divulgacion)
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)
    form = _formulario()
    form.validate_on_submit.return_value = False
    usuario = _usuario(app, id_usuario=9, permisos=["editar_divulgaciones"])

    with patch.object(div_ctrl, "PublicacionForm", return_value=form), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ), patch.object(div_ctrl, "render_template") as render:
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/10/editar"):
            div_ctrl.divulgacion_admin_editar(10)

    assert form.id_actividad.data == 7
    assert form.nombre_divulgacion.data == "Divulgación previa"
    assert form.descripcion_divulgacion.data == "Descripción previa"
    assert form.permiso_divulgacion.data == "Interno"
    assert render.call_args.kwargs["es_edicion"] is True


@pytest.mark.parametrize(
    "permisos, estado_formulario, estado_esperado",
    [
        (["editar_divulgaciones"], "publicado", "borrador"),
        (["editar_divulgaciones", "aprobar_divulgaciones"], "archivado", "archivado"),
    ],
)
def test_cp_uni_01_26_editar_post_actualiza_y_audita(
    app, monkeypatch, permisos, estado_formulario, estado_esperado
):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    divulgacion = SimpleNamespace(
        id_actividad=7,
        nombre_divulgacion="Anterior",
        descripcion_divulgacion="Anterior",
        permiso_divulgacion="Público",
    )
    pub = _publicacion(10, divulgacion=divulgacion)
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)
    form = _formulario(
        id_actividad=8,
        nombre_divulgacion="Actualizado",
        descripcion_divulgacion="Nueva descripción",
        permiso_divulgacion="Interno",
        titulo="Título actualizado",
        prioridad=7,
        estado=estado_formulario,
    )

    def _validar_con_datos_enviados():
        form.id_actividad.data = 8
        form.nombre_divulgacion.data = "Actualizado"
        form.descripcion_divulgacion.data = "Nueva descripción"
        form.permiso_divulgacion.data = "Interno"
        return True

    form.validate_on_submit.side_effect = _validar_con_datos_enviados
    usuario = _usuario(app, id_usuario=9, rol="tecnico", permisos=permisos)

    with patch.object(div_ctrl, "PublicacionForm", return_value=form), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ), patch.object(
        ServicioNotificacion, "notificar_por_permiso"
    ) as notificar, patch.object(
        ServicioNotificacion, "crear_aviso"
    ) as aviso, patch.object(
        div_ctrl, "registrar_accion"
    ) as auditar:
        with _ctx(
            app,
            usuario=usuario,
            ruta="/admin/divulgacion/10/editar",
            metodo="POST",
            data=DATOS_VALIDOS,
        ):
            respuesta = div_ctrl.divulgacion_admin_editar(10)
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert divulgacion.id_actividad == 8
    assert divulgacion.nombre_divulgacion == "Actualizado"
    assert pub.titulo_publicacion == "Título actualizado"
    assert pub.prioridad == 7
    assert pub.estado_publicacion == estado_esperado
    assert isinstance(pub.actualizado_en, datetime)
    assert sesion.commits == 1
    notificar.assert_called_once()
    aviso.assert_called_once()
    assert auditar.call_args.args == ("Divulgación", 10, "Modificar", "usuario_9")
    assert auditar.call_args.kwargs["estado_nuevo"] == estado_esperado
    assert mensajes == ["Publicación actualizada correctamente."]


def test_cp_uni_01_27_editar_publicado_bloquea_no_aprobador(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(10, estado_publicacion="publicado", divulgacion=None)
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)
    usuario = _usuario(app, permisos=["editar_divulgaciones"])

    with patch.object(div_ctrl, "PublicacionForm", return_value=_formulario()), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ):
        with _ctx(
            app,
            usuario=usuario,
            ruta="/admin/divulgacion/10/editar",
            metodo="POST",
            data=DATOS_VALIDOS,
        ):
            respuesta = div_ctrl.divulgacion_admin_editar(10)
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert sesion.commits == 0
    assert mensajes == ["No puedes modificar una publicación activa en la web."]


def test_cp_uni_01_28_editar_sin_permiso_redirige(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(10, divulgacion=None)
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)

    usuario = _usuario(app, id_usuario=2, rol="tecnico", permisos=[])
    with patch.object(
        div_ctrl, "verificar_permiso_dinamico", return_value=True
    ), patch.object(div_ctrl, "has_permission", return_value=False), patch.object(
        div_ctrl, "PublicacionForm", return_value=_formulario()
    ), patch.object(
        div_ctrl, "_cargar_formulario_divulgacion"
    ):
        with _ctx(app, usuario=usuario, ruta="/admin/divulgacion/10/editar"):
            respuesta = div_ctrl.divulgacion_admin_editar(10)
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert sesion.commits == 0
    assert mensajes == [
        "Acceso denegado: No posee los privilegios para modificar esta publicación."
    ]


def test_cp_uni_01_29_eliminar_post_valido(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(99, titulo_publicacion="Boletín temporal")
    query = MagicMock()
    query.get_or_404.return_value = pub
    query.filter_by.return_value.first.return_value = None
    monkeypatch.setattr(Publicacion, "query", query)
    usuario = _usuario(app, id_usuario=9, permisos=["eliminar_divulgaciones"])

    with patch.object(
        ServicioNotificacion, "notificar_por_permiso"
    ) as notificar, patch.object(
        ServicioNotificacion, "crear_aviso"
    ) as aviso, patch.object(
        div_ctrl, "registrar_accion"
    ) as auditar:
        with _ctx(
            app,
            usuario=usuario,
            ruta="/admin/divulgacion/99/eliminar",
            metodo="POST",
        ):
            respuesta = div_ctrl.divulgacion_admin_eliminar(99)
            mensajes = get_flashed_messages()
            consulta_post = Publicacion.query.filter_by(id_publicacion=99).first()

    assert respuesta.status_code == 302
    assert pub in sesion.deleted
    assert sesion.commits == 1
    assert consulta_post is None
    notificar.assert_called_once()
    aviso.assert_called_once()
    assert auditar.call_args.args == ("Divulgación", 99, "Eliminar", "usuario_9")
    assert "estado_nuevo" not in auditar.call_args.kwargs
    assert mensajes == ["Publicación removida con éxito de la base de datos."]


def test_cp_uni_01_30_eliminar_publicado_bloquea_no_aprobador(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(99, estado_publicacion="publicado")
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)
    usuario = _usuario(app, permisos=["eliminar_divulgaciones"])

    with _ctx(
        app, usuario=usuario, ruta="/admin/divulgacion/99/eliminar", metodo="POST"
    ):
        respuesta = div_ctrl.divulgacion_admin_eliminar(99)
        mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert sesion.deleted == []
    assert sesion.commits == 0
    assert mensajes == ["No se permite la eliminación de un contenido activo en el portal."]


def test_cp_uni_01_31_eliminar_sin_permiso_redirige(app, monkeypatch):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(99)
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)

    usuario = _usuario(app, id_usuario=2, rol="tecnico", permisos=[])
    with patch.object(
        div_ctrl, "verificar_permiso_dinamico", return_value=True
    ), patch.object(div_ctrl, "has_permission", return_value=False):
        with _ctx(
            app, usuario=usuario, ruta="/admin/divulgacion/99/eliminar", metodo="POST"
        ):
            respuesta = div_ctrl.divulgacion_admin_eliminar(99)
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert sesion.deleted == []
    assert mensajes == [
        "Acceso denegado: No posee la autoría para eliminar este expediente."
    ]


@pytest.mark.parametrize(
    "nombre_vista, estado_final, publicado_en_esperado, permiso",
    [
        ("divulgacion_admin_aprobar", "publicado", True, "aprobar_divulgaciones"),
        ("divulgacion_admin_despublicar", "borrador", False, "aprobar_divulgaciones"),
    ],
)
def test_cp_uni_01_32_cambio_estado_publicacion(
    app, monkeypatch, nombre_vista, estado_final, publicado_en_esperado, permiso
):
    sesion = SesionFalsa()
    monkeypatch.setattr(div_ctrl.db, "session", sesion)
    pub = _publicacion(
        10,
        titulo_publicacion="Boletín",
        estado_publicacion="borrador" if estado_final == "publicado" else "publicado",
        publicado_en=None if estado_final == "publicado" else datetime(2026, 1, 1),
    )
    query = MagicMock()
    query.get_or_404.return_value = pub
    monkeypatch.setattr(Publicacion, "query", query)
    usuario = _usuario(app, id_usuario=9, permisos=[permiso])

    with patch.object(
        ServicioNotificacion, "notificar_por_permiso"
    ) as notificar, patch.object(
        ServicioNotificacion, "crear_aviso"
    ) as aviso, patch.object(
        div_ctrl, "registrar_accion"
    ) as auditar:
        with _ctx(
            app,
            usuario=usuario,
            ruta=f"/admin/divulgacion/10/{nombre_vista.split('_')[-1]}",
            metodo="POST",
        ):
            respuesta = getattr(div_ctrl, nombre_vista)(10)
            mensajes = get_flashed_messages()

    assert respuesta.status_code == 302
    assert pub.estado_publicacion == estado_final
    assert (pub.publicado_en is not None) is publicado_en_esperado
    assert sesion.commits == 1
    notificar.assert_called_once()
    aviso.assert_called_once()
    assert auditar.call_args.kwargs["estado_nuevo"] == estado_final
    assert len(mensajes) == 1


@patch.object(serv_notif.db, "session")
@patch.object(serv_notif, "Notificacion")
def test_cp_uni_01_33_servicio_crear_aviso(notificacion_mock, sesion_mock, app):
    with _ctx(app):
        resultado = ServicioNotificacion.crear_aviso(9, "Mensaje", "Divulgación")

    assert resultado is True
    notificacion_mock.assert_called_once_with(
        id_usuario=9, mensaje="Mensaje", categoria="Divulgación", leido=False
    )
    sesion_mock.add.assert_called_once_with(notificacion_mock.return_value)
    sesion_mock.commit.assert_called_once()


@patch.object(serv_notif.db, "session")
@patch.object(serv_notif, "Notificacion")
def test_cp_uni_01_34_servicio_crear_aviso_error(notificacion_mock, sesion_mock, app):
    sesion_mock.add.side_effect = Exception("Fallo")
    with _ctx(app):
        resultado = ServicioNotificacion.crear_aviso(9, "Mensaje")

    assert resultado is False
    sesion_mock.rollback.assert_called_once()
    sesion_mock.commit.assert_not_called()


@patch.object(serv_notif.db, "session")
@patch.object(serv_notif, "Notificacion")
def test_cp_uni_01_35_servicio_notificar_por_permiso(notificacion_mock, sesion_mock, app):
    emisor = SimpleNamespace(
        id_usuario=1,
        rol="tecnico",
        has_permission=lambda permiso: False,
    )
    autorizado = SimpleNamespace(
        id_usuario=2,
        rol="tecnico",
        has_permission=lambda permiso: permiso == "crear_divulgaciones",
    )
    administrador = SimpleNamespace(
        id_usuario=3,
        rol="administrador",
        has_permission=lambda permiso: False,
    )
    query = MagicMock()
    query.filter_by.return_value.all.return_value = [emisor, autorizado, administrador]
    patcher = patch.object(serv_notif.Usuario, "query", query)
    patcher.start()

    with _ctx(app):
        resultado = ServicioNotificacion.notificar_por_permiso(
            "crear_divulgaciones", "Nueva divulgación", "Divulgación", emisor_id=1
        )
    patcher.stop()

    assert resultado is True
    assert sesion_mock.add.call_count == 2
    assert notificacion_mock.call_args_list[0].kwargs["id_usuario"] == 2
    assert notificacion_mock.call_args_list[1].kwargs["id_usuario"] == 3
    assert notificacion_mock.call_args_list[0].kwargs["categoria"] == "Divulgación"
    sesion_mock.commit.assert_called_once()


@patch.object(serv_aud.db, "session")
@patch.object(serv_aud, "BitacoraTransaccion")
def test_cp_uni_01_36_registrar_accion_bitacora(bitacora_mock, sesion_mock):
    registrar_accion(
        "Divulgación", 10, "Modificar", "usuario_9", detalle="Cambio", estado_nuevo="publicado"
    )

    bitacora_mock.assert_called_once_with(
        modulo="Divulgación",
        registro_id=10,
        accion="Modificar",
        estado_nuevo="publicado",
        usuario="usuario_9",
        detalle="Cambio",
    )
    sesion_mock.add.assert_called_once()
    sesion_mock.commit.assert_called_once()


@patch.object(serv_aud.db, "session")
@patch.object(serv_aud, "BitacoraTransaccion")
def test_cp_uni_01_37_registrar_accion_error(bitacora_mock, sesion_mock):
    sesion_mock.add.side_effect = Exception("Fallo")
    registrar_accion("Divulgación", 0, "Crear", "")

    sesion_mock.rollback.assert_called_once()
    sesion_mock.commit.assert_not_called()
    assert bitacora_mock.call_args.kwargs["usuario"] == "Sistema"
    assert bitacora_mock.call_args.kwargs["registro_id"] == 0


@pytest.mark.parametrize(
    "id_rol, esperado",
    [("3", 3), (3, 3), ("x", None), (None, None)],
)
def test_cp_uni_01_38_current_role_id(app, id_rol, esperado):
    usuario = _usuario(app, id_rol=id_rol)
    with _ctx(app, usuario=usuario):
        assert auth.current_role_id() == esperado


@pytest.mark.parametrize(
    "permisos, consulta, esperado",
    [
        (["crear_divulgaciones"], "editar_divulgaciones", True),
        (["eliminar_divulgaciones"], "eliminar_divulgaciones", True),
        (["ver_divulgaciones"], "aprobar_divulgaciones", False),
    ],
)
def test_cp_uni_01_39_has_permission_fallback(app, permisos, consulta, esperado):
    usuario = _usuario(app, permisos=permisos)
    with _ctx(app, usuario=usuario):
        assert auth.has_permission(consulta) is esperado


def test_cp_uni_01_40_superuser_bypasses_permission(app):
    usuario = _usuario(app, rol="administrador", permisos=[])
    with _ctx(app, usuario=usuario):
        assert auth.is_superuser() is True
        assert auth.has_permission("aprobar_divulgaciones") is True
        assert auth.verificar_permiso_dinamico("aprobar_divulgaciones") is True


def test_cp_uni_01_41_verificar_permiso_dinamico_rechaza(app):
    usuario = _usuario(app, permisos=[])
    with _ctx(app, usuario=usuario):
        with pytest.raises(Forbidden):
            auth.verificar_permiso_dinamico("reportes_divulgaciones")
        assert any(
            "No tiene privilegios institucionales" in mensaje
            for mensaje in get_flashed_messages()
        )


def test_cp_uni_01_42_decoradores_autorizacion(app):
    @auth.role_required("operativo")
    def vista_rol():
        return "rol-ok"

    @auth.permission_required("aprobar_divulgaciones")
    def vista_permiso():
        return "permiso-ok"

    usuario = _usuario(
        app, rol="operativo", permisos=["aprobar_divulgaciones"]
    )
    with _ctx(app, usuario=usuario):
        assert vista_rol() == "rol-ok"
        assert vista_permiso() == "permiso-ok"

    sin_permisos = _usuario(app, id_usuario=2, rol="tecnico", permisos=[])
    with _ctx(app, usuario=sin_permisos):
        assert vista_permiso().status_code == 302
        assert vista_rol().status_code == 302


def test_cp_uni_01_43_rutas_divulgacion_registradas(app):
    rutas = {regla.rule for regla in app.url_map.iter_rules()}
    assert "/admin/divulgacion/" in rutas
    assert "/admin/divulgacion/nuevo" in rutas
    assert "/admin/divulgacion/reporte" in rutas
    assert "/admin/divulgacion/<int:pub_id>/editar" in rutas
    assert "/admin/divulgacion/<int:pub_id>/eliminar" in rutas
    assert "/admin/divulgacion/<int:pub_id>/aprobar" in rutas
    assert "/admin/divulgacion/<int:pub_id>/despublicar" in rutas
    assert "/publicaciones/<int:pub_id>" in rutas
