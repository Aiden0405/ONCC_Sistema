# app/blueprints/comunitario/controllers/formaciones.py
import io
import math
from collections import Counter
from datetime import datetime
from types import SimpleNamespace
from xml.sax.saxutils import escape
from flask import abort, current_app, flash, redirect, render_template, request, url_for, Response
from flask_login import login_required, current_user

from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from app import db
from app.blueprints.comunitario import comunitario_bp
from app.blueprints.comunitario.forms import RegistroComunitarioForm
from app.models.esquema_activo import (
    NivelActivo as Nivel,
    InstitucionActiva as Institucion,
    ComunidadActiva as Comunidad
)
from app.models.actividad import Actividad
from app.models.bitacora import BitacoraTransaccion
from app.models.esquema_activo import FormacionActiva as Formacion
from app.models.tecnico import Tecnico
from app.constants import ESTADOS_TRANSACCION
from app.services.notificacion import ServicioNotificacion
from app.services.bitacora_service import BitacoraService
from app.services.reportes import (
    crear_distribucion,
    filas_csv_estadisticas,
    parse_periodo,
    respuesta_csv,
)
from app.utils.authorization import has_permission, is_superuser, verificar_permiso_dinamico
from app.utils.validation import normalize_text, parse_positive_int


def _tipos_permitidos(accion):
    return {
        tipo
        for tipo, permiso in (
            ('FORMACION', f'{accion}_formaciones'),
            ('SENSIBILIZACION', f'{accion}_sensibilizaciones'),
        )
        if has_permission(permiso)
    }


def _cargar_registro_choices(form, tipos_permitidos=None):
    tipos_permitidos = tipos_permitidos or set()
    actividades_disponibles = (
        Actividad.query
        .outerjoin(Formacion, Actividad.id_actividad == Formacion.id_actividad)
        .filter(Formacion.id_formacion.is_(None))
        .filter(Actividad.tipo_actividad.in_(tipos_permitidos))
        .order_by(Actividad.id_actividad.desc())
        .all()
    )

    if actividades_disponibles:
        form.id_actividad.choices = [
            (a.id_actividad, f"Actividad #{a.id_actividad} - {a.tipo_actividad} ({a.fecha_actividad})") 
            for a in actividades_disponibles
        ]
    else:
        form.id_actividad.choices = [(0, "No hay actividades disponibles para vincular")]

    instituciones = Institucion.query.order_by(Institucion.nombre_institucion.asc()).all()
    form.id_institucion.choices = [(0, 'No aplica')] + [
        (inst.id_institucion, inst.nombre_institucion) for inst in instituciones
    ]

    tecnicos = Tecnico.query.order_by(Tecnico.apellidos.asc(), Tecnico.nombres.asc()).all()
    form.tecnico.choices = [(t.id_tecnico, f"{t.nombres} {t.apellidos}") for t in tecnicos]
    
    return actividades_disponibles


def _resolver_institucion_destino(tipo_destino, institucion_id, comunidad_id):
    if tipo_destino == 'COMUNIDAD':
        return None
    if tipo_destino != 'INSTITUCION':
        raise ValueError('El destino seleccionado no es válido.')

    institucion = Institucion.query.get(institucion_id)
    if not institucion or institucion.id_comunidad != comunidad_id:
        raise ValueError('Seleccione una institución de la comunidad de la actividad.')
    return institucion.id_institucion


def _cargar_estados_registros():
    estados = {}
    eventos = (
        BitacoraTransaccion.query
        .filter(
            BitacoraTransaccion.modulo.in_(['formaciones', 'sensibilizaciones']),
            BitacoraTransaccion.accion.in_(['Crear', 'CambiarEstado']),
        )
        .order_by(BitacoraTransaccion.id.desc())
        .all()
    )
    for evento in eventos:
        estados.setdefault(evento.registro_id, evento.estado_nuevo or 'borrador')
    return estados


