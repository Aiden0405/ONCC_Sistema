from pathlib import Path
from unittest.mock import MagicMock
import pytest
from flask import Blueprint, Flask, abort
from flask_login import LoginManager, login_user
from sqlalchemy.exc import IntegrityError

from app.blueprints.core import core_bp
from app.blueprints.core.controllers import auth as auth_ctrl
from app.blueprints.core.controllers import roles as rol_ctrl
from app.blueprints.core.controllers import usuarios as usr_ctrl
from app.models.role import ModuloPermiso, ModuloSistema, Permission, Permiso, Role
from app.models.usuario import Usuario


def _crear_app_seguridad() -> Flask:
    templates_dir = Path(__file__).resolve().parents[1] / "app" / "templates"
    app = Flask(__name__, template_folder=str(templates_dir))
    app.config["SECRET_KEY"] = "test-secret-seguridad-oncc"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "core.login"

    @login_manager.user_loader
    def load_user(user_id):
        user = MagicMock()
        user.id = int(user_id)
        user.id_usuario = int(user_id)
        user.nombre_usuario = "admin_oncc"
        user.correo = "admin@oncc.gob.ve"
        user.rol = "Superusuario"
        user.get_id.return_value = str(user_id)
        user.is_authenticated = True
        user.is_active = True
        return user

    dashboard_bp = Blueprint("dashboard", __name__)

    @dashboard_bp.route("/dashboard")
    def index():
        return "Dashboard ONCC"

    app.register_blueprint(core_bp)
    app.register_blueprint(dashboard_bp)
    return app


def _usuario_admin_mock() -> MagicMock:
    admin = MagicMock()
    admin.id = 1
    admin.id_usuario = 1
    admin.nombre_usuario = "admin_oncc"
    admin.correo = "admin@oncc.gob.ve"
    admin.rol = "Superusuario"
    admin.get_id.return_value = "1"
    admin.is_authenticated = True
    admin.is_active = True
    return admin


# =============================================================================
# 1. RNF-SEG-01-02 | CP-API-10-02 — Listar Usuarios sin sesión activa
# =============================================================================
def test_cp_api_10_02_listar_usuarios_sin_sesion_interceptado():
    """CP-API-10-02: GET /admin/usuarios/ sin cookie de sesión es interceptado por Flask-Login."""
    app = _crear_app_seguridad()
    client = app.test_client()

    resp = client.get("/admin/usuarios/", follow_redirects=False)

    assert resp.status_code in (302, 401)
    if resp.status_code == 302:
        assert "/auth/login" in resp.headers["Location"]


