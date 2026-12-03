from datetime import date
from unittest.mock import MagicMock

from flask import Flask
from flask_login import LoginManager, login_user

from app.blueprints.monitoreo.controllers import actividades as act_ctrl


def _crear_app_actividades() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-actividades"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False

    if hasattr(act_ctrl, "db"):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
        act_ctrl.db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = user_id
        user.id_usuario = int(user_id)
        user.nombre_usuario = "operador_oncc"
        user.correo = "operador@oncc.gob.ve"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(act_ctrl.monitoreo_bp)
    return app


def test_cp_uni_06_01_registrar_actividad_operativa_en_agenda(monkeypatch):
    """CP-UNI-06-01: Inserta actividad operativa con técnico, comunidad y estatus."""
    app = _crear_app_actividades()

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.nombre_usuario = "operador_oncc"
    usuario_mock.correo = "operador@oncc.gob.ve"
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    tecnico_mock = MagicMock()
    tecnico_mock.id_tecnico = 5
    tecnico_mock.id_usuario = 12
    tecnico_mock.nombres = "Ana"
    tecnico_mock.apellidos = "Pérez"

    query_tecnico = MagicMock()
    query_tecnico.order_by.return_value.all.return_value = [tecnico_mock]
    query_tecnico.get.return_value = tecnico_mock

    comunidad_mock = MagicMock()
    comunidad_mock.id_comunidad = 3
    comunidad_mock.nombre_comunidad = "Barrio Unión"
    query_comunidad = MagicMock()
    query_comunidad.order_by.return_value.all.return_value = [comunidad_mock]

    nivel_mock = MagicMock()
    nivel_mock.id_nivel = 2
    nivel_mock.nombre_nivel = "Parroquial"
    query_nivel = MagicMock()
    query_nivel.order_by.return_value.all.return_value = [nivel_mock]

    class _FakeForm:
        def __init__(self, *args, **kwargs):
            self.tecnico_responsable = MagicMock(data=5, choices=[])

    agregados = []

    def _add_fake(obj):
        if isinstance(obj, act_ctrl.Actividad) and getattr(obj, "id_actividad", None) is None:
            obj.id_actividad = 101
        agregados.append(obj)

    session_mock = MagicMock()
    session_mock.add.side_effect = _add_fake

    datos_form = {
        "fecha": "2026-11-26",
        "actividad": "Inspección Hidrológica Preventiva",
        "area": "MONITOREO",
        "tecnico_responsable": "5",
        "id_comunidad": "3",
        "id_nivel": "2",
        "estado_actividad": "Planificada",
        "poblacion": "150",
        "descripcion": "Levantamiento de cota y caudal en quebrada.",
        "acuerdos": "Coordinar brigada comunitaria.",
    }

    with app.app_context():
        monkeypatch.setattr(act_ctrl.Tecnico, "query", query_tecnico, raising=False)
        monkeypatch.setattr(act_ctrl.Comunidad, "query", query_comunidad, raising=False)
        monkeypatch.setattr(act_ctrl.Nivel, "query", query_nivel, raising=False)
        monkeypatch.setattr(act_ctrl, "ActividadForm", _FakeForm, raising=False)
        monkeypatch.setattr(act_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl, "_guardar_archivo", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl.db, "session", session_mock)

        with app.test_request_context(
            "/actividades/nueva",
            method="POST",
            data=datos_form,
        ):
            login_user(usuario_mock)
            resp = act_ctrl.nueva()
            status_code = resp.status_code if hasattr(resp, "status_code") else 302

            assert status_code in (200, 302)

            actividades_creadas = [o for o in agregados if isinstance(o, act_ctrl.Actividad)]
            vinculos_tecnico = [o for o in agregados if isinstance(o, act_ctrl.ActividadTecnico)]
            bitacoras = [o for o in agregados if isinstance(o, act_ctrl.BitacoraTransaccion)]

            assert len(actividades_creadas) == 1
            act = actividades_creadas[0]
            assert act.fecha_actividad == date(2026, 11, 26)
            assert act.tipo_actividad == "MONITOREO"
            assert act.id_comunidad == 3
            assert act.id_nivel == 2

            assert len(vinculos_tecnico) == 1
            assert vinculos_tecnico[0].id_tecnico == 5
            assert vinculos_tecnico[0].id_actividad == 101

            assert len(bitacoras) == 1
            assert bitacoras[0].registro_id == 101
            assert bitacoras[0].estado_nuevo == "Planificada"

            session_mock.commit.assert_called_once()


