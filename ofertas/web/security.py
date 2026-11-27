"""Login via Telegram, sessao assinada, CSRF e cabecalhos de seguranca. So usa a biblioteca padrao."""

from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Mapping
from urllib.parse import urlsplit

SESSION_COOKIE = "s"
SESSION_TTL = 7 * 86400
CLOCK_SKEW = 60

# Unica origem externa permitida: o widget de login do Telegram (script + iframe).
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'none'",
        "script-src 'self' https://telegram.org",
        "style-src 'self'",
        "img-src 'self' data:",
        "frame-src https://oauth.telegram.org",
        "connect-src 'self'",
        "form-action 'self'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ]
)

SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    # O popup de login do Telegram e aberto pelo iframe; "allow-popups" mantem ele funcionando.
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
}


def _is_chat_id(value: str) -> bool:
    return value.lstrip("-").isdigit() and len(value) <= 20


def verify_telegram_login(params: Mapping[str, str], bot_token: str, max_age: int, now: float | None = None) -> bool:
    """Valida os dados do Telegram Login Widget (https://core.telegram.org/widgets/login#checking-authorization)."""
    data = dict(params)
    given = data.pop("hash", "")
    if not given or not _is_chat_id(data.get("id", "")):
        return False
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hashlib.sha256(bot_token.encode()).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, given):
        return False
    try:
        age = (time.time() if now is None else now) - int(data.get("auth_date", ""))
    except ValueError:
        return False
    return -CLOCK_SKEW <= age <= max_age


class SessionSigner:
    """Cookie de sessao no formato 'uid.expiracao.assinatura' (HMAC-SHA256).

    A chave e derivada do mesmo jeito que na versao antiga, entao sessoes abertas continuam validas
    enquanto o segredo (SESSION_SECRET, ou o BOT_TOKEN se ele estiver vazio) nao mudar.
    """

    def __init__(self, secret: str, ttl: int = SESSION_TTL):
        self._key = hashlib.sha256(b"session:" + secret.encode()).digest()
        self.ttl = ttl

    def _sign(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode(), hashlib.sha256).hexdigest()

    def make(self, uid: str, now: float | None = None) -> str:
        expires = int(time.time() if now is None else now) + self.ttl
        payload = f"{uid}.{expires}"
        return f"{payload}.{self._sign(payload)}"

    def read(self, token: str, now: float | None = None) -> str | None:
        try:
            uid, expires, signature = token.split(".")
            valid = hmac.compare_digest(signature, self._sign(f"{uid}.{expires}"))
            fresh = int(expires) > (time.time() if now is None else now)
        except ValueError:
            return None
        return uid if valid and fresh and _is_chat_id(uid) else None

    def csrf_token(self, session_token: str) -> str:
        """Token CSRF atrelado a sessao: muda a cada login e nao pode ser forjado sem a chave."""
        return hmac.new(self._key, b"csrf:" + session_token.encode(), hashlib.sha256).hexdigest()

    def check_csrf(self, session_token: str, given: str) -> bool:
        return bool(session_token and given) and hmac.compare_digest(self.csrf_token(session_token), given)


def same_origin(origin: str | None, referer: str | None, host: str) -> bool:
    """Confere Origin (ou Referer) contra o host. Sem nenhum dos dois, decide o token CSRF."""
    source = origin or referer
    if not source:
        return True
    if source == "null":
        return False
    return urlsplit(source).netloc == host