# =============================================================================
# 2. RNF-SEG-01-03 | CP-UNI-10-03 — Editar Usuario conservando id_usuario
# =============================================================================
def test_cp_uni_10_03_editar_usuario_mantiene_pk(monkeypatch):
    """CP-UNI-10-03: Actualiza nombre_usuario e id_rol conservando inalterada la PK id_usuario."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    usuario_objetivo = Usuario(
        id_usuario=14,
        nombre_usuario="Pedro Gomez",
        correo="pedro@oncc.gob.ve",
        clave="hash_existente",
        id_rol=3,
        estatus=True,
    )
    rol_nuevo = Role(id_rol=2, nombre="Coordinador")

    query_usr = MagicMock()
    query_usr.get_or_404.return_value = usuario_objetivo
    monkeypatch.setattr(usr_ctrl.Usuario, "query", query_usr)

    query_rol = MagicMock()
    query_rol.get.return_value = rol_nuevo
    monkeypatch.setattr(usr_ctrl.Role, "query", query_rol)

    session_mock = MagicMock()
    monkeypatch.setattr(usr_ctrl.db, "session", session_mock)
    monkeypatch.setattr(usr_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl, "is_superuser", lambda: True)
    monkeypatch.setattr(usr_ctrl, "_usuario_gestionable", lambda u: True)
    monkeypatch.setattr(usr_ctrl, "_rol_asignable", lambda r: True)
    monkeypatch.setattr(usr_ctrl, "registrar_accion", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

    with app.app_context():
        with app.test_request_context(
            "/admin/usuarios/14/editar",
            method="POST",
            data={
                "nombre_usuario": "Pedro Antonio Gomez",
                "id_rol": "2",
                "estatus": "1",
            },
        ):
            login_user(admin)
            resp = usr_ctrl.usuario_editar(14)

            assert resp.status_code == 302
            assert usuario_objetivo.id_usuario == 14
            assert usuario_objetivo.nombre_usuario == "Pedro Antonio Gomez"
            assert usuario_objetivo.id_rol == 2
            session_mock.commit.assert_called_once()


# =============================================================================
# 3. RNF-SEG-01-04 | CP-UNI-10-04 — Baja / Inactivación de Usuario (estatus=False)
# =============================================================================
def test_cp_uni_10_04_baja_usuario_cambia_estatus_a_false(monkeypatch):
    """CP-UNI-10-04: Ejecuta baja lógica sobre el usuario cambiando estatus a False."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    usuario_operario = Usuario(
        id_usuario=18,
        nombre_usuario="Carlos Ruiz",
        correo="cruiz@oncc.gob.ve",
        clave="hash_existente",
        id_rol=3,
        estatus=True,
    )

    query_usr = MagicMock()
    query_usr.get_or_404.return_value = usuario_operario
    monkeypatch.setattr(usr_ctrl.Usuario, "query", query_usr)

    acciones_registradas = []
    session_mock = MagicMock()
    monkeypatch.setattr(usr_ctrl.db, "session", session_mock)
    monkeypatch.setattr(usr_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl, "is_superuser", lambda: True)
    monkeypatch.setattr(usr_ctrl, "_usuario_gestionable", lambda u: True)
    monkeypatch.setattr(
        usr_ctrl,
        "registrar_accion",
        lambda mod, reg_id, acc, usr, **kw: acciones_registradas.append((acc, kw.get("estado_nuevo"))),
    )
    monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

    with app.app_context():
        with app.test_request_context(
            "/admin/usuarios/18/editar",
            method="POST",
            data={"estatus": "0"},
        ):
            login_user(admin)
            resp = usr_ctrl.usuario_editar(18)

            assert resp.status_code == 302
            assert usuario_operario.estatus is False
            assert ("ActualizarEstado", "Inactivo") in acciones_registradas
            session_mock.commit.assert_called_once()


# =============================================================================
# 4. RNF-SEG-01-04 | CP-ACE-10-04 — Aceptación Login con cuenta inhabilitada
# =============================================================================
def test_cp_ace_10_04_login_cuenta_inhabilitada_deniega_acceso(monkeypatch):
    """CP-ACE-10-04: Deniega inicio de sesión a cuenta con estatus=False sin crear sesión."""
    app = _crear_app_seguridad()

    usuario_inactivo = Usuario(
        id_usuario=18,
        nombre_usuario="Carlos Ruiz",
        correo="cruiz@oncc.gob.ve",
        id_rol=3,
        estatus=False,
    )
    usuario_inactivo.set_password("ClaveValida2026*")

    query_usr = MagicMock()
    query_usr.filter_by.return_value.first.return_value = usuario_inactivo
    monkeypatch.setattr(auth_ctrl.Usuario, "query", query_usr)

    fallos = []
    inicios_sesion = []
    monkeypatch.setattr(auth_ctrl.LoginSecurityService, "esta_limitado", lambda ip, correo: False)
    monkeypatch.setattr(
        auth_ctrl.LoginSecurityService,
        "registrar_fallo",
        lambda ip, correo: fallos.append((ip, correo)),
    )
    monkeypatch.setattr(
        auth_ctrl.gestor,
        "iniciar_sesion",
        lambda u: inicios_sesion.append(u),
    )

    client = app.test_client()
    resp = client.post(
        "/auth/login",
        data={"correo": "cruiz@oncc.gob.ve", "password": "ClaveValida2026*"},
        follow_redirects=False,
    )
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert len(inicios_sesion) == 0
    assert len(fallos) == 1
    assert auth_ctrl.MENSAJE_LOGIN_INVALIDO in html


