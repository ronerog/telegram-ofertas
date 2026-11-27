"""Cliente minimo da Bot API do Telegram."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import aiohttp

log = logging.getLogger(__name__)

MAX_MESSAGE_LEN = 4000


class BotApi:
    def __init__(self, http: aiohttp.ClientSession, token: str):
        self._http = http
        self._base = f"https://api.telegram.org/bot{token}"

    async def send_message(self, chat_id: str, text: str) -> bool:
        # Texto puro (sem parse_mode): conteudo vindo dos grupos nunca e interpretado como HTML/Markdown.
        async with self._http.post(
            f"{self._base}/sendMessage",
            json={"chat_id": chat_id, "text": text[:MAX_MESSAGE_LEN], "disable_web_page_preview": False},
        ) as resp:
            if resp.status != 200:
                log.warning("sendMessage falhou (%s) para %s: %s", resp.status, chat_id, (await resp.text())[:200])
                return False
            return True

    async def send_document(self, chat_id: str, path: Path) -> bool:
        form = aiohttp.FormData()
        form.add_field("chat_id", chat_id)
        form.add_field("document", path.read_bytes(), filename=path.name)
        async with self._http.post(
            f"{self._base}/sendDocument", data=form, timeout=aiohttp.ClientTimeout(total=60)
        ) as resp:
            if resp.status != 200:
                log.warning("sendDocument falhou (%s)", resp.status)
                return False
            return True

    async def get_updates(self, offset: int, timeout: int = 30) -> list[dict[str, Any]]:
        async with self._http.get(
            f"{self._base}/getUpdates",
            params={"timeout": timeout, "offset": offset, "allowed_updates": '["message"]'},
            timeout=aiohttp.ClientTimeout(total=timeout + 15),
        ) as resp:
            data = await resp.json()
        if not data.get("ok"):
            log.warning("getUpdates falhou: %s", str(data.get("description", ""))[:200])
            return []
        return data.get("result", [])
