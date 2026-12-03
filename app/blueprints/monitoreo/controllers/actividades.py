# app/blueprints/monitoreo/controllers/actividades.py
import os
import io
import uuid
from collections import Counter
from datetime import datetime
from xml.sax.saxutils import escape

from flask import abort, current_app, flash, redirect, render_template, request, url_for, Response
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename
from sqlalchemy import text
from PIL import Image

from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from app import db
from app.blueprints.monitoreo import monitoreo_bp
from app.constants import ESTADOS_ACTIVIDAD
from app.models.actividad import Actividad, ActividadTecnico, Monitoreo, Imagenes, ImagenesActividad
from app.models.bitacora import BitacoraTransaccion
from app.models.tecnico import Tecnico
from app.models.esquema_activo import ComunidadActiva as Comunidad
from app.models.esquema_activo import NivelActivo as Nivel
from app.blueprints.core.forms import ActividadForm
from app.services.notificacion import ServicioNotificacion
from app.services.bitacora_service import BitacoraService
from app.services.reportes import (
    crear_distribucion,
    filas_csv_estadisticas,
    parse_periodo,
    respuesta_csv,
)
from app.utils.authorization import verificar_permiso_dinamico
from app.utils.validation import normalize_text, parse_positive_int


def _guardar_archivo(archivo, carpeta):
    if not archivo or not archivo.filename:
        return None

    nombre_archivo = secure_filename(archivo.filename)
    extensiones = {
        'minutas': {'pdf'},
        'fotos_actividad': {'jpg', 'jpeg', 'png', 'webp'},
    }.get(carpeta, set())
    if not nombre_archivo or '.' not in nombre_archivo or nombre_archivo.rsplit('.', 1)[1].lower() not in extensiones:
        raise ValueError('El archivo no tiene un formato permitido para este campo.')
    extension = nombre_archivo.rsplit('.', 1)[1].lower()
    try:
        if carpeta == 'minutas':
            contenido_valido = archivo.stream.read(5) == b'%PDF-'
        else:
            with Image.open(archivo.stream) as imagen:
                imagen.verify()
            contenido_valido = True
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise ValueError('El contenido del archivo no es válido para su formato.') from error
    finally:
        archivo.stream.seek(0)
    if not contenido_valido:
        raise ValueError('El contenido del archivo no es válido para su formato.')

    nombre_archivo = f'{uuid.uuid4().hex}.{extension}'
    destino = os.path.join(current_app.root_path, 'static', 'uploads', carpeta)
    os.makedirs(destino, exist_ok=True)
    ruta_completa = os.path.join(destino, nombre_archivo)
    archivo.save(ruta_completa)
    return os.path.join('uploads', carpeta, nombre_archivo).replace('\\', '/')


def _cargar_tecnicos(form):
    tecnicos = Tecnico.query.order_by(Tecnico.apellidos.asc(), Tecnico.nombres.asc()).all()
    form.tecnico_responsable.choices = [(0, 'Seleccione el analista/técnico...')]

    if tecnicos:
        form.tecnico_responsable.choices.extend(
            (tecnico.id_tecnico, f"{tecnico.nombres} {tecnico.apellidos}")
            for tecnico in tecnicos
        )
    else:
        form.tecnico_responsable.choices = [(0, 'No hay técnicos registrados')]


def _obtener_estado_operativo(actividad_id):
    ultima_bitacora = (
        BitacoraTransaccion.query
        .filter(
            BitacoraTransaccion.modulo == 'actividades',
            BitacoraTransaccion.registro_id == actividad_id,
            BitacoraTransaccion.accion.in_(
                ('creacion', 'edicion', 'CambiarEstado')
            ),
        )
        .order_by(BitacoraTransaccion.id.desc())
        .first()
    )
    if ultima_bitacora and ultima_bitacora.estado_nuevo in ESTADOS_ACTIVIDAD:
        return ultima_bitacora.estado_nuevo
    return 'Completado'


def _obtener_datos_geograficos():
    """Consulta jerárquica para alimentar los desplegables en cascada."""
    estados = db.session.execute(text("SELECT id_estado, nombre_estado FROM estado ORDER BY nombre_estado ASC;")).fetchall()
    municipios = db.session.execute(text("SELECT id_municipio, id_estado, nombre_municipio FROM municipio ORDER BY nombre_municipio ASC;")).fetchall()
    parroquias = db.session.execute(text("SELECT id_parroquia, id_municipio, nombre_parroquia FROM parroquia ORDER BY nombre_parroquia ASC;")).fetchall()
    
    comunidades = db.session.query(Comunidad).join(Comunidad.parroquia).order_by(Comunidad.nombre_comunidad.asc()).all()
    niveles = Nivel.query.order_by(Nivel.nombre_nivel.asc()).all()
    
    return estados, municipios, parroquias, comunidades, niveles


