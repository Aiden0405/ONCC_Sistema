import io
from collections import Counter
from datetime import datetime, timedelta, timezone

from flask import current_app, render_template, session, request, redirect, url_for, flash, abort, Response
from flask_login import login_required, current_user

from app import db
from app.blueprints.core.forms import PublicacionForm
from app.services.notificacion import ServicioNotificacion
from app.services.auditoria import registrar_accion
from sqlalchemy.exc import OperationalError

from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from app.blueprints.core import core_bp
from app.models.actividad import Actividad
from app.models.divulgacion import Divulgacion, Publicacion
from app.models.geomatica import MapaRiesgo
from app.models.visita_portal import VisitaPortal
from app.services.reportes import (
    crear_distribucion,
    filas_csv_estadisticas,
    parse_periodo,
    respuesta_csv,
)
from app.utils.authorization import (
    current_permission_names,
    has_permission,
    is_superuser,
    verificar_permiso_dinamico,
)


def _cargar_formulario_divulgacion(form):
    actividades = Actividad.query.order_by(Actividad.id_actividad.desc()).all()
    if actividades:
        form.id_actividad.choices = [
            (a.id_actividad, f"Actividad #{a.id_actividad} - {a.tipo_actividad} ({a.fecha_actividad})") 
            for a in actividades
        ]
    else:
        form.id_actividad.choices = [(0, "No hay actividades registradas en la BD")]


def _crear_cascada_divulgacion(form, usuario_id_actual, permisos_del_rol):
    actividad_padre = Actividad.query.get_or_404(form.id_actividad.data)

    nueva_divulgacion = Divulgacion(
        id_actividad=actividad_padre.id_actividad,
        nombre_divulgacion=form.nombre_divulgacion.data,
        descripcion_divulgacion=form.descripcion_divulgacion.data,
        permiso_divulgacion=form.permiso_divulgacion.data,
    )
    db.session.add(nueva_divulgacion)
    db.session.flush()

    pub = Publicacion(
        tipo=form.tipo.data,
        titulo_publicacion=form.titulo.data,
        resumen=form.resumen.data,
        contenido=form.contenido.data,
        prioridad=form.prioridad.data if form.prioridad.data else 1,
        id_usuario=usuario_id_actual,
        id_divulgacion=nueva_divulgacion.id_divulgacion,
        fecha_publicacion=actividad_padre.fecha_actividad,
    )

    if _puede_publicar(permisos_del_rol):
        pub.estado_publicacion = form.estado.data
        if form.estado.data == 'publicado':
            pub.publicado_en = datetime.utcnow()
    else:
        pub.estado_publicacion = 'borrador'

    db.session.add(pub)
    return actividad_padre, nueva_divulgacion, pub


def _puede_publicar(permisos):
    return is_superuser() or {
        'aprobar_divulgaciones',
        'publicar_divulgaciones',
    }.issubset(set(permisos))


def _registrar_visita_mensual():
    mes_actual = datetime.now(timezone.utc).strftime('%Y-%m')
    if session.get('public_visit_month') != mes_actual:
        session['public_visit_month'] = mes_actual
        db.session.add(VisitaPortal(mes=mes_actual))
        db.session.commit()
    return VisitaPortal.query.filter_by(mes=mes_actual).count()


# ==============================================================================
# VISTAS PÚBLICAS
# ==============================================================================