# =============================================================================
# 5. RNF-SEG-02-01 | CP-UNI-11-01 — Crear Rol y asignar permisos en tabla pivot
# =============================================================================
def test_cp_uni_11_01_crear_rol_y_tabla_pivot_permisos(monkeypatch):
    """CP-UNI-11-01: Crea un nuevo Rol e inserta registros en la tabla pivot permisos."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    # Paso A: Creación del Rol en rol_nuevo
    query_role = MagicMock()
    query_role.filter.return_value.first.return_value = None
    monkeypatch.setattr(rol_ctrl.Role, "query", query_role)

    objetos_guardados = []

    def _add_fake(obj):
        if isinstance(obj, Role) and getattr(obj, "id_rol", None) is None:
            obj.id_rol = 6
        objetos_guardados.append(obj)

    session_mock = MagicMock()
    session_mock.add.side_effect = _add_fake
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl, "is_superuser_role", lambda r: False)
    monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

    with app.app_context():
        with app.test_request_context(
            "/admin/roles/nuevo",
            method="POST",
            data={"nombre": "Analista Hidrometeorologico"},
        ):
            login_user(admin)
            resp_rol = rol_ctrl.rol_nuevo()
            assert resp_rol.status_code == 302

    roles_creados = [o for o in objetos_guardados if isinstance(o, Role)]
    assert len(roles_creados) == 1
    rol_creado = roles_creados[0]
    assert rol_creado.id_rol == 6
    assert rol_creado.nombre_rol == "Analista Hidrometeorologico"

    # Paso B: Asignación de permisos en la tabla pivot (Permiso)
    perm_leer = Permission(id_modulo=10, nombre="ver_climaticos", descripcion="Ver mapas climáticos")
    perm_crear = Permission(id_modulo=11, nombre="registrar_climaticos", descripcion="Registrar lecturas")
    modulo_clima = ModuloSistema(id_modulo_sistema=3, clave="climaticos", nombre="Mapas Climáticos")
    rel_1 = ModuloPermiso(id_modulo_sistema=3, id_modulo=10, accion="leer")
    rel_2 = ModuloPermiso(id_modulo_sistema=3, id_modulo=11, accion="crear")

    query_role.get_or_404.return_value = rol_creado
    monkeypatch.setattr(
        rol_ctrl.Permission,
        "query",
        MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[perm_leer, perm_crear])))),
    )
    monkeypatch.setattr(
        rol_ctrl.ModuloSistema,
        "query",
        MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[modulo_clima])))),
    )
    monkeypatch.setattr(
        rol_ctrl.ModuloPermiso,
        "query",
        MagicMock(all=MagicMock(return_value=[rel_1, rel_2])),
    )
    monkeypatch.setattr(
        rol_ctrl.Permiso,
        "query",
        MagicMock(filter_by=MagicMock(return_value=MagicMock(delete=MagicMock()))),
    )
    monkeypatch.setattr(rol_ctrl, "has_permission", lambda p: True)

    with app.app_context():
        with app.test_request_context(
            "/admin/roles/6/permisos",
            method="POST",
            data={"permisos": ["10", "11"]},
        ):
            login_user(admin)
            resp_perm = rol_ctrl.rol_gestionar_permisos(6)
            assert resp_perm.status_code == 302

    pivots = [o for o in objetos_guardados if isinstance(o, Permiso)]
    assert len(pivots) == 2
    assert {(p.id_rol, p.id_modulo) for p in pivots} == {(6, 10), (6, 11)}


# =============================================================================
# 6. RNF-SEG-01-01 | CP-UNI-10-01 — Hashing irreversible con Werkzeug al crear Usuario
# =============================================================================
def test_cp_uni_10_01_hashing_irreversible_werkzeug_al_crear_usuario(monkeypatch):
    """CP-UNI-10-01: Verifica que Werkzeug encripte la clave antes del INSERT en PostgreSQL."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()
    clave_plana = "ClaveSegura2026*"

    rol_destino = Role(id_rol=3, nombre="Tecnico")
    monkeypatch.setattr(usr_ctrl.Role, "query", MagicMock(get=MagicMock(return_value=rol_destino)))

    query_usr = MagicMock()
    query_usr.filter_by.return_value.first.return_value = None
    monkeypatch.setattr(usr_ctrl.Usuario, "query", query_usr)

    agregados = []

    def _add_fake(obj):
        if isinstance(obj, Usuario) and getattr(obj, "id_usuario", None) is None:
            obj.id_usuario = 25
        agregados.append(obj)

    session_mock = MagicMock()
    session_mock.add.side_effect = _add_fake
    monkeypatch.setattr(usr_ctrl.db, "session", session_mock)
    monkeypatch.setattr(usr_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl, "_rol_asignable", lambda r: True)
    monkeypatch.setattr(usr_ctrl, "registrar_accion", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "notificar_por_permiso", lambda *a, **kw: None)
    monkeypatch.setattr(usr_ctrl.ServicioNotificacion, "crear_aviso", lambda *a, **kw: None)

    with app.app_context():
        with app.test_request_context(
            "/admin/usuarios/nuevo",
            method="POST",
            data={
                "nombre_usuario": "Maria Elena",
                "correo": "maria.elena@oncc.gob.ve",
                "id_rol": "3",
                "password": clave_plana,
                "estatus": "1",
            },
        ):
            login_user(admin)
            resp = usr_ctrl.usuario_nuevo()
            assert resp.status_code == 302

    usuarios_insertados = [o for o in agregados if isinstance(o, Usuario)]
    assert len(usuarios_insertados) == 1
    nuevo = usuarios_insertados[0]

    assert nuevo.clave != clave_plana
    assert clave_plana not in nuevo.clave
    assert nuevo.clave.startswith(("scrypt:", "pbkdf2:sha256:"))
    assert nuevo.check_password(clave_plana) is True
    assert nuevo.check_password("ClaveIncorrecta") is False
    session_mock.commit.assert_called_once()