# ==============================================================================
# 1. READ (HISTORIAL DE ACTIVIDADES Y REPORTES)
# ==============================================================================
@monitoreo_bp.route('/actividades/')
@login_required
def actividades_index():
    verificar_permiso_dinamico('ver_actividades')
    per_page = request.args.get('per_page', 8, type=int)
    if per_page not in {2, 3, 8}:
        per_page = 8
    page = max(request.args.get('page', 1, type=int), 1)
    query = Actividad.query.order_by(
        Actividad.fecha_actividad.desc(),
        Actividad.id_actividad.desc(),
    )
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    if page > max(pagination.pages, 1):
        page = max(pagination.pages, 1)
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    actividades = pagination.items
    
    for act in actividades:
        act.estado_operativo_real = _obtener_estado_operativo(act.id_actividad)

        if act.comunidad and act.comunidad.parroquia:
            act.parroquia_nombre = act.comunidad.parroquia.nombre_parroquia
            if act.comunidad.parroquia.municipio:
                act.municipio_nombre = act.comunidad.parroquia.municipio.nombre_municipio
                if act.comunidad.parroquia.municipio.estado:
                    act.estado_geo_nombre = act.comunidad.parroquia.municipio.estado.nombre_estado
                else:
                    act.estado_geo_nombre = 'Lara'
            else:
                act.municipio_nombre = 'Iribarren'
                act.estado_geo_nombre = 'Lara'
        else:
            act.parroquia_nombre = 'Catedral'
            act.municipio_nombre = 'Iribarren'
            act.estado_geo_nombre = 'Lara'

    comunidades = Comunidad.query.order_by(Comunidad.nombre_comunidad.asc()).all()
    niveles = Nivel.query.order_by(Nivel.nombre_nivel.asc()).all()

    return render_template(
        'actividades/index.html', 
        actividades=actividades, 
        comunidades=comunidades,
        niveles=niveles,
        pagination=pagination,
        per_page_options=(2, 3, 8),
    )