@core_bp.route('/')
def home():
    mapas_registrados = MapaRiesgo.query.count()
    visitas_mensuales = _registrar_visita_mensual()
    publicaciones = []
    cant_borradores = 0
    cant_publicados = 0

    if not current_user.is_authenticated:
        cant_publicados = Publicacion.query.filter_by(estado_publicacion='publicado').count()
    else:
        usuario_id_actual = int(current_user.get_id())

        if not has_permission('aprobar_divulgaciones') and not is_superuser():
            cant_borradores = Publicacion.query.filter_by(id_usuario=usuario_id_actual, estado_publicacion='borrador').count()
            cant_publicados = Publicacion.query.filter_by(id_usuario=usuario_id_actual, estado_publicacion='publicado').count()
        else:
            cant_borradores = Publicacion.query.filter_by(estado_publicacion='borrador').count()
            cant_publicados = Publicacion.query.filter_by(estado_publicacion='publicado').count()

    try:
        publicaciones = (
            Publicacion.query.filter_by(estado_publicacion='publicado')
            .order_by(Publicacion.prioridad.desc(), Publicacion.publicado_en.desc())
            .limit(4)
            .all()
        )
    except OperationalError:
        db.session.rollback()

    comunidades_por_estado = Counter()

    monitoreo = [
        {"estado": "Lara", "lat": 10.073, "lng": -69.322, "temperatura": 28.4, "lluvia": 12, "humedad": 61, "riesgo": "Medio", "comunidades": comunidades_por_estado.get("Lara", 0)},
        {"estado": "Yaracuy", "lat": 10.339, "lng": -68.745, "temperatura": 27.1, "lluvia": 18, "humedad": 67, "riesgo": "Medio-Alto", "comunidades": comunidades_por_estado.get("Yaracuy", 0)},
        {"estado": "Falcón", "lat": 11.062, "lng": -69.681, "temperatura": 30.2, "lluvia": 4, "humedad": 48, "riesgo": "Bajo", "comunidades": comunidades_por_estado.get("Falcón", 0)}
    ]

    return render_template(
        'public/home.html',
        visitas_mensuales=visitas_mensuales,
        monitoreo=monitoreo,
        mapas_registrados=mapas_registrados,
        publicaciones=publicaciones,
        cant_borradores=cant_borradores,    
        cant_publicados=cant_publicados     
    )


@core_bp.route('/publicaciones/<int:pub_id>')
def divulgacion_detalle(pub_id):
    publicacion = Publicacion.query.filter_by(id_publicacion=pub_id, estado_publicacion='publicado').first_or_404()
    actividad_vinculada = publicacion.divulgacion.actividad if publicacion.divulgacion and publicacion.divulgacion.actividad else None
    return render_template('public/divulgacion_detalle.html', publicacion=publicacion, actividad_vinculada=actividad_vinculada)


@core_bp.route('/acerca')
def acerca():
    return render_template('public/acerca.html')


@core_bp.route('/servicios')
def servicios():
    return render_template('public/servicios.html')


@core_bp.route('/contacto')
def contacto():
    return render_template('public/contacto.html')


# ==============================================================================
# PANEL ADMINISTRATIVO
# ==============================================================================

@core_bp.route('/admin/divulgacion/')
@login_required
def divulgacion_admin_index():
    verificar_permiso_dinamico('ver_divulgaciones')
    usuario_id_actual = int(current_user.get_id())
    permisos_del_rol = current_permission_names()

    if not has_permission('aprobar_divulgaciones') and not is_superuser():
        cant_borradores = Publicacion.query.filter_by(id_usuario=usuario_id_actual, estado_publicacion='borrador').count()
        cant_publicados = Publicacion.query.filter_by(id_usuario=usuario_id_actual, estado_publicacion='publicado').count()
        publicaciones = (
            Publicacion.query.filter(Publicacion.id_usuario == usuario_id_actual)
            .order_by(Publicacion.prioridad.desc(), Publicacion.creado_en.desc())
            .all()
        )
    else: 
        cant_borradores = Publicacion.query.filter_by(estado_publicacion='borrador').count()
        cant_publicados = Publicacion.query.filter_by(estado_publicacion='publicado').count()
        publicaciones = Publicacion.query.order_by(Publicacion.prioridad.desc(), Publicacion.creado_en.desc()).all()
        
    return render_template(
        'divulgacion/admin_index.html', 
        publicaciones=publicaciones,
        cant_borradores=cant_borradores,  
        cant_publicados=cant_publicados,
        permisos_activos=permisos_del_rol  
    )


