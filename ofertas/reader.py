"""Leitor dos grupos (Telethon, conta de usuario): detecta ofertas e dispara os avisos."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from ofertas.prices import fmt_money, parse_prices
from ofertas.services import Services
from ofertas.stats import ReadStats
from ofertas.telegram_api import BotApi

if TYPE_CHECKING:
    from telethon import TelegramClient

log = logging.getLogger(__name__)

MAX_ALERT_TEXT = 700
SEND_INTERVAL = 0.05


def chat_title(chat: Any) -> str:
    return getattr(chat, "title", None) or getattr(chat, "username", None) or "grupo"


def message_link(chat: Any, message_id: int, is_channel: bool) -> str:
    username = getattr(chat, "username", None)
    if username:
        return f"https://t.me/{username}/{message_id}"
    if is_channel:
        return f"https://t.me/c/{chat.id}/{message_id}"
    return ""


def format_alert(term: str, title: str, best_price: float, text: str, link: str) -> str:
    price_line = f"Menor preco detectado: {fmt_money(best_price)}\n" if best_price else ""
    return f"Oferta: {term}\nGrupo: {title}\n{price_line}\n{text[:MAX_ALERT_TEXT]}\n\n{link}".strip()


def register_reader(client: TelegramClient, svc: Services, api: BotApi, stats: ReadStats) -> None:
    from telethon import events
    from telethon.tl.types import Channel

    @client.on(events.NewMessage(chats=list(svc.settings.groups) or None))
    async def on_message(event) -> None:
        if event.is_private:
            return
        chat = await event.get_chat()
        title = chat_title(chat)
        stats.hit(title)
        text = event.raw_text or ""
        if not text:
            return
        hits = svc.find_matches(text)
        if not hits:
            return

        link = message_link(chat, event.id, isinstance(chat, Channel))
        prices = parse_prices(text)
        best = min(prices) if prices else 0.0
        for watch in hits:
            svc.repo.insert_match(watch["id"], title, best, link, text[:MAX_ALERT_TEXT])
            log.info("Match '%s' em %s", watch["term"], title)
            await api.send_message(watch["user_id"], format_alert(watch["term"], title, best, text, link))
            await asyncio.sleep(SEND_INTERVAL)
