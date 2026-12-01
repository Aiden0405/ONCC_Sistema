from datetime import date, datetime, timezone

import pytest

from app import create_app, db
from app.blueprints.comunitario.controllers import formaciones
from app.blueprints.core.controllers import divulgacion
from app.blueprints.monitoreo.controllers import actividades
from app.models.actividad import Actividad
from app.models.divulgacion import Divulgacion, Publicacion
from app.models.esquema_activo import (
    ComunidadActiva,
    EstadoActivo,
    FormacionActiva,
    InstitucionActiva,
    MunicipioActivo,
    NivelActivo,
    ParroquiaActiva,
)
from app.models.visita_portal import VisitaPortal

pytestmark = pytest.mark.integration


class IsolatedConfig:
    SECRET_KEY = 'test-secret-key'
    SQLALCHEMY_DATABASE_URI = 'sqlite://'
    SQLALCHEMY_BINDS = {'seguridad': 'sqlite://'}
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    TESTING = True


@pytest.fixture
def stats_client(monkeypatch):
    app = create_app(IsolatedConfig)
    app.config['LOGIN_DISABLED'] = True

    monkeypatch.setattr(actividades, 'verificar_permiso_dinamico', lambda _name: True)
    monkeypatch.setattr(formaciones, 'verificar_permiso_dinamico', lambda _name: True)
    monkeypatch.setattr(formaciones, 'has_permission', lambda _name: True)
    monkeypatch.setattr(divulgacion, 'verificar_permiso_dinamico', lambda _name: True)

    tables = [
        EstadoActivo.__table__,
        MunicipioActivo.__table__,
        ParroquiaActiva.__table__,
        ComunidadActiva.__table__,
        NivelActivo.__table__,
        InstitucionActiva.__table__,
        Actividad.__table__,
        FormacionActiva.__table__,
        Divulgacion.__table__,
        Publicacion.__table__,
        VisitaPortal.__table__,
    ]

    with app.app_context():
        db.metadata.create_all(bind=db.engine, tables=tables)
        db.session.execute(EstadoActivo.__table__.insert(), {
            'id_estado': 1,
            'nombre_estado': 'Lara',
        })
        db.session.execute(MunicipioActivo.__table__.insert(), {
            'id_municipio': 1,
            'id_estado': 1,
            'nombre_municipio': 'Iribarren',
        })
        db.session.execute(ParroquiaActiva.__table__.insert(), {
            'id_parroquia': 1,
            'id_municipio': 1,
            'nombre_parroquia': 'Catedral',
        })
        db.session.execute(ComunidadActiva.__table__.insert(), {
            'id_comunidad': 1,
            'id_parroquia': 1,
            'nombre_comunidad': 'Comunidad Demo',
        })
        db.session.execute(NivelActivo.__table__.insert(), {
            'id_nivel': 1,
            'nombre_nivel': 'Inicial',
            'descripcion': 'Nivel de prueba',
        })
        db.session.execute(Actividad.__table__.insert(), [
            {
                'id_actividad': 1,
                'fecha_actividad': date(2026, 1, 15),
                'tipo_actividad': 'FORMACION',
                'id_comunidad': 1,
                'id_nivel': 1,
                'poblacion': 12,
            },
            {
                'id_actividad': 2,
                'fecha_actividad': date(2026, 2, 15),
                'tipo_actividad': 'MONITOREO',
                'id_comunidad': 1,
                'id_nivel': 1,
                'poblacion': 4,
            },
        ])
        db.session.execute(FormacionActiva.__table__.insert(), {
            'id_formacion': 1,
            'nombre_formacion': 'Prevención comunitaria',
            'id_actividad': 1,
            'tipo_actividad': 'FORMACION',
            'tipo_destino': 'COMUNIDAD',
            'id_nivel': 1,
        })
        db.session.execute(Publicacion.__table__.insert(), [
            {
                'id_publicacion': 1,
                'id_usuario': 1,
                'tipo': 'Boletin',
                'titulo_publicacion': 'Aviso de prueba',
                'estado_publicacion': 'publicado',
                'fecha_publicacion': date(2026, 1, 15),
                'creado_en': datetime(2026, 1, 15, 10, 0),
                'publicado_en': datetime(2026, 1, 16, 10, 0),
            },
            {
                'id_publicacion': 2,
                'id_usuario': 1,
                'tipo': 'Informe',
                'titulo_publicacion': 'Borrador de prueba',
                'estado_publicacion': 'borrador',
                'fecha_publicacion': date(2026, 2, 15),
                'publicado_en': None,
                'creado_en': datetime(2026, 2, 15, 10, 0),
            },
        ])
        ahora = datetime.now(timezone.utc)
        db.session.execute(VisitaPortal.__table__.insert(), {
            'mes': ahora.strftime('%Y-%m'),
            'creado_en': ahora,
        })
        db.session.commit()
        yield app.test_client()
        db.session.remove()
        db.metadata.drop_all(bind=db.engine, tables=tables)


def test_module_statistics_pages_apply_date_filters_and_download_csv(stats_client):
    casos = [
        (
            '/actividades/estadisticas',
            'Actividades registradas',
            'Comunidad Demo',
            'estadisticas_actividades.csv',
            'MONITOREO',
        ),
        (
            '/formaciones/estadisticas',
            'Formaciones y sensibilizaciones',
            'Comunidad Demo',
            'estadisticas_formaciones_sensibilizaciones.csv',
            'MONITOREO',
        ),
        (
            '/admin/divulgacion/estadisticas',
            'Publicaciones creadas',
            'Boletin',
            'estadisticas_divulgacion.csv',
            'Informe',
        ),
    ]
    filtros = {'desde': '2026-01-01', 'hasta': '2026-01-31'}

    for path, etiqueta, contenido, nombre_csv, categoria_excluida in casos:
        response = stats_client.get(path, query_string=filtros)

        assert response.status_code == 200
        assert etiqueta.encode() in response.data
        assert contenido.encode() in response.data

        csv_response = stats_client.get(
            path,
            query_string={**filtros, 'formato': 'csv'},
        )
        assert csv_response.status_code == 200
        assert nombre_csv in csv_response.headers['Content-Disposition']
        assert categoria_excluida.encode() not in csv_response.data
