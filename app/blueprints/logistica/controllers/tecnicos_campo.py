from flask import flash, jsonify, redirect, render_template, request, url_for, Response
from flask_login import login_required, current_user

from app.blueprints.logistica import logistica_bp
from app.services.tecnico_service import TecnicoService
from app.utils.authorization import verificar_permiso_dinamico


@logistica_bp.route('/tecnicos-campo')
@login_required
def tecnicos_campo_index():
    verificar_permiso_dinamico('ver_tecnicos')
    usuarios_tecnicos = TecnicoService.listar_tecnicos()
    tecnicos = TecnicoService.serializar(usuarios_tecnicos)
    return render_template('logistica/tecnicos_campo.html', tecnicos=tecnicos, tecnicos_json=TecnicoService.serializar(usuarios_tecnicos))


@logistica_bp.route('/tecnicos-campo/nuevo', methods=['POST'])
@login_required
def tecnicos_nuevo():
    verificar_permiso_dinamico('registrar_tecnicos')
    resultado = TecnicoService.crear_tecnico(
        request.form, usuario_auditoria=current_user.nombre_usuario
    )
    if not resultado['ok']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'ok': False, 'error': resultado['error']})
        flash(resultado['error'], 'error')
        return redirect(url_for('logistica.tecnicos_campo_index'))

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'ok': True, 'redirect': url_for('logistica.tecnicos_campo_index'), 'mensaje': resultado['mensaje']})
    flash(resultado['mensaje'], 'success')
    return redirect(url_for('logistica.tecnicos_campo_index'))


@logistica_bp.route('/tecnicos-campo/<int:tecnico_id>/editar', methods=['POST'])
@login_required
def tecnicos_editar(tecnico_id):
    permiso_edicion = 'editar_mi_tecnico' if int(tecnico_id) == int(current_user.id_usuario) else 'editar_tecnicos'
    verificar_permiso_dinamico(permiso_edicion)
    resultado = TecnicoService.actualizar_tecnico(
        tecnico_id, request.form, usuario_auditoria=current_user.nombre_usuario
    )
    if not resultado['ok']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'ok': False, 'error': resultado['error']})
        flash(resultado['error'], 'error')
        return redirect(url_for('logistica.tecnicos_campo_index'))

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'ok': True, 'redirect': url_for('logistica.tecnicos_campo_index'), 'mensaje': resultado['mensaje']})
    flash(resultado['mensaje'], 'success')
    return redirect(url_for('logistica.tecnicos_campo_index'))


@logistica_bp.route('/tecnicos-campo/<int:tecnico_id>/eliminar', methods=['POST'])
@login_required
def tecnicos_eliminar(tecnico_id):
    verificar_permiso_dinamico('eliminar_tecnicos')
    TecnicoService.eliminar_tecnico(
        tecnico_id, usuario_auditoria=current_user.nombre_usuario
    )
    flash('Técnico eliminado del sistema.', 'success')
    return redirect(url_for('logistica.tecnicos_campo_index'))


@logistica_bp.route('/tecnicos-campo/<int:tecnico_id>/movimientos')
@login_required
def tecnicos_movimientos(tecnico_id):
    verificar_permiso_dinamico('ver_movimientos_tecnicos')
    movimientos = TecnicoService.serializar_movimientos_tecnico(tecnico_id)
    return jsonify({'movimientos': movimientos})


@logistica_bp.route('/tecnicos-campo/reporte', methods=['GET'])
@login_required
def reporte_tecnicos():
    verificar_permiso_dinamico('ver_reportes_tecnicos')
    usuarios_tecnicos = TecnicoService.listar_tecnicos()
    tecnicos = TecnicoService.serializar(usuarios_tecnicos)
    ids = request.args.get('ids')
    if ids:
        id_list = [int(x) for x in ids.split(',') if x.strip().isdigit()]
        if id_list:
            tecnicos = [t for t in tecnicos if t['id_usuario'] in id_list]
    buf = TecnicoService.generar_reporte_pdf(tecnicos)
    return Response(buf, mimetype='application/pdf',
                    headers={'Content-Disposition': 'inline; filename=reporte_tecnicos.pdf'})


@logistica_bp.route('/tecnicos-campo/estadistica', methods=['GET'])
@login_required
def estadistica_tecnicos():
    verificar_permiso_dinamico('ver_reportes_tecnicos')
    usuarios_tecnicos = TecnicoService.listar_tecnicos()
    tecnicos = TecnicoService.serializar(usuarios_tecnicos)
    ids = request.args.get('ids')
    if ids:
        id_list = [int(x) for x in ids.split(',') if x.strip().isdigit()]
        if id_list:
<<<<<<< Updated upstream
            tecnicos = [t for t in tecnicos if t['id_usuario'] in id_list]
    buf = TecnicoService.generar_estadistica_tecnicos_pdf(tecnicos)
=======
            tecnicos = [tecnico for tecnico in tecnicos if tecnico['id_usuario'] in id_list]
    buf = TecnicoService.generar_reporte_pdf(tecnicos)
>>>>>>> Stashed changes
    return Response(buf, mimetype='application/pdf',
                    headers={'Content-Disposition': 'inline; filename=estadistica_tecnicos.pdf'})