def _paginar_lista(registros):
    per_page = request.args.get('per_page', 8, type=int)
    if per_page not in {2, 3, 8}:
        per_page = 8
    total = len(registros)
    pages = max(math.ceil(total / per_page), 1)
    page = min(max(request.args.get('page', 1, type=int), 1), pages)
    inicio = (page - 1) * per_page
    paginacion = SimpleNamespace(
        page=page,
        per_page=per_page,
        total=total,
        pages=pages,
        has_prev=page > 1,
        has_next=page < pages,
        prev_num=page - 1,
        next_num=page + 1,
    )
    return registros[inicio:inicio + per_page], paginacion


def _registrar_registro_comunitario(form):
    actividad_padre = Actividad.query.get(form.id_actividad.data)
    if not actividad_padre:
        raise ValueError('Debe vincular la formación a una actividad de campo existente.')

    if actividad_padre.tipo_actividad not in {'FORMACION', 'SENSIBILIZACION'}:
        raise ValueError('La actividad seleccionada no es de formación ni sensibilización.')

    tecnico_id = form.tecnico.data
    tecnicos_asignados = {
        asignacion.id_tecnico for asignacion in actividad_padre.tecnicos_asociados
    }
    if tecnico_id not in tecnicos_asignados:
        raise ValueError('El técnico debe estar asignado a la actividad de origen.')

    tipo_destino = form.tipo_destino.data
    institucion_id = _resolver_institucion_destino(
        tipo_destino, form.id_institucion.data, actividad_padre.id_comunidad
    )

    tecnico = Tecnico.query.get(tecnico_id)
    if tecnico is None:
        raise ValueError('El técnico seleccionado no existe o no está activo.')

    nombre_tecnico = f"{tecnico.nombres} {tecnico.apellidos}".strip()
    
    formacion = Formacion(
        nombre_formacion=f"{form.nombre.data}||{nombre_tecnico}",
        id_institucion=institucion_id,
        tipo_destino=tipo_destino,
        id_tecnico=tecnico_id,
        id_actividad=actividad_padre.id_actividad,
        id_nivel=actividad_padre.id_nivel,
        tipo_actividad=actividad_padre.tipo_actividad,
    )
    db.session.add(formacion)
    return formacion


@comunitario_bp.route('/formaciones', methods=['GET', 'POST'])
@login_required  
def formaciones_index():
    if not (has_permission('ver_formaciones') or has_permission('ver_sensibilizaciones')):
        verificar_permiso_dinamico('ver_formaciones')

    tipos_visibles = _tipos_permitidos('ver')
    form = RegistroComunitarioForm()
    tipos_creables = _tipos_permitidos('registrar')
    tipos_reportables = _tipos_permitidos('reportes')
    if is_superuser():
        tipos_reportables = {'FORMACION', 'SENSIBILIZACION'}
    act_disponibles = _cargar_registro_choices(form, tipos_creables)
    formaciones_procesadas = [
        registro
        for registro in Formacion.obtener_historial_completo()
        if registro['tipo'] in tipos_visibles
    ]
    formaciones_procesadas, pagination = _paginar_lista(formaciones_procesadas)
    instituciones = Institucion.query.all()
    comunidades = Comunidad.query.order_by(Comunidad.nombre_comunidad.asc()).all()
    niveles = Nivel.query.order_by(Nivel.nombre_nivel.asc()).all()

    return render_template(
        'formaciones/index.html', 
        form=form,
        formaciones=formaciones_procesadas,
        actividades_disponibles=act_disponibles,
        instituciones=instituciones,
        comunidades=comunidades,
        niveles=niveles,
        tipos_creables=tipos_creables,
        tipos_reportables=tipos_reportables,
        estados_transaccion=ESTADOS_TRANSACCION,
        pagination=pagination,
        per_page_options=(2, 3, 8),
    )


