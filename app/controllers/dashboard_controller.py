from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.models.actividad import Actividad
from app.models.divulgacion import Publicacion
from app.models.esquema_activo import FormacionActiva
from app.models.geomatica import MapaRiesgo
from app.models.inventario import InventarioEquipo
from app.utils.authorization import has_full_access_role


dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/sistema')
@dashboard_bp.route('/dashboard')
@dashboard_bp.route('/monitoreo')
@login_required
def index():
    alcance_global = has_full_access_role(current_user.rol)
    if alcance_global:
        actividades_query = Actividad.query
        publicaciones_query = Publicacion.query
        formaciones_query = FormacionActiva.query
        mapas_query = MapaRiesgo.query
        inventario_query = InventarioEquipo.query
    else:
        usuario_id = current_user.id_usuario
        actividades_query = Actividad.query.filter(Actividad.id_usuario == usuario_id)
        publicaciones_query = Publicacion.query.filter(Publicacion.id_usuario == usuario_id)
        actividad_ids = actividades_query.with_entities(Actividad.id_actividad).scalar_subquery()
        formaciones_query = FormacionActiva.query.filter(FormacionActiva.id_actividad.in_(actividad_ids))
        mapas_query = MapaRiesgo.query.filter(MapaRiesgo.id_actividad.in_(actividad_ids))
        # Inventario no tiene FK de propietario; se filtra por el responsable registrado.
        responsable = (current_user.nombre_usuario or '').strip()
        inventario_query = InventarioEquipo.query.filter(
            or_(
                InventarioEquipo.responsable.ilike(f'%{responsable}%'),
                InventarioEquipo.responsable.ilike(f'%{current_user.correo}%'),
            )
        )

    actividades = actividades_query.order_by(
        Actividad.fecha_actividad.desc(), Actividad.id_actividad.desc()
    ).limit(5).all()
    total_actividades = actividades_query.count()

    mapa_estados = [
        {'nombre': 'Lara', 'lat': 10.073, 'lng': -69.322, 'color': '#16a34a', 'conteo': 0},
        {'nombre': 'Yaracuy', 'lat': 10.339, 'lng': -68.745, 'color': '#3b82f6', 'conteo': 0},
        {'nombre': 'Falcón', 'lat': 11.062, 'lng': -69.681, 'color': '#f59e0b', 'conteo': 0},
    ]

    modulos_operativos = {
        'inventario': inventario_query.count(),
        'mapas': mapas_query.count(),
        'actividades': total_actividades,
        'divulgacion': publicaciones_query.count(),
        'divulgacion_publicadas': publicaciones_query.filter_by(estado_publicacion='publicado').count(),
        'divulgacion_borradores': publicaciones_query.filter_by(estado_publicacion='borrador').count(),
        'comunidades': 0,
        'formaciones': formaciones_query.filter(FormacionActiva.tipo_actividad == 'FORMACION').count(),
        'sensibilizaciones': formaciones_query.filter(FormacionActiva.tipo_actividad == 'SENSIBILIZACION').count(),
    }

    resumen = {
        'inventario': modulos_operativos['inventario'],
        'mapas': modulos_operativos['mapas'],
        'formaciones': modulos_operativos['formaciones'],
        'sensibilizaciones': modulos_operativos['sensibilizaciones'],
        'divulgacion': modulos_operativos['divulgacion'],
    }

    return render_template(
        'dashboard.html',
        resumen=resumen,
        comunidades=[],
        actividades_recientes=actividades,
        mapa_estados=mapa_estados,
        modulos_operativos=modulos_operativos,
        alcance_global=alcance_global,
    )
