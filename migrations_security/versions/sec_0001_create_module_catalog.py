"""Create security module catalog tables.

Revision ID: sec_0001
Revises:
"""
from alembic import op
import sqlalchemy as sa


revision = 'sec_0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table('modulos'):
        raise RuntimeError("No existe la tabla de seguridad requerida 'modulos'.")

    if not inspector.has_table('modulos_sistema'):
        op.create_table(
            'modulos_sistema',
            sa.Column('id_modulo_sistema', sa.Integer(), primary_key=True),
            sa.Column('clave', sa.String(length=80), nullable=False, unique=True),
            sa.Column('nombre', sa.String(length=100), nullable=False, unique=True),
            sa.Column('descripcion', sa.Text(), nullable=True),
        )

    if not inspector.has_table('modulo_permiso'):
        op.create_table(
            'modulo_permiso',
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


def downgrade():
    raise RuntimeError('La migración de seguridad no admite downgrade para proteger sus datos.')
