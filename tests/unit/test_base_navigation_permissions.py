import re
from types import SimpleNamespace

import pytest
from flask import request

from app import create_app

pytestmark = pytest.mark.unit


def _render_base_with_permissions(app, permissions):
    user = SimpleNamespace(
        is_authenticated=True,
        role=SimpleNamespace(nombre_rol='Técnico'),
        permission_names=permissions,
        nombre_usuario='Técnico de prueba',
    )

    with app.test_request_context('/'):
        return app.jinja_env.get_template('base.html').render(
            current_user=user,
            request=request,
            url_for=lambda *_args, **_kwargs: '#',
            csrf_token=lambda: 'test-token',
            conteo_alertas=0,
            alertas_sistema=[],
            has_permission=lambda name: name in permissions,
            is_superuser=lambda: False,
        )


@pytest.mark.parametrize(
    ('permission', 'visible_label', 'hidden_label'),
    [
        ('ver_bitacora', 'Bitácora del Sistema', 'Catálogos del Sistema'),
        ('ver_catalogos', 'Catálogos del Sistema', 'Bitácora del Sistema'),
    ],
)
def test_navigation_shows_only_the_granted_parametrization_link(
    permission, visible_label, hidden_label
):
    app = create_app()

    rendered = _render_base_with_permissions(app, [permission])
    rendered_without_comments = re.sub(r'<!--.*?-->', '', rendered, flags=re.DOTALL)

    assert visible_label in rendered_without_comments
    assert hidden_label not in rendered_without_comments
