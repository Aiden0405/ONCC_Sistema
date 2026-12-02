from io import BytesIO
from types import SimpleNamespace

import pytest
from flask import get_flashed_messages
from flask_login import login_user
from werkzeug.exceptions import Forbidden
from werkzeug.datastructures import FileStorage

from app import create_app, db
from app.blueprints.comunitario.controllers import formaciones
from app.blueprints.monitoreo.controllers import actividades

pytestmark = pytest.mark.unit


class AuthenticatedUser:
    is_authenticated = True
    is_active = True
    id_usuario = 14
    nombre_usuario = 'operator'

    def get_id(self):
        return str(self.id_usuario)


def test_visible_community_record_types_follow_permissions(monkeypatch):
    allowed = {'ver_formaciones'}
    monkeypatch.setattr(
        formaciones,
        'has_permission',
        lambda permission: permission in allowed,
    )

    assert formaciones._tipos_permitidos('ver') == {'FORMACION'}

    allowed.add('ver_sensibilizaciones')
    assert formaciones._tipos_permitidos('ver') == {
        'FORMACION',
        'SENSIBILIZACION',
    }


def test_formation_only_operator_cannot_register_a_sensitization(monkeypatch):
    app = create_app()
    activity = SimpleNamespace(tipo_actividad='SENSIBILIZACION')
    form = SimpleNamespace(
        id_actividad=SimpleNamespace(data=8),
        validate_on_submit=lambda: True,
    )
    requested_permissions = []
    monkeypatch.setattr(formaciones, 'RegistroComunitarioForm', lambda: form)
    monkeypatch.setattr(formaciones, '_cargar_registro_choices', lambda *_args: [])
    monkeypatch.setattr(
        formaciones,
        'Institucion',
        SimpleNamespace(query=SimpleNamespace(all=lambda: [])),
    )
    empty_ordered_query = SimpleNamespace(
        order_by=lambda *_args: SimpleNamespace(all=lambda: [])
    )
    monkeypatch.setattr(
        formaciones,
        'Comunidad',
        SimpleNamespace(
            query=empty_ordered_query,
            nombre_comunidad=SimpleNamespace(asc=lambda: 'comunidad'),
        ),
    )
    monkeypatch.setattr(
        formaciones,
        'Nivel',
        SimpleNamespace(
            query=empty_ordered_query,
            nombre_nivel=SimpleNamespace(asc=lambda: 'nivel'),
        ),
    )
    monkeypatch.setattr(
        formaciones,
        'Actividad',
        SimpleNamespace(query=SimpleNamespace(get=lambda _id: activity)),
    )
    monkeypatch.setattr(
        formaciones,
        'has_permission',
        lambda permission: permission == 'registrar_formaciones',
    )

    def deny_sensitization(permission):
        requested_permissions.append(permission)
        raise Forbidden()

    monkeypatch.setattr(
        formaciones, 'verificar_permiso_dinamico', deny_sensitization
    )

    with app.test_request_context('/formaciones/nuevo', method='POST'):
        login_user(AuthenticatedUser())
        with pytest.raises(Forbidden):
            formaciones.formacion_nuevo()

    assert requested_permissions == ['registrar_sensibilizaciones']


def test_community_record_creation_requires_technician_assigned_to_activity(monkeypatch):
    activity = SimpleNamespace(
        id_actividad=8,
        tipo_actividad='SENSIBILIZACION',
        id_comunidad=20,
        id_nivel=3,
        tecnicos_asociados=[SimpleNamespace(id_tecnico=5)],
    )
    technician = SimpleNamespace(id_tecnico=5, nombres='Ana', apellidos='Pérez')
    monkeypatch.setattr(
        formaciones,
        'Actividad',
        SimpleNamespace(query=SimpleNamespace(get=lambda _id: activity)),
    )
    monkeypatch.setattr(
        formaciones,
        'Tecnico',
        SimpleNamespace(query=SimpleNamespace(get=lambda _id: technician)),
    )
    monkeypatch.setattr(formaciones.db.session, 'add', lambda _record: None)
    form = SimpleNamespace(
        id_actividad=SimpleNamespace(data=8),
        tecnico=SimpleNamespace(data=5),
        tipo_destino=SimpleNamespace(data='COMUNIDAD'),
        id_institucion=SimpleNamespace(data=0),
        nombre=SimpleNamespace(data='Prevención comunitaria'),
    )

    record = formaciones._registrar_registro_comunitario(form)

    assert record.tipo_actividad == 'SENSIBILIZACION'
    assert record.id_tecnico == 5
    assert record.id_institucion is None


