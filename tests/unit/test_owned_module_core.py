import pytest

from app import create_app
from app.blueprints.core.controllers import divulgacion
from app.blueprints.core.controllers.roles import _normalizar_nombre_rol
from app.models.usuario import Usuario

pytestmark = pytest.mark.unit


def test_user_password_is_hashed_and_verifiable():
    usuario = Usuario(
        nombre_usuario='Prueba',
        correo='prueba@example.org',
        id_rol=1,
    )

    usuario.set_password('ClaveSegura2026*')

    assert usuario.clave != 'ClaveSegura2026*'
    assert usuario.check_password('ClaveSegura2026*')
    assert not usuario.check_password('ClaveIncorrecta2026*')


@pytest.mark.parametrize(
    ('permissions', 'superuser', 'expected'),
    [
        ({'aprobar_divulgaciones', 'publicar_divulgaciones'}, False, True),
        ({'aprobar_divulgaciones'}, False, False),
        ({'publicar_divulgaciones'}, False, False),
        (set(), True, True),
    ],
)
def test_publication_requires_approval_and_publish_permissions(
    monkeypatch, permissions, superuser, expected
):
    app = create_app()
    monkeypatch.setattr(divulgacion, 'is_superuser', lambda: superuser)

    with app.app_context():
        assert divulgacion._puede_publicar(permissions) is expected


def test_role_name_is_trimmed_and_normalized():
    app = create_app()

    with app.app_context():
        assert _normalizar_nombre_rol('  Coordinador Regional  ') == 'Coordinador Regional'


def test_role_name_cannot_use_reserved_superuser_name():
    app = create_app()

    with app.app_context():
        with pytest.raises(ValueError, match='reservado'):
            _normalizar_nombre_rol('Superusuario')