def test_cp_uni_06_03_actualizar_estatus_actividad_pendiente_a_completada(monkeypatch):
    """CP-UNI-06-03: Actualiza estatus de actividad de 'Pendiente' a 'Completada' y persiste."""
    app = _crear_app_actividades()

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.nombre_usuario = "operador_oncc"
    usuario_mock.correo = "operador@oncc.gob.ve"
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    actividad_existente = MagicMock()
    actividad_existente.id_actividad = 101
    actividad_existente.fecha_actividad = date(2026, 11, 26)
    actividad_existente.tipo_actividad = "MONITOREO"
    actividad_existente.id_comunidad = 3
    actividad_existente.id_nivel = 2
    actividad_existente.poblacion = 150
    actividad_existente.descripcion = "Levantamiento de cota y caudal en quebrada."
    actividad_existente.acuerdos = "Coordinar brigada comunitaria."
    actividad_existente.fotos_archivos = None
    actividad_existente.monitoreo = MagicMock(nombre_monitoreo="Inspección Hidrológica Preventiva")

    query_act = MagicMock()
    query_act.get_or_404.return_value = actividad_existente

    class _FakeForm:
        def __init__(self, *args, **kwargs):
            self.tecnico_responsable = MagicMock(data=0, choices=[])

    historial_bitacora = [
        MagicMock(id=1, modulo="actividades", registro_id=101, estado_nuevo="Pendiente")
    ]

    def _add_fake(obj):
        if isinstance(obj, act_ctrl.BitacoraTransaccion):
            obj.id = len(historial_bitacora) + 1
            historial_bitacora.append(obj)

    class _FakeNoAutoflush:
        def __enter__(self):
            return None

        def __exit__(self, exc_type, exc_val, exc_tb):
            return False

    session_mock = MagicMock()
    session_mock.no_autoflush = _FakeNoAutoflush()
    session_mock.add.side_effect = _add_fake

    def _filter_by_bitacora(**kwargs):
        filtrados = [
            b for b in historial_bitacora
            if b.modulo == kwargs.get("modulo") and b.registro_id == kwargs.get("registro_id")
        ]
        ordenado = MagicMock()
        ordenado.order_by.return_value.first.return_value = filtrados[-1] if filtrados else None
        return ordenado

    query_bitacora = MagicMock()
    query_bitacora.filter_by.side_effect = _filter_by_bitacora

    datos_edicion = {
        "fecha": "2026-11-26",
        "actividad": "Inspección Hidrológica Preventiva",
        "area": "MONITOREO",
        "id_comunidad": "3",
        "id_nivel": "2",
        "estado_actividad": "Completada",
        "poblacion": "150",
        "descripcion": "Levantamiento de cota y caudal en quebrada.",
        "acuerdos": "Coordinar brigada comunitaria.",
    }

    with app.app_context():
        monkeypatch.setattr(act_ctrl.Actividad, "query", query_act, raising=False)
        monkeypatch.setattr(
            act_ctrl.Comunidad,
            "query",
            MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
            raising=False,
        )
        monkeypatch.setattr(
            act_ctrl.Nivel,
            "query",
            MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
            raising=False,
        )
        monkeypatch.setattr(
            act_ctrl.Tecnico,
            "query",
            MagicMock(
                order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))),
                get=MagicMock(return_value=None),
            ),
            raising=False,
        )
        monkeypatch.setattr(
            act_ctrl.ActividadTecnico,
            "query",
            MagicMock(filter_by=MagicMock(return_value=MagicMock(delete=MagicMock()))),
            raising=False,
        )
        monkeypatch.setattr(act_ctrl.BitacoraTransaccion, "query", query_bitacora, raising=False)
        monkeypatch.setattr(act_ctrl, "ActividadForm", _FakeForm, raising=False)
        monkeypatch.setattr(act_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl, "_guardar_archivo", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(act_ctrl.db, "session", session_mock)

        with app.test_request_context(
            "/actividades/101/editar",
            method="POST",
            data=datos_edicion,
        ):
            login_user(usuario_mock)
            resp = act_ctrl.editar(101)
            status_code = resp.status_code if hasattr(resp, "status_code") else 302

            assert status_code in (200, 302)
            session_mock.commit.assert_called_once()

            ultima = act_ctrl.BitacoraTransaccion.query.filter_by(
                modulo="actividades", registro_id=101
            ).order_by(act_ctrl.BitacoraTransaccion.id.desc()).first()

            assert ultima is not None
            assert ultima.estado_nuevo == "Completada"
            assert ultima.accion == "edicion"