@comunitario_bp.route('/formaciones/estadisticas')
@login_required
def formaciones_estadisticas():
    if not (has_permission('reportes_formaciones') or has_permission('reportes_sensibilizaciones')):
        verificar_permiso_dinamico('reportes_formaciones')

    tipos_reportables = _tipos_permitidos('reportes')
    formato = request.args.get('formato')
    tipo = request.args.get('tipo', '').strip()
    destino = request.args.get('destino', '').strip()

    try:
        desde, hasta = parse_periodo(
            request.args.get('desde', '').strip(),
            request.args.get('hasta', '').strip(),
        )
        if tipo and tipo not in tipos_reportables:
            raise ValueError('El tipo seleccionado no está disponible para su usuario.')
        if destino and destino not in {'COMUNIDAD', 'INSTITUCION'}:
            raise ValueError('El destino seleccionado no es válido.')
    except ValueError as error:
        if formato == 'csv':
            abort(400, description=str(error))
        flash(str(error), 'error')
        desde, hasta, tipo, destino = None, None, '', ''

    consulta = (
        db.session.query(
            Formacion.tipo_actividad,
            Formacion.tipo_destino,
            Actividad.fecha_actividad,
            Actividad.poblacion,
            Comunidad.nombre_comunidad,
            Institucion.nombre_institucion,
            Nivel.nombre_nivel,
        )
        .join(Actividad, Formacion.id_actividad == Actividad.id_actividad)
        .join(Comunidad, Actividad.id_comunidad == Comunidad.id_comunidad)
        .join(Nivel, Formacion.id_nivel == Nivel.id_nivel)
        .outerjoin(Institucion, Formacion.id_institucion == Institucion.id_institucion)
        .filter(Formacion.tipo_actividad.in_(tipos_reportables))
    )
    if desde:
        consulta = consulta.filter(Actividad.fecha_actividad >= desde)
    if hasta:
        consulta = consulta.filter(Actividad.fecha_actividad <= hasta)
    if tipo:
        consulta = consulta.filter(Formacion.tipo_actividad == tipo)
    if destino:
        consulta = consulta.filter(Formacion.tipo_destino == destino)
    registros = consulta.all()

    por_tipo = Counter(registro[0] for registro in registros)
    por_destino = Counter(registro[1] for registro in registros)
    por_nivel = Counter(registro[6] for registro in registros)
    por_mes = Counter(
        registro[2].strftime('%Y-%m') for registro in registros if registro[2]
    )
    por_lugar = Counter(
        (
            'Institución' if registro[1] == 'INSTITUCION' else 'Comunidad',
            (registro[5] or 'Sin institución')
            if registro[1] == 'INSTITUCION'
            else (registro[4] or 'Sin comunidad'),
        )
        for registro in registros
    )
    participaciones = sum(registro[3] or 0 for registro in registros)
    etiquetas_tipo = {
        'FORMACION': 'Formación',
        'SENSIBILIZACION': 'Sensibilización',
    }
    etiquetas_destino = {
        'COMUNIDAD': 'Comunidad',
        'INSTITUCION': 'Institución',
    }
    distribuciones = [
        crear_distribucion(
            'Registros por tipo',
            [
                (etiquetas_tipo.get(nombre, nombre), cantidad, '')
                for nombre, cantidad in sorted(por_tipo.items())
            ],
        ),
        crear_distribucion(
            'Registros por destino',
            [
                (etiquetas_destino.get(nombre, nombre), cantidad, '')
                for nombre, cantidad in sorted(por_destino.items())
            ],
        ),
        crear_distribucion(
            'Destinos con más registros',
            [
                (f'{tipo_lugar}: {nombre}', cantidad, '')
                for (tipo_lugar, nombre), cantidad in por_lugar.most_common(10)
            ],
        ),
        crear_distribucion(
            'Registros por nivel',
            [(nombre, cantidad, '') for nombre, cantidad in sorted(por_nivel.items())],
        ),
        crear_distribucion(
            'Registros por mes',
            [(mes, cantidad, '') for mes, cantidad in sorted(por_mes.items())],
        ),
    ]
    metricas = [
        {
            'etiqueta': 'Formaciones y sensibilizaciones',
            'cantidad': len(registros),
            'detalle': 'Registros que coinciden con el período y los filtros.',
        },
        {
            'etiqueta': 'Participaciones reportadas',
            'cantidad': participaciones,
            'detalle': 'Suma del campo población de la actividad vinculada.',
        },
    ]
    filtros = {
        'desde': desde.isoformat() if desde else '',
        'hasta': hasta.isoformat() if hasta else '',
        'tipo': tipo,
        'destino': destino,
    }
    if formato == 'csv':
        return respuesta_csv(
            'estadisticas_formaciones_sensibilizaciones.csv',
            ['Sección', 'Categoría', 'Cantidad', 'Detalle'],
            filas_csv_estadisticas(metricas, distribuciones),
        )

    query_csv = dict(filtros)
    query_csv['formato'] = 'csv'
    selectores = [
        {
            'nombre': 'tipo',
            'etiqueta': 'Tipo de actividad',
            'opciones': [
                {'valor': valor, 'etiqueta': etiquetas_tipo.get(valor, valor)}
                for valor in sorted(tipos_reportables)
            ],
        },
        {
            'nombre': 'destino',
            'etiqueta': 'Destino',
            'opciones': [
                {'valor': 'COMUNIDAD', 'etiqueta': 'Comunidad'},
                {'valor': 'INSTITUCION', 'etiqueta': 'Institución'},
            ],
        },
    ]
    return render_template(
        'reportes/estadisticas.html',
        titulo='Estadísticas de Formación y Sensibilización',
        descripcion='Resumen de registros, destinos y participaciones reportadas.',
        endpoint=request.endpoint,
        volver_endpoint='comunitario.formaciones_index',
        csv_url=url_for('comunitario.formaciones_estadisticas', **query_csv),
        filtros=filtros,
        selectores=selectores,
        metricas=metricas,
        distribuciones=distribuciones,
        notas=[
            'La población es una suma de participaciones reportadas y no identifica personas únicas.',
            'Los resultados incluyen únicamente los tipos de registro que su usuario está autorizado a consultar.',
        ],
        periodo_texto='Rango aplicado: {} a {}.'.format(
            filtros['desde'] or 'inicio',
            filtros['hasta'] or 'hoy',
        ),
    )