# =============================================================================
# 7. RNF-SEG-02-04 | CP-UNI-11-04 — Eliminar Rol con usuarios activos vinculados
# =============================================================================
def test_cp_uni_11_04_eliminar_rol_con_usuarios_activos_rechazado(monkeypatch):
    """CP-UNI-11-04: Bloquea eliminación de un rol que posee usuarios activos o restricción FK."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    rol_con_usuarios = MagicMock()
    rol_con_usuarios.id_rol = 3
    rol_con_usuarios.nombre_rol = "Tecnico"
    rol_con_usuarios.usuarios = [MagicMock(id_usuario=10)]

    query_role = MagicMock()
    query_role.get_or_404.return_value = rol_con_usuarios
    monkeypatch.setattr(rol_ctrl.Role, "query", query_role)

    session_mock = MagicMock()
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl, "is_superuser_role", lambda r: False)

    # Caso A: Detección relacional previa (impide borrar rol con usuarios vinculados)
    with app.app_context():
        with app.test_request_context("/admin/roles/3/eliminar", method="POST"):
            login_user(admin)
            resp = rol_ctrl.rol_eliminar(3)
            assert resp.status_code == 302
            session_mock.delete.assert_not_called()

    # Caso B: Violación de IntegrityError en commit de PostgreSQL -> ejecuta rollback
    rol_con_usuarios.usuarios = []
    session_mock.commit.side_effect = IntegrityError(
        "DELETE FROM rol WHERE id_rol = 3",
        {},
        Exception('violates foreign key constraint "usuario_id_rol_fkey"'),
    )
    monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

    with app.app_context():
        with app.test_request_context("/admin/roles/3/eliminar", method="POST"):
            login_user(admin)
            resp_fk = rol_ctrl.rol_eliminar(3)
            assert resp_fk.status_code == 302
            session_mock.rollback.assert_called_once()


# =============================================================================
# 8. RNF-SEG-03-01 | CP-UNI-12-01 — Crear Permiso validando slug técnico único
# =============================================================================
def test_cp_uni_12_01_crear_permiso_slug_unico(monkeypatch):
    """CP-UNI-12-01: Inserta permiso nuevo y bloquea creación si el slug técnico ya existe."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    modulo_obj = ModuloSistema(id_modulo_sistema=4, clave="reportes", nombre="Reportes")
    monkeypatch.setattr(rol_ctrl.ModuloSistema, "query", MagicMock(get=MagicMock(return_value=modulo_obj)))

    slugs_existentes = {"ver_mapas"}
    query_perm = MagicMock()
    query_perm.filter_by.side_effect = lambda nombre_modulo: MagicMock(
        first=MagicMock(return_value=Permission(id_modulo=1, nombre=nombre_modulo) if nombre_modulo in slugs_existentes else None)
    )
    monkeypatch.setattr(rol_ctrl.Permission, "query", query_perm)

    agregados = []

    def _add_fake(obj):
        if isinstance(obj, Permission) and getattr(obj, "id_modulo", None) is None:
            obj.id_modulo = 45
            slugs_existentes.add(obj.nombre_modulo)
        agregados.append(obj)

    session_mock = MagicMock()
    session_mock.add.side_effect = _add_fake
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

    # 1. Slug único -> se inserta correctamente
    with app.app_context():
        with app.test_request_context(
            "/admin/permisos/nuevo",
            method="POST",
            data={
                "nombre": "exportar_boletin_pdf",
                "descripcion": "Permite exportar boletines climáticos en PDF",
                "id_modulo_sistema": "4",
                "accion": "reportes",
            },
        ):
            login_user(admin)
            resp_ok = rol_ctrl.permiso_nuevo()
            assert resp_ok.status_code == 302

    permisos_creados = [o for o in agregados if isinstance(o, Permission)]
    assert len(permisos_creados) == 1
    assert permisos_creados[0].nombre_modulo == "exportar_boletin_pdf"

    # 2. Slug duplicado -> rechaza y hace rollback
    with app.app_context():
        with app.test_request_context(
            "/admin/permisos/nuevo",
            method="POST",
            data={
                "nombre": "exportar_boletin_pdf",
                "descripcion": "Intento duplicado",
                "id_modulo_sistema": "4",
                "accion": "reportes",
            },
        ):
            login_user(admin)
            rol_ctrl.permiso_nuevo()
            session_mock.rollback.assert_called_once()