@monitoreo_bp.route('/actividades/estadisticas')
@login_required
def actividades_estadisticas():
    verificar_permiso_dinamico('reportes_actividades')
    formato = request.args.get('formato')
    tipo = request.args.get('tipo', '').strip()
    comunidad_raw = request.args.get('comunidad', '').strip()

    tipos = {
        'MONITOREO': 'Monitoreo',
        'FORMACION': 'Formación',
        'SENSIBILIZACION': 'Sensibilización',
    }

    try:
        desde, hasta = parse_periodo(
            request.args.get('desde', '').strip(),
            request.args.get('hasta', '').strip(),
        )
        if tipo and tipo not in tipos:
            raise ValueError('El tipo de actividad seleccionado no es válido.')
        try:
            comunidad_id = int(comunidad_raw) if comunidad_raw else None
        except ValueError as error:
            raise ValueError('La comunidad seleccionada no es válida.') from error
        if comunidad_id is not None and comunidad_id <= 0:
            raise ValueError('La comunidad seleccionada no es válida.')
    except ValueError as error:
        if formato == 'csv':
            abort(400, description=str(error))
        flash(str(error), 'error')
        desde, hasta, tipo, comunidad_id = None, None, '', None

    condiciones = []
    if desde:
        condiciones.append(Actividad.fecha_actividad >= desde)
    if hasta:
        condiciones.append(Actividad.fecha_actividad <= hasta)
    if tipo:
        condiciones.append(Actividad.tipo_actividad == tipo)
    if comunidad_id:
        condiciones.append(Actividad.id_comunidad == comunidad_id)

    consulta = Actividad.query
    for condicion in condiciones:
        consulta = consulta.filter(condicion)

    cantidad_total = consulta.count()
    participaciones = (
        consulta.with_entities(db.func.coalesce(db.func.sum(Actividad.poblacion), 0))
        .scalar()
        or 0
    )
    por_tipo = (
        consulta.with_entities(
            Actividad.tipo_actividad,
            db.func.count(Actividad.id_actividad),
            db.func.coalesce(db.func.sum(Actividad.poblacion), 0),
        )
        .group_by(Actividad.tipo_actividad)
        .order_by(db.func.count(Actividad.id_actividad).desc())
        .all()
    )

    consulta_comunidades = db.session.query(
        Comunidad.nombre_comunidad,
        db.func.count(Actividad.id_actividad),
        db.func.coalesce(db.func.sum(Actividad.poblacion), 0),
    ).join(Actividad, Actividad.id_comunidad == Comunidad.id_comunidad)
    if condiciones:
        consulta_comunidades = consulta_comunidades.filter(*condiciones)
    por_comunidad = (
        consulta_comunidades
        .group_by(Comunidad.id_comunidad, Comunidad.nombre_comunidad)
        .order_by(db.func.count(Actividad.id_actividad).desc())
        .limit(10)
        .all()
    )
    comunidades_total = consulta.with_entities(Actividad.id_comunidad).distinct().count()

    meses = Counter(
        fecha.strftime('%Y-%m')
        for (fecha,) in consulta.with_entities(Actividad.fecha_actividad).all()
        if fecha
    )
    distribuciones = [
        crear_distribucion(
            'Actividades por tipo',
            [
                (
                    tipos.get(nombre, nombre),
                    cantidad,
                    f'{poblacion} participaciones reportadas',
                )
                for nombre, cantidad, poblacion in por_tipo
            ],
        ),
        crear_distribucion(
            'Comunidades con más actividades',
            [
                (nombre, cantidad, f'{poblacion} participaciones reportadas')
                for nombre, cantidad, poblacion in por_comunidad
            ],
        ),
        crear_distribucion(
            'Actividades por mes',
            [(mes, cantidad, '') for mes, cantidad in sorted(meses.items())],
        ),
    ]
    metricas = [
        {
            'etiqueta': 'Actividades registradas',
            'cantidad': cantidad_total,
            'detalle': 'Según el período y los filtros seleccionados.',
        },
        {
            'etiqueta': 'Participaciones reportadas',
            'cantidad': participaciones,
            'detalle': 'Suma del campo población en las actividades.',
        },
        {
            'etiqueta': 'Comunidades atendidas',
            'cantidad': comunidades_total,
            'detalle': 'Se muestran hasta diez comunidades en el desglose.',
        },
    ]

    filtros = {
        'desde': desde.isoformat() if desde else '',
        'hasta': hasta.isoformat() if hasta else '',
        'tipo': tipo,
        'comunidad': str(comunidad_id or ''),
    }
    if formato == 'csv':
        return respuesta_csv(
            'estadisticas_actividades.csv',
            ['Sección', 'Categoría', 'Cantidad', 'Detalle'],
            filas_csv_estadisticas(metricas, distribuciones),
        )

    comunidades = Comunidad.query.order_by(Comunidad.nombre_comunidad.asc()).all()
    query_csv = dict(filtros)
    query_csv['formato'] = 'csv'
    return render_template(
        'reportes/estadisticas.html',
        titulo='Estadísticas de Actividades',
        descripcion='Resumen de actividades, participaciones reportadas y comunidades atendidas.',
        endpoint=request.endpoint,
        volver_endpoint='monitoreo.actividades_index',
        csv_url=url_for('monitoreo.actividades_estadisticas', **query_csv),
        filtros=filtros,
        selectores=[
            {
                'nombre': 'tipo',
                'etiqueta': 'Tipo de actividad',
                'opciones': [
                    {'valor': valor, 'etiqueta': etiqueta}
                    for valor, etiqueta in tipos.items()
                ],
            },
            {
                'nombre': 'comunidad',
                'etiqueta': 'Comunidad',
                'opciones': [
                    {
                        'valor': str(comunidad.id_comunidad),
                        'etiqueta': comunidad.nombre_comunidad,
                    }
                    for comunidad in comunidades
                ],
            },
        ],
        metricas=metricas,
        distribuciones=distribuciones,
        notas=[
            'Las participaciones son la suma de registros de población; no representan personas únicas.',
        ],
        periodo_texto='Rango aplicado: {} a {}.'.format(
            filtros['desde'] or 'inicio',
            filtros['hasta'] or 'hoy',
        ),
    )


