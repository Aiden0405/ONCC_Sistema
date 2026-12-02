import pytest

from app.utils.validation import (
    normalize_text,
    parse_positive_int,
    validate_email,
    validate_new_password,
    validate_person_text,
)


def test_cp_uni_val_01_normalizar_y_sanitizar_texto_persona():
    """CP-UNI-VAL-01: Normaliza texto válido y rechaza etiquetas HTML/scripts o cadenas fuera de rango."""
    assert normalize_text("  Observatorio Nacional  ", min_length=3, max_length=50, field="Nombre") == "Observatorio Nacional"
    assert validate_person_text("María José O'Connor-Pérez (Sede 1)", field="Nombre") == "María José O'Connor-Pérez (Sede 1)"

    with pytest.raises(ValueError, match="Nombre debe tener entre 1 y 120 caracteres"):
        validate_person_text("   ", field="Nombre")

    with pytest.raises(ValueError, match="Nombre contiene caracteres no permitidos"):
        validate_person_text("Juan <script>alert(1)</script>", field="Nombre")

    with pytest.raises(ValueError, match="Nombre contiene caracteres no permitidos"):
        validate_person_text("Admin; DROP TABLE usuario;--", field="Nombre")


def test_cp_uni_val_02_politica_contrasena_robusta():
    """CP-UNI-VAL-02: Valida longitud mínima, ausencia de espacios, complejidad y entropía de contraseña."""
    assert validate_new_password("ClaveSegura2026*") == "ClaveSegura2026*"

    with pytest.raises(ValueError, match="entre 12 y 128 caracteres"):
        validate_new_password("Corta1A*")

    with pytest.raises(ValueError, match="no puede contener espacios"):
        validate_new_password("Clave Segura2026*")

    with pytest.raises(ValueError, match="un carácter especial"):
        validate_new_password("ClaveSegura20260")

    with pytest.raises(ValueError, match="demasiado fácil de adivinar"):
        validate_new_password("Aa1!Aa1!Aa1!")


def test_cp_uni_val_03_validar_correo_y_entero_positivo():
    """CP-UNI-VAL-03: Normaliza correos institucionales y valida identificadores enteros positivos."""
    assert validate_email("  Gabriel.Castaneda@ONCC.GOB.VE ") == "gabriel.castaneda@oncc.gob.ve"

    with pytest.raises(ValueError, match="formato válido"):
        validate_email("usuario-sin-arroba.gob.ve")

    with pytest.raises(ValueError, match="formato válido"):
        validate_email("a" * 45 + "@oncc.gob.ve")

    assert parse_positive_int("25", field="ID de comunidad") == 25

    for invalido in ("0", "-8", "abc", None):
        with pytest.raises(ValueError):
            parse_positive_int(invalido, field="ID de comunidad")