@comunitario_bp.route('/formaciones/reporte')
@login_required
def formaciones_reporte():
    if not (has_permission('reportes_formaciones') or has_permission('reportes_sensibilizaciones')):
        verificar_permiso_dinamico('reportes_formaciones')

    tipos_reportables = _tipos_permitidos('reportes')
    registros = [
        registro
        for registro in Formacion.obtener_historial_completo()
        if registro['tipo'] in tipos_reportables
    ]
    
    ids_param = request.args.get('ids')
    if ids_param:
        id_list = [int(x) for x in ids_param.split(',') if x.strip().isdigit()]
        if id_list:
            registros = [r for r in registros if r['id_formacion'] in id_list]

    tecnico = request.args.get('tecnico', type=int)
    comunidad = request.args.get('comunidad', type=int)
    nivel = request.args.get('nivel', type=int)
    tipo = request.args.get('tipo')
    desde = request.args.get('desde')
    hasta = request.args.get('hasta')
    mes = request.args.get('mes', type=int)
    anio = request.args.get('anio', type=int)
    estado = request.args.get('estado')
    
    estados = _cargar_estados_registros()

    def coincide(registro):
        fecha_str = str(registro.get('fecha_actividad_cruda', '')) 
        
        return (
            (not tecnico or registro.get('id_tecnico') == tecnico)
            and (not comunidad or registro.get('id_comunidad') == comunidad)
            and (not nivel or registro.get('id_nivel') == nivel)
            and (not tipo or registro.get('tipo') == tipo)
            and (not desde or fecha_str >= desde)
            and (not hasta or fecha_str <= hasta)
            and (not mes or (len(fecha_str) >= 7 and int(fecha_str[5:7]) == mes))
            and (not anio or (len(fecha_str) >= 4 and int(fecha_str[0:4]) == anio))
            and (not estado or estados.get(registro.get('id_formacion'), 'borrador') == estado)
        )

    filas_filtradas = [r for r in registros if coincide(r)]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=25, leftMargin=25, topMargin=25, bottomMargin=25)
    elements = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=15, textColor=colors.HexColor('#16a34a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('SubTitleStyle', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor('#6b7280'), spaceAfter=12)
    
    header_cell_style = ParagraphStyle('HeaderCell', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8, textColor=colors.whitesmoke)
    body_cell_style = ParagraphStyle('BodyCell', parent=styles['Normal'], fontName='Helvetica', fontSize=7.5, textColor=colors.HexColor('#374151'))
    
    elements.append(Paragraph("Reporte Consolidado de Formaciones y Sensibilizaciones", title_style))
    elements.append(Paragraph(f"Generado por: {current_user.correo} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    
    headers = [
        Paragraph("Tipo", header_cell_style),
        Paragraph("ID", header_cell_style),
        Paragraph("Tema / Campaña", header_cell_style),
        Paragraph("Técnico", header_cell_style),
        Paragraph("Destino", header_cell_style),
        Paragraph("Comunidad / Inst.", header_cell_style),
        Paragraph("Fecha", header_cell_style),
        Paragraph("Nivel", header_cell_style),
        Paragraph("Estado", header_cell_style)
    ]
    
    table_data = [headers]
    
    for reg in filas_filtradas:
        destino_str = f"Inst: {reg.get('nombre_institucion', '')}" if reg.get('tipo_destino') == 'INSTITUCION' else f"Com: {reg.get('nombre_comunidad', '')}"
        table_data.append([
            Paragraph(escape(str(reg.get('tipo', ''))), body_cell_style),
            Paragraph(f"#{reg.get('id_formacion', '')}", body_cell_style),
            Paragraph(escape(str(reg.get('tema', ''))), body_cell_style),
            Paragraph(escape(str(reg.get('tecnico', ''))), body_cell_style),
            Paragraph(escape(str(reg.get('tipo_destino', ''))), body_cell_style),
            Paragraph(escape(destino_str), body_cell_style),
            Paragraph(escape(str(reg.get('fecha_actividad_cruda', ''))), body_cell_style),
            Paragraph(escape(str(reg.get('nombre_nivel', ''))), body_cell_style),
            Paragraph(escape(str(estados.get(reg.get('id_formacion'), 'borrador'))), body_cell_style)
        ])
        
    t = Table(table_data, colWidths=[65, 32, 140, 110, 65, 150, 65, 80, 65])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#16a34a')),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
        ('TOPPADDING', (0, 0), (-1, 0), 5),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#f9fafb')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('TOPPADDING', (0, 1), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
    ]))
    
    elements.append(t)
    doc.build(elements)
    buffer.seek(0)
    
    return Response(buffer, mimetype='application/pdf', headers={'Content-Disposition': 'inline; filename=reporte_formaciones.pdf'})


