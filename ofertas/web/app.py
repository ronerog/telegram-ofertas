"""Painel web (aiohttp + Jinja2)."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.abc import AbstractAccessLogger
from jinja2 import Environment, PackageLoader, select_autoescape

from ofertas.prices import fmt_money, parse_money
from ofertas.ratelimit import RateLimiter
from ofertas.services import Services, Signup
from ofertas.web.security import SECURITY_HEADERS, SESSION_COOKIE, SessionSigner, same_origin, verify_telegram_login
from ofertas.web.views import landing_context, panel_context

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
MAX_BODY = 16 * 1024

SIGNER = web.AppKey("signer", SessionSigner)
SERVICES = web.AppKey("services", Services)
JINJA = web.AppKey("jinja", Environment)
LIMITS = web.AppKey("limits", dict)
UID = web.RequestKey("uid", str)
CSRF = web.RequestKey("csrf", str)


class SafeAccessLogger(AbstractAccessLogger):
    """Log de acesso SEM query string: a URL de login do Telegram carrega dados assinados reutilizaveis."""

    def log(self, request: web.BaseRequest, response: web.StreamResponse, time: float) -> None:
        self.logger.info(
            '%s "%s %s" %s %.0fms', client_ip(request), request.method, request.path, response.status, time * 1000
        )


def client_ip(request: web.BaseRequest) -> str:
    # Atras do proxy da hospedagem, o ultimo item do X-Forwarded-For e o IP que o proxy viu.
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.rsplit(",", 1)[-1].strip() or request.remote or "?"


def _asset_version() -> str:
    digest = hashlib.sha256()
    for path in sorted(STATIC_DIR.iterdir()):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


def make_jinja(settings_tz) -> Environment:
    env = Environment(
        loader=PackageLoader("ofertas.web", "templates"),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["money"] = fmt_money
    env.filters["when"] = lambda ts: datetime.fromtimestamp(ts, settings_tz).strftime("%d/%m %H:%M") if ts else "-"
    env.globals["asset_v"] = _asset_version()
    return env


def render(request: web.Request, template: str, status: int = 200, **ctx: Any) -> web.Response:
    ctx.setdefault("csrf", request.get(CSRF, ""))
    html = request.app[JINJA].get_template(template).render(**ctx)
    return web.Response(text=html, content_type="text/html", status=status)


# ------------------------------------------------------------------ middlewares


@web.middleware
async def security_headers(request: web.Request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        response = exc
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.path == "/" or request.path.startswith("/auth"):
        response.headers["Cache-Control"] = "no-store"
    if isinstance(response, web.HTTPException):
        raise response
    return response


@web.middleware
async def session_and_csrf(request: web.Request, handler):
    signer = request.app[SIGNER]
    token = request.cookies.get(SESSION_COOKIE, "")
    uid = signer.read(token) if token else None
    if uid and not request.app[SERVICES].repo.user_exists(uid):
        uid = None
    request[UID] = uid or ""
    request[CSRF] = signer.csrf_token(token) if uid else ""

    if request.method == "POST":
        if not same_origin(request.headers.get("Origin"), request.headers.get("Referer"), request.host):
            return web.Response(status=403, text="Origem invalida")
        if uid:
            form = await request.post()
            if not signer.check_csrf(token, str(form.get("csrf", ""))):
                return web.Response(status=403, text="Sessao expirada. Recarregue a pagina.")
            if not request.app[LIMITS]["post"].allow(uid):
                return web.Response(status=429, text="Muitas acoes seguidas. Aguarde um minuto.")
    elif not request.app[LIMITS]["get"].allow(client_ip(request)):
        return web.Response(status=429, text="Muitas requisicoes. Aguarde um minuto.")
    return await handler(request)


# ------------------------------------------------------------------ handlers


def need_login(request: web.Request) -> str:
    if not request[UID]:
        raise web.HTTPSeeOther("/")
    return request[UID]


async def index(request: web.Request) -> web.Response:
    svc = request.app[SERVICES]
    uid = request[UID]
    if uid:
        return render(request, "panel.html", **panel_context(svc, uid))
    return render(request, "landing.html", **landing_context(svc))


async def auth_telegram(request: web.Request) -> web.Response:
    svc = request.app[SERVICES]
    if not request.app[LIMITS]["auth"].allow(client_ip(request)):
        return web.Response(status=429, text="Muitas tentativas. Aguarde um minuto.")
    params = dict(request.query)
    if not verify_telegram_login(params, svc.settings.bot_token, svc.settings.login_max_age):
        return web.Response(status=403, text="Login invalido ou expirado. Tente entrar novamente.")
    uid = params["id"]
    if svc.ensure_user(uid, params.get("first_name", "")) is not Signup.OK:
        return web.Response(status=403, text="Cadastro indisponivel no momento.")
    log.info("Login no painel: %s", uid)
    response = web.HTTPSeeOther("/")
    response.set_cookie(
        SESSION_COOKIE,
        request.app[SIGNER].make(uid),
        max_age=request.app[SIGNER].ttl,
        httponly=True,
        secure=True,
        samesite="Lax",
        path="/",
    )
    raise response


async def logout(request: web.Request) -> web.Response:
    response = web.HTTPSeeOther("/")
    response.del_cookie(SESSION_COOKIE, path="/")
    raise response


async def add(request: web.Request) -> web.Response:
    uid = need_login(request)
    svc = request.app[SERVICES]
    form = await request.post()
    target = uid
    if svc.settings.is_admin(uid) and form.get("user_id"):
        target = str(form["user_id"])
    error = svc.add_watch(
        target, str(form.get("term", "")), str(form.get("exclude", "")), parse_money(str(form.get("max_price", "")))
    )
    if error:
        return render(request, "panel.html", status=400, error=error, **panel_context(svc, uid))
    raise web.HTTPSeeOther("/")


async def toggle(request: web.Request) -> web.Response:
    uid = need_login(request)
    svc = request.app[SERVICES]
    watch_id = int(request.match_info["id"])
    if svc.can_manage_watch(uid, watch_id):
        svc.repo.toggle_active(watch_id)
    raise web.HTTPSeeOther("/")


async def delete(request: web.Request) -> web.Response:
    uid = need_login(request)
    svc = request.app[SERVICES]
    watch_id = int(request.match_info["id"])
    if svc.can_manage_watch(uid, watch_id):
        svc.repo.delete_watch(watch_id)
    raise web.HTTPSeeOther("/")


async def user_delete(request: web.Request) -> web.Response:
    uid = need_login(request)
    svc = request.app[SERVICES]
    if svc.settings.is_admin(uid):
        svc.remove_user(request.match_info["id"])
    raise web.HTTPSeeOther("/")


# ------------------------------------------------------------------ app


def build_app(svc: Services) -> web.Application:
    settings = svc.settings
    app = web.Application(middlewares=[security_headers, session_and_csrf], client_max_size=MAX_BODY)
    app[SERVICES] = svc
    app[SIGNER] = SessionSigner(settings.session_secret or settings.bot_token)
    app[JINJA] = make_jinja(settings.tz)
    app[LIMITS] = {
        "get": RateLimiter(limit=120, period=60),
        "post": RateLimiter(limit=30, period=60),
        "auth": RateLimiter(limit=10, period=60),
    }
    app.add_routes(
        [
            web.get("/", index),
            web.get("/auth/telegram", auth_telegram),
            web.post("/logout", logout),
            web.post("/add", add),
            web.post(r"/toggle/{id:\d{1,18}}", toggle),
            web.post(r"/delete/{id:\d{1,18}}", delete),
            web.post(r"/user/delete/{id:-?\d{1,20}}", user_delete),
        ]
    )
    app.router.add_static("/static", STATIC_DIR, append_version=False)
    return app