def test_institution_destination_must_belong_to_activity_community(monkeypatch):
    institution = SimpleNamespace(id_institucion=11, id_comunidad=21)
    monkeypatch.setattr(
        formaciones,
        'Institucion',
        SimpleNamespace(query=SimpleNamespace(get=lambda _id: institution)),
    )

    with pytest.raises(ValueError, match='comunidad de la actividad'):
        formaciones._resolver_institucion_destino('INSTITUCION', 11, 20)


@pytest.mark.parametrize(
    ('record_type', 'permission', 'expected_module'),
    [
        ('FORMACION', 'cambiar_estado_formaciones', 'formaciones'),
        ('SENSIBILIZACION', 'cambiar_estado_sensibilizaciones', 'sensibilizaciones'),
    ],
)
def test_community_status_change_is_audited_for_correct_module(
    monkeypatch, record_type, permission, expected_module
):
    app = create_app()
    record = SimpleNamespace(id_formacion=42, tipo_actividad=record_type)
    audit_events = []
    commits = []
    requested_permissions = []
    monkeypatch.setattr(
        formaciones,
        'Formacion',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: record)),
    )
    monkeypatch.setattr(
        formaciones,
        'verificar_permiso_dinamico',
        lambda value: requested_permissions.append(value),
    )
    monkeypatch.setattr(
        formaciones.BitacoraService,
        'registrar',
        lambda *args: audit_events.append(args),
    )
    monkeypatch.setattr(db.session, 'commit', lambda: commits.append(True))

    with app.test_request_context(
        '/formaciones/cambiar_estado/42',
        method='POST',
        data={'estado': 'aprobado'},
    ):
        login_user(AuthenticatedUser())
        response = formaciones.formacion_cambiar_estado(42)

    assert response.status_code == 302
    assert requested_permissions == [permission]
    assert audit_events[0][:4] == (
        expected_module,
        42,
        'CambiarEstado',
        'aprobado',
    )
    assert commits == [True]


def test_invalid_community_status_is_not_saved(monkeypatch):
    app = create_app()
    record = SimpleNamespace(id_formacion=42, tipo_actividad='FORMACION')
    audit_events = []
    commits = []
    monkeypatch.setattr(
        formaciones,
        'Formacion',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: record)),
    )
    monkeypatch.setattr(formaciones, 'verificar_permiso_dinamico', lambda _value: None)
    monkeypatch.setattr(
        formaciones.BitacoraService,
        'registrar',
        lambda *args: audit_events.append(args),
    )
    monkeypatch.setattr(db.session, 'commit', lambda: commits.append(True))

    with app.test_request_context(
        '/formaciones/cambiar_estado/42',
        method='POST',
        data={'estado': 'inventado'},
    ):
        login_user(AuthenticatedUser())
        response = formaciones.formacion_cambiar_estado(42)

    assert response.status_code == 302
    assert audit_events == []
    assert commits == []


