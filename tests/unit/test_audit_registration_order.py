from app import create_app, db
from app.blueprints.comunitario.controllers import formaciones

import pytest

pytestmark = pytest.mark.unit


class AuthenticatedUser:
    is_authenticated = True
    is_active = True
    id_usuario = 7
    nombre_usuario = 'audit-test'

    def get_id(self):
        return str(self.id_usuario)


class FakeFormacion:
    id_formacion = 31
    tipo_actividad = 'FORMACION'


class FakeFormacionQuery:
    def get_or_404(self, _registro_id):
        return FakeFormacion()


def test_formacion_delete_registers_audit_before_business_commit(monkeypatch):
    app = create_app()
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    events = []

    with app.app_context():
        monkeypatch.setattr(formaciones, 'verificar_permiso_dinamico', lambda _permiso: None)
        monkeypatch.setattr(formaciones.Formacion, 'query', FakeFormacionQuery())
        monkeypatch.setattr(db.session, 'add', lambda registro: events.append(('audit', registro)))
        monkeypatch.setattr(db.session, 'delete', lambda registro: events.append(('delete', registro)))
        monkeypatch.setattr(db.session, 'commit', lambda: events.append(('commit', None)))
        monkeypatch.setattr(
            formaciones.ServicioNotificacion, 'notificar_por_permiso',
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            formaciones.ServicioNotificacion, 'crear_aviso',
            lambda *args, **kwargs: None,
        )

        with app.test_request_context('/formaciones/eliminar/31', method='POST'):
            from flask_login import login_user

            login_user(AuthenticatedUser())
            response = formaciones.formacion_eliminar(31)

    assert response.status_code == 302
    assert [event[0] for event in events] == ['audit', 'delete', 'commit']
    registro = events[0][1]
    assert registro.modulo == 'formaciones'
    assert registro.registro_id == 31
    assert registro.accion == 'Eliminar'
    assert registro.detalle == 'Registro comunitario eliminado'
