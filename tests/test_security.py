import hashlib
import hmac
import time

import pytest

from ofertas.web.security import SessionSigner, same_origin, verify_telegram_login

from .conftest import BOT_TOKEN, telegram_login_params


class TestTelegramLogin:
    def test_valid(self):
        assert verify_telegram_login(telegram_login_params("42"), BOT_TOKEN, max_age=3600)

    def test_tampered(self):
        params = telegram_login_params("42")
        params["id"] = "43"
        assert not verify_telegram_login(params, BOT_TOKEN, max_age=3600)

    def test_wrong_token(self):
        assert not verify_telegram_login(telegram_login_params("42", token="999:OTHER"), BOT_TOKEN, max_age=3600)

    def test_missing_hash(self):
        params = telegram_login_params("42")
        del params["hash"]
        assert not verify_telegram_login(params, BOT_TOKEN, max_age=3600)

    def test_expired(self):
        old = int(time.time()) - 7200
        assert not verify_telegram_login(telegram_login_params("42", auth_date=old), BOT_TOKEN, max_age=3600)

    def test_from_future(self):
        future = int(time.time()) + 3600
        assert not verify_telegram_login(telegram_login_params("42", auth_date=future), BOT_TOKEN, max_age=3600)

    def test_non_numeric_id(self):
        assert not verify_telegram_login(telegram_login_params("abc"), BOT_TOKEN, max_age=3600)


class TestSession:
    def test_roundtrip(self):
        signer = SessionSigner("segredo")
        assert signer.read(signer.make("42")) == "42"

    def test_tampered_signature(self):
        signer = SessionSigner("segredo")
        token = signer.make("42")
        assert signer.read(token[:-1] + ("0" if token[-1] != "0" else "1")) is None

    def test_tampered_uid(self):
        signer = SessionSigner("segredo")
        _, exp, sig = signer.make("42").split(".")
        assert signer.read(f"1000.{exp}.{sig}") is None

    def test_expired(self):
        signer = SessionSigner("segredo")
        assert signer.read(signer.make("42", now=0)) is None

    @pytest.mark.parametrize("token", ["", "a.b", "a.b.c.d", "x.y.z"])
    def test_malformed(self, token):
        assert SessionSigner("segredo").read(token) is None

    def test_compatible_with_previous_version(self):
        """Cookies emitidos pela versao antiga (chave = sha256('session:' + BOT_TOKEN)) continuam validos."""
        key = hashlib.sha256(b"session:" + BOT_TOKEN.encode()).digest()
        payload = f"42.{int(time.time()) + 3600}"
        legacy = f"{payload}.{hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()}"
        assert SessionSigner(BOT_TOKEN).read(legacy) == "42"

    def test_csrf(self):
        signer = SessionSigner("segredo")
        token = signer.make("42")
        csrf = signer.csrf_token(token)
        assert signer.check_csrf(token, csrf)
        assert not signer.check_csrf(token, "")
        assert not signer.check_csrf(signer.make("43"), csrf)


@pytest.mark.parametrize(
    ("origin", "referer", "ok"),
    [
        (None, None, True),
        ("https://painel.app", None, True),
        ("https://evil.com", None, False),
        ("null", None, False),
        (None, "https://painel.app/", True),
        (None, "https://evil.com/painel.app", False),
    ],
)
def test_same_origin(origin, referer, ok):
    assert same_origin(origin, referer, "painel.app") is ok