@monitoreo_bp.route('/actividades/reporte')
@login_required
def actividades_reporte():
    verificar_permiso_dinamico('reportes_actividades')
    actividades = Actividad.query.order_by(Actividad.fecha_actividad.desc()).all()
    
    ids_param = request.args.get('ids')
    if ids_param:
        id_list = [int(x) for x in ids_param.split(',') if x.strip().isdigit()]
        if id_list:
            actividades = [a for a in actividades if a.id_actividad in id_list]

    tipo_filtro = request.args.get('tipo', '').strip()
    desde = request.args.get('desde', '').strip()
    hasta = request.args.get('hasta', '').strip()
    comunidad_id = request.args.get('comunidad', type=int)
    nivel_id = request.args.get('nivel', type=int)

    def coincide(act):
        fecha_str = str(act.fecha_actividad) if act.fecha_actividad else ''

        return (
            (not tipo_filtro or act.tipo_actividad == tipo_filtro)
            and (not comunidad_id or act.id_comunidad == comunidad_id)
            and (not nivel_id or act.id_nivel == nivel_id)
            and (not desde or (fecha_str and fecha_str >= desde))
            and (not hasta or (fecha_str and fecha_str <= hasta))
        )

    actividades_finales = [a for a in actividades if coincide(a)]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=25, leftMargin=25, topMargin=25, bottomMargin=25)
    elements = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=15, textColor=colors.HexColor('#16a34a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('SubTitleStyle', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor('#6b7280'), spaceAfter=12)
    
    header_cell_style = ParagraphStyle('HeaderCell', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8, textColor=colors.whitesmoke)
    body_cell_style = ParagraphStyle('BodyCell', parent=styles['Normal'], fontName='Helvetica', fontSize=7.5, textColor=colors.HexColor('#374151'))
    
    elements.append(Paragraph("Reporte Consolidado de Despliegues y Actividades", title_style))
    elements.append(Paragraph(f"Generado por: {current_user.correo} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    
    headers = [
        Paragraph("ID", header_cell_style),
        Paragraph("Fecha", header_cell_style),
        Paragraph("Área / Tipo", header_cell_style),
        Paragraph("Nombre de la Actividad", header_cell_style),
        Paragraph("Estatus", header_cell_style),
        Paragraph("Técnico Asignado", header_cell_style),
        Paragraph("Comunidad / Ubicación", header_cell_style)
    ]
    
    table_data = [headers]
    
    for act in actividades_finales:
        nombre_act = "Jornada General"
        if act.monitoreo and act.monitoreo.nombre_monitoreo:
            nombre_act = act.monitoreo.nombre_monitoreo
        elif hasattr(act, 'mapa_riesgo') and act.mapa_riesgo and hasattr(act.mapa_riesgo, 'nombre_mapa'):
            nombre_act = act.mapa_riesgo.nombre_mapa
        elif hasattr(act, 'formacion_activa_rel') and act.formacion_activa_rel and hasattr(act.formacion_activa_rel, 'tema_real'):
            nombre_act = act.formacion_activa_rel.tema_real
        elif hasattr(act, 'sensibilizacion_activa_rel') and act.sensibilizacion_activa_rel and hasattr(act.sensibilizacion_activa_rel, 'campana_real'):
            nombre_act = act.sensibilizacion_activa_rel.campana_real
        elif hasattr(act, 'descripcion') and act.descripcion:
            nombre_act = act.descripcion

        estatus = _obtener_estado_operativo(act.id_actividad)

        tecnico_txt = "Sin asignar"
        if act.tecnicos_asociados:
            t = act.tecnicos_asociados[0].tecnico
            tecnico_txt = f"{t.nombres} {t.apellidos}"
        elif hasattr(act, 'formacion_activa_rel') and act.formacion_activa_rel and hasattr(act.formacion_activa_rel, 'tecnico_real'):
            tecnico_txt = act.formacion_activa_rel.tecnico_real
        elif hasattr(act, 'sensibilizacion_activa_rel') and act.sensibilizacion_activa_rel and hasattr(act.sensibilizacion_activa_rel, 'facilitador_real'):
            tecnico_txt = act.sensibilizacion_activa_rel.facilitador_real

        comunidad_txt = act.comunidad.nombre_comunidad if act.comunidad else "Comunidad Central"

        table_data.append([
            Paragraph(f"#{act.id_actividad}", body_cell_style),
            Paragraph(escape(str(act.fecha_actividad)) if act.fecha_actividad else 'N/D', body_cell_style),
            Paragraph(escape(str(act.tipo_actividad)), body_cell_style),
            Paragraph(escape(str(nombre_act)), body_cell_style),
            Paragraph(escape(str(estatus)), body_cell_style),
            Paragraph(escape(str(tecnico_txt)), body_cell_style),
            Paragraph(escape(str(comunidad_txt)), body_cell_style)
        ])
        
    t = Table(table_data, colWidths=[40, 70, 95, 230, 80, 110, 117])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#16a34a')),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 5),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#f9fafb')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('TOPPADDING', (0, 1), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
    ]))
    
    elements.append(t)
    doc.build(elements)
    buffer.seek(0)
    
    return Response(buffer, mimetype='application/pdf', headers={'Content-Disposition': 'inline; filename=reporte_actividades.pdf'})


