from flask import Flask, url_for

from app.blueprints.logistica import logistica_bp


def test_inventario_statistic_endpoints_are_registered():
    app = Flask(__name__)
    app.register_blueprint(logistica_bp)

    with app.test_request_context():
        assert url_for("logistica.estadistica_equipos") == "/inventario/estadistica-equipos"
        assert url_for("logistica.estadistica_movimientos") == "/inventario/estadistica-movimientos"
