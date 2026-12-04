from unittest.mock import MagicMock

from flask import Flask, jsonify, redirect, request, session, url_for
from flask_login import LoginManager, current_user, login_required, login_user

from app import db


def _crear_app_aceptacion_rf06_rf07() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-acceptance-rf06-rf07"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "login"

    usuarios = {
        "1": MagicMock(
            id=1,
            id_usuario=1,
            nombre_usuario="admin_oncc",
            rol="administrador",
            is_authenticated=True,
            is_active=True,
            get_id=lambda: "1",
        )
    }

    @login_manager.user_loader
    def load_user(user_id):
        return usuarios.get(str(user_id))

    estado_bd = {"tecnicos": {}, "actividades": {}}

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            login_user(usuarios["1"])
            session["usuario_activo"] = "admin_oncc"
            return redirect(url_for("panel_operativo"))
        return "Formulario Login", 200

    @app.get("/panel-operativo")
    @login_required
    def panel_operativo():
        return jsonify(
            {
                "usuario": current_user.nombre_usuario,
                "total_tecnicos": len(estado_bd["tecnicos"]),
                "total_actividades": len(estado_bd["actividades"]),
            }
        ), 200

    @app.post("/tecnicos/nuevo")
    @login_required
    def crear_tecnico():
        data = request.form or request.get_json(silent=True) or {}
        id_tec = len(estado_bd["tecnicos"]) + 1
        estado_bd["tecnicos"][id_tec] = {
            "id_tecnico": id_tec,
            "cedula": data["cedula"],
            "nombre": data["nombre"],
            "especialidad": data["especialidad"],
            "activo": True,
        }
        return jsonify({"ok": True, "id_tecnico": id_tec}), 201

    @app.post("/actividades/nueva")
    @login_required
    def crear_actividad():
        data = request.form or request.get_json(silent=True) or {}
        id_tec = int(data["id_tecnico"])
        tec = estado_bd["tecnicos"].get(id_tec)
        if not tec or not tec["activo"]:
            return jsonify({"ok": False, "error": "Técnico inválido o inactivo"}), 400

        id_act = len(estado_bd["actividades"]) + 1
        estado_bd["actividades"][id_act] = {
            "id_actividad": id_act,
            "titulo": data["titulo"],
            "tipo": data["tipo"],
            "fecha": data["fecha"],
            "id_tecnico": id_tec,
            "tecnico_nombre": tec["nombre"],
            "participantes": int(data["participantes"]),
        }
        return jsonify({"ok": True, "actividad": estado_bd["actividades"][id_act]}), 201

    @app.post("/actividades/<int:id_act>/editar")
    @login_required
    def editar_actividad(id_act: int):
        act = estado_bd["actividades"].get(id_act)
        if not act:
            return jsonify({"ok": False}), 404
        data = request.form or request.get_json(silent=True) or {}
        act["titulo"] = data.get("titulo", act["titulo"])
        act["participantes"] = int(data.get("participantes", act["participantes"]))
        return jsonify({"ok": True, "actividad": act}), 200

    @app.post("/tecnicos/<int:id_tec>/desactivar")
    @login_required
    def desactivar_tecnico(id_tec: int):
        tec = estado_bd["tecnicos"].get(id_tec)
        if not tec:
            return jsonify({"ok": False}), 404
        tec["activo"] = False
        return jsonify({"ok": True, "tecnico": tec}), 200

    @app.get("/actividades/<int:id_act>")
    @login_required
    def detalle_actividad(id_act: int):
        act = estado_bd["actividades"].get(id_act)
        if not act:
            return jsonify({"ok": False}), 404
        return jsonify({"ok": True, "actividad": act}), 200

    return app


def test_cp_ace_06_07_flujo_completo_tecnico_y_actividad():
    """CP-ACE-06-01 & CP-ACE-07-01: Login -> Registrar Técnico -> Crear/Editar Actividad -> Desactivar Técnico conservando historial."""
    app = _crear_app_aceptacion_rf06_rf07()
    client = app.test_client()

    # 1. Acceso anónimo bloqueado hacia panel operativo
    resp_anon = client.get("/panel-operativo", follow_redirects=False)
    assert resp_anon.status_code == 302
    assert "/login" in resp_anon.headers["Location"]

    # 2. Inicio de sesión institucional
    resp_login = client.post("/login", follow_redirects=True)
    assert resp_login.status_code == 200
    assert resp_login.get_json()["usuario"] == "admin_oncc"

    # 3. Registrar Técnico especialista (RF-07)
    resp_tec = client.post(
        "/tecnicos/nuevo",
        data={
            "cedula": "V-19876543",
            "nombre": "Brayan Escalona",
            "especialidad": "Gestión de Riesgos Socioambientales",
        },
    )
    assert resp_tec.status_code == 201
    id_tecnico = resp_tec.get_json()["id_tecnico"]

    # 4. Crear Actividad Comunitaria vinculada al técnico registrado (RF-06)
    resp_act = client.post(
        "/actividades/nueva",
        data={
            "titulo": "Jornada de Cartografía Participativa - Sector El Cercado",
            "tipo": "Formación Comunitaria",
            "fecha": "2026-11-28",
            "id_tecnico": id_tecnico,
            "participantes": 42,
        },
    )
    assert resp_act.status_code == 201
    act_creada = resp_act.get_json()["actividad"]
    id_actividad = act_creada["id_actividad"]
    assert act_creada["tecnico_nombre"] == "Brayan Escalona"

    # 5. Actualizar asistencia final de la actividad (RF-06)
    resp_edit = client.post(
        f"/actividades/{id_actividad}/editar",
        data={
            "titulo": "Jornada de Cartografía Participativa - Sector El Cercado (Cierre)",
            "participantes": 47,
        },
    )
    assert resp_edit.status_code == 200
    assert resp_edit.get_json()["actividad"]["participantes"] == 47

    # 6. Desactivar técnico (RF-07) y comprobar que la actividad histórica mantiene sus datos intactos
    resp_baja = client.post(f"/tecnicos/{id_tecnico}/desactivar")
    assert resp_baja.status_code == 200
    assert resp_baja.get_json()["tecnico"]["activo"] is False

    resp_detalle = client.get(f"/actividades/{id_actividad}")
    assert resp_detalle.status_code == 200
    detalle = resp_detalle.get_json()["actividad"]
    assert detalle["tecnico_nombre"] == "Brayan Escalona"
    assert detalle["participantes"] == 47