def test_activity_status_change_persists_only_allowed_values(monkeypatch):
    app = create_app()
    activity = SimpleNamespace(id_actividad=12)
    audit_events = []
    commits = []
    monkeypatch.setattr(
        actividades,
        'Actividad',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: activity)),
    )
    monkeypatch.setattr(actividades, 'verificar_permiso_dinamico', lambda _value: None)
    monkeypatch.setattr(
        actividades.BitacoraService,
        'registrar',
        lambda *args: audit_events.append(args),
    )
    monkeypatch.setattr(db.session, 'commit', lambda: commits.append(True))

    with app.test_request_context(
        '/actividades/12/estado',
        method='POST',
        data={'estado': 'Suspendida'},
    ):
        login_user(AuthenticatedUser())
        response = actividades.actividades_cambiar_estado(12)

    assert response.status_code == 302
    assert audit_events[0][:4] == (
        'actividades',
        12,
        'CambiarEstado',
        'Suspendida',
    )
    assert commits == [True]


def test_activity_uploads_use_unique_names_and_reject_unsupported_extensions(tmp_path):
    app = create_app()
    app.root_path = str(tmp_path)
    first = FileStorage(stream=BytesIO(b'%PDF-first'), filename='minutes.pdf')
    second = FileStorage(stream=BytesIO(b'%PDF-second'), filename='minutes.pdf')
    invalid = FileStorage(stream=BytesIO(b'not a pdf'), filename='minutes.exe')
    spoofed = FileStorage(stream=BytesIO(b'not a pdf'), filename='spoofed.pdf')

    with app.app_context():
        first_path = actividades._guardar_archivo(first, 'minutas')
        second_path = actividades._guardar_archivo(second, 'minutas')
        with pytest.raises(ValueError, match='formato permitido'):
            actividades._guardar_archivo(invalid, 'minutas')
        with pytest.raises(ValueError, match='contenido del archivo'):
            actividades._guardar_archivo(spoofed, 'minutas')

    assert first_path != second_path
    assert tmp_path.joinpath('static', *first_path.split('/')).exists()
    assert tmp_path.joinpath('static', *second_path.split('/')).exists()


def test_activity_history_status_ignores_non_status_audit_events(monkeypatch):
    class Column:
        def __init__(self, name):
            self.name = name

        def __eq__(self, value):
            return self.name, 'eq', value

        def in_(self, values):
            return self.name, 'in', tuple(values)

        def desc(self):
            return self.name, 'desc'

    class Query:
        def __init__(self):
            self.filters = []

        def filter(self, *criteria):
            self.filters.extend(criteria)
            return self

        def order_by(self, _ordering):
            return self

        def first(self):
            return SimpleNamespace(estado_nuevo='Planificada')

    query = Query()
    monkeypatch.setattr(
        actividades,
        'BitacoraTransaccion',
        SimpleNamespace(
            query=query,
            modulo=Column('modulo'),
            registro_id=Column('registro_id'),
            accion=Column('accion'),
            id=Column('id'),
        ),
    )

    assert actividades._obtener_estado_operativo(12) == 'Planificada'
    assert ('accion', 'in', ('creacion', 'edicion', 'CambiarEstado')) in query.filters


