"""Crear catálogo de módulos y relación módulo-permiso en la BD de seguridad.

Revision ID: d6e7f8a9b0c1
Revises: c151141fef6e
"""
from alembic import op
from flask import current_app
import sqlalchemy as sa


revision = 'd6e7f8a9b0c1'
down_revision = 'c151141fef6e'
branch_labels = None
depends_on = None


def _security_engine():
    return current_app.extensions['sqlalchemy'].engines['seguridad']


def _tables():
    metadata = sa.MetaData()
    modules = sa.Table(
        'modulos_sistema',
        metadata,
        sa.Column('id_modulo_sistema', sa.Integer(), primary_key=True),
        sa.Column('clave', sa.String(length=80), nullable=False, unique=True),
        sa.Column('nombre', sa.String(length=100), nullable=False, unique=True),
        sa.Column('descripcion', sa.Text(), nullable=True),
    )
    sa.Table(
        'modulos',
        metadata,
        sa.Column('id_modulo', sa.Integer(), primary_key=True),
    )
    module_permissions = sa.Table(
        'modulo_permiso',
        metadata,
        sa.Column(
            'id_modulo_sistema',
            sa.Integer(),
            sa.ForeignKey('modulos_sistema.id_modulo_sistema', ondelete='CASCADE'),
            primary_key=True,
        ),
        sa.Column(
            'id_modulo',
            sa.Integer(),
            sa.ForeignKey('modulos.id_modulo', ondelete='CASCADE'),
            primary_key=True,
        ),
        sa.Column('accion', sa.String(length=60), nullable=False),
    )
    return modules, module_permissions


def upgrade():
    # Flask-Migrate's current env manages the default DB, while RBAC uses a
    # separate SQLAlchemy bind; create these tables in that bind explicitly.
    engine = _security_engine()
    modules, module_permissions = _tables()
    modules.create(engine, checkfirst=True)
    module_permissions.create(engine, checkfirst=True)


def downgrade():
    engine = _security_engine()
    modules, module_permissions = _tables()
    module_permissions.drop(engine, checkfirst=True)
    modules.drop(engine, checkfirst=True)
