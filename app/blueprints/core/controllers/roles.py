import io
import re
import unicodedata
from datetime import datetime
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from flask import current_app, flash, redirect, render_template, request, url_for, abort, Response
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.blueprints.core import core_bp
from app.models.role import (
    ModuloPermiso,
    ModuloSistema,
    Permission,
    Role,
    Permiso,
    UserPermissionOverride,
)
from app.models.usuario import Usuario
from app.services.auditoria import registrar_accion
from app.services.notificacion import ServicioNotificacion
from app.constants import KNOWN_PERMISSION_SLUGS, LEGACY_PERMISSION_NAMES, RBAC_MODULES
from app.utils.authorization import (
    has_permission,
    is_superuser_role,
    usuario_gestionable,
    verificar_permiso_dinamico,
)
from app.utils.validation import normalize_text

ACCIONES_PERMISO = {
    'leer', 'crear', 'actualizar', 'eliminar', 'reportes',
    'aprobar', 'publicar', 'retirar', 'cambiar_estado',
    'asignar', 'otra',
}


def _normalizar_nombre_rol(nombre):
    nombre = normalize_text(nombre, min_length=3, max_length=80, field='El nombre del rol')
    if is_superuser_role(nombre):
        raise ValueError('Ese nombre está reservado para el rol superusuario.')
    return nombre


def _normalizar_codigo_permiso(codigo):
    codigo = (codigo or '').strip().lower()
    if not re.fullmatch(r'[a-z][a-z0-9_]{2,79}', codigo):
        raise ValueError(
            'Use un código de 3 a 80 caracteres: letras minúsculas, números y guion bajo.'
        )
    if codigo in LEGACY_PERMISSION_NAMES:
        raise ValueError('Ese código está reservado para compatibilidad.')
    return codigo


def _permiso_sistema(nombre_permiso):
    return nombre_permiso in KNOWN_PERMISSION_SLUGS or nombre_permiso in LEGACY_PERMISSION_NAMES


def _crear_clave_modulo(nombre):
    normalizado = unicodedata.normalize('NFKD', nombre)
    normalizado = normalizado.encode('ascii', 'ignore').decode('ascii').lower()
    clave = re.sub(r'[^a-z0-9]+', '_', normalizado).strip('_')
    if not clave or len(clave) > 80:
        raise ValueError('El nombre debe producir un identificador válido de hasta 80 caracteres.')
    return clave


def _validar_descripcion(descripcion, requerido=True):
    descripcion = (descripcion or '').strip()
    if requerido and not descripcion:
        raise ValueError('La descripción es obligatoria.')
    if len(descripcion) > 500:
        raise ValueError('La descripción no puede superar los 500 caracteres.')
    return descripcion


# =============================================================================
#  RUTAS DE ROLES
# =============================================================================

@core_bp.route('/admin/roles/')
@login_required
def rol_index():
    verificar_permiso_dinamico('ver_roles')
    roles = Role.query.order_by(Role.id_rol).all()
    
    # 🌟 Agrupación inteligente idéntica a la vista de Usuarios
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
            
    # Manejo seguro por si no has importado LEGACY_PERMISSION_NAMES en este archivo
    try:
        from app.constants import LEGACY_PERMISSION_NAMES
        legacy_names = LEGACY_PERMISSION_NAMES
    except ImportError:
        legacy_names = []

    permisos_sin_modulo = [
        permiso for permiso in permisos
        if permiso.nombre_modulo not in permisos_asignados
        and permiso.nombre_modulo not in legacy_names
    ]
            
    return render_template(
        'roles/index.html', 
        roles=roles, 
        permisos_por_modulo=permisos_por_modulo,
        permisos_sin_modulo=permisos_sin_modulo
    )