def test_activity_creation_rejects_overlong_description(monkeypatch):
    app = create_app()
    monkeypatch.setattr(actividades, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(actividades, '_cargar_tecnicos', lambda _form: None)
    monkeypatch.setattr(
        actividades,
        '_obtener_datos_geograficos',
        lambda: ([], [], [], [], []),
    )
    monkeypatch.setattr(
        actividades,
        'render_template',
        lambda *_args, **_kwargs: 'invalid form',
    )

    with app.test_request_context(
        '/actividades/nueva',
        method='POST',
        data={
            'fecha': '2026-06-08',
            'actividad': 'Visita comunitaria',
            'area': 'MONITOREO',
            'estado_actividad': 'Planificada',
            'id_comunidad': '1',
            'id_nivel': '1',
            'poblacion': '0',
            'descripcion': 'x' * 5001,
        },
    ):
        login_user(AuthenticatedUser())
        response = actividades.nueva()
        mensajes = get_flashed_messages(category_filter=['error'])

    assert response == 'invalid form'
    assert any('La descripción' in mensaje for mensaje in mensajes)


def test_community_edit_rejects_technician_not_assigned_to_source_activity(monkeypatch):
    app = create_app()
    activity = SimpleNamespace(
        id_comunidad=20,
        tecnicos_asociados=[SimpleNamespace(id_tecnico=5)],
    )
    record = SimpleNamespace(
        id_formacion=42,
        tipo_actividad='FORMACION',
        actividad=activity,
        nombre_formacion='Tema anterior||Técnico anterior',
    )
    monkeypatch.setattr(
        formaciones,
        'Formacion',
        SimpleNamespace(query=SimpleNamespace(get_or_404=lambda _id: record)),
    )
    monkeypatch.setattr(formaciones, 'verificar_permiso_dinamico', lambda _name: None)
    monkeypatch.setattr(
        formaciones,
        'Tecnico',
        SimpleNamespace(query=SimpleNamespace(
            get=lambda _id: pytest.fail('unassigned technician must be rejected first')
        )),
    )

    with app.test_request_context(
        '/formaciones/editar/42',
        method='POST',
        data={
            'edit_nombre_formacion': 'Tema nuevo',
            'edit_tecnico': '8',
            'edit_tipo_destino': 'COMUNIDAD',
            'edit_id_institucion': '0',
        },
    ):
        login_user(AuthenticatedUser())
        response = formaciones.formacion_editar(42)

    assert response.status_code == 302
    assert record.nombre_formacion == 'Tema anterior||Técnico anterior'


def test_community_history_pagination_supports_small_pages():
    app = create_app()
    records = [{'id': value} for value in range(1, 6)]

    with app.test_request_context('/formaciones?page=2&per_page=2'):
        page_records, pagination = formaciones._paginar_lista(records)

    assert [record['id'] for record in page_records] == [3, 4]
    assert pagination.total == 5
    assert pagination.pages == 3
    assert pagination.has_prev
    assert pagination.has_next


def test_community_history_pagination_clamps_page_and_page_size():
    app = create_app()
    records = [{'id': value} for value in range(1, 4)]

    with app.test_request_context('/formaciones?page=99&per_page=7'):
        page_records, pagination = formaciones._paginar_lista(records)

    assert [record['id'] for record in page_records] == [1, 2, 3]
    assert pagination.per_page == 8
    assert pagination.page == 1
    assert not pagination.has_prev
    assert not pagination.has_next


def test_activity_history_passes_validated_page_size_to_database(monkeypatch):
    app = create_app()
    pagination = SimpleNamespace(items=[], pages=2)
    calls = []

    class Query:
        def order_by(self, *_columns):
            return self

        def paginate(self, page, per_page, error_out):
            calls.append((page, per_page, error_out))
            return pagination

    monkeypatch.setattr(actividades, 'verificar_permiso_dinamico', lambda _permission: None)
    monkeypatch.setattr(
        actividades,
        'Actividad',
        SimpleNamespace(
            query=Query(),
            fecha_actividad=SimpleNamespace(desc=lambda: 'fecha'),
            id_actividad=SimpleNamespace(desc=lambda: 'id'),
        ),
    )
    empty_query = SimpleNamespace(
        order_by=lambda *_columns: SimpleNamespace(all=lambda: [])
    )
    monkeypatch.setattr(
        actividades,
        'Comunidad',
        SimpleNamespace(query=empty_query, nombre_comunidad=SimpleNamespace(asc=lambda: 'comunidad')),
    )
    monkeypatch.setattr(
        actividades,
        'Nivel',
        SimpleNamespace(query=empty_query, nombre_nivel=SimpleNamespace(asc=lambda: 'nivel')),
    )
    monkeypatch.setattr(
        actividades, 'render_template', lambda _template, **context: context
    )

    with app.test_request_context('/actividades/?page=99&per_page=3'):
        login_user(AuthenticatedUser())
        context = actividades.actividades_index()

    assert calls == [(99, 3, False), (2, 3, False)]
    assert context['pagination'] is pagination