@core_bp.route('/admin/divulgacion/estadisticas')
@login_required
def divulgacion_estadisticas():
    verificar_permiso_dinamico('reportes_divulgaciones')
    formato = request.args.get('formato')
    tipo = request.args.get('tipo', '').strip()
    estado = request.args.get('estado', '').strip()

    tipos_disponibles = [
        valor
        for (valor,) in (
            Publicacion.query.with_entities(Publicacion.tipo)
            .filter(Publicacion.tipo.isnot(None))
            .distinct()
            .order_by(Publicacion.tipo.asc())
            .all()
        )
    ]
    estados_disponibles = [
        valor
        for (valor,) in (
            Publicacion.query.with_entities(Publicacion.estado_publicacion)
            .filter(Publicacion.estado_publicacion.isnot(None))
            .distinct()
            .order_by(Publicacion.estado_publicacion.asc())
            .all()
        )
    ]

    try:
        desde, hasta = parse_periodo(
            request.args.get('desde', '').strip(),
            request.args.get('hasta', '').strip(),
        )
        if tipo and tipo not in tipos_disponibles:
            raise ValueError('El tipo de publicación seleccionado no es válido.')
        if estado and estado not in estados_disponibles:
            raise ValueError('El estado seleccionado no es válido.')
    except ValueError as error:
        if formato == 'csv':
            abort(400, description=str(error))
        flash(str(error), 'error')
        desde, hasta, tipo, estado = None, None, '', ''

    consulta = Publicacion.query
    if desde:
        consulta = consulta.filter(
            Publicacion.creado_en >= datetime.combine(desde, datetime.min.time())
        )
    if hasta:
        consulta = consulta.filter(
            Publicacion.creado_en
            < datetime.combine(hasta + timedelta(days=1), datetime.min.time())
        )
    if tipo:
        consulta = consulta.filter(Publicacion.tipo == tipo)
    if estado:
        consulta = consulta.filter(Publicacion.estado_publicacion == estado)

    cantidad_total = consulta.count()
    por_estado = (
        consulta.with_entities(
            Publicacion.estado_publicacion,
            db.func.count(Publicacion.id_publicacion),
        )
        .group_by(Publicacion.estado_publicacion)
        .order_by(db.func.count(Publicacion.id_publicacion).desc())
        .all()
    )
    por_tipo = (
        consulta.with_entities(
            Publicacion.tipo,
            db.func.count(Publicacion.id_publicacion),
        )
        .group_by(Publicacion.tipo)
        .order_by(db.func.count(Publicacion.id_publicacion).desc())
        .all()
    )
    fechas_creacion = consulta.with_entities(Publicacion.creado_en).all()
    por_mes = Counter(
        fecha.strftime('%Y-%m')
        for (fecha,) in fechas_creacion
        if fecha
    )
    estados = dict(por_estado)
    mes_actual = datetime.now(timezone.utc).strftime('%Y-%m')
    visitas_mes = VisitaPortal.query.filter_by(mes=mes_actual).count()

    distribuciones = [
        crear_distribucion(
            'Publicaciones por estado actual',
            [
                (str(nombre).replace('_', ' ').title(), cantidad, '')
                for nombre, cantidad in por_estado
            ],
        ),
        crear_distribucion(
            'Publicaciones por tipo',
            [(str(nombre), cantidad, '') for nombre, cantidad in por_tipo],
        ),
        crear_distribucion(
            'Publicaciones creadas por mes',
            [(mes, cantidad, '') for mes, cantidad in sorted(por_mes.items())],
        ),
    ]
    metricas = [
        {
            'etiqueta': 'Publicaciones creadas',
            'cantidad': cantidad_total,
            'detalle': 'En el período y con los filtros seleccionados.',
        },
        {
            'etiqueta': 'Actualmente publicadas',
            'cantidad': estados.get('publicado', 0),
            'detalle': 'Estado actual de las publicaciones filtradas.',
        },
        {
            'etiqueta': 'Borradores actuales',
            'cantidad': estados.get('borrador', 0),
            'detalle': 'Estado actual de las publicaciones filtradas.',
        },
        {
            'etiqueta': 'Sesiones registradas este mes',
            'cantidad': visitas_mes,
            'detalle': 'Contador mensual existente del portal público.',
        },
    ]
    filtros = {
        'desde': desde.isoformat() if desde else '',
        'hasta': hasta.isoformat() if hasta else '',
        'tipo': tipo,
        'estado': estado,
    }
    if formato == 'csv':
        return respuesta_csv(
            'estadisticas_divulgacion.csv',
            ['Sección', 'Categoría', 'Cantidad', 'Detalle'],
            filas_csv_estadisticas(metricas, distribuciones),
        )

    query_csv = dict(filtros)
    query_csv['formato'] = 'csv'
    return render_template(
        'reportes/estadisticas.html',
        titulo='Estadísticas de Divulgación',
        descripcion='Seguimiento de publicaciones por estado, tipo y período de creación.',
        endpoint=request.endpoint,
        volver_endpoint='core.divulgacion_admin_index',
        csv_url=url_for('core.divulgacion_estadisticas', **query_csv),
        filtros=filtros,
        selectores=[
            {
                'nombre': 'tipo',
                'etiqueta': 'Tipo de publicación',
                'opciones': [
                    {'valor': str(valor), 'etiqueta': str(valor)}
                    for valor in tipos_disponibles
                ],
            },
            {
                'nombre': 'estado',
                'etiqueta': 'Estado',
                'opciones': [
                    {
                        'valor': str(valor),
                        'etiqueta': str(valor).replace('_', ' ').title(),
                    }
                    for valor in estados_disponibles
                ],
            },
        ],
        metricas=metricas,
        distribuciones=distribuciones,
        notas=[
            'Las visitas se cuentan por sesión mensual registrada; no representan personas únicas ni vistas por publicación.',
            'El sistema no registra qué publicación específica fue vista. El filtro de fechas se aplica a la fecha de creación; los estados reflejan la situación actual.',
        ],
        periodo_texto='Rango de creación aplicado: {} a {}.'.format(
            filtros['desde'] or 'inicio',
            filtros['hasta'] or 'hoy',
        ),
    )


