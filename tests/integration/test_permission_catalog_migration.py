import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, inspect

from app import create_app, db

pytestmark = pytest.mark.integration


def test_catalog_migration_creates_tables_in_security_bind():
    class IsolatedConfig:
        SECRET_KEY = 'test-secret-key'
        SQLALCHEMY_DATABASE_URI = 'sqlite://'
        SQLALCHEMY_BINDS = {'seguridad': 'sqlite://'}
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        WTF_CSRF_ENABLED = False

    app = create_app(IsolatedConfig)
    migration_path = (
        Path(__file__).parents[2]
        / 'migrations'
        / 'versions'
        / 'd6e7f8a9b0c1_catalogo_modulos_sistema.py'
    )
    spec = importlib.util.spec_from_file_location('module_catalog_migration', migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        security_engine = db.engines['seguridad']
        Table(
            'modulos',
            MetaData(),
            Column('id_modulo', Integer, primary_key=True),
        ).create(security_engine)

        migration.upgrade()

        table_names = set(inspect(security_engine).get_table_names())
        assert {'modulos_sistema', 'modulo_permiso'} <= table_names