@core_bp.route('/admin/roles/reporte')
@login_required
def rol_reporte():
    verificar_permiso_dinamico('reportes_roles')
    roles = Role.query.order_by(Role.id_rol).all()
    
    ids_param = request.args.get('ids')
    if ids_param:
        id_list = [int(x) for x in ids_param.split(',') if x.strip().isdigit()]
        if id_list:
            roles = [r for r in roles if r.id_rol in id_list]

    nivel_filtro = request.args.get('nivel', '')
    permiso_filtro = request.args.get('permiso_filtro', type=int)

    def coincide(rol):
        cantidad = len(rol.permissions)
        is_root = rol.nombre_rol.lower() in ('superusuario', 'super usuario')

        if nivel_filtro == 'raiz' and not is_root:
            return False
        if nivel_filtro == 'privilegiado' and (is_root or cantidad <= 15):
            return False
        if nivel_filtro == 'estandar' and (is_root or cantidad > 15):
            return False

        if permiso_filtro:
            tiene_permiso = any(p.id_modulo == permiso_filtro for p in rol.permissions)
            if not tiene_permiso:
                return False

        return True

    roles_finales = [r for r in roles if coincide(r)]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    elements = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=15, textColor=colors.HexColor('#16a34a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('SubTitleStyle', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor('#6b7280'), spaceAfter=12)
    
    header_cell_style = ParagraphStyle('HeaderCell', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=9, textColor=colors.whitesmoke)
    body_cell_style = ParagraphStyle('BodyCell', parent=styles['Normal'], fontName='Helvetica', fontSize=8, textColor=colors.HexColor('#374151'))
    
    elements.append(Paragraph("Reporte de Auditoría: Matriz de Seguridad y Accesos", title_style))
    elements.append(Paragraph(f"Generado por: {current_user.correo} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    
    headers = [
        Paragraph("ID", header_cell_style),
        Paragraph("Denominación del Rol", header_cell_style),
        Paragraph("Capacidad (Permisos)", header_cell_style),
        Paragraph("Nivel de Acceso", header_cell_style)
    ]
    
    table_data = [headers]
    
    for rol in roles_finales:
        cantidad_permisos = len(rol.permissions)
        
        nivel_acceso = "Estándar"
        if rol.nombre_rol.lower() in ('superusuario', 'super usuario'):
            nivel_acceso = "Raíz (Acceso Total)"
        elif cantidad_permisos > 15:
            nivel_acceso = "Privilegiado"

        table_data.append([
            Paragraph(f"#{rol.id_rol}", body_cell_style),
            Paragraph(rol.nombre_rol, body_cell_style),
            Paragraph(f"{cantidad_permisos} permisos asignados", body_cell_style),
            Paragraph(nivel_acceso, body_cell_style)
        ])
        
    t = Table(table_data, colWidths=[50, 200, 150, 140])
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
    
    return Response(buffer, mimetype='application/pdf', headers={'Content-Disposition': 'inline; filename=auditoria_roles_seguridad.pdf'})


@core_bp.route('/admin/roles/nuevo', methods=['GET', 'POST'])
@login_required
def rol_nuevo():
    verificar_permiso_dinamico('registrar_roles')
    
    if request.method == 'POST':
        nombre = (request.form.get('nombre') or '').strip()
        
        if not nombre:
            flash('Nombre obligatorio.', 'error')
            return render_template('roles/formulario.html')
        try:
            nombre = _normalizar_nombre_rol(nombre)
        except ValueError as error:
            flash(str(error), 'error')
            return render_template('roles/formulario.html')

        if nombre.casefold() == 'administrador' and not is_superuser_role(current_user.rol):
            flash('Solo el superusuario puede crear el rol Administrador.', 'error')
            return render_template('roles/formulario.html')

        if Role.query.filter(db.func.lower(Role.nombre_rol) == nombre.lower()).first():
            flash('Rol ya existe.', 'error')
            return render_template('roles/formulario.html')

        rol = Role(nombre=nombre)
        
        try:
            db.session.add(rol)
            db.session.flush()
            if nombre.lower() == 'administrador':
                permisos_admin = Permission.query.filter(
                    ~Permission.nombre_modulo.in_({
                        'aprobar_divulgaciones',
                        'publicar_divulgaciones',
                        'despublicar_divulgaciones',
                    })
                ).all()
                for permiso in permisos_admin:
                    db.session.add(Permiso(id_rol=rol.id_rol, id_modulo=permiso.id_modulo))
            registrar_accion(
                'Roles', rol.id_rol, 'Crear', current_user.nombre_usuario,
                detalle='Rol creado',
            )
            if nombre.lower() == 'administrador':
                registrar_accion(
                    'Roles', rol.id_rol, 'ActualizarPermisos', current_user.nombre_usuario,
                    detalle='Permisos predeterminados asignados',
                )
            db.session.commit()
            mensaje = f"Se creó el rol institucional '{rol.nombre_rol}'."
            ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Seguridad')

            if nombre.lower() == 'administrador':
                flash('Rol Administrador registrado con sus permisos institucionales por defecto.', 'success')
            else:
                flash('Rol registrado. Ahora defina sus accesos.', 'success')
            
            return redirect(url_for('core.rol_gestionar_permisos', rol_id=rol.id_rol))
            
        except Exception as e:
            db.session.rollback()
            flash('Error de consistencia en la base de datos.', 'error')
            return render_template('roles/formulario.html')

    return render_template('roles/formulario.html')


@core_bp.route('/admin/roles/<int:rol_id>/editar', methods=['GET', 'POST'])
@login_required
def rol_editar(rol_id):
    verificar_permiso_dinamico('editar_roles')
    
    rol = Role.query.get_or_404(rol_id)
    if is_superuser_role(rol.nombre_rol):
        flash('El rol superusuario es estructural y no puede renombrarse.', 'error')
        abort(403)
        
    if request.method == 'POST':
        nombre_anterior = rol.nombre_rol
        try:
            nuevo_nombre = _normalizar_nombre_rol(request.form.get('nombre') or rol.nombre_rol)
            conflicto = Role.query.filter(
                db.func.lower(Role.nombre_rol) == nuevo_nombre.lower(),
                Role.id_rol != rol.id_rol,
            ).first()
            if conflicto:
                flash('Ya existe otro rol con ese nombre.', 'error')
                return render_template('roles/formulario.html', rol=rol)
            rol.nombre_rol = nuevo_nombre
        except ValueError as error:
            flash(str(error), 'error')
            return render_template('roles/formulario.html', rol=rol)
        
        try:
            if rol.nombre_rol != nombre_anterior:
                registrar_accion(
                    'Roles', rol.id_rol, 'Modificar', current_user.nombre_usuario,
                    detalle='Nombre de rol actualizado',
                )
            db.session.commit()
            mensaje = f"El rol '{nombre_anterior}' fue renombrado a '{rol.nombre_rol}'."
            ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Seguridad')

            flash('Nombre del rol actualizado con éxito.', 'success')
            return redirect(url_for('core.rol_index'))
        except Exception:
            db.session.rollback()
            flash('Error al actualizar el rol.', 'error')
            return render_template('roles/formulario.html', rol=rol)

    return render_template('roles/formulario.html', rol=rol)


@core_bp.route('/admin/roles/<int:rol_id>/eliminar', methods=['POST'])
@login_required
def rol_eliminar(rol_id):
    verificar_permiso_dinamico('eliminar_roles')
    
    rol = Role.query.get_or_404(rol_id)
    if is_superuser_role(rol.nombre_rol):
        flash('El rol superusuario es estructural y no puede eliminarse.', 'error')
        abort(403)
        
    rol_id_temp = rol.id_rol
    rol_nombre_temp = rol.nombre_rol
    if rol.usuarios:
        flash('Reasigne los usuarios antes de eliminar este rol.', 'error')
        return redirect(url_for('core.rol_index'))
    
    try:
        registrar_accion(
            'Roles', rol_id_temp, 'Eliminar', current_user.nombre_usuario,
            detalle='Rol eliminado',
        )
        db.session.delete(rol)
        db.session.commit()
        mensaje = f"El rol '{rol_nombre_temp}' fue eliminado del esquema de seguridad."
        ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Seguridad')

        flash('Rol eliminado con éxito.', 'success')
        return redirect(url_for('core.rol_index'))
    except Exception:
        db.session.rollback()
        flash('No se puede eliminar el rol debido a restricciones de integridad en la base de datos.', 'error')
        return redirect(url_for('core.rol_index'))


@core_bp.route('/admin/roles/<int:rol_id>/permisos', methods=['GET', 'POST'])
@login_required
def rol_gestionar_permisos(rol_id):
    verificar_permiso_dinamico('asignar_permisos_roles')
    
    rol = Role.query.get_or_404(rol_id)
    rol_raiz = is_superuser_role(rol.nombre_rol)
    if rol_raiz and request.method == 'POST':
        flash('El rol superusuario tiene acceso total permanente y no se modifica desde esta matriz.', 'error')
        abort(403)
        
    permisos = Permission.query.order_by(Permission.nombre_modulo).all()
    permisos_por_id = {permiso.id_modulo: permiso for permiso in permisos}
    modulos = ModuloSistema.query.order_by(ModuloSistema.nombre).all()
    relaciones_modulo_permiso = ModuloPermiso.query.all()
    ids_modulos_mapa_funcionales = {
        modulo.id_modulo_sistema
        for modulo in modulos
        if modulo.clave in {
            'mapas_riesgo', 'mapas_climaticos', 'elementos_mapa', 'simbologia',
        }
    }
    permisos_mapa_funcionales = {
        relacion.id_modulo
        for relacion in relaciones_modulo_permiso
        if relacion.id_modulo_sistema in ids_modulos_mapa_funcionales
    }
    acciones_por_modulo = {modulo.id_modulo_sistema: [] for modulo in modulos}
    permisos_en_modulos = set()
    for relacion in relaciones_modulo_permiso:
        permiso = permisos_por_id.get(relacion.id_modulo)
        if permiso and relacion.id_modulo_sistema in acciones_por_modulo:
            acciones_por_modulo[relacion.id_modulo_sistema].append(
                (relacion.accion, permiso)
            )
            permisos_en_modulos.add(permiso.id_modulo)

    matriz = []
    acciones_formacion_sensibilizacion = []
    grupo_formacion_agregado = False
    for modulo in modulos:
        if (
            (modulo.clave == 'mapas' or modulo.nombre.strip().lower() == 'mapas')
            and not any(
                permiso.nombre_modulo not in LEGACY_PERMISSION_NAMES
                and permiso.id_modulo not in permisos_mapa_funcionales
                for _, permiso in acciones_por_modulo[modulo.id_modulo_sistema]
            )
        ):
            continue

        if modulo.clave in {'formaciones', 'sensibilizaciones'}:
            if not grupo_formacion_agregado:
                matriz.append((
                    'formaciones_sensibilizaciones',
                    {'label': 'Formaciones y sensibilizaciones'},
                    acciones_formacion_sensibilizacion,
                ))
                grupo_formacion_agregado = True
            prefijo = modulo.clave
            acciones_formacion_sensibilizacion.extend(
                (f'{prefijo}_{accion}', permiso)
                for accion, permiso in sorted(
                    acciones_por_modulo[modulo.id_modulo_sistema],
                    key=lambda item: (
                        item[0] != 'leer',
                        item[0],
                        item[1].nombre_modulo,
                    ),
                )
            )
            continue

        matriz.append((
            modulo.clave,
            {'label': modulo.nombre},
            sorted(
                acciones_por_modulo[modulo.id_modulo_sistema],
                key=lambda item: (item[0] != 'leer', item[0], item[1].nombre_modulo),
            ),
        ))

    permisos_personalizados = [
        permiso for permiso in permisos
        if permiso.id_modulo not in permisos_en_modulos
        and permiso.nombre_modulo not in LEGACY_PERMISSION_NAMES
    ]
    if permisos_personalizados:
        matriz.append((
            'sin_modulo',
            {'label': 'Permisos sin módulo'},
            [('personalizado', permiso) for permiso in permisos_personalizados],
        ))
    
    if request.method == 'POST':
        if not is_superuser_role(current_user.rol) and any(
            not has_permission(permiso.nombre_modulo)
            for permiso in rol.permissions
        ):
            abort(403)

        seleccion = {
            int(pid) for pid in request.form.getlist('permisos')
            if pid.isdigit()
        }
        permisos_seleccionados = [
            permiso for permiso in permisos
            if permiso.id_modulo in seleccion
        ]
        if len(permisos_seleccionados) != len(seleccion):
            flash('La selección contiene permisos inexistentes.', 'error')
            return render_template(
                'roles/permisos.html', rol=rol, permisos=permisos,
                matriz=matriz, rol_raiz=rol_raiz,
                seleccion_actual=seleccion,
            )
        if not is_superuser_role(current_user.rol):
            if any(
                not has_permission(permiso.nombre_modulo)
                for permiso in permisos_seleccionados
            ):
                abort(403)

        for modulo in modulos:
            acciones = acciones_por_modulo[modulo.id_modulo_sistema]
            permiso_leer = next(
                (permiso for accion, permiso in acciones if accion == 'leer'),
                None,
            )
            acciones_internas = [
                permiso.id_modulo
                for accion, permiso in acciones
                if accion != 'leer'
            ]
            if any(permiso_id in seleccion for permiso_id in acciones_internas):
                if not permiso_leer or permiso_leer.id_modulo not in seleccion:
                    flash(
                        f"En el módulo '{modulo.nombre}' debe seleccionar primero 'Leer / Acceso' para asignar acciones.",
                        'error',
                    )
                    return render_template(
                        'roles/permisos.html',
                        rol=rol,
                        permisos=permisos,
                        matriz=matriz,
                        rol_raiz=rol_raiz,
                        seleccion_actual=seleccion,
                    )
        try:
            Permiso.query.filter_by(id_rol=rol.id_rol).delete()
            
            for pid in seleccion:
                db.session.add(Permiso(id_rol=rol.id_rol, id_modulo=pid))
            
            registrar_accion(
                'Roles', rol.id_rol, 'ActualizarPermisos', current_user.nombre_usuario,
                detalle='Matriz de permisos del rol actualizada',
            )
            db.session.commit()
            mensaje = f"Se actualizaron los permisos del rol '{rol.nombre_rol}'."
            ServicioNotificacion.notificar_por_permiso('gestionar_usuarios', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Seguridad')

            flash('Matriz de accesos actualizada con éxito.', 'success')
            return redirect(url_for('core.rol_index'))
            
        except Exception as e:
            db.session.rollback()
            flash('Error crítico al guardar la matriz de accesos.', 'error')
            return redirect(url_for('core.rol_index'))

    return render_template('roles/permisos.html', rol=rol, permisos=permisos, matriz=matriz, rol_raiz=rol_raiz)


@core_bp.route('/admin/usuarios/<int:usuario_id>/permisos-excepciones', methods=['POST'])
@login_required
def usuario_permiso_excepcion(usuario_id):
    verificar_permiso_dinamico('asignar_permisos_roles')

    usuario = Usuario.query.get_or_404(usuario_id)
    if is_superuser_role(usuario.rol):
        flash('El superusuario tiene acceso total permanente y no admite permisos individuales.', 'error')
        return redirect(url_for('usuario.index'))
    if not usuario_gestionable(usuario):
        abort(403)

    permiso_id = request.form.get('permiso_id', type=int)
    efecto = request.form.get('efecto')
    if not permiso_id or efecto not in {'conceder', 'revocar', 'quitar'}:
        flash('La excepción de permiso no es válida.', 'error')
        return redirect(url_for('usuario.index'))

    permiso = Permission.query.get_or_404(permiso_id)
    if (
        efecto in {'conceder', 'quitar'}
        and not is_superuser_role(current_user.rol)
        and not has_permission(permiso.nombre_modulo)
    ):
        permiso_base = (
            usuario.role
            and permiso.nombre_modulo in {
                item.nombre_modulo for item in usuario.role.permissions
            }
        )
        if efecto == 'conceder' or (efecto == 'quitar' and permiso_base):
            flash('No puede conceder un permiso que no posee.', 'error')
            return redirect(url_for('core.usuario_index'))
    modulo_padre = next(
        (
            module for module in RBAC_MODULES.values()
            if permiso.nombre_modulo in module['permissions'].values()
        ),
        None,
    )
    if modulo_padre:
        permiso_lectura = modulo_padre['permissions']['leer']
        permisos_modulo = set(modulo_padre['permissions'].values())
        if efecto == 'conceder' and permiso.nombre_modulo != permiso_lectura and not usuario.has_permission(permiso_lectura):
            flash('Primero debe conceder el permiso "Leer" del módulo antes de asignar acciones internas.', 'error')
            return redirect(url_for('usuario.index'))
        if efecto == 'revocar' and permiso.nombre_modulo == permiso_lectura:
            conserva_accion = any(
                usuario.has_permission(nombre)
                for nombre in permisos_modulo
                if nombre != permiso_lectura
            )
            if conserva_accion:
                flash('No puede revocar el acceso al módulo mientras conserve acciones internas.', 'error')
                return redirect(url_for('usuario.index'))
    override = UserPermissionOverride.query.get((usuario.id_usuario, permiso.id_modulo))
    try:
        hubo_cambio = True
        if efecto == 'quitar':
            if override:
                db.session.delete(override)
            else:
                hubo_cambio = False
        elif override:
            nuevo_efecto = efecto == 'conceder'
            hubo_cambio = override.concedido != nuevo_efecto
            override.concedido = nuevo_efecto
        else:
            db.session.add(UserPermissionOverride(
                id_usuario=usuario.id_usuario,
                id_modulo=permiso.id_modulo,
                concedido=efecto == 'conceder',
            ))
        if hubo_cambio:
            registrar_accion(
                'Roles', usuario.id_usuario, 'ActualizarPermisos', current_user.nombre_usuario,
                detalle=f'Excepción de permiso #{permiso.id_modulo} actualizada',
                estado_nuevo=efecto,
            )
        db.session.commit()
        flash('Excepción individual actualizada correctamente.', 'success')
    except Exception:
        db.session.rollback()
        flash('No se pudo actualizar la excepción individual.', 'error')

    return redirect(url_for('usuario.index'))


# =============================================================================
#  CATÁLOGO DE MÓDULOS DEL SISTEMA
# =============================================================================

@core_bp.route('/admin/modulos/')
@login_required
def modulo_index():
    verificar_permiso_dinamico('ver_permisos')
    modulos = ModuloSistema.query.order_by(ModuloSistema.nombre).all()
    return render_template(
        'roles/modulos_index.html',
        modulos=modulos,
        modulos_integrados=set(RBAC_MODULES),
    )


@core_bp.route('/admin/modulos/nuevo', methods=['GET', 'POST'])
@login_required
def modulo_nuevo():
    verificar_permiso_dinamico('registrar_permisos')
    if request.method == 'POST':
        nombre = (request.form.get('nombre') or '').strip()
        try:
            if not 3 <= len(nombre) <= 100:
                raise ValueError('El nombre del módulo debe tener entre 3 y 100 caracteres.')
            descripcion = _validar_descripcion(request.form.get('descripcion'), requerido=False)
            clave = _crear_clave_modulo(nombre)
            existente = ModuloSistema.query.filter(
                or_(
                    db.func.lower(ModuloSistema.nombre) == nombre.casefold(),
                    ModuloSistema.clave == clave,
                )
            ).first()
            if existente:
                raise ValueError('Ya existe un módulo con ese nombre o identificador.')

            modulo = ModuloSistema(clave=clave, nombre=nombre, descripcion=descripcion)
            db.session.add(modulo)
            db.session.flush()
            registrar_accion(
                'Roles', modulo.id_modulo_sistema, 'Crear', current_user.nombre_usuario,
                detalle=f'Módulo funcional {modulo.nombre} registrado',
            )
            db.session.commit()
            flash('Módulo registrado. Ahora puede vincularle permisos desde el catálogo de permisos.', 'success')
            return redirect(url_for('core.modulo_index'))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
        except Exception:
            db.session.rollback()
            flash('No se pudo registrar el módulo.', 'error')

    return render_template(
        'roles/modulo_formulario.html',
        modulo=None,
        nombre=request.form.get('nombre', ''),
        descripcion=request.form.get('descripcion', ''),
    )


@core_bp.route('/admin/modulos/<int:modulo_id>/editar', methods=['GET', 'POST'])
@login_required
def modulo_editar(modulo_id):
    verificar_permiso_dinamico('editar_permisos')
    modulo = ModuloSistema.query.get_or_404(modulo_id)
    if request.method == 'POST':
        nombre = (request.form.get('nombre') or '').strip()
        try:
            if not 3 <= len(nombre) <= 100:
                raise ValueError('El nombre del módulo debe tener entre 3 y 100 caracteres.')
            descripcion = _validar_descripcion(request.form.get('descripcion'), requerido=False)
            existente = ModuloSistema.query.filter(
                db.func.lower(ModuloSistema.nombre) == nombre.casefold(),
                ModuloSistema.id_modulo_sistema != modulo.id_modulo_sistema,
            ).first()
            if existente:
                raise ValueError('Ya existe otro módulo con ese nombre.')

            nombre_anterior = modulo.nombre
            modulo.nombre = nombre
            modulo.descripcion = descripcion
            registrar_accion(
                'Roles', modulo.id_modulo_sistema, 'Modificar', current_user.nombre_usuario,
                detalle=f'Módulo {nombre_anterior} actualizado',
            )
            db.session.commit()
            flash('Módulo actualizado correctamente.', 'success')
            return redirect(url_for('core.modulo_index'))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
        except Exception:
            db.session.rollback()
            flash('No se pudo actualizar el módulo.', 'error')

    return render_template(
        'roles/modulo_formulario.html',
        modulo=modulo,
        nombre=request.form.get('nombre', modulo.nombre),
        descripcion=request.form.get('descripcion', modulo.descripcion or ''),
    )


@core_bp.route('/admin/modulos/<int:modulo_id>/eliminar', methods=['POST'])
@login_required
def modulo_eliminar(modulo_id):
    verificar_permiso_dinamico('eliminar_permisos')
    modulo = ModuloSistema.query.get_or_404(modulo_id)
    if modulo.clave in RBAC_MODULES:
        flash('Los módulos integrados del sistema no se pueden eliminar.', 'error')
        return redirect(url_for('core.modulo_index'))
    if ModuloPermiso.query.filter_by(
        id_modulo_sistema=modulo.id_modulo_sistema
    ).first():
        flash('Quite o reasigne los permisos vinculados antes de eliminar este módulo.', 'error')
        return redirect(url_for('core.modulo_index'))

    try:
        registrar_accion(
            'Roles', modulo.id_modulo_sistema, 'Eliminar', current_user.nombre_usuario,
            detalle=f'Módulo {modulo.nombre} eliminado',
        )
        db.session.delete(modulo)
        db.session.commit()
        flash('Módulo eliminado del catálogo.', 'success')
    except Exception:
        db.session.rollback()
        flash('No se pudo eliminar el módulo.', 'error')
    return redirect(url_for('core.modulo_index'))


# =============================================================================
#  CATÁLOGO DE PERMISOS / ACCIONES
# =============================================================================

@core_bp.route('/admin/permisos/')
@login_required
def permiso_index():
    verificar_permiso_dinamico('ver_permisos')
    page = request.args.get('page', 1, type=int)
    pagination = Permission.query.order_by(Permission.id_modulo).paginate(page=page, per_page=10)
    ids_pagina = [permiso.id_modulo for permiso in pagination.items]
    relaciones = ModuloPermiso.query.filter(
        ModuloPermiso.id_modulo.in_(ids_pagina)
    ).all() if ids_pagina else []
    modulos_por_id = {
        modulo.id_modulo_sistema: modulo
        for modulo in ModuloSistema.query.all()
    }
    permisos_por_modulo = {}
    for relacion in relaciones:
        modulo = modulos_por_id.get(relacion.id_modulo_sistema)
        if modulo:
            permisos_por_modulo.setdefault(relacion.id_modulo, []).append(
                (modulo.nombre, relacion.accion)
            )

    ids_asignados = set()
    ids_con_excepciones = set()
    if ids_pagina:
        ids_asignados = {
            id_modulo for (id_modulo,) in db.session.query(Permiso.id_modulo)
            .filter(Permiso.id_modulo.in_(ids_pagina)).distinct().all()
        }
        ids_con_excepciones = {
            id_modulo for (id_modulo,) in db.session.query(UserPermissionOverride.id_modulo)
            .filter(UserPermissionOverride.id_modulo.in_(ids_pagina)).distinct().all()
        }
    permisos_eliminables = {
        permiso.id_modulo for permiso in pagination.items
        if not _permiso_sistema(permiso.nombre_modulo)
        and permiso.id_modulo not in ids_asignados
        and permiso.id_modulo not in ids_con_excepciones
    }
    return render_template(
        'roles/permisos_index.html',
        pagination=pagination,
        permisos=pagination.items,
        permisos_por_modulo=permisos_por_modulo,
        permisos_eliminables=permisos_eliminables,
        permisos_sistema=set(KNOWN_PERMISSION_SLUGS) | LEGACY_PERMISSION_NAMES,
    )


@core_bp.route('/admin/permisos/nuevo', methods=['GET', 'POST'])
@login_required
def permiso_nuevo():
    verificar_permiso_dinamico('registrar_permisos')

    if request.method == 'POST':
        try:
            codigo = _normalizar_codigo_permiso(request.form.get('nombre'))
            descripcion = _validar_descripcion(request.form.get('descripcion'))
            modulo_id = request.form.get('id_modulo_sistema', type=int)
            modulo = ModuloSistema.query.get(modulo_id) if modulo_id else None
            if not modulo:
                raise ValueError('Seleccione un módulo existente.')
            accion = (request.form.get('accion') or '').strip()
            if accion not in ACCIONES_PERMISO:
                raise ValueError('Seleccione una acción válida para el módulo.')
            if Permission.query.filter_by(nombre_modulo=codigo).first():
                raise ValueError('Ya existe un módulo o permiso con ese código.')

            permiso = Permission(nombre=codigo, descripcion=descripcion)
            db.session.add(permiso)
            db.session.flush()
            db.session.add(ModuloPermiso(
                id_modulo_sistema=modulo.id_modulo_sistema,
                id_modulo=permiso.id_modulo,
                accion=accion,
            ))
            registrar_accion(
                'Roles', permiso.id_modulo, 'Crear', current_user.nombre_usuario,
                detalle=f'Permiso {codigo} agregado al módulo {modulo.nombre}',
            )
            db.session.commit()
            flash('Permiso registrado y vinculado al módulo. Asígnelo a los roles correspondientes.', 'success')
            return redirect(url_for('core.permiso_index'))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
        except Exception:
            db.session.rollback()
            flash('No se pudo registrar el módulo o permiso.', 'error')

    return render_template(
        'roles/permiso_formulario.html',
        permiso=None,
        modulos=ModuloSistema.query.order_by(ModuloSistema.nombre).all(),
    )


@core_bp.route('/admin/permisos/<int:permiso_id>/eliminar', methods=['POST'])
@login_required
def permiso_eliminar(permiso_id):
    verificar_permiso_dinamico('eliminar_permisos')
    permiso = Permission.query.get_or_404(permiso_id)

    if _permiso_sistema(permiso.nombre_modulo):
        flash('Los permisos integrados del sistema no se pueden eliminar.', 'error')
        return redirect(url_for('core.permiso_index'))

    tiene_roles = Permiso.query.filter_by(id_modulo=permiso.id_modulo).first()
    tiene_excepciones = UserPermissionOverride.query.filter_by(
        id_modulo=permiso.id_modulo
    ).first()
    if tiene_roles or tiene_excepciones:
        flash('No se puede eliminar: el permiso está asignado a roles o tiene excepciones de usuario.', 'error')
        return redirect(url_for('core.permiso_index'))

    try:
        registrar_accion(
            'Roles', permiso.id_modulo, 'Eliminar', current_user.nombre_usuario,
            detalle=f'Permiso personalizado {permiso.nombre_modulo} eliminado del catálogo',
        )
        db.session.delete(permiso)
        db.session.commit()
        flash('Módulo o permiso eliminado del catálogo.', 'success')
    except Exception:
        db.session.rollback()
        flash('No se pudo eliminar el módulo o permiso.', 'error')
    return redirect(url_for('core.permiso_index'))


@core_bp.route('/admin/permisos/reporte')
@login_required
def permiso_reporte():
    verificar_permiso_dinamico('reportes_permisos')
    permisos = Permission.query.order_by(Permission.nombre_modulo).all()
    
    # 1. Filtros parametrizados
    modulo_filtro = request.args.get('modulo', '').strip().lower()
    asignacion_filtro = request.args.get('asignacion', '').strip()
    
    def coincide_permiso(p):
        # Filtrar por módulo (buscando palabras clave en el nombre del permiso)
        if modulo_filtro:
            if modulo_filtro not in p.nombre_modulo:
                return False
        
        # Filtrar por exposición/asignación
        cantidad_roles = len(p.roles)
        if asignacion_filtro == 'huerfanos' and cantidad_roles > 0:
            return False
        if asignacion_filtro == 'asignados' and cantidad_roles == 0:
            return False
            
        return True
        
    permisos_finales = [p for p in permisos if coincide_permiso(p)]

    # 🌟 GENERACIÓN DE PDF PROFESIONAL PARA PERMISOS
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    elements = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=15, textColor=colors.HexColor('#16a34a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('SubTitleStyle', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor('#6b7280'), spaceAfter=12)
    
    header_cell_style = ParagraphStyle('HeaderCell', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=9, textColor=colors.whitesmoke)
    body_cell_style = ParagraphStyle('BodyCell', parent=styles['Normal'], fontName='Helvetica', fontSize=8, textColor=colors.HexColor('#374151'))
    
    elements.append(Paragraph("Catálogo Global de Privilegios y Permisos (RBAC)", title_style))
    elements.append(Paragraph(f"Generado por: {current_user.correo} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    
    headers = [
        Paragraph("ID", header_cell_style),
        Paragraph("Slug / Nombre Técnico", header_cell_style),
        Paragraph("Descripción del Acceso", header_cell_style),
        Paragraph("Roles Asignados", header_cell_style)
    ]
    
    table_data = [headers]
    
    for permiso in permisos_finales:
        descripcion_txt = permiso.descripcion or getattr(permiso, 'descripcion_modulo', 'Sin descripción')
        cantidad = len(permiso.roles)
        roles_txt = f"{cantidad} rol(es)" if cantidad > 0 else "Sin asignar (Inactivo)"
        
        table_data.append([
            Paragraph(f"#{permiso.id_modulo}", body_cell_style),
            Paragraph(permiso.nombre_modulo, body_cell_style),
            Paragraph(descripcion_txt, body_cell_style),
            Paragraph(roles_txt, body_cell_style)
        ])
        
    t = Table(table_data, colWidths=[50, 180, 400, 100])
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
    
    return Response(buffer, mimetype='application/pdf', headers={'Content-Disposition': 'inline; filename=reporte_permisos_catalogo.pdf'})

@core_bp.route('/admin/permisos/<int:permiso_id>/editar', methods=['GET', 'POST'])
@login_required
def permiso_editar(permiso_id):
    verificar_permiso_dinamico('editar_permisos')

    permiso = Permission.query.get_or_404(permiso_id)
    modulos = ModuloSistema.query.order_by(ModuloSistema.nombre).all()
    relacion_actual = ModuloPermiso.query.filter_by(id_modulo=permiso.id_modulo).first()
    es_integrado = _permiso_sistema(permiso.nombre_modulo)

    def render_form():
        return render_template(
            'roles/permiso_formulario.html',
            permiso=permiso,
            modulos=modulos,
            modulo_actual=(
                relacion_actual.id_modulo_sistema if relacion_actual else None
            ),
            accion_actual=relacion_actual.accion if relacion_actual else '',
            permiso_integrado=es_integrado,
        )
    
    if request.method == 'POST':
        try:
            permiso.descripcion = _validar_descripcion(request.form.get('descripcion'))
            if not es_integrado:
                modulo_id = request.form.get('id_modulo_sistema', type=int)
                modulo = ModuloSistema.query.get(modulo_id) if modulo_id else None
                accion = (request.form.get('accion') or '').strip()
                if not modulo:
                    raise ValueError('Seleccione un módulo existente.')
                if accion not in ACCIONES_PERMISO:
                    raise ValueError('Seleccione una acción válida para el módulo.')

                for relacion in permiso.modulos_rel:
                    db.session.delete(relacion)
                db.session.add(ModuloPermiso(
                    id_modulo_sistema=modulo.id_modulo_sistema,
                    id_modulo=permiso.id_modulo,
                    accion=accion,
                ))

            registrar_accion(
                'Roles', permiso.id_modulo, 'Modificar', current_user.nombre_usuario,
                detalle='Descripción o módulo del permiso actualizado',
            )
            db.session.commit()
            flash('Permiso actualizado correctamente.', 'success')
            return redirect(url_for('core.permiso_index'))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
            return render_form()
        except Exception:
            db.session.rollback()
            flash('No se pudo actualizar el permiso.', 'error')
            return render_form()

    return render_form()
