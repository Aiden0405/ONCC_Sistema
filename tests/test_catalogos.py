from unittest.mock import MagicMock
from flask import Flask
from flask_login import LoginManager, login_user
from sqlalchemy.exc import IntegrityError

from app import db
from app.blueprints.core import core_bp
from app.models.esquema_activo import ComunidadActiva as Comunidad
from app.models.esquema_activo import InstitucionActiva as Institucion
from app.models.esquema_activo import NivelActivo as Nivel

try:
    from app.blueprints.parametrizacion import catalogos as cat_ctrl
except ImportError:
    from app.blueprints.parametrizacion import catalogos as cat_ctrl


def _crear_app_catalogos() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-catalogos-oncc"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_BINDS"] = {"seguridad": "sqlite:///:memory:"}

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "core.login"

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = int(user_id)
        user.id_usuario = int(user_id)
        user.nombre_usuario = "admin_oncc"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    app.register_blueprint(core_bp)
    if "core.catalogos_index" not in app.view_functions:
        app.add_url_rule(
            "/admin/catalogos",
            endpoint="core.catalogos_index",
            view_func=lambda: "Catalogos ONCC",
        )
    return app


def _admin_mock() -> MagicMock:
    admin = MagicMock(
        id=1,
        id_usuario=1,
        nombre_usuario="admin_oncc",
        is_authenticated=True,
        is_active=True,
    )
    admin.get_id.return_value = "1"
    return admin


def test_cp_uni_cat_01_crear_y_editar_institucion_con_bitacora(monkeypatch):
    """CP-UNI-CAT-01: Registra y actualiza instituciones vinculadas a comunidad con auditoría en bitácora."""
    app = _crear_app_catalogos()
    admin = _admin_mock()

    with app.app_context():
        agregados = []
        bitacora_regs = []

        def _add_fake(obj):
            if isinstance(obj, Institucion) and getattr(obj, "id_institucion", None) is None:
                obj.id_institucion = 10
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(cat_ctrl.db, "session", session_mock)
        monkeypatch.setattr(cat_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(
            cat_ctrl.BitacoraService,
            "registrar",
            lambda mod, reg_id, acc, est, usr, det: bitacora_regs.append((mod, reg_id, acc)),
        )
        monkeypatch.setattr(cat_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        # 1. Registro exitoso
        with app.test_request_context(
            "/admin/catalogos/instituciones/nueva",
            method="POST",
            data={"nombre_institucion": "U.E.N. Quibor", "id_comunidad": "4", "tipo": "Educativa"},
        ):
            login_user(admin)
            resp_crear = cat_ctrl.nueva_institucion()
            assert resp_crear.status_code == 302

        instituciones = [o for o in agregados if isinstance(o, Institucion)]
        assert len(instituciones) == 1
        inst_creada = instituciones[0]
        assert inst_creada.nombre_institucion == "U.E.N. Quibor"
        assert ("parametrizacion", 10, "Crear") in bitacora_regs

        # 2. Edición exitosa conservando PK
        query_inst = MagicMock()
        query_inst.get_or_404.return_value = inst_creada
        monkeypatch.setattr(cat_ctrl.Institucion, "query", query_inst)

        with app.test_request_context(
            "/admin/catalogos/instituciones/10/editar",
            method="POST",
            data={"nombre_institucion": "U.E.N. Bolivariana Quibor"},
        ):
            login_user(admin)
            resp_editar = cat_ctrl.editar_institucion(10)
            assert resp_editar.status_code == 302
            assert inst_creada.nombre_institucion == "U.E.N. Bolivariana Quibor"
            assert ("parametrizacion", 10, "Modificar") in bitacora_regs


def test_cp_uni_cat_02_crear_y_eliminar_comunidad_protege_integridad(monkeypatch):
    """CP-UNI-CAT-02: Crea comunidad asociada a parroquia y protege integridad FK al eliminar."""
    app = _crear_app_catalogos()
    admin = _admin_mock()

    with app.app_context():
        agregados = []

        def _add_fake(obj):
            if isinstance(obj, Comunidad) and getattr(obj, "id_comunidad", None) is None:
                obj.id_comunidad = 22
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(cat_ctrl.db, "session", session_mock)
        monkeypatch.setattr(cat_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        # 1. Crear comunidad
        with app.test_request_context(
            "/admin/catalogos/comunidades/nueva",
            method="POST",
            data={"nombre_comunidad": "Sector El Molino", "id_parroquia": "7"},
        ):
            login_user(admin)
            resp_crear = cat_ctrl.nueva_comunidad()
            assert resp_crear.status_code == 302

        com_creada = [o for o in agregados if isinstance(o, Comunidad)][0]
        assert com_creada.id_parroquia == 7

        # 2. Eliminación bloqueada por integridad referencial -> ejecuta rollback
        query_com = MagicMock()
        query_com.get_or_404.return_value = com_creada
        monkeypatch.setattr(cat_ctrl.Comunidad, "query", query_com)
        session_mock.commit.side_effect = IntegrityError(
            "DELETE FROM comunidad",
            {},
            Exception('violates foreign key constraint "actividad_id_comunidad_fkey"'),
        )

        with app.test_request_context("/admin/catalogos/comunidades/22/eliminar", method="POST"):
            login_user(admin)
            resp_del = cat_ctrl.eliminar_comunidad(22)
            assert resp_del.status_code == 302
            session_mock.rollback.assert_called_once()


def test_cp_uni_cat_03_crud_niveles_instruccion(monkeypatch):
    """CP-UNI-CAT-03: Ejecuta ciclo completo de creación, edición y baja de niveles formativos."""
    app = _crear_app_catalogos()
    admin = _admin_mock()

    with app.app_context():
        agregados = []

        def _add_fake(obj):
            if isinstance(obj, Nivel) and getattr(obj, "id_nivel", None) is None:
                obj.id_nivel = 5
            agregados.append(obj)

        session_mock = MagicMock()
        session_mock.add.side_effect = _add_fake
        monkeypatch.setattr(cat_ctrl.db, "session", session_mock)
        monkeypatch.setattr(cat_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.BitacoraService, "registrar", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
        monkeypatch.setattr(cat_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

        # 1. Crear nivel
        with app.test_request_context(
            "/admin/catalogos/niveles/nuevo",
            method="POST",
            data={"nombre_nivel": "Educación Media"},
        ):
            login_user(admin)
            assert cat_ctrl.nuevo_nivel().status_code == 302

        nivel_obj = [o for o in agregados if isinstance(o, Nivel)][0]
        assert "Educación Media" in nivel_obj.descripcion

        # 2. Editar nivel
        query_niv = MagicMock()
        query_niv.get_or_404.return_value = nivel_obj
        monkeypatch.setattr(cat_ctrl.Nivel, "query", query_niv)

        with app.test_request_context(
            "/admin/catalogos/niveles/5/editar",
            method="POST",
            data={"nombre_nivel": "Educación Media General", "descripcion": "Nivel diversificado"},
        ):
            login_user(admin)
            assert cat_ctrl.editar_nivel(5).status_code == 302
            assert nivel_obj.nombre_nivel == "Educación Media General"

        # 3. Eliminar nivel
        with app.test_request_context("/admin/catalogos/niveles/5/eliminar", method="POST"):
            login_user(admin)
            assert cat_ctrl.eliminar_nivel(5).status_code == 302
            session_mock.delete.assert_called_once_with(nivel_obj)