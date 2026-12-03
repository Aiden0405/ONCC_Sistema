from datetime import date

import pytest

from app.services.reportes import crear_distribucion, parse_periodo

pytestmark = pytest.mark.unit


def test_parse_periodo_accepts_optional_iso_dates():
    assert parse_periodo('2026-01-02', '') == (date(2026, 1, 2), None)
    assert parse_periodo('', '') == (None, None)


def test_parse_periodo_rejects_invalid_or_reversed_dates():
    with pytest.raises(ValueError, match='formato AAAA-MM-DD'):
        parse_periodo('02-01-2026', '')

    with pytest.raises(ValueError, match='posterior'):
        parse_periodo('2026-02-01', '2026-01-31')


def test_crear_distribucion_handles_empty_values_and_calculates_relative_bars():
    distribution = crear_distribucion(
        'Por tipo',
        [('Actividad', 4, ''), ('Formación', 2, 'participaciones')],
    )

    assert [row['porcentaje'] for row in distribution['filas']] == [100, 50]
    assert crear_distribucion('Sin datos', [])['filas'] == []
