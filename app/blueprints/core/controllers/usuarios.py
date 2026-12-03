# app/blueprints/core/controllers/usuarios.py
import io
from datetime import datetime
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from flask import current_app, flash, redirect, render_template, request, url_for, abort, Response
from flask_login import current_user, login_required

from app import db
from app.blueprints.core import core_bp
from app.models.role import Permission, Role, UserPermissionOverride
from app.constants import LEGACY_PERMISSION_NAMES, RBAC_MODULES
from app.models.usuario import Usuario
from app.models.notificacion import Notificacion
from app.models.password_reset import PasswordReset
from app.services.auditoria import registrar_accion
from app.services.notificacion import ServicioNotificacion
from app.utils.authorization import (
    PERMISSION_FALLBACKS,
    current_permission_names,
    has_permission,
    is_superuser,
    is_superuser_role,
    usuario_gestionable,
    verificar_permiso_dinamico,
)
from app.utils.validation import parse_positive_int, validate_email, validate_new_password, validate_person_text


def _permisos_del_rol(rol):
    return {permiso.nombre_modulo for permiso in rol.permissions}


def _expandir_permisos(permisos):
    permisos = set(permisos)
    for permiso, fallbacks in PERMISSION_FALLBACKS.items():
        if permisos.intersection(fallbacks):
            permisos.add(permiso)
    return permisos


def _rol_asignable(rol):
    if not rol:
        return False
    if is_superuser():
        return True
    if is_superuser_role(rol.nombre_rol):
        return False
    permisos_operador = _expandir_permisos(current_permission_names())
    return _expandir_permisos(_permisos_del_rol(rol)).issubset(permisos_operador)


def _roles_asignables():
    roles = Role.query.order_by(Role.id_rol).all()
    return [rol for rol in roles if _rol_asignable(rol)]


def _usuario_gestionable(usuario):
    return usuario_gestionable(usuario)


def _normalizar_estatus_usuario(estatus, *, predeterminado=None):
    if estatus is None and predeterminado is not None:
        return predeterminado
    if estatus not in {'0', '1'}:
        raise ValueError('Seleccione un estado de cuenta válido.')
    return estatus == '1'


@core_bp.route('/admin/usuarios/')
@login_required
def usuario_index():
    verificar_permiso_dinamico('ver_usuarios')
    usuarios = Usuario.query.order_by(Usuario.nombre_usuario).all()
    roles = Role.query.order_by(Role.id_rol).all()
    usuarios_gestionables = {
        usuario.id_usuario for usuario in usuarios
        if _usuario_gestionable(usuario)
    }
    
    permisos = Permission.query.order_by(Permission.nombre_modulo).all()
    permisos_por_nombre = {permiso.nombre_modulo: permiso for permiso in permisos}
    permisos_por_modulo = []
    permisos_asignados = set()
    for module in RBAC_MODULES.values():
        permisos_modulo = [
            (accion, permisos_por_nombre[nombre])
            for accion, nombre in module['permissions'].items()
            if nombre in permisos_por_nombre
        ]
        if permisos_modulo:
            permisos_por_modulo.append((module['label'], permisos_modulo))
            permisos_asignados.update(permiso.nombre_modulo for _, permiso in permisos_modulo)
    permisos_sin_modulo = [
        permiso for permiso in permisos
        if permiso.nombre_modulo not in permisos_asignados
        and permiso.nombre_modulo not in LEGACY_PERMISSION_NAMES
    ]
    excepciones = {
        usuario.id_usuario: {
            override.id_modulo: override
            for override in UserPermissionOverride.query.filter_by(id_usuario=usuario.id_usuario).all()
        }
        for usuario in usuarios
    }
    return render_template(
        'usuarios/index.html',
        whitespaces=True,
        usuarios=usuarios,
        usuarios_gestionables=usuarios_gestionables,
        roles=roles,
        permisos=permisos,
        permisos_por_modulo=permisos_por_modulo,
        permisos_sin_modulo=permisos_sin_modulo,
        excepciones=excepciones,
        puede_gestionar_excepciones=has_permission('asignar_permisos_roles'),
    )