# ==============================================================================
# 2. CREATE (NUEVA ACTIVIDAD)
# ==============================================================================
@monitoreo_bp.route('/actividades/nueva', methods=['GET', 'POST'])
@login_required
def nueva():
    verificar_permiso_dinamico('registrar_actividades')
    form = ActividadForm()
    _cargar_tecnicos(form)
    
    estados, municipios, parroquias, comunidades, niveles = _obtener_datos_geograficos()
    
    if request.method == 'POST':
        fecha = request.form.get('fecha', '').strip()
        nombre_actividad = request.form.get('actividad', '').strip()
        area = request.form.get('area', 'MONITOREO').strip()
        estado_operativo = request.form.get('estado_actividad', 'Planificada')
        
        try:
            id_tecnico = int(form.tecnico_responsable.data or 0)
        except (ValueError, TypeError):
            id_tecnico = 0

        try:
            nombre_actividad = normalize_text(nombre_actividad, max_length=180, field='El nombre de la actividad')
            fecha_actividad = datetime.strptime(fecha, '%Y-%m-%d').date()
            descripcion = normalize_text(
                request.form.get('descripcion', ''),
                min_length=0,
                max_length=5000,
                field='La descripción',
            )
            acuerdos = normalize_text(
                request.form.get('acuerdos', ''),
                min_length=0,
                max_length=5000,
                field='Los acuerdos',
            )
            comunidad_id = parse_positive_int(request.form.get('id_comunidad'), field='La comunidad')
            nivel_id = parse_positive_int(request.form.get('id_nivel'), field='El nivel')
            poblacion = int(request.form.get('poblacion', 0) or 0)
            if poblacion < 0 or poblacion > 100000000:
                raise ValueError('La población debe ser un número entre 0 y 100000000.')
            if area not in {'MAPA_RIESGO', 'MONITOREO', 'FORMACION', 'SENSIBILIZACION'}:
                raise ValueError('El área seleccionada no es válida.')
            if estado_operativo not in ESTADOS_ACTIVIDAD:
                raise ValueError('El estado operativo seleccionado no es válido.')
            if not Tecnico.query.get(id_tecnico):
                raise ValueError('Debe seleccionar un técnico responsable válido.')
            if not Comunidad.query.get(comunidad_id) or not Nivel.query.get(nivel_id):
                raise ValueError('La comunidad o el nivel seleccionado no existe.')
        except (ValueError, TypeError) as error:
            flash(str(error) or 'Debe completar los campos obligatorios de la actividad.', 'error')
            return render_template('actividades/formulario.html', form=form, estados=estados, municipios=municipios, parroquias=parroquias, comunidades=comunidades, niveles=niveles)

        try:
            user_id = getattr(current_user, 'id_usuario', None) or getattr(current_user, 'id', 1)
            archivos_subidos = 0

            nueva_actividad = Actividad(
                fecha_actividad=fecha_actividad,
                tipo_actividad=area,
                id_comunidad=comunidad_id,
                id_nivel=nivel_id,
                id_usuario=user_id,
                descripcion=nombre_actividad if area == 'MAPA_RIESGO' else (request.form.get('descripcion', '').strip() or None),
                poblacion=poblacion,
                acuerdos=acuerdos or None,
            )

            minuta_pdf = _guardar_archivo(request.files.get('minuta_archivo'), 'minutas')
            if minuta_pdf:
                nueva_actividad.minuta_archivo = minuta_pdf
                archivos_subidos += 1

            db.session.add(nueva_actividad)
            db.session.flush()

            if id_tecnico > 0:
                db.session.add(ActividadTecnico(id_actividad=nueva_actividad.id_actividad, id_tecnico=id_tecnico))

            if nueva_actividad.tipo_actividad == 'MONITOREO':
                db.session.add(Monitoreo(
                    id_actividad=nueva_actividad.id_actividad, 
                    nombre_monitoreo=nombre_actividad, 
                    tipo_actividad='MONITOREO'
                ))

            for foto in request.files.getlist('fotos_archivos'):
                ruta_foto = _guardar_archivo(foto, 'fotos_actividad')
                if ruta_foto:
                    archivos_subidos += 1
                    rutas_fotos = [ruta for ruta in (nueva_actividad.fotos_archivos or '').split(', ') if ruta]
                    rutas_fotos.append(ruta_foto)
                    nueva_actividad.fotos_archivos = ', '.join(rutas_fotos)
                    nueva_img = Imagenes(url_imagen=ruta_foto, nombre_imagen=os.path.basename(ruta_foto), fecha_imagen=datetime.utcnow().date())
                    db.session.add(nueva_img)
                    db.session.flush()
                    db.session.add(ImagenesActividad(id_imagen=nueva_img.id_imagen, id_actividad=nueva_actividad.id_actividad))

            BitacoraService.registrar(
                'actividades', nueva_actividad.id_actividad, 'creacion',
                estado_operativo, getattr(current_user, 'nombre_usuario', 'Usuario Activo'),
                f'Actividad {nueva_actividad.tipo_actividad} registrada en {estado_operativo}'
            )
            if archivos_subidos:
                BitacoraService.registrar(
                    'actividades', nueva_actividad.id_actividad, 'CargarArchivo',
                    None, getattr(current_user, 'nombre_usuario', 'Usuario Activo'),
                    f'Se adjuntaron {archivos_subidos} archivo(s) a la actividad'
                )

            db.session.commit()
            mensaje = f'Se registró la actividad #{nueva_actividad.id_actividad}.'
            ServicioNotificacion.notificar_por_permiso('gestionar_actividades', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Actividades')
            if id_tecnico > 0:
                tecnico = Tecnico.query.get(id_tecnico)
                if tecnico and tecnico.id_usuario:
                    ServicioNotificacion.crear_aviso(id_usuario=tecnico.id_usuario, mensaje=f'Se te asignó la actividad #{nueva_actividad.id_actividad}.', categoria='Actividades')
            flash('Actividad registrada exitosamente.', 'success')
            return redirect(url_for('monitoreo.actividades_index'))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo registrar la actividad.')
            flash('No se pudo registrar la actividad. Revise los datos e intente nuevamente.', 'error')

    return render_template('actividades/formulario.html', form=form, actividad_obj=None, estados=estados, municipios=municipios, parroquias=parroquias, comunidades=comunidades, niveles=niveles)


# ==============================================================================
# 3. UPDATE (EDITAR ACTIVIDAD)
# ==============================================================================
@monitoreo_bp.route('/actividades/<int:actividad_id>/editar', methods=['GET', 'POST'])
@login_required
def editar(actividad_id):
    verificar_permiso_dinamico('editar_actividades')
    actividad_obj = Actividad.query.get_or_404(actividad_id)
    form = ActividadForm()
    _cargar_tecnicos(form)

    estados, municipios, parroquias, comunidades, niveles = _obtener_datos_geograficos()

    if request.method == 'POST':
        try:
            archivos_subidos = 0
            with db.session.no_autoflush:
                fecha_str = request.form.get('fecha', '').strip()
                if not fecha_str:
                    raise ValueError('La fecha de actividad es obligatoria.')
                fecha_actividad = datetime.strptime(fecha_str, '%Y-%m-%d').date()
                nombre_actividad = request.form.get('actividad', '').strip()
                if nombre_actividad:
                    nombre_actividad = normalize_text(
                        nombre_actividad,
                        max_length=180,
                        field='El nombre de la actividad',
                    )
                descripcion = normalize_text(
                    request.form.get('descripcion', ''),
                    min_length=0,
                    max_length=5000,
                    field='La descripción',
                )
                acuerdos = normalize_text(
                    request.form.get('acuerdos', ''),
                    min_length=0,
                    max_length=5000,
                    field='Los acuerdos',
                )

                area_nueva = request.form.get('area', 'MONITOREO').strip()
                if area_nueva not in {'MAPA_RIESGO', 'MONITOREO', 'FORMACION', 'SENSIBILIZACION'}:
                    raise ValueError('El área seleccionada no es válida.')

                if (
                    actividad_obj.formacion_activa_rel
                    and actividad_obj.formacion_activa_rel.tipo_actividad != area_nueva
                ):
                    raise ValueError('No se puede cambiar el área de una actividad ya vinculada a formación o sensibilización.')
                if actividad_obj.monitoreo and area_nueva != 'MONITOREO':
                    raise ValueError('No se puede cambiar el área de una actividad que ya tiene un registro de monitoreo.')

                comunidad_id = parse_positive_int(
                    request.form.get('id_comunidad'), field='La comunidad'
                )
                nivel_id = parse_positive_int(
                    request.form.get('id_nivel'), field='El nivel'
                )
                comunidad = Comunidad.query.get(comunidad_id)
                nivel = Nivel.query.get(nivel_id)
                if not comunidad or not nivel:
                    raise ValueError('La comunidad o el nivel seleccionado no existe.')
                registro_comunitario = actividad_obj.formacion_activa_rel
                if (
                    registro_comunitario
                    and registro_comunitario.tipo_destino == 'INSTITUCION'
                    and (
                        not registro_comunitario.institucion
                        or registro_comunitario.institucion.id_comunidad != comunidad_id
                    )
                ):
                    raise ValueError('La institución vinculada no pertenece a la comunidad seleccionada.')

                estado_operativo = request.form.get('estado_actividad', 'Planificada')
                if estado_operativo not in ESTADOS_ACTIVIDAD:
                    raise ValueError('El estado operativo seleccionado no es válido.')

                actividad_obj.fecha_actividad = fecha_actividad
                actividad_obj.tipo_actividad = area_nueva

                actividad_obj.id_comunidad = comunidad_id
                actividad_obj.id_nivel = nivel_id
                if registro_comunitario:
                    registro_comunitario.id_nivel = nivel_id
                actividad_obj.descripcion = descripcion or None
                actividad_obj.poblacion = int(request.form.get('poblacion', 0) or 0)
                if actividad_obj.poblacion < 0 or actividad_obj.poblacion > 100000000:
                    raise ValueError('La población debe ser un número entre 0 y 100000000.')
                actividad_obj.acuerdos = acuerdos or None

                if nombre_actividad:
                    if actividad_obj.tipo_actividad == 'MONITOREO':
                        if actividad_obj.monitoreo:
                            actividad_obj.monitoreo.nombre_monitoreo = nombre_actividad
                            actividad_obj.monitoreo.tipo_actividad = 'MONITOREO'
                        else:
                            db.session.add(Monitoreo(
                                id_actividad=actividad_obj.id_actividad, 
                                nombre_monitoreo=nombre_actividad, 
                                tipo_actividad='MONITOREO'
                            ))
                    elif actividad_obj.tipo_actividad == 'MAPA_RIESGO':
                        actividad_obj.descripcion = nombre_actividad
                    elif actividad_obj.tipo_actividad == 'FORMACION':
                        if hasattr(actividad_obj, 'formacion_activa_rel') and actividad_obj.formacion_activa_rel:
                            tecnico_previo = getattr(actividad_obj.formacion_activa_rel, 'tecnico_real', '')
                            actividad_obj.formacion_activa_rel.nombre_formacion = f"{nombre_actividad}||{tecnico_previo}"
                        else:
                            actividad_obj.descripcion = nombre_actividad
                    elif actividad_obj.tipo_actividad == 'SENSIBILIZACION':
                        if hasattr(actividad_obj, 'sensibilizacion_activa_rel') and actividad_obj.sensibilizacion_activa_rel:
                            facilitador_previo = getattr(actividad_obj.sensibilizacion_activa_rel, 'facilitador_real', '')
                            actividad_obj.sensibilizacion_activa_rel.nombre_sensibilizacion = f"{nombre_actividad}||{facilitador_previo}"
                        else:
                            actividad_obj.descripcion = nombre_actividad

                nueva_minuta = _guardar_archivo(request.files.get('minuta_archivo'), 'minutas')
                if nueva_minuta:
                    actividad_obj.minuta_archivo = nueva_minuta
                    archivos_subidos += 1

                try:
                    id_tecnico = int(form.tecnico_responsable.data or 0)
                except (ValueError, TypeError):
                    id_tecnico = 0

                if not Tecnico.query.get(id_tecnico):
                    raise ValueError('Debe seleccionar un técnico responsable válido.')
                ActividadTecnico.query.filter_by(id_actividad=actividad_obj.id_actividad).delete()
                db.session.add(ActividadTecnico(id_actividad=actividad_obj.id_actividad, id_tecnico=id_tecnico))
                if registro_comunitario:
                    tecnico = Tecnico.query.get(id_tecnico)
                    registro_comunitario.id_tecnico = id_tecnico
                    registro_comunitario.nombre_formacion = (
                        f'{registro_comunitario.tema_real}||{tecnico.nombres} {tecnico.apellidos}'
                    )

                for foto in request.files.getlist('fotos_archivos'):
                    ruta_foto = _guardar_archivo(foto, 'fotos_actividad')
                    if ruta_foto:
                        archivos_subidos += 1
                        rutas_fotos = [ruta for ruta in (actividad_obj.fotos_archivos or '').split(', ') if ruta]
                        rutas_fotos.append(ruta_foto)
                        actividad_obj.fotos_archivos = ', '.join(rutas_fotos)
                        nueva_img = Imagenes(url_imagen=ruta_foto, nombre_imagen=os.path.basename(ruta_foto), fecha_imagen=datetime.utcnow().date())
                        db.session.add(nueva_img)
                        db.session.flush()
                        db.session.add(ImagenesActividad(id_imagen=nueva_img.id_imagen, id_actividad=actividad_obj.id_actividad))

                BitacoraService.registrar(
                    'actividades', actividad_obj.id_actividad, 'edicion',
                    estado_operativo, getattr(current_user, 'nombre_usuario', 'Usuario Activo'),
                    f'Actividad {actividad_obj.tipo_actividad} actualizada a {estado_operativo}'
                )
                if archivos_subidos:
                    BitacoraService.registrar(
                        'actividades', actividad_obj.id_actividad, 'CargarArchivo',
                        None, getattr(current_user, 'nombre_usuario', 'Usuario Activo'),
                        f'Se adjuntaron {archivos_subidos} archivo(s) a la actividad'
                    )

            db.session.commit()
            mensaje = f'Se actualizó la actividad #{actividad_obj.id_actividad}.'
            ServicioNotificacion.notificar_por_permiso('gestionar_actividades', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Actividades')
            if id_tecnico > 0:
                tecnico = Tecnico.query.get(id_tecnico)
                if tecnico and tecnico.id_usuario:
                    ServicioNotificacion.crear_aviso(id_usuario=tecnico.id_usuario, mensaje=f'Se te asignó la actividad #{actividad_obj.id_actividad}.', categoria='Actividades')
            flash('Actividad actualizada exitosamente.', 'success')
            return redirect(url_for('monitoreo.actividades_index'))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo actualizar la actividad.')
            flash('No se pudo actualizar la actividad. Revise los datos e intente nuevamente.', 'error')

    # PRECARGA EN GET
    if actividad_obj.monitoreo:
        actividad_obj.nombre_formulario = actividad_obj.monitoreo.nombre_monitoreo
    elif hasattr(actividad_obj, 'mapa_riesgo') and actividad_obj.mapa_riesgo and hasattr(actividad_obj.mapa_riesgo, 'nombre_mapa'):
        actividad_obj.nombre_formulario = actividad_obj.mapa_riesgo.nombre_mapa
    elif hasattr(actividad_obj, 'formacion_activa_rel') and actividad_obj.formacion_activa_rel:
        actividad_obj.nombre_formulario = actividad_obj.formacion_activa_rel.tema_real
    elif hasattr(actividad_obj, 'sensibilizacion_activa_rel') and actividad_obj.sensibilizacion_activa_rel:
        actividad_obj.nombre_formulario = actividad_obj.sensibilizacion_activa_rel.campana_real
    else:
        actividad_obj.nombre_formulario = actividad_obj.descripcion or "Actividad General"

    if actividad_obj.tecnicos_asociados:
        form.tecnico_responsable.data = actividad_obj.tecnicos_asociados[0].id_tecnico

    actividad_obj.estado = _obtener_estado_operativo(actividad_obj.id_actividad)

    if actividad_obj.imagenes_asociadas:
        actividad_obj.fotos_archivos = ", ".join([img_rel.imagen.url_imagen for img_rel in actividad_obj.imagenes_asociadas])

    return render_template('actividades/formulario.html', form=form, actividad_obj=actividad_obj, estados=estados, municipios=municipios, parroquias=parroquias, comunidades=comunidades, niveles=niveles)


# ==============================================================================
# 4. DELETE (ELIMINAR ACTIVIDAD)
# ==============================================================================
@monitoreo_bp.route('/actividades/<int:actividad_id>/eliminar', methods=['POST'])
@login_required
def eliminar(actividad_id):
    verificar_permiso_dinamico('eliminar_actividades')
    actividad_obj = Actividad.query.get_or_404(actividad_id)

    try:
        tipo_eliminado = actividad_obj.tipo_actividad
        BitacoraService.registrar(
            'actividades', actividad_obj.id_actividad, 'eliminacion', None,
            getattr(current_user, 'nombre_usuario', 'Usuario Activo'),
            f'Actividad {tipo_eliminado} eliminada'
        )
        db.session.delete(actividad_obj)
        db.session.commit()
        mensaje = f'Se eliminó la actividad #{actividad_id}.'
        ServicioNotificacion.notificar_por_permiso('gestionar_actividades', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Actividades')
        flash('Actividad eliminada correctamente.', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo eliminar la actividad.')
        flash('No se pudo eliminar la actividad.', 'error')

    return redirect(url_for('monitoreo.actividades_index'))


# ==============================================================================
# 5. CAMBIAR ESTADO RÁPIDO
# ==============================================================================
@monitoreo_bp.route('/actividades/<int:actividad_id>/estado', methods=['POST'])
@login_required
def actividades_cambiar_estado(actividad_id):
    verificar_permiso_dinamico('cambiar_estado_actividades')
    actividad = Actividad.query.get_or_404(actividad_id)
    estado = request.form.get('estado')
    if estado not in ESTADOS_ACTIVIDAD:
        flash('El estado operativo seleccionado no es válido.', 'error')
        return redirect(url_for('monitoreo.actividades_index'))

    try:
        BitacoraService.registrar(
            'actividades', actividad.id_actividad, 'CambiarEstado', estado,
            getattr(current_user, 'nombre_usuario', 'Usuario Activo'),
            'Estado operativo de la actividad actualizado',
        )
        db.session.commit()
        flash('Estado actualizado correctamente.', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo actualizar el estado de la actividad.')
        flash('No se pudo actualizar el estado de la actividad.', 'error')
    return redirect(url_for('monitoreo.actividades_index'))