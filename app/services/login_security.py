import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from flask import current_app

from app import db
from app.models.bitacora import BitacoraTransaccion
from app.services.bitacora_service import BitacoraService


VENTANA_INTENTOS = timedelta(minutes=15)
MAX_INTENTOS_IP = 20
MAX_INTENTOS_IP_CUENTA = 5


class LoginSecurityService:
    @staticmethod
    def _huella(valor):
        clave = current_app.secret_key
        if isinstance(clave, str):
            clave = clave.encode('utf-8')
        return hmac.new(clave, valor.encode('utf-8'), hashlib.sha256).hexdigest()

    @classmethod
    def esta_limitado(cls, ip, correo):
        ip_huella = cls._huella(f'ip:{ip or "desconocida"}')
        cuenta_ip_huella = cls._huella(
            f'cuenta-ip:{ip or "desconocida"}:{(correo or "").strip().lower()}'
        )
        desde = datetime.now(timezone.utc).replace(tzinfo=None) - VENTANA_INTENTOS

        intentos = BitacoraTransaccion.query.filter_by(
            modulo='autenticacion',
            accion='login_fallido',
        ).filter(BitacoraTransaccion.creado_en >= desde)

        intentos_ip = intentos.filter(
            BitacoraTransaccion.detalle.like(f'ip={ip_huella};%')
        ).count()
        if intentos_ip >= MAX_INTENTOS_IP:
            return True

        intentos_cuenta_ip = intentos.filter(
            BitacoraTransaccion.detalle == f'ip={ip_huella};cuenta={cuenta_ip_huella}'
        ).count()
        return intentos_cuenta_ip >= MAX_INTENTOS_IP_CUENTA

    @classmethod
    def registrar_fallo(cls, ip, correo):
        ip_huella = cls._huella(f'ip:{ip or "desconocida"}')
        cuenta_ip_huella = cls._huella(
            f'cuenta-ip:{ip or "desconocida"}:{(correo or "").strip().lower()}'
        )
        BitacoraService.registrar(
            'autenticacion',
            0,
            'login_fallido',
            None,
            'Sistema',
            f'ip={ip_huella};cuenta={cuenta_ip_huella}',
        )
        db.session.commit()