# =============================================================================
# 9. RNF-SEG-03-03 | CP-UNI-12-03 — Editar Permiso preservando el slug técnico
# =============================================================================
def test_cp_uni_12_03_editar_permiso_preserva_slug_tecnico(monkeypatch):
    """CP-UNI-12-03: Actualiza la descripción del permiso conservando intacto nombre_modulo."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    permiso_obj = Permission(
        id_modulo=12,
        nombre="aprobar_divulgaciones",
        descripcion="Descripción inicial",
    )
    query_perm = MagicMock()
    query_perm.get_or_404.return_value = permiso_obj
    monkeypatch.setattr(rol_ctrl.Permission, "query", query_perm)
    monkeypatch.setattr(
        rol_ctrl.ModuloSistema,
        "query",
        MagicMock(order_by=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
    )
    monkeypatch.setattr(
        rol_ctrl.ModuloPermiso,
        "query",
        MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
    )

    session_mock = MagicMock()
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

    with app.app_context():
        with app.test_request_context(
            "/admin/permisos/12/editar",
            method="POST",
            data={
                "nombre": "slug_alterado_malicioso",
                "descripcion": "Permite aprobar y publicar alertas oficiales del ONCC",
            },
        ):
            login_user(admin)
            resp = rol_ctrl.permiso_editar(12)
            assert resp.status_code == 302
            assert permiso_obj.nombre_modulo == "aprobar_divulgaciones"
            assert permiso_obj.descripcion == "Permite aprobar y publicar alertas oficiales del ONCC"
            session_mock.commit.assert_called_once()


# =============================================================================
# 10. RNF-SEG-03-04 | CP-UNI-12-04 — Eliminar / Inactivar Permiso del catálogo
# =============================================================================
def test_cp_uni_12_04_eliminar_permiso_protege_integridad_catalogo(monkeypatch):
    """CP-UNI-12-04: Bloquea eliminación si está asignado a roles y permite baja si no tiene vínculos."""
    app = _crear_app_seguridad()
    admin = _usuario_admin_mock()

    permiso_custom = Permission(
        id_modulo=50,
        nombre="auditar_estacion_experimental",
        descripcion="Permiso personalizado de prueba",
    )
    query_perm = MagicMock()
    query_perm.get_or_404.return_value = permiso_custom
    monkeypatch.setattr(rol_ctrl.Permission, "query", query_perm)

    session_mock = MagicMock()
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", lambda *a, **kw: None)
    monkeypatch.setattr(rol_ctrl, "registrar_accion", lambda *a, **kw: None)

    # 1. Si está asignado a un rol -> protege integridad y NO elimina
    monkeypatch.setattr(
        rol_ctrl.Permiso,
        "query",
        MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=Permiso(id_rol=2, id_modulo=50))))),
    )
    monkeypatch.setattr(
        rol_ctrl.UserPermissionOverride,
        "query",
        MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
    )

    with app.app_context():
        with app.test_request_context("/admin/permisos/50/eliminar", method="POST"):
            login_user(admin)
            resp_bloqueado = rol_ctrl.permiso_eliminar(50)
            assert resp_bloqueado.status_code == 302
            session_mock.delete.assert_not_called()

    # 2. Sin roles ni excepciones activas -> ejecuta baja controlada del catálogo
    monkeypatch.setattr(
        rol_ctrl.Permiso,
        "query",
        MagicMock(filter_by=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
    )
    with app.app_context():
        with app.test_request_context("/admin/permisos/50/eliminar", method="POST"):
            login_user(admin)
            resp_ok = rol_ctrl.permiso_eliminar(50)
            assert resp_ok.status_code == 302
            session_mock.delete.assert_called_once_with(permiso_custom)
            session_mock.commit.assert_called_once()


# =============================================================================
# 11. RNF-02 | CP-API-RNF-02 — Acceso a ruta administrativa sin privilegios (403)
# =============================================================================
def test_cp_api_rnf_02_post_admin_sin_privilegios_retorna_403(monkeypatch):
    """CP-API-RNF-02: Usuario sin privilegios recibe HTTP 403 Forbidden al hacer POST administrativo."""
    app = _crear_app_seguridad()

    tecnico_sin_permisos = MagicMock()
    tecnico_sin_permisos.id = 9
    tecnico_sin_permisos.id_usuario = 9
    tecnico_sin_permisos.nombre_usuario = "tecnico_campo"
    tecnico_sin_permisos.rol = "Tecnico"
    tecnico_sin_permisos.get_id.return_value = "9"
    tecnico_sin_permisos.is_authenticated = True
    tecnico_sin_permisos.is_active = True

    def _denegar_permiso(permiso_requerido):
        abort(403)

    session_mock = MagicMock()
    monkeypatch.setattr(rol_ctrl.db, "session", session_mock)
    monkeypatch.setattr(rol_ctrl, "verificar_permiso_dinamico", _denegar_permiso)

    client = app.test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = "9"
        sess["_fresh"] = True

    resp = client.post(
        "/admin/roles/nuevo",
        data={"nombre": "Rol No Autorizado"},
        follow_redirects=False,
    )

    assert resp.status_code == 403
    session_mock.add.assert_not_called()
    session_mock.commit.assert_not_called()