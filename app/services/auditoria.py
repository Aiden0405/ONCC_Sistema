from app.services.bitacora_service import BitacoraService


def registrar_accion(modulo, registro_id, accion, usuario_nombre, detalle=None, estado_nuevo=None):
    return BitacoraService.registrar(
        modulo, registro_id, accion, estado_nuevo, usuario_nombre, detalle
    )
