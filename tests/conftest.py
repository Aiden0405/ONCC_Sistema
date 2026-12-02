import os
from pathlib import Path
from dotenv import load_dotenv
import pytest

# Carga .env.nuevo.test antes de importar la app
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_TEST_PATH = BASE_DIR / ".env.nuevo.test"

if ENV_TEST_PATH.exists():
    load_dotenv(ENV_TEST_PATH, override=True)

from app import create_app, db


@pytest.fixture(scope="session")
def app():
    """Crea la instancia de Flask usando la base de datos configurada."""
    flask_app = create_app()
    flask_app.config.update({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
    })

    with flask_app.app_context():
        yield flask_app
        db.session.remove()