@core_bp.route('/admin/usuarios/reporte')
@login_required
def usuario_reporte():
    verificar_permiso_dinamico('reportes_usuarios')
    usuarios = Usuario.query.order_by(Usuario.nombre_usuario).all()
    
    ids_param = request.args.get('ids')
    if ids_param:
        id_list = [int(x) for x in ids_param.split(',') if x.strip().isdigit()]
        if id_list:
            usuarios = [u for u in usuarios if u.id_usuario in id_list]

    rol_filtro = request.args.get('rol', type=int)
    estatus_filtro = request.args.get('estatus')

    def coincide(u):
        if rol_filtro and u.id_rol != rol_filtro:
            return False
        if estatus_filtro == '1' and not u.estatus:
            return False
        if estatus_filtro == '0' and u.estatus:
            return False
        return True

    usuarios_finales = [u for u in usuarios if coincide(u)]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    elements = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=15, textColor=colors.HexColor('#16a34a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('SubTitleStyle', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor('#6b7280'), spaceAfter=12)
    
    header_cell_style = ParagraphStyle('HeaderCell', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=9, textColor=colors.whitesmoke)
    body_cell_style = ParagraphStyle('BodyCell', parent=styles['Normal'], fontName='Helvetica', fontSize=8, textColor=colors.HexColor('#374151'))
    
    elements.append(Paragraph("Reporte de Autenticación y Cuentas de Acceso Institucional", title_style))
    elements.append(Paragraph(f"Generado por: {current_user.correo} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    
    headers = [
        Paragraph("ID", header_cell_style),
        Paragraph("Nombre de Usuario", header_cell_style),
        Paragraph("Correo Electrónico", header_cell_style),
        Paragraph("Rol Asignado", header_cell_style),
        Paragraph("Estatus", header_cell_style)
    ]
    
    table_data = [headers]
    
    for u in usuarios_finales:
        estatus_txt = "Activo" if u.estatus else "Inactivo (Suspendido)"
        rol_txt = u.rol if u.rol else "Sin definir"
        
        table_data.append([
            Paragraph(f"#{u.id_usuario}", body_cell_style),
            Paragraph(u.nombre_usuario, body_cell_style),
            Paragraph(u.correo, body_cell_style),
            Paragraph(rol_txt, body_cell_style),
            Paragraph(estatus_txt, body_cell_style)
        ])
        
    t = Table(table_data, colWidths=[50, 180, 250, 140, 110])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#16a34a')),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 6),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#f9fafb')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('TOPPADDING', (0, 1), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 5),
    ]))
    
    elements.append(t)
    doc.build(elements)
    buffer.seek(0)
    
    return Response(buffer, mimetype='application/pdf', headers={'Content-Disposition': 'inline; filename=reporte_usuarios.pdf'})


@core_bp.route('/admin/usuarios/nuevo', methods=['GET', 'POST'])
@login_required
def usuario_nuevo():
    verificar_permiso_dinamico('registrar_usuarios')
    
    if request.method == 'POST':
        nombre = (request.form.get('nombre_usuario') or '').strip()
        correo = (request.form.get('correo') or '').strip().lower()
        id_rol_form = request.form.get('id_rol')
        password = request.form.get('password') or ''
        estatus_form = request.form.get('estatus')

        if not nombre or not correo or not password or not id_rol_form:
            flash('Nombre, correo, rol y contraseña son obligatorios.', 'error')
            roles = _roles_asignables()
            return render_template('usuarios/formulario.html', roles=roles)
        if password != (request.form.get('password_confirm') or ''):
            flash('Las contraseñas no coinciden.', 'error')
            roles = _roles_asignables()
            return render_template('usuarios/formulario.html', roles=roles)
            
        try:
            nombre = validate_person_text(nombre, field='El nombre')
            
            correo = validate_email(correo)
                
            validate_new_password(password)
            rol_destino = parse_positive_int(id_rol_form, field='El rol')
            bool_estatus = _normalizar_estatus_usuario(
                estatus_form,
                predeterminado=True,
            )
        except ValueError as error:
            flash(str(error), 'error')
            roles = _roles_asignables()
            return render_template('usuarios/formulario.html', roles=roles)

        rol_objetivo = Role.query.get(rol_destino)
        if not _rol_asignable(rol_objetivo):
            flash('No puede asignar un rol con permisos que no posee.', 'error')
            roles = _roles_asignables()
            return render_template('usuarios/formulario.html', roles=roles)

        existe = Usuario.query.filter(
            db.func.lower(Usuario.correo) == correo
        ).first()
        if existe:
            flash('Ya existe un usuario con ese correo.', 'error')
            roles = _roles_asignables()
            return render_template('usuarios/formulario.html', roles=roles)

        nuevo_usuario = Usuario(
            nombre_usuario=nombre,
            correo=correo,
            id_rol=rol_destino,
            estatus=bool_estatus
        )
        nuevo_usuario.set_password(password)

        db.session.add(nuevo_usuario)
        db.session.flush()
        registrar_accion(
            'Usuarios', nuevo_usuario.id_usuario, 'Crear', current_user.nombre_usuario,
            detalle='Cuenta de usuario creada',
            estado_nuevo='Activo' if nuevo_usuario.estatus else 'Inactivo',
        )
        registrar_accion(
            'Usuarios', nuevo_usuario.id_usuario, 'ActualizarPermisos', current_user.nombre_usuario,
            detalle='Rol inicial asignado',
            estado_nuevo=f'Rol {rol_destino}',
        )
        db.session.commit()
        mensaje = f"Se registró al nuevo usuario {nuevo_usuario.nombre_usuario}."
        ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=nuevo_usuario.id_usuario, mensaje=mensaje, categoria='Usuarios')

        flash('Usuario creado correctamente.', 'success')
        return redirect(url_for('core.usuario_index'))

    roles = _roles_asignables()
    return render_template('usuarios/formulario.html', roles=roles)


