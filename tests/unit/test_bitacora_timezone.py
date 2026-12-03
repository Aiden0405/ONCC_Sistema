from datetime import datetime

import pytest

from app import create_app

pytestmark = pytest.mark.unit


def test_bitacora_displays_naive_utc_timestamps_in_caracas_time():
    app = create_app()

    with app.app_context():
        assert app.jinja_env.filters['local_datetime'](
            datetime(2026, 11, 25, 18, 32)
        ) == '2026-11-25 14:32'


def test_bitacora_displays_missing_timestamp_as_not_available():
    app = create_app()

    with app.app_context():
        assert app.jinja_env.filters['local_datetime'](None) == 'N/D'
