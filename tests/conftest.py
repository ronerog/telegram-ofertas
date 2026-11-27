from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import replace

import pytest

from ofertas.config import Settings
from ofertas.db import init_schema
from ofertas.repository import Repository
from ofertas.services import Services
from ofertas.web.app import build_app

BOT_TOKEN = "123456:TEST-TOKEN"
ADMIN = "1000"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        api_id=1,
        api_hash="x",
        session_string="x",
        bot_token=BOT_TOKEN,
        bot_username="ofertas_test_bot",
        admin_chat_id=ADMIN,
        db_path=tmp_path / "ofertas.db",
    )


@pytest.fixture
def repo(settings) -> Repository:
    init_schema(settings.db_path, settings.admin_chat_id)
    return Repository(settings.db_path)


@pytest.fixture
def svc(repo, settings) -> Services:
    return Services(repo, settings)


@pytest.fixture
def make_svc(repo, settings):
    def factory(**overrides) -> Services:
        return Services(repo, replace(settings, **overrides))

    return factory


def telegram_login_params(user_id: str, auth_date: int | None = None, token: str = BOT_TOKEN, **extra) -> dict:
    data = {
        "id": user_id,
        "first_name": extra.pop("first_name", "Teste"),
        "auth_date": str(auth_date or int(time.time())),
    }
    data.update(extra)
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hashlib.sha256(token.encode()).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return data


@pytest.fixture
async def client(aiohttp_client, svc):
    return await aiohttp_client(build_app(svc))
