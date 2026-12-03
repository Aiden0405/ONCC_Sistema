from app import create_app, db
from app.services.bitacora_service import BitacoraService

import pytest

pytestmark = pytest.mark.unit


def test_registrar_agrega_bitacora_sin_confirmar_transaccion(monkeypatch):
    app = create_app()
    agregados = []
    commits = []

    with app.app_context():
        monkeypatch.setattr(db.session, 'add', agregados.append)
        monkeypatch.setattr(db.session, 'commit', lambda: commits.append(True))

        registro = BitacoraService.registrar(
            'inventario', 12, 'modificacion', 'Disponible', 'Ana', 'Cambio de estado'
        )

    assert agregados == [registro]
    assert registro.modulo == 'inventario'
    assert registro.registro_id == 12
    assert registro.accion == 'modificacion'
    assert registro.estado_nuevo == 'Disponible'
    assert registro.usuario == 'Ana'
    assert registro.detalle == 'Cambio de estado'
    assert commits == []
