import os
from io import BytesIO

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from app import create_app
from app.blueprints.mapas.controllers.riesgo import (
    MAX_TAMANO_MAPA,
    _nombre_archivo_unico,
    _resolver_archivo_mapa,
    _validar_archivo_mapa,
)

pytestmark = [pytest.mark.unit, pytest.mark.security]


def _png_bytes():
    contenido = BytesIO()
    Image.new('RGB', (1, 1)).save(contenido, format='PNG')
    return contenido.getvalue()


def test_ssbc_upload_accepts_valid_image_and_uses_unique_safe_filename():
    archivo = FileStorage(
        stream=BytesIO(_png_bytes()),
        filename='../../mapa.png',
    )

    extension, error = _validar_archivo_mapa(archivo)
    nombre_generado = _nombre_archivo_unico(extension)

    assert extension == 'png'
    assert error is None
    assert '/' not in nombre_generado
    assert '\\' not in nombre_generado
    assert nombre_generado.endswith('.png')
    assert _nombre_archivo_unico('png') != nombre_generado


def test_ssbc_upload_rejects_mismatched_image_content():
    archivo = FileStorage(stream=BytesIO(b'not an image'), filename='mapa.png')

    extension, error = _validar_archivo_mapa(archivo)

    assert extension is None
    assert error == 'El contenido del archivo no es válido para su formato.'


def test_ssbc_upload_rejects_files_over_server_side_limit():
    archivo = FileStorage(
        stream=BytesIO(b'x' * (MAX_TAMANO_MAPA + 1)),
        filename='mapa.geojson',
    )

    extension, error = _validar_archivo_mapa(archivo)

    assert extension is None
    assert error == 'El archivo no debe exceder los 5MB.'


def test_ssbc_upload_storage_resolves_to_private_instance_directory():
    app = create_app()

    with app.app_context():
        directorio, ruta = _resolver_archivo_mapa('privado/mapas/imagenes/mapa.png')
        assert directorio == os.path.join(app.instance_path, 'uploads')
        assert ruta.startswith(directorio)

        assert _resolver_archivo_mapa('privado/mapas/../../secret.txt') == (None, None)
