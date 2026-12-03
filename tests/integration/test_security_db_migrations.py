from flask import Flask
from sqlalchemy import inspect

from app import db
from app.cli import upgrade_security_database


def test_security_migration_only_changes_security_bind(tmp_path):
    normal_database = tmp_path / 'normal.sqlite'
    security_database = tmp_path / 'security.sqlite'
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{normal_database}',
        SQLALCHEMY_BINDS={'seguridad': f'sqlite:///{security_database}'},
    )
    db.init_app(app)

    with app.app_context():
        security_engine = db.engines['seguridad']
        with security_engine.begin() as connection:
            connection.exec_driver_sql(
                'CREATE TABLE modulos (id_modulo INTEGER PRIMARY KEY)'
            )

        upgrade_security_database()

        security_tables = set(inspect(security_engine).get_table_names())
        assert {'modulos_sistema', 'modulo_permiso', 'alembic_version_seguridad'} <= security_tables
        assert not normal_database.exists()
