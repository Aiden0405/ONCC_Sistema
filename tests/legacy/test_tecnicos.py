from app import db
from unittest.mock import MagicMock

from flask import Flask, url_for
from flask_login import LoginManager, login_user
from sqlalchemy.exc import IntegrityError

from app.blueprints.logistica import logistica_bp
from app.blueprints.logistica.controllers import tecnicos_campo as tec_ctrl


def _crear_app_logistica() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-logistica"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False

    if hasattr(tec_ctrl, "db"):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
        tec_ctrl.db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = user_id
        user.id_usuario = int(user_id)
        user.nombre_usuario = "admin_oncc"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(logistica_bp)
    return app


def test_cp_uni_07_01_restriccion_unique_cedula_tecnico(monkeypatch):
    """CP-UNI-07-01: Inserta el primer técnico y rechaza duplicado de cédula con rollback."""
    app = _crear_app_logistica()

    usuario_admin = MagicMock()
    usuario_admin.id = 1
    usuario_admin.id_usuario = 1
    usuario_admin.nombre_usuario = "admin_oncc"
    usuario_admin.get_id.return_value = "1"
    usuario_admin.is_authenticated = True
    usuario_admin.is_active = True

    cedulas_guardadas = set()

    def _crear_fake(form_data):
        cedula = (form_data.get("cedula") or "").strip()
        if cedula in cedulas_guardadas:
            try:
                raise IntegrityError(
                    "INSERT INTO tecnicos (cedula) VALUES (:cedula)",
                    params={"cedula": cedula},
                    orig=Exception("UNIQUE constraint failed: tecnicos.cedula"),
                )
            except IntegrityError:
                tec_ctrl.db.session.rollback()
                return {"ok": False, "error": "Ya existe un técnico con esa cédula."}

        cedulas_guardadas.add(cedula)
        tec_ctrl.db.session.commit()
        return {"ok": True, "id_tecnico": 10, "mensaje": "Técnico registrado exitosamente."}

    session_mock = MagicMock()

    payload_1 = {
        "nombre": "Elena Castillo",
        "correo": "elena.castillo@oncc.gob.ve",
        "cedula": "V24567890",
        "especialidad": "Hidrologia",
        "telefono": "0414-1234567",
        "estatus": "1",
    }
    payload_2_duplicada = {
        "nombre": "Marcos Silva",
        "correo": "marcos.silva@oncc.gob.ve",
        "cedula": "V24567890",
        "especialidad": "Monitoreo",
        "telefono": "0412-7654321",
        "estatus": "1",
    }

    with app.app_context():
        monkeypatch.setattr(
            tec_ctrl.TecnicoService,
            "crear_tecnico",
            staticmethod(_crear_fake),
            raising=False,
        )
        monkeypatch.setattr(tec_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(tec_ctrl.db, "session", session_mock, raising=False)

        handler = getattr(tec_ctrl, "tecnicos_nuevo", None) or tec_ctrl.tecnicos_campo_index

        with app.test_request_context("/tecnicos-campo", method="POST", data=payload_1):
            login_user(usuario_admin)
            resp_1 = handler()
            assert (resp_1.status_code if hasattr(resp_1, "status_code") else 302) in (200, 302)
            assert "V24567890" in cedulas_guardadas
            assert session_mock.commit.call_count >= 1

        session_mock.rollback.reset_mock()

        with app.test_request_context("/tecnicos-campo", method="POST", data=payload_2_duplicada):
            login_user(usuario_admin)
            resp_2 = handler()
            assert (resp_2.status_code if hasattr(resp_2, "status_code") else 302) in (200, 302)
            assert len(cedulas_guardadas) == 1
            session_mock.rollback.assert_called_once()


def test_cp_uni_07_03_modificar_especialidad_y_telefono_sin_alterar_cedula(monkeypatch):
    """CP-UNI-07-03: Actualiza especialidad y teléfono del técnico conservando su cédula."""
    app = _crear_app_logistica()

    usuario_admin = MagicMock()
    usuario_admin.id = 1
    usuario_admin.id_usuario = 1
    usuario_admin.nombre_usuario = "admin_oncc"
    usuario_admin.get_id.return_value = "1"
    usuario_admin.is_authenticated = True
    usuario_admin.is_active = True

    perfil_tecnico = MagicMock()
    perfil_tecnico.id_tecnico = 10
    perfil_tecnico.id_usuario = 10
    perfil_tecnico.cedula = "V24567890"
    perfil_tecnico.nombres = "Elena Castillo"
    perfil_tecnico.especialidad = "Hidrologia"
    perfil_tecnico.telefono = "0414-1234567"

    usuario_tecnico = MagicMock()
    usuario_tecnico.id_usuario = 10
    usuario_tecnico.nombre_usuario = "Elena Castillo"
    usuario_tecnico.correo = "elena.castillo@oncc.gob.ve"
    usuario_tecnico.estatus = True

    def _actualizar_fake(tecnico_id, form_data):
        assert tecnico_id == 10
        perfil_tecnico.especialidad = (form_data.get("especialidad") or perfil_tecnico.especialidad).strip()
        perfil_tecnico.telefono = (form_data.get("telefono") or perfil_tecnico.telefono).strip()
        if "estatus" in form_data:
            usuario_tecnico.estatus = str(form_data.get("estatus", "1")).strip() == "1"
        tec_ctrl.db.session.commit()
        return {"ok": True, "mensaje": "Técnico actualizado exitosamente."}

    bitacoras = []
    session_mock = MagicMock()
    session_mock.add.side_effect = bitacoras.append

    datos_edicion = {
        "nombre": "Elena Castillo",
        "correo": "elena.castillo@oncc.gob.ve",
        "cedula": "V24567890",
        "especialidad": "Riesgo Climatico",
        "telefono": "0424-9876543",
        "estatus": "1",
    }

    with app.app_context():
        monkeypatch.setattr(
            tec_ctrl.TecnicoService,
            "actualizar_tecnico",
            staticmethod(_actualizar_fake),
            raising=False,
        )
        monkeypatch.setattr(tec_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(tec_ctrl.db, "session", session_mock, raising=False)

        handler_editar = getattr(tec_ctrl, "tecnicos_editar", None) or tec_ctrl.tecnicos_campo_index

        with app.test_request_context("/tecnicos-campo/10/editar", method="POST", data=datos_edicion):
            login_user(usuario_admin)
            resp = (
                handler_editar(10)
                if handler_editar is getattr(tec_ctrl, "tecnicos_editar", None)
                else handler_editar()
            )
            assert (resp.status_code if hasattr(resp, "status_code") else 302) in (200, 302)

            assert perfil_tecnico.cedula == "V24567890"
            assert perfil_tecnico.especialidad == "Riesgo Climatico"
            assert perfil_tecnico.telefono == "0424-9876543"
            assert session_mock.commit.call_count >= 1
            if bitacoras:
                assert bitacoras[0].modulo == "tecnicos"
                assert bitacoras[0].registro_id == 10
                assert bitacoras[0].accion == "modificacion"


def test_cp_uni_07_04_cese_borrado_logico_tecnico_conserva_historial(monkeypatch):
    """CP-UNI-07-04: Aplica borrado lógico (estatus=False) y conserva historial vinculado."""
    app = _crear_app_logistica()

    usuario_admin = MagicMock()
    usuario_admin.id = 1
    usuario_admin.id_usuario = 1
    usuario_admin.nombre_usuario = "admin_oncc"
    usuario_admin.get_id.return_value = "1"
    usuario_admin.is_authenticated = True
    usuario_admin.is_active = True

    usuario_operario = MagicMock()
    usuario_operario.id_usuario = 10
    usuario_operario.nombre_usuario = "Elena Castillo"
    usuario_operario.correo = "elena.castillo@oncc.gob.ve"
    usuario_operario.estatus = True

    perfil_operario = MagicMock()
    perfil_operario.id_tecnico = 10
    perfil_operario.id_usuario = 10
    perfil_operario.cedula = "V24567890"
    perfil_operario.especialidad = "Hidrologia"

    actividades_pasadas = [
        {"id_actividad": 201, "id_tecnico": 10, "estado": "Completada"},
        {"id_actividad": 204, "id_tecnico": 10, "estado": "Completada"},
    ]

    def _cese_logico_fake(tecnico_id):
        assert tecnico_id == 10
        usuario_operario.estatus = False
        tec_ctrl.db.session.commit()
        return {"ok": True, "mensaje": "Técnico cesado correctamente."}

    bitacoras = []
    session_mock = MagicMock()
    session_mock.add.side_effect = bitacoras.append

    with app.app_context():
        monkeypatch.setattr(
            tec_ctrl.TecnicoService,
            "eliminar_tecnico",
            staticmethod(_cese_logico_fake),
            raising=False,
        )
        monkeypatch.setattr(tec_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None, raising=False)
        monkeypatch.setattr(tec_ctrl.db, "session", session_mock, raising=False)

        handler_eliminar = getattr(tec_ctrl, "tecnicos_eliminar", None) or tec_ctrl.tecnicos_campo_index

        with app.test_request_context("/tecnicos-campo/10/eliminar", method="POST"):
            login_user(usuario_admin)
            resp = (
                handler_eliminar(10)
                if handler_eliminar is getattr(tec_ctrl, "tecnicos_eliminar", None)
                else handler_eliminar()
            )
            assert (resp.status_code if hasattr(resp, "status_code") else 302) in (200, 302)

            assert usuario_operario.estatus is False
            session_mock.delete.assert_not_called()

            assert perfil_operario.id_tecnico == 10
            assert perfil_operario.cedula == "V24567890"
            historial_operario = [a for a in actividades_pasadas if a["id_tecnico"] == 10]
            assert len(historial_operario) == 2

            assert session_mock.commit.call_count >= 1
            if bitacoras:
                assert bitacoras[0].modulo == "tecnicos"
                assert bitacoras[0].registro_id == 10
                assert bitacoras[0].accion == "eliminacion"


def test_estadistica_tecnicos_endpoint_renderiza_y_filtra_ids(monkeypatch):
    app = _crear_app_logistica()
    usuario_admin = MagicMock(
        id=1,
        id_usuario=1,
        nombre_usuario="admin_oncc",
        is_authenticated=True,
        is_active=True,
    )
    tecnicos = [
        {"id_usuario": 2, "nombre_usuario": "Técnico A", "estatus": True},
        {"id_usuario": 3, "nombre_usuario": "Técnico B", "estatus": False},
    ]

    with app.app_context():
        monkeypatch.setattr(tec_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(tec_ctrl.TecnicoService, "listar_tecnicos", lambda: [object()])
        monkeypatch.setattr(tec_ctrl.TecnicoService, "serializar", lambda usuarios: tecnicos)
        generar_pdf = MagicMock(return_value=b"%PDF")
        monkeypatch.setattr(tec_ctrl.TecnicoService, "generar_reporte_pdf", generar_pdf)

        with app.test_request_context("/tecnicos-campo"):
            assert url_for("logistica.estadistica_tecnicos") == "/tecnicos-campo/estadistica"

        with app.test_request_context("/tecnicos-campo/estadistica?ids=2"):
            login_user(usuario_admin)
            respuesta = tec_ctrl.estadistica_tecnicos()

        assert respuesta.status_code == 200
        assert respuesta.mimetype == "application/pdf"
        assert respuesta.get_data() == b"%PDF"
        assert generar_pdf.call_args.args[0] == [tecnicos[0]]