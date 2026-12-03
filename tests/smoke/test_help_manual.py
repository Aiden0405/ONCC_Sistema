import pytest

from app import create_app

pytestmark = pytest.mark.smoke


def test_user_manual_is_served_as_a_pdf():
    app = create_app()
    app.jinja_env.get_template('usuarios/ayuda.html')
    response = app.test_client().get(
        '/static/docs/Manual_de_Usuario_ONCC_Sistema.pdf'
    )

    assert response.status_code == 200
    assert response.mimetype == 'application/pdf'
    assert response.data.startswith(b'%PDF-')