@comunitario_bp.route('/formaciones/nuevo', methods=['GET', 'POST'])
@login_required
def formacion_nuevo():
    if not (has_permission('registrar_formaciones') or has_permission('registrar_sensibilizaciones')):
        verificar_permiso_dinamico('registrar_formaciones')

    form = RegistroComunitarioForm()
    tipos_creables = _tipos_permitidos('registrar')
    tipos_reportables = _tipos_permitidos('reportes')
    act_disponibles = _cargar_registro_choices(form, tipos_creables)
    instituciones = Institucion.query.all()
    comunidades = Comunidad.query.order_by(Comunidad.nombre_comunidad.asc()).all()
    niveles = Nivel.query.order_by(Nivel.nombre_nivel.asc()).all()

    if request.method == 'POST' and form.validate_on_submit():
        actividad_padre = Actividad.query.get(form.id_actividad.data)
        if actividad_padre:
            permiso_creacion = (
                'registrar_sensibilizaciones'
                if actividad_padre.tipo_actividad == 'SENSIBILIZACION'
                else 'registrar_formaciones'
            )
            verificar_permiso_dinamico(permiso_creacion)

        try:
            if not actividad_padre:
                raise ValueError('Debe vincular la formación a una actividad de campo existente.')

            formacion = _registrar_registro_comunitario(form)
            db.session.flush()
            modulo_auditoria = (
                'sensibilizaciones'
                if formacion.tipo_actividad == 'SENSIBILIZACION'
                else 'formaciones'
            )
            BitacoraService.registrar(
                modulo_auditoria, formacion.id_formacion, 'Crear', 'borrador',
                current_user.nombre_usuario, 'Registro comunitario creado'
            )
            db.session.commit()
            
            actividad_padre = Actividad.query.get(form.id_actividad.data)
            es_formacion = actividad_padre.tipo_actividad == 'FORMACION'
            
            modulo = 'gestionar_formaciones' if es_formacion else 'gestionar_sensibilizaciones'
            categoria = 'Formaciones' if es_formacion else 'Sensibilizaciones'
            etiqueta = 'formación' if es_formacion else 'sensibilización'
            
            mensaje = f'Se registró una nueva {etiqueta} comunitaria.'
            ServicioNotificacion.notificar_por_permiso(modulo, mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria=categoria)
            flash(f'{etiqueta.capitalize()} registrada con éxito.', 'success')
            return redirect(url_for('comunitario.formaciones_index'))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo registrar la formación o sensibilización.')
            flash('No se pudo registrar el formulario. Revise los datos e intente nuevamente.', 'error')

    formaciones_procesadas = [
        registro
        for registro in Formacion.obtener_historial_completo()
        if registro['tipo'] in _tipos_permitidos('ver')
    ]
    formaciones_procesadas, pagination = _paginar_lista(formaciones_procesadas)
    return render_template(
        'formaciones/index.html',
        form=form,
        formaciones=formaciones_procesadas,
        actividades_disponibles=act_disponibles,
        instituciones=instituciones,
        comunidades=comunidades,
        niveles=niveles,
        tipos_creables=tipos_creables,
        tipos_reportables=tipos_reportables,
        estados_transaccion=ESTADOS_TRANSACCION,
        pagination=pagination,
        per_page_options=(2, 3, 8),
    )


