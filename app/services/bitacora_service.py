from app import db
from app.models.bitacora import BitacoraTransaccion


class BitacoraService:
    @staticmethod
    def registrar(modulo, registro_id, accion, estado_nuevo, usuario, detalle=None):
        """Add an audit event to the current session without committing it."""
        bitacora = BitacoraTransaccion(
            modulo=modulo,
            registro_id=registro_id or 0,
            accion=accion,
            estado_nuevo=estado_nuevo,
            usuario=usuario or 'Sistema',
            detalle=detalle,
        )
        db.session.add(bitacora)
        return bitacora