@core_bp.route('/admin/usuarios/<int:usuario_id>/editar', methods=['GET', 'POST'])
@login_required
def usuario_editar(usuario_id):
    verificar_permiso_dinamico('editar_usuarios')
    
    usuario = Usuario.query.get_or_404(usuario_id)

    if not is_superuser() and usuario.id_usuario == current_user.id_usuario:
        flash('Para modificar sus datos personales, utilice el módulo dedicado "Mi Perfil".', 'error')
        return redirect(url_for('core.usuario_index'))

    if not _usuario_gestionable(usuario):
        abort(403)

    if request.method == 'POST':
        rol_anterior = usuario.id_rol
        estado_anterior = usuario.estatus
        nombre_anterior = usuario.nombre_usuario
        credencial_actualizada = False
        nueva_pass = request.form.get('password') or ''
        confirmacion_pass = request.form.get('password_confirm') or ''
        if (nueva_pass or confirmacion_pass) and nueva_pass != confirmacion_pass:
            flash('Las contraseñas no coinciden.', 'error')
            return redirect(url_for('core.usuario_editar', usuario_id=usuario.id_usuario))
        nombre = (request.form.get('nombre_usuario') or '').strip()
        id_rol_form = request.form.get('id_rol')
        estatus_form = request.form.get('estatus')

        if id_rol_form and usuario.id_usuario != current_user.id_usuario:
            try:
                rol_destino = parse_positive_int(id_rol_form, field='El rol')
            except ValueError as error:
                flash(str(error), 'error')
                return redirect(url_for('core.usuario_index'))
            rol_objetivo = Role.query.get(rol_destino)
            if not _rol_asignable(rol_objetivo):
                flash('No puede asignar un rol con permisos que no posee.', 'error')
                return redirect(url_for('core.usuario_index'))
            usuario.id_rol = rol_objetivo.id_rol

        if estatus_form is not None and usuario.id_usuario != current_user.id_usuario:
            try:
                usuario.estatus = _normalizar_estatus_usuario(estatus_form)
            except ValueError as error:
                flash(str(error), 'error')
                return redirect(url_for('core.usuario_index'))

        if nombre:
            try:
                usuario.nombre_usuario = validate_person_text(nombre, field='El nombre')
            except ValueError as error:
                flash(str(error), 'error')
                return redirect(url_for('core.usuario_index'))

        if nueva_pass:
            try:
                validate_new_password(nueva_pass)
            except ValueError as error:
                flash(str(error), 'error')
                return redirect(url_for('core.usuario_index'))
            usuario.set_password(nueva_pass)
            credencial_actualizada = True

        if usuario.nombre_usuario != nombre_anterior:
            registrar_accion(
                'Usuarios', usuario.id_usuario, 'Modificar', current_user.nombre_usuario,
                detalle='Nombre de cuenta actualizado',
            )
        if usuario.id_rol != rol_anterior:
            registrar_accion(
                'Usuarios', usuario.id_usuario, 'ActualizarPermisos', current_user.nombre_usuario,
                detalle='Rol de cuenta actualizado',
                estado_nuevo=f'Rol {usuario.id_rol}',
            )
        if usuario.estatus != estado_anterior:
            registrar_accion(
                'Usuarios', usuario.id_usuario, 'ActualizarEstado', current_user.nombre_usuario,
                detalle='Estado de cuenta actualizado',
                estado_nuevo='Activo' if usuario.estatus else 'Inactivo',
            )
        if credencial_actualizada:
            registrar_accion(
                'Usuarios', usuario.id_usuario, 'CambiarCredencial', current_user.nombre_usuario,
                detalle='Credencial actualizada',
            )
        db.session.commit()
        mensaje = f"Tu perfil fue actualizado por {current_user.nombre_usuario}."
        ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', f'Se actualizó el usuario {usuario.nombre_usuario}.', emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=usuario.id_usuario, mensaje=mensaje, categoria='Usuarios')
        
        flash('Usuario actualizado correctamente.', 'success')
        return redirect(url_for('core.usuario_index'))

    roles = _roles_asignables()
    return render_template('usuarios/formulario.html', usuario=usuario, roles=roles)


