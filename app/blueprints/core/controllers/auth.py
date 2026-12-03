import requests
from flask import current_app, flash, redirect, render_template, request, url_for, session
from flask_login import current_user, login_required, login_user, logout_user
from urllib.parse import urljoin, urlparse

from flask_mail import Message
from app import db, mail

from app.blueprints.core import core_bp
from app.blueprints.core.forms import LoginForm, ResetRequestForm, ResetPasswordForm
from app.models.usuario import Usuario
from app.services.gestor_sesion import GestorSesion
from app.services.login_security import LoginSecurityService

gestor = GestorSesion()
MENSAJE_LOGIN_INVALIDO = 'Credenciales inválidas. Verifique correo y contraseña.'


def is_safe_url(target):
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ('http', 'https') and ref_url.netloc == test_url.netloc


def _url_base_publica():
    base_url = current_app.config.get('PUBLIC_BASE_URL')
    if not base_url and (
        current_app.testing
        or current_app.config.get('APP_ENV') in {'development', 'dev', 'testing', 'test'}
    ):
        base_url = request.host_url
    if not isinstance(base_url, str) or not base_url.strip():
        return None

    parsed = urlparse(base_url.strip())
    entorno_local = current_app.testing or current_app.config.get(
        'APP_ENV'
    ) in {'development', 'dev', 'testing', 'test'}
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.scheme not in ({'https', 'http'} if entorno_local else {'https'})
    ):
        return None
    return base_url.strip().rstrip('/') + '/'


def _usuario_por_correo(correo):
    return Usuario.query.filter(
        db.func.lower(Usuario.correo) == correo
    ).first()


def _recaptcha_valido():
    secret = current_app.config.get('RECAPTCHA_SECRET_KEY')
    respuesta = request.form.get('g-recaptcha-response', '').strip()
    if current_app.testing and not respuesta:
        return True
    if not secret or not respuesta:
        return False
    try:
        response = requests.post(
            current_app.config['RECAPTCHA_VERIFY_URL'],
            data={
                'secret': secret,
                'response': respuesta,
                'remoteip': request.remote_addr,
            },
            timeout=5,
        )
        if not response.ok:
            return False
        payload = response.json()
        return isinstance(payload, dict) and payload.get('success') is True
    except (requests.RequestException, ValueError):
        return False


def _respuesta_login_invalido(form, ip, correo):
    LoginSecurityService.registrar_fallo(ip, correo)
    flash(MENSAJE_LOGIN_INVALIDO, 'error')
    return render_template('auth/login.html', form=form)


@core_bp.route('/auth/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    form = LoginForm()

    if form.validate_on_submit():
        correo = (form.correo.data or '').strip().lower()
        password = form.password.data or ''
        ip = request.remote_addr

        if LoginSecurityService.esta_limitado(ip, correo):
            flash('Demasiados intentos. Intente nuevamente más tarde.', 'error')
            return render_template('auth/login.html', form=form), 429

        if not _recaptcha_valido():
            LoginSecurityService.registrar_fallo(ip, correo)
            flash('Complete correctamente la verificación de seguridad.', 'error')
            return render_template('auth/login.html', form=form)

        if not correo or not password:
            return _respuesta_login_invalido(form, ip, correo)

        usuario = _usuario_por_correo(correo)

        if not usuario:
            return _respuesta_login_invalido(form, ip, correo)

        if not usuario.estatus:
            return _respuesta_login_invalido(form, ip, correo)

        if usuario.check_password(password):
            gestor.iniciar_sesion(usuario)
            next_page = request.args.get('next') or form.next.data
            if next_page and is_safe_url(next_page):
                return redirect(next_page)
            return redirect(url_for('dashboard.index'))

        return _respuesta_login_invalido(form, ip, correo)
    elif request.method == 'POST':
        flash('Revise los datos del formulario e intente nuevamente.', 'error')

    return render_template('auth/login.html', form=form)


@core_bp.route('/auth/logout', methods=['POST'])
@login_required
def logout():
    gestor.cerrar_sesion()
    return redirect(url_for('core.login'))


@core_bp.route('/auth/recuperar', methods=['GET', 'POST'])
def recuperar_contrasena():
    form = ResetRequestForm()

    if form.validate_on_submit():
        correo = (form.correo.data or '').strip().lower()

        if not _recaptcha_valido():
            flash('Complete correctamente la verificación de seguridad.', 'error')
            return render_template('auth/recuperar.html', form=form)

        usuario = _usuario_por_correo(correo)
        
        if usuario:
            base_url = _url_base_publica()
            if not base_url:
                current_app.logger.error(
                    'No se envió recuperación: falta una PUBLIC_BASE_URL HTTPS válida.'
                )
                flash(
                    'Si el correo institucional se encuentra registrado, recibirá un enlace de recuperación en breve.',
                    'info',
                )
                return redirect(url_for('core.login'))

            token = gestor.solicitar_recuperacion(correo)
            if token:
                ruta_recuperacion = url_for(
                    'core.restablecer_contrasena', token=token
                )
                enlace_recuperacion = urljoin(
                    base_url,
                    ruta_recuperacion.lstrip('/'),
                )
                
                try:
                    msg = Message(
                        subject="Restablecimiento de Contraseña - ONCC",
                        recipients=[usuario.correo]
                    )
                    msg.body = f"Hola, {usuario.nombre_usuario}.\n\nPara restablecer tu contraseña del sistema ONCC, haz clic en el siguiente enlace:\n{enlace_recuperacion}\n\nEste enlace expirará en 10 minutos."
                    msg.html = render_template('auth/correo_recuperacion.html', usuario=usuario, enlace=enlace_recuperacion)
                    mail.send(msg)
                except Exception:
                    current_app.logger.exception(
                        'No se pudo enviar el correo de recuperación.'
                    )

        flash('Si el correo institucional se encuentra registrado, recibirá un enlace de recuperación en breve.', 'info')
        return redirect(url_for('core.login'))

    return render_template('auth/recuperar.html', form=form)


@core_bp.route('/auth/restablecer/<token>', methods=['GET', 'POST'])
def restablecer_contrasena(token):
    form = ResetPasswordForm()
    if form.validate_on_submit():
        pwd = form.password.data or ''
        if gestor.confirmar_restauracion(token, pwd):
            flash('Contraseña restablecida correctamente. Ya puedes iniciar sesión.', 'success')
            return redirect(url_for('core.login'))
        flash('El enlace es inválido o ha expirado.', 'error')
    return render_template('auth/reset_password.html', form=form)