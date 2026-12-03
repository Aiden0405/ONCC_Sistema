from datetime import date
from unittest.mock import MagicMock

from flask import Flask
from flask_login import LoginManager, login_user

from app.blueprints.comunitario.controllers import formaciones as form_ctrl


def _crear_app_formaciones() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-formaciones"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False

    if hasattr(form_ctrl, "db"):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
        form_ctrl.db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = user_id
        user.id_usuario = int(user_id)
        user.nombre_usuario = "coordinador_oncc"
        user.correo = "coordinador@oncc.gob.ve"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(form_ctrl.comunitario_bp)
    return app


def test_cp_uni_02_01_registrar_formacion_vinculada_a_actividad(monkeypatch):
    """CP-UNI-02-01: Instancia secuencialmente Actividad y Formacion vinculadas por id_actividad."""
    app = _crear_app_formaciones()

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.nombre_usuario = "coordinador_oncc"
    usuario_mock.correo = "coordinador@oncc.gob.ve"
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    tecnico_mock = MagicMock()
    tecnico_mock.id_tecnico = 7
    tecnico_mock.nombres = "Carlos"
    tecnico_mock.apellidos = "Mendoza"

    query_tecnico = MagicMock()
    query_tecnico.get.return_value = tecnico_mock
    query_tecnico.filter.return_value.order_by.return_value.all.return_value = [tecnico_mock]

    class _FakeFormacion:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class _FakeRegistroForm:
        def __init__(self, *args, **kwargs):
            self.fecha_actividad = MagicMock(data=date(2026, 11, 26), choices=[])
            self.tipo_actividad = MagicMock(data="FORMACION", choices=[])
            self.id_comunidad = MagicMock(data=4, choices=[])
            self.id_nivel = MagicMock(data=2, choices=[])
            self.id_institucion = MagicMock(data=9, choices=[])
            self.tipo_destino = MagicMock(data="INSTITUCION", choices=[])
            self.tecnico = MagicMock(data=7, choices=[])
            self.nombre = MagicMock(data="Taller de Sistemas de Alerta Temprana", choices=[])

        def validate_on_submit(self):
            return True

    orden_insercion = []

    def _add_fake(obj):
        if isinstance(obj, form_ctrl.Actividad):
            orden_insercion.append(("actividad", obj))
        elif hasattr(obj, "nombre_formacion") or getattr(obj, "__class__", None).__name__ in ("_FakeFormacion", "Formacion"):
            orden_insercion.append(("formacion", obj))

    def _flush_fake():
        for tipo_obj, obj in orden_insercion:
            if tipo_obj == "actividad" and getattr(obj, "id_actividad", None) is None:
                obj.id_actividad = 305

    session_mock = MagicMock()
    session_mock.add.side_effect = _add_fake
    session_mock.flush.side_effect = _flush_fake

    with app.app_context():
        monkeypatch.setattr(form_ctrl.Tecnico, "query", query_tecnico, raising=False)
        monkeypatch.setattr(
            form_ctrl.Comunidad,
            "query",
            MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
            raising=False,
        )
        monkeypatch.setattr(
            form_ctrl.Nivel,
            "query",
            MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
            raising=False,
        )
        monkeypatch.setattr(
            form_ctrl.Institucion,
            "query",
            MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
            raising=False,
        )
        monkeypatch.setattr(
            form_ctrl.Formacion,
            "obtener_historial_completo",
            classmethod(lambda cls: []),
            raising=False,
        )
        monkeypatch.setattr(form_ctrl, "Formacion", _FakeFormacion, raising=False)
        monkeypatch.setattr(form_ctrl, "RegistroComunitarioForm", _FakeRegistroForm, raising=False)
        monkeypatch.setattr(form_ctrl, "has_permission", lambda *a, **kw: True, raising=False)
        monkeypatch.setattr(form_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.db, "session", session_mock)

        with app.test_request_context("/formaciones/nuevo", method="POST"):
            login_user(usuario_mock)
            resp = form_ctrl.formacion_nuevo()
            status_code = resp.status_code if hasattr(resp, "status_code") else 302

            assert status_code in (200, 302)
            assert [tipo for tipo, _ in orden_insercion] == ["actividad", "formacion"]

            act_creada = orden_insercion[0][1]
            form_creada = orden_insercion[1][1]

            assert act_creada.id_actividad == 305
            assert act_creada.tipo_actividad == "FORMACION"
            assert act_creada.fecha_actividad == date(2026, 11, 26)
            assert act_creada.id_comunidad == 4
            assert act_creada.id_nivel == 2

            assert form_creada.id_actividad == 305
            assert form_creada.id_tecnico == 7
            assert form_creada.id_nivel == 2
            assert form_creada.id_institucion == 9
            assert form_creada.tipo_destino == "INSTITUCION"
            assert "Taller de Sistemas de Alerta Temprana||Carlos Mendoza" == form_creada.nombre_formacion

            session_mock.flush.assert_called_once()
            session_mock.commit.assert_called_once()