@core_bp.route('/admin/usuarios/<int:usuario_id>/eliminar', methods=['POST'])
@login_required
def usuario_eliminar(usuario_id):
    verificar_permiso_dinamico('eliminar_usuarios')
    
    usuario = Usuario.query.get_or_404(usuario_id)
    
    if usuario.id_usuario == current_user.id_usuario:
        flash('No puede eliminar su propio usuario mientras esté autenticado en el sistema.', 'error')
        return redirect(url_for('core.usuario_index'))

    if not _usuario_gestionable(usuario):
        abort(403)

    usuario_id = usuario.id_usuario

    Notificacion.query.filter_by(id_usuario=usuario.id_usuario).delete(synchronize_session=False)
    PasswordReset.query.filter_by(user_id=usuario.id_usuario).delete(synchronize_session=False)
    registrar_accion(
        'Usuarios', usuario_id, 'Eliminar', current_user.nombre_usuario,
        detalle='Cuenta de usuario eliminada',
    )
    db.session.delete(usuario)
    db.session.commit()
    mensaje = f"Se eliminó la cuenta #{usuario_id}."
    ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', mensaje, emisor_id=current_user.id_usuario)

    flash('Usuario eliminado correctamente.', 'success')
    return redirect(url_for('core.usuario_index'))


@core_bp.route('/admin/usuarios/perfil', methods=['GET', 'POST'])
@login_required
def usuario_perfil():
    usuario = Usuario.query.get_or_404(current_user.id_usuario)
    if request.method == 'POST':
        nueva_pass = request.form.get('password') or ''
        confirmacion_pass = request.form.get('password_confirm') or ''
        if (nueva_pass or confirmacion_pass) and nueva_pass != confirmacion_pass:
            flash('Las contraseñas no coinciden.', 'error')
            return redirect(url_for('core.usuario_perfil'))

        nombre_anterior = usuario.nombre_usuario
        nombre = (request.form.get('nombre_usuario') or usuario.nombre_usuario).strip()
        try:
            usuario.nombre_usuario = validate_person_text(nombre, field='El nombre')
        except ValueError as error:
            flash(str(error), 'error')
            return redirect(url_for('core.usuario_index'))

        credencial_actualizada = bool(nueva_pass)
        if nueva_pass:
            try:
                validate_new_password(nueva_pass)
            except ValueError as error:
                flash(str(error), 'error')
                return redirect(url_for('core.usuario_index'))
            usuario.set_password(nueva_pass)

        if usuario.nombre_usuario != nombre_anterior:
            registrar_accion(
                'Usuarios', usuario.id_usuario, 'Modificar', usuario.nombre_usuario,
                detalle='Nombre de perfil actualizado',
            )
        if credencial_actualizada:
            registrar_accion(
                'Usuarios', usuario.id_usuario, 'CambiarCredencial', usuario.nombre_usuario,
                detalle='Credencial actualizada',
            )
        db.session.add(usuario)
        db.session.commit()
        flash('Perfil actualizado correctamente.', 'success')
        return redirect(url_for('core.usuario_index'))

    roles = Role.query.order_by(Role.id_rol).all()
    return render_template('usuarios/formulario.html', usuario=usuario, es_perfil=True, roles=roles)


@core_bp.route('/admin/notificaciones/leer', methods=['POST'])
@login_required
def marcar_notificaciones_leidas():
    from app.models.notificacion import Notificacion

    try:
        notificaciones_pendientes = Notificacion.query.filter(
            (Notificacion.id_usuario == current_user.id_usuario) | (Notificacion.id_usuario.is_(None)),
            Notificacion.leido == False
        ).all()

        for notif in notificaciones_pendientes:
            notif.leido = True
        
        db.session.commit()
        return {'status': 'success', 'message': 'Estatus de lectura sincronizado con éxito.'}, 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudieron marcar las notificaciones como leídas.')
        return {'status': 'error', 'message': 'No se pudieron actualizar las notificaciones.'}, 500


@core_bp.route('/admin/notificaciones/historial')
@login_required
def notificaciones_historial():
    from app.models.notificacion import Notificacion

    try:
        notificaciones_pendientes = Notificacion.query.filter(
            (Notificacion.id_usuario == current_user.id_usuario) | (Notificacion.id_usuario.is_(None)),
            Notificacion.leido == False
        ).all()

        for notif in notificaciones_pendientes:
            notif.leido = True
        
        db.session.commit()
    except Exception:
        db.session.rollback()

    historial = Notificacion.query.filter(
        (Notificacion.id_usuario == current_user.id_usuario) | (Notificacion.id_usuario.is_(None))
    ).order_by(Notificacion.fecha_creacion.desc()).all()

    return render_template('usuarios/notificaciones_historial.html', historial=historial)