@comunitario_bp.route('/formaciones/editar/<int:id_formacion>', methods=['POST'])
@login_required
def formacion_editar(id_formacion):
    formacion = Formacion.query.get_or_404(id_formacion)
    permiso_edicion = (
        'editar_sensibilizaciones'
        if formacion.tipo_actividad == 'SENSIBILIZACION'
        else 'editar_formaciones'
    )
    verificar_permiso_dinamico(permiso_edicion)

    try:
        actividad = formacion.actividad
        tema_nuevo = normalize_text(
            request.form.get('edit_nombre_formacion', ''),
            max_length=180,
            field='El tema o campaña',
        )
        id_tecnico_nuevo = parse_positive_int(
            request.form.get('edit_tecnico'), field='El técnico'
        )
        tecnicos_asignados = {
            asignacion.id_tecnico for asignacion in actividad.tecnicos_asociados
        }
        if id_tecnico_nuevo not in tecnicos_asignados:
            raise ValueError('El técnico debe estar asignado a la actividad de origen.')
        tecnico_nuevo = Tecnico.query.get(id_tecnico_nuevo)
        if tecnico_nuevo is None:
            raise ValueError('El técnico seleccionado no existe.')

        tipo_destino_nuevo = request.form.get('edit_tipo_destino')
        id_institucion_nueva = request.form.get('edit_id_institucion', type=int) or 0
        institucion_id = _resolver_institucion_destino(
            tipo_destino_nuevo, id_institucion_nueva, actividad.id_comunidad
        )

        formacion.nombre_formacion = (
            f"{tema_nuevo}||{tecnico_nuevo.nombres} {tecnico_nuevo.apellidos}".strip()
        )
        formacion.tipo_destino = tipo_destino_nuevo
        formacion.id_tecnico = tecnico_nuevo.id_tecnico
        formacion.id_institucion = institucion_id

        modulo_auditoria = (
            'sensibilizaciones'
            if formacion.tipo_actividad == 'SENSIBILIZACION'
            else 'formaciones'
        )
        BitacoraService.registrar(
            modulo_auditoria, formacion.id_formacion, 'Modificar', 'Actualizado',
            current_user.nombre_usuario, 'Registro comunitario actualizado'
        )
        db.session.commit()
        es_formacion = formacion.tipo_actividad == 'FORMACION'
        mensaje = f'Se actualizó el registro #{id_formacion}.'
        permiso_notificacion = (
            'gestionar_formaciones' if es_formacion else 'gestionar_sensibilizaciones'
        )
        categoria = 'Formaciones' if es_formacion else 'Sensibilizaciones'
        ServicioNotificacion.notificar_por_permiso(
            permiso_notificacion, mensaje, emisor_id=current_user.id_usuario
        )
        ServicioNotificacion.crear_aviso(
            id_usuario=current_user.id_usuario, mensaje=mensaje, categoria=categoria
        )
        flash('Registro actualizado correctamente.', 'success')
    except ValueError as error:
        db.session.rollback()
        flash(str(error), 'error')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo actualizar la formación o sensibilización.')
        flash('No se pudo actualizar el registro. Revise los datos e intente nuevamente.', 'error')

    return redirect(url_for('comunitario.formaciones_index'))


@comunitario_bp.route('/formaciones/eliminar/<int:id_formacion>', methods=['POST'])
@login_required
def formacion_eliminar(id_formacion):
    formacion = Formacion.query.get_or_404(id_formacion)
    permiso_eliminacion = 'eliminar_sensibilizaciones' if formacion.tipo_actividad == 'SENSIBILIZACION' else 'eliminar_formaciones'
    verificar_permiso_dinamico(permiso_eliminacion)
    
    try:
        modulo_auditoria = (
            'sensibilizaciones'
            if formacion.tipo_actividad == 'SENSIBILIZACION'
            else 'formaciones'
        )
        BitacoraService.registrar(
            modulo_auditoria, formacion.id_formacion, 'Eliminar', None,
            current_user.nombre_usuario, 'Registro comunitario eliminado'
        )
        db.session.delete(formacion)
        db.session.commit()
        mensaje = f'Se eliminó la formación #{id_formacion}.'
        ServicioNotificacion.notificar_por_permiso('gestionar_formaciones', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Formaciones')
        flash('Formación eliminada del historial (La actividad base se mantiene).', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo eliminar la formación o sensibilización.')
        flash('No se pudo eliminar el registro.', 'error')

    return redirect(url_for('comunitario.formaciones_index'))


@comunitario_bp.route('/formaciones/cambiar_estado/<int:id_formacion>', methods=['POST'])
@login_required
def formacion_cambiar_estado(id_formacion):
    formacion = Formacion.query.get_or_404(id_formacion)
    permiso_estado = (
        'cambiar_estado_sensibilizaciones'
        if formacion.tipo_actividad == 'SENSIBILIZACION'
        else 'cambiar_estado_formaciones'
    )
    verificar_permiso_dinamico(permiso_estado)

    nuevo_estado = request.form.get('estado')
    if nuevo_estado not in ESTADOS_TRANSACCION:
        flash('El estado seleccionado no es válido.', 'error')
        return redirect(url_for('comunitario.formaciones_index'))

    try:
        modulo = (
            'sensibilizaciones'
            if formacion.tipo_actividad == 'SENSIBILIZACION'
            else 'formaciones'
        )
        BitacoraService.registrar(
            modulo, formacion.id_formacion, 'CambiarEstado', nuevo_estado,
            current_user.nombre_usuario, 'Estado del registro comunitario actualizado',
        )
        db.session.commit()
        flash('Estado actualizado correctamente.', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo actualizar el estado del registro comunitario.')
        flash('No se pudo actualizar el estado del registro.', 'error')
    return redirect(url_for('comunitario.formaciones_index'))