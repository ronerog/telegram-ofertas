"""Raiz de composicao: le a configuracao, monta os servicos e inicia leitor, bot e painel."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

import aiohttp
from aiohttp import web

from ofertas import __version__
from ofertas.backup import backup_loop
from ofertas.bot.polling import bot_loop
from ofertas.config import PROJECT_ROOT, ConfigError, Settings, load_settings
from ofertas.db import init_schema
from ofertas.reader import register_reader
from ofertas.repository import Repository
from ofertas.services import Services
from ofertas.stats import ReadStats, stats_loop
from ofertas.telegram_api import BotApi
from ofertas.web.app import SafeAccessLogger, build_app

log = logging.getLogger("ofertas")


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def load_dotenv(path: Path) -> None:
    """Carrega KEY=VALUE de um .env local (desenvolvimento). Nao sobrescreve variaveis ja definidas."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


async def main(settings: Settings) -> None:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    init_schema(settings.db_path, settings.admin_chat_id)
    log.info("Monitor de Ofertas %s | banco: %s", __version__, settings.db_path)
    repo = Repository(settings.db_path)
    svc = Services(repo, settings)

    client = TelegramClient(StringSession(settings.session_string), settings.api_id, settings.api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        raise SystemExit("SESSION_STRING invalida ou expirada. Gere outra com scripts/gerar_sessao.py")
    me = await client.get_me()
    log.info("Conta leitora: %s", me.username or me.id)

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        api = BotApi(http, settings.bot_token)
        stats = ReadStats()
        register_reader(client, svc, api, stats)

        runner = web.AppRunner(build_app(svc), access_log_class=SafeAccessLogger)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", settings.port).start()  # noqa: S104 (container)
        log.info("Painel na porta %s | escutando %s", settings.port, list(settings.groups) or "todos os grupos")

        tasks = [
            asyncio.create_task(bot_loop(api, svc)),
            asyncio.create_task(backup_loop(api, repo, settings)),
            asyncio.create_task(stats_loop(stats, settings.stats_minutes)),
        ]
        try:
            await client.run_until_disconnected()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await runner.cleanup()
            await client.disconnect()


def run() -> None:
    setup_logging()
    load_dotenv(PROJECT_ROOT / ".env")
    try:
        settings = load_settings()
    except ConfigError as exc:
        raise SystemExit("Configuracao invalida:\n- " + "\n- ".join(exc.errors)) from None
    asyncio.run(main(settings))