@core_bp.route('/admin/divulgacion/reporte')
@login_required
def divulgacion_reporte():
    verificar_permiso_dinamico('reportes_divulgaciones')
    
    publicaciones = Publicacion.query.order_by(Publicacion.creado_en.desc()).all()
    
    # 1. Filtro inteligente por IDs visibles desde la tabla (vía JavaScript)
    ids_param = request.args.get('ids')
    if ids_param:
        id_list = [int(x) for x in ids_param.split(',') if x.strip().isdigit()]
        if id_list:
            publicaciones = [p for p in publicaciones if p.id_publicacion in id_list]

    # 2. Filtros parametrizados avanzados (Tipo, Prioridad, Estatus, Fechas)
    tipo_filtro = request.args.get('tipo', '').strip()
    prioridad_filtro = request.args.get('prioridad', type=int)
    estado_filtro = request.args.get('estado', '').strip()
    desde = request.args.get('desde', '').strip()
    hasta = request.args.get('hasta', '').strip()

    def coincide(pub):
        if tipo_filtro and str(pub.tipo).lower() != tipo_filtro.lower():
            return False
        if prioridad_filtro and pub.prioridad != prioridad_filtro:
            return False
        if estado_filtro and str(pub.estado_publicacion).lower() != estado_filtro.lower():
            return False
            
        if pub.creado_en:
            fecha_pub = pub.creado_en.date() if isinstance(pub.creado_en, datetime) else pub.creado_en
            if desde:
                try:
                    if fecha_pub < datetime.strptime(desde, '%Y-%m-%d').date():
                        return False
                except ValueError:
                    pass
            if hasta:
                try:
                    if fecha_pub > datetime.strptime(hasta, '%Y-%m-%d').date():
                        return False
                except ValueError:
                    pass
        elif desde or hasta:
            return False

        return True

    publicaciones_finales = [p for p in publicaciones if coincide(p)]

    # 🌟 GENERACIÓN DE PDF PROFESIONAL
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=25, leftMargin=25, topMargin=25, bottomMargin=25)
    elements = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=15, textColor=colors.HexColor('#16a34a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('SubTitleStyle', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor('#6b7280'), spaceAfter=12)
    
    header_cell_style = ParagraphStyle('HeaderCell', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8, textColor=colors.whitesmoke)
    body_cell_style = ParagraphStyle('BodyCell', parent=styles['Normal'], fontName='Helvetica', fontSize=7.5, textColor=colors.HexColor('#374151'))
    
    elements.append(Paragraph("Reporte Consolidado de Gobernanza y Divulgación Institucional", title_style))
    elements.append(Paragraph(f"Generado por: {current_user.correo} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    
    headers = [
        Paragraph("ID", header_cell_style),
        Paragraph("Título del Contenido", header_cell_style),
        Paragraph("Tipo", header_cell_style),
        Paragraph("Prioridad", header_cell_style),
        Paragraph("Estatus", header_cell_style),
        Paragraph("Autor", header_cell_style),
        Paragraph("Creación", header_cell_style)
    ]
    
    table_data = [headers]
    
    for pub in publicaciones_finales:
        titulo_txt = pub.titulo_publicacion if pub.titulo_publicacion else "Sin Título"
        autor_txt = pub.autor.nombre_usuario if pub.autor else "Sistema"
        creacion_txt = pub.creado_en.strftime('%Y-%m-%d') if pub.creado_en else 'N/D'

        table_data.append([
            Paragraph(f"#{pub.id_publicacion}", body_cell_style),
            Paragraph(titulo_txt, body_cell_style),
            Paragraph(str(pub.tipo), body_cell_style),
            Paragraph(f"Nivel {pub.prioridad or 1}", body_cell_style),
            Paragraph(str(pub.estado_publicacion).upper(), body_cell_style),
            Paragraph(autor_txt, body_cell_style),
            Paragraph(creacion_txt, body_cell_style)
        ])
        
    t = Table(table_data, colWidths=[45, 270, 95, 75, 75, 110, 62])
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
    
    return Response(buffer, mimetype='application/pdf', headers={'Content-Disposition': 'inline; filename=reporte_divulgaciones.pdf'})


@core_bp.route('/admin/divulgacion/nuevo', methods=['GET', 'POST'])
@login_required
def divulgacion_admin_nuevo():
    verificar_permiso_dinamico('registrar_divulgaciones')
    
    form = PublicacionForm()
    _cargar_formulario_divulgacion(form)

    if form.validate_on_submit():
        usuario_id_actual = int(current_user.get_id())
        permisos_del_rol = current_permission_names()

        try:
            _, _, pub = _crear_cascada_divulgacion(form, usuario_id_actual, permisos_del_rol)
            db.session.flush()
            registrar_accion(
                'Divulgación', pub.id_publicacion, 'Crear',
                getattr(current_user, 'nombre_usuario', 'Usuario'),
                detalle='Contenido de divulgación creado',
                estado_nuevo=pub.estado_publicacion,
            )
            db.session.commit()
            mensaje = f"Se registró la divulgación '{pub.titulo_publicacion[:35]}'."
            ServicioNotificacion.notificar_por_permiso('crear_divulgaciones', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Divulgación')

            flash('Publicación guardada de forma exitosa.', 'success')
            return redirect(url_for('core.divulgacion_admin_index'))
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo registrar la divulgación.')
            flash('No se pudo registrar la divulgación. Revise los datos e intente nuevamente.', 'error')
        
    return render_template('divulgacion/admin_form.html', form=form, es_edicion=False)


@core_bp.route('/admin/divulgacion/<int:pub_id>/editar', methods=['GET', 'POST'])
@login_required
def divulgacion_admin_editar(pub_id):
    verificar_permiso_dinamico('editar_divulgaciones')
    
    pub = Publicacion.query.get_or_404(pub_id)
    permisos_del_rol = current_permission_names()
    usuario_id_actual = int(current_user.get_id())
    
    if not has_permission('editar_divulgaciones'):
        flash('Acceso denegado: No posee los privilegios para modificar esta publicación.', 'error')
        return redirect(url_for('core.divulgacion_admin_index'))
    
    puede_aprobar = has_permission('aprobar_divulgaciones') or is_superuser()
    puede_publicar = _puede_publicar(permisos_del_rol)
    if pub.id_usuario != usuario_id_actual and not puede_aprobar:
        abort(403)

    if pub.estado_publicacion == 'publicado' and not puede_publicar:
        flash('No puedes modificar una publicación activa en la web.', 'error')
        return redirect(url_for('core.divulgacion_admin_index'))

    form = PublicacionForm(obj=pub)
    divulgacion = pub.divulgacion
    _cargar_formulario_divulgacion(form)

    if divulgacion:
        form.id_actividad.data = divulgacion.id_actividad
        form.nombre_divulgacion.data = divulgacion.nombre_divulgacion
        form.descripcion_divulgacion.data = divulgacion.descripcion_divulgacion
        form.permiso_divulgacion.data = divulgacion.permiso_divulgacion

    if form.validate_on_submit():
        try:
            if divulgacion:
                divulgacion.id_actividad = form.id_actividad.data
                divulgacion.nombre_divulgacion = form.nombre_divulgacion.data
                divulgacion.descripcion_divulgacion = form.descripcion_divulgacion.data
                divulgacion.permiso_divulgacion = form.permiso_divulgacion.data

            pub.tipo = form.tipo.data
            pub.titulo_publicacion = form.titulo.data
            pub.resumen = form.resumen.data
            pub.contenido = form.contenido.data
            pub.prioridad = form.prioridad.data if form.prioridad.data else 1
            pub.actualizado_en = datetime.utcnow()

            if not puede_publicar:
                pub.estado_publicacion = 'borrador'
            else:
                pub.estado_publicacion = form.estado.data
                pub.publicado_en = (
                    datetime.utcnow()
                    if pub.estado_publicacion == 'publicado'
                    else None
                )

            registrar_accion(
                'Divulgación', pub.id_publicacion, 'Modificar',
                getattr(current_user, 'nombre_usuario', 'Usuario'),
                detalle='Contenido de divulgación actualizado',
                estado_nuevo=pub.estado_publicacion,
            )
            db.session.commit()
            mensaje = f'Se actualizó la divulgación #{pub.id_publicacion}.'
            ServicioNotificacion.notificar_por_permiso('crear_divulgaciones', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Divulgación')

            flash('Publicación actualizada correctamente.', 'success')
            return redirect(url_for('core.divulgacion_admin_index'))
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo actualizar la divulgación.')
            flash('No se pudo actualizar la divulgación. Revise los datos e intente nuevamente.', 'error')
        
    return render_template('divulgacion/admin_form.html', form=form, es_edicion=True)


@core_bp.route('/admin/divulgacion/<int:pub_id>/eliminar', methods=['POST'])
@login_required
def divulgacion_admin_eliminar(pub_id):
    verificar_permiso_dinamico('eliminar_divulgaciones')
    
    pub = Publicacion.query.get_or_404(pub_id)
    usuario_id_actual = int(current_user.get_id())
    
    if not has_permission('eliminar_divulgaciones'):
        flash('Acceso denegado: No posee la autoría para eliminar este expediente.', 'error')
        return redirect(url_for('core.divulgacion_admin_index'))
    
    if (
        pub.id_usuario != usuario_id_actual
        and not has_permission('aprobar_divulgaciones')
        and not is_superuser()
    ):
        abort(403)

    if pub.estado_publicacion == 'publicado' and not has_permission('aprobar_divulgaciones') and not is_superuser():
        flash('No se permite la eliminación de un contenido activo en el portal.', 'error')
        return redirect(url_for('core.divulgacion_admin_index'))

    titulo_eliminado = pub.titulo_publicacion
    registrar_accion(
        'Divulgación', pub.id_publicacion, 'Eliminar',
        getattr(current_user, 'nombre_usuario', 'Usuario'),
        detalle='Contenido de divulgación eliminado',
        estado_nuevo=pub.estado_publicacion,
    )
    db.session.delete(pub)
    db.session.commit()
    mensaje = f"Se eliminó la divulgación '{titulo_eliminado[:35]}'."
    ServicioNotificacion.notificar_por_permiso('crear_divulgaciones', mensaje, emisor_id=current_user.id_usuario)
    ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Divulgación')

    flash('Publicación removida con éxito de la base de datos.', 'success')
    return redirect(url_for('core.divulgacion_admin_index'))


@core_bp.route('/admin/divulgacion/<int:pub_id>/aprobar', methods=['POST'])
@login_required
def divulgacion_admin_aprobar(pub_id):
    verificar_permiso_dinamico('aprobar_divulgaciones')
    if not has_permission('publicar_divulgaciones') and not is_superuser():
        abort(403)
    
    pub = Publicacion.query.get_or_404(pub_id)
    pub.estado_publicacion = 'publicado'
    pub.publicado_en = datetime.utcnow()
    registrar_accion(
        'Divulgación', pub.id_publicacion, 'ActualizarEstado',
        getattr(current_user, 'nombre_usuario', 'Usuario'),
        detalle='Contenido aprobado y publicado',
        estado_nuevo='publicado',
    )
    db.session.commit()
    mensaje = f"Se aprobó y publicó la divulgación '{pub.titulo_publicacion[:35]}'."
    ServicioNotificacion.notificar_por_permiso('aprobar_divulgaciones', mensaje, emisor_id=current_user.id_usuario)
    ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Divulgación')

    flash('Publicación aprobada y publicada exitosamente.', 'success')
    return redirect(url_for('core.divulgacion_admin_index'))


@core_bp.route('/admin/divulgacion/<int:pub_id>/despublicar', methods=['POST'])
@login_required
def divulgacion_admin_despublicar(pub_id):
    verificar_permiso_dinamico('despublicar_divulgaciones')
    
    pub = Publicacion.query.get_or_404(pub_id)
    pub.estado_publicacion = 'borrador'
    pub.publicado_en = None
    registrar_accion(
        'Divulgación', pub.id_publicacion, 'ActualizarEstado',
        getattr(current_user, 'nombre_usuario', 'Usuario'),
        detalle='Contenido retirado de publicación',
        estado_nuevo='borrador',
    )
    db.session.commit()
    mensaje = f"Se retiró de publicación la divulgación '{pub.titulo_publicacion[:35]}'."
    ServicioNotificacion.notificar_por_permiso('aprobar_divulgaciones', mensaje, emisor_id=current_user.id_usuario)
    ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Divulgación')

    flash('El contenido ha sido retirado de la web pública y devuelto a borrador.', 'success')
    return redirect(url_for('core.divulgacion_admin_index'))