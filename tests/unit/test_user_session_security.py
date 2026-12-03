from types import SimpleNamespace

import pytest

from app import create_app, login_manager
from app.models.usuario import Usuario

pytestmark = [pytest.mark.unit, pytest.mark.security]


def test_user_loader_rejects_inactive_accounts(monkeypatch):
    app = create_app()
    usuarios = {
        14: SimpleNamespace(estatus=True),
        15: SimpleNamespace(estatus=False),
    }
    with app.app_context():
        monkeypatch.setattr(
            Usuario,
            'query',
            SimpleNamespace(get=lambda user_id: usuarios.get(user_id)),
        )

        assert login_manager._user_callback('14') is usuarios[14]
        assert login_manager._user_callback('15') is None
        assert login_manager._user_callback('invalid') is None
