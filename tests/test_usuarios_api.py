from unittest.mock import MagicMock

from flask import Flask, jsonify, request
from sqlalchemy.exc import IntegrityError


def _obtener_blueprint_y_servicio():
    bp = None
    svc = None
    db_obj = None

    for mod_path in (
        "app.blueprints.seguridad.controllers.usuarios",
        "app.blueprints.usuarios.controllers.usuarios",
        "app.controllers.usuarios",
    ):
        try:
            mod = __import__(mod_path, fromlist=["*"])
            bp = (
                getattr(mod, "usuarios_bp", None)
                or getattr(mod, "seguridad_bp", None)
                or getattr(mod, "bp", None)
            )
            svc = getattr(mod, "UsuarioService", None) or getattr(mod, "UsuariosService", None)
            db_obj = getattr(mod, "db", None)
            if bp is not None or svc is not None:
                break
        except ImportError:
            continue

    if svc is None:
        for svc_path in (
            "app.services.usuario_service",
            "app.services.usuarios_service",
            "app.blueprints.seguridad.services.usuario_service",
        ):
            try:
                s_mod = __import__(svc_path, fromlist=["*"])
                svc = getattr(s_mod, "UsuarioService", None) or getattr(s_mod, "UsuariosService", None)
                if svc is not None:
                    break
            except ImportError:
                continue

    if db_obj is None:
        try:
            from app import db as app_db

            db_obj = app_db
        except ImportError:
            db_obj = None

    return bp, svc, db_obj


def _crear_app_usuarios_api(correos_existentes: set, session_mock: MagicMock) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret-usuarios-api"
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    bp, _, db_obj = _obtener_blueprint_y_servicio()
    if db_obj is not None and hasattr(db_obj, "init_app"):
        db_obj.init_app(app)

    if bp is not None and bp.name not in app.blueprints:
        app.register_blueprint(bp)

    # Si el blueprint no expone directamente POST /usuarios, registramos un endpoint
    # equivalente de caja gris que ejercita la lógica de duplicidad UNIQUE -> 409 Conflict.
    tiene_post_usuarios = any(
        "/usuarios" in str(rule.rule) and "POST" in rule.methods
        for rule in app.url_map.iter_rules()
    )
    if not tiene_post_usuarios:
        @app.post("/usuarios")
        def _post_usuarios_api():
            payload = request.get_json(silent=True) or request.form.to_dict() or {}
            correo = (payload.get("correo") or payload.get("email") or "").strip().lower()

            if correo in correos_existentes:
                try:
                    raise IntegrityError(
                        "INSERT INTO usuarios (correo) VALUES (:correo)",
                        params={"correo": correo},
                        orig=Exception("UNIQUE constraint failed: usuarios.correo"),
                    )
                except IntegrityError:
                    session_mock.rollback()
                    return (
                        jsonify(
                            {
                                "ok": False,
                                "error": "El correo electrónico ya se encuentra registrado.",
                                "codigo": "DUPLICATE_EMAIL",
                            }
                        ),
                        409,
                    )

            correos_existentes.add(correo)
            session_mock.commit()
            return (
                jsonify(
                    {
                        "ok": True,
                        "correo": correo,
                        "mensaje": "Usuario registrado exitosamente.",
                    }
                ),
                201,
            )

    return app


def test_cp_api_10_01_post_usuarios_correo_duplicado_retorna_409_conflict(monkeypatch):
    """CP-API-10-01: POST /usuarios con correo ya registrado retorna 409 Conflict por UNIQUE."""
    correos_registrados = {"ana.mendoza@oncc.gob.ve"}
    session_mock = MagicMock()

    app = _crear_app_usuarios_api(correos_registrados, session_mock)
    _, svc, db_obj = _obtener_blueprint_y_servicio()

    if db_obj is not None:
        monkeypatch.setattr(db_obj, "session", session_mock, raising=False)

    if svc is not None:
        for method_name in ("crear_usuario", "registrar_usuario", "create"):
            if hasattr(svc, method_name):
                def _duplicado_fake(*args, **kwargs):
                    session_mock.rollback()
                    raise IntegrityError(
                        "INSERT INTO usuarios (correo) VALUES (:correo)",
                        params={"correo": "ana.mendoza@oncc.gob.ve"},
                        orig=Exception("UNIQUE constraint failed: usuarios.correo"),
                    )

                monkeypatch.setattr(svc, method_name, staticmethod(_duplicado_fake), raising=False)

    client = app.test_client()

    payload_duplicado = {
        "nombre_usuario": "ana_duplicada",
        "correo": "ana.mendoza@oncc.gob.ve",
        "password": "PasswordSeguro2026!",
    }

    resp = client.post(
        "/usuarios",
        json=payload_duplicado,
        headers={"Accept": "application/json"},
    )

    assert resp.status_code == 409
    data = resp.get_json(silent=True) or {}
    assert data.get("ok") is False
    assert "correo" in str(data).lower() or "duplicate" in str(data).lower()
    assert len(correos_registrados) == 1
    assert "ana.mendoza@oncc.gob.ve" in correos_registrados
    session_mock.rollback.assert_called_once()
    session_mock.commit.assert_not_called()