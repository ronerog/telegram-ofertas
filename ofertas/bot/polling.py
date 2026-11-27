"""Long polling da Bot API: recebe comandos e responde."""

from __future__ import annotations

import asyncio
import logging

from ofertas.bot.commands import handle_command
from ofertas.ratelimit import RateLimiter
from ofertas.services import Services
from ofertas.telegram_api import BotApi

log = logging.getLogger(__name__)

MAX_COMMAND_LEN = 500


async def bot_loop(api: BotApi, svc: Services, limiter: RateLimiter | None = None) -> None:
    limiter = limiter or RateLimiter(limit=20, period=60)
    offset = 0
    while True:
        try:
            for update in await api.get_updates(offset):
                offset = update["update_id"] + 1
                msg = update.get("message") or {}
                text = msg.get("text")
                chat = msg.get("chat") or {}
                if not text or chat.get("type") != "private":
                    continue
                chat_id = str(chat["id"])
                if not limiter.allow(chat_id):
                    continue  # silencio: nao responder spam
                name = (msg.get("from") or {}).get("first_name", "")
                reply = handle_command(svc, chat_id, name, text[:MAX_COMMAND_LEN])
                await api.send_message(chat_id, reply)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Erro no bot_loop")
            await asyncio.sleep(5)
