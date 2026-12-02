import pytest

pytestmark = pytest.mark.unit

from config import (
    _resolve_recaptcha_key,
    _resolve_secret_key,
    _resolve_secure_cookie,
)


def test_production_requires_secret_key():
    with pytest.raises(RuntimeError, match='SECRET_KEY must be configured'):
        _resolve_secret_key('production', None)


def test_production_rejects_short_secret_key():
    with pytest.raises(RuntimeError, match='at least 32 characters'):
        _resolve_secret_key('production', 'too-short')


def test_production_accepts_configured_secret_key():
    secret_key = 'a' * 64

    assert _resolve_secret_key('production', secret_key) == secret_key


def test_development_generates_temporary_secret_key():
    assert len(_resolve_secret_key('development', None)) == 32


def test_secure_cookies_cannot_be_disabled_outside_development():
    assert _resolve_secure_cookie('production', 'false') is True
    assert _resolve_secure_cookie('staging', 'false') is True


def test_secure_cookies_can_be_disabled_for_local_http_development():
    assert _resolve_secure_cookie('development', 'false') is False
    assert _resolve_secure_cookie('test', 'false') is False


def test_production_requires_non_test_recaptcha_keys():
    with pytest.raises(RuntimeError, match='Valid reCAPTCHA keys'):
        _resolve_recaptcha_key('production', None, 'test-key')
    with pytest.raises(RuntimeError, match='Valid reCAPTCHA keys'):
        _resolve_recaptcha_key('production', 'test-key', 'test-key')
    assert _resolve_recaptcha_key('production', 'production-key', 'test-key') == 'production-key'