def test_cp_uni_02_03_modificar_formacion_conservando_identificadores(monkeypatch):
    """CP-UNI-02-03: Actualiza datos desde modal de edición conservando PKs."""
    app = _crear_app_formaciones()

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.nombre_usuario = "coordinador_oncc"
    usuario_mock.correo = "coordinador@oncc.gob.ve"
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    formacion_existente = MagicMock()
    formacion_existente.id_formacion = 55
    formacion_existente.id = 55
    formacion_existente.id_actividad = 305
    formacion_existente.tipo_actividad = "FORMACION"
    formacion_existente.nombre_formacion = "Taller Inicial||Carlos Mendoza"
    formacion_existente.tecnico_real = "Carlos Mendoza"
    formacion_existente.id_tecnico = 7
    formacion_existente.id_nivel = 2
    formacion_existente.id_institucion = 9
    formacion_existente.tipo_destino = "INSTITUCION"

    actividad_existente = MagicMock()
    actividad_existente.id_actividad = 305
    actividad_existente.id = 305
    actividad_existente.fecha_actividad = date(2026, 11, 20)
    actividad_existente.id_comunidad = 4
    actividad_existente.id_nivel = 2

    tecnico_nuevo = MagicMock()
    tecnico_nuevo.id_tecnico = 12
    tecnico_nuevo.nombres = "Lucía"
    tecnico_nuevo.apellidos = "Rojas"

    query_formacion = MagicMock()
    query_formacion.get_or_404.return_value = formacion_existente

    query_actividad = MagicMock()
    query_actividad.get.return_value = actividad_existente

    query_tecnico = MagicMock()
    query_tecnico.get.return_value = tecnico_nuevo

    session_mock = MagicMock()

    datos_modal = {
        "edit_nombre_formacion": "Taller Avanzado de Riesgo Hidrometeorológico",
        "edit_tecnico": "12",
        "edit_fecha": "2026-11-28",
        "edit_id_comunidad": "6",
        "edit_id_institucion": "14",
        "edit_id_nivel": "3",
        "edit_tipo_destino": "INSTITUCION",
    }

    with app.app_context():
        monkeypatch.setattr(form_ctrl.Formacion, "query", query_formacion, raising=False)
        monkeypatch.setattr(form_ctrl.Actividad, "query", query_actividad, raising=False)
        monkeypatch.setattr(form_ctrl.Tecnico, "query", query_tecnico, raising=False)
        monkeypatch.setattr(form_ctrl.db, "session", session_mock)
        monkeypatch.setattr(form_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None, raising=False)

        with app.test_request_context(
            "/formaciones/editar/55",
            method="POST",
            data=datos_modal,
        ):
            login_user(usuario_mock)
            resp = form_ctrl.formacion_editar(55)
            status_code = resp.status_code if hasattr(resp, "status_code") else 302

            assert status_code in (200, 302)

            # Identificadores primarios y vínculos base conservados
            assert formacion_existente.id_formacion == 55
            assert formacion_existente.id == 55
            assert formacion_existente.id_actividad == 305
            assert actividad_existente.id_actividad == 305

            # Valores actualizados desde el modal
            assert formacion_existente.nombre_formacion == "Taller Avanzado de Riesgo Hidrometeorológico||Lucía Rojas"
            assert formacion_existente.id_tecnico == 12
            assert formacion_existente.id_nivel == 3
            assert formacion_existente.id_institucion == 14
            assert formacion_existente.tipo_destino == "INSTITUCION"

            assert actividad_existente.fecha_actividad == date(2026, 11, 28)
            assert actividad_existente.id_comunidad == 6
            assert actividad_existente.id_nivel == 3

            session_mock.commit.assert_called_once()


def test_cp_uni_02_04_eliminar_formacion_y_actividad_asociada_sin_huerfanos(monkeypatch):
    """CP-UNI-02-04: Elimina Formacion y su Actividad asociada sin dejar huérfanos."""
    app = _crear_app_formaciones()

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.id_usuario = 1
    usuario_mock.nombre_usuario = "coordinador_oncc"
    usuario_mock.correo = "coordinador@oncc.gob.ve"
    usuario_mock.get_id.return_value = "1"
    usuario_mock.is_authenticated = True
    usuario_mock.is_active = True

    formacion_obj = MagicMock()
    formacion_obj.id_formacion = 55
    formacion_obj.id_actividad = 305
    formacion_obj.tipo_actividad = "FORMACION"

    actividad_asociada = MagicMock()
    actividad_asociada.id_actividad = 305

    estado_borrado = {"formacion": False, "actividad": False}

    def _get_actividad(act_id):
        if act_id == 305 and not estado_borrado["actividad"]:
            return actividad_asociada
        return None

    def _filter_by_formacion(**kwargs):
        res = MagicMock()
        res.first.return_value = None if estado_borrado["formacion"] else formacion_obj
        return res

    def _filter_by_actividad(**kwargs):
        res = MagicMock()
        res.first.return_value = None if estado_borrado["actividad"] else actividad_asociada
        return res

    query_formacion = MagicMock()
    query_formacion.get_or_404.return_value = formacion_obj
    query_formacion.filter_by.side_effect = _filter_by_formacion

    query_actividad = MagicMock()
    query_actividad.get.side_effect = _get_actividad
    query_actividad.filter_by.side_effect = _filter_by_actividad

    class _FakeSession:
        def __init__(self):
            self.deleted = []
            self.committed = False
            self.rolled_back = False

        def delete(self, obj):
            self.deleted.append(obj)
            if obj is formacion_obj:
                estado_borrado["formacion"] = True
            elif obj is actividad_asociada:
                estado_borrado["actividad"] = True

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

        def remove(self):
            pass

    session_mock = _FakeSession()

    with app.app_context():
        monkeypatch.setattr(form_ctrl.Formacion, "query", query_formacion, raising=False)
        monkeypatch.setattr(form_ctrl.Actividad, "query", query_actividad, raising=False)
        monkeypatch.setattr(form_ctrl.db, "session", session_mock)
        monkeypatch.setattr(form_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(form_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None, raising=False)

        with app.test_request_context(
            "/formaciones/eliminar/55",
            method="POST",
        ):
            login_user(usuario_mock)
            resp = form_ctrl.formacion_eliminar(55)
            status_code = resp.status_code if hasattr(resp, "status_code") else 302

            assert status_code in (200, 302)
            assert formacion_obj in session_mock.deleted
            assert actividad_asociada in session_mock.deleted
            assert session_mock.committed is True
            assert session_mock.rolled_back is False

            # Sin registros huérfanos en ninguna de las dos entidades
            assert form_ctrl.Formacion.query.filter_by(id_formacion=55).first() is None
            assert form_ctrl.Actividad.query.filter_by(id_actividad=305).first() is None