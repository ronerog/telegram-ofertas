"""Envia periodicamente uma copia do banco ao admin, para nao perder dados num redeploy."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from datetime import datetime
from pathlib import Path

from ofertas.config import Settings
from ofertas.repository import Repository
from ofertas.telegram_api import BotApi

log = logging.getLogger(__name__)

FIRST_BACKUP_DELAY = 300


async def backup_loop(api: BotApi, repo: Repository, settings: Settings) -> None:
    if not settings.admin_chat_id or settings.backup_hours <= 0:
        return
    await asyncio.sleep(FIRST_BACKUP_DELAY)
    while True:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dst = Path(tmp) / f"ofertas-{datetime.now(settings.tz):%Y%m%d-%H%M}.db"
                repo.backup_to(dst)
                await api.send_document(settings.admin_chat_id, dst)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Erro no backup")
        await asyncio.sleep(settings.backup_hours * 3600)
