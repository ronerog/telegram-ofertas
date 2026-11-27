"""Regras de negocio compartilhadas pelo bot, pelo painel e pelo leitor."""

from __future__ import annotations

from enum import Enum

from ofertas.config import Settings
from ofertas.dedupe import Deduper, dedupe_key
from ofertas.matcher import TextIndex, term_tokens
from ofertas.prices import MAX_PRICE, parse_prices
from ofertas.repository import Repository, Row

MAX_TERM_LEN = 80
MAX_EXCLUDE_LEN = 200
MAX_NAME_LEN = 60


class Signup(Enum):
    OK = "ok"
    CLOSED = "closed"
    FULL = "full"


class Services:
    def __init__(self, repo: Repository, settings: Settings, deduper: Deduper | None = None):
        self.repo = repo
        self.settings = settings
        self.deduper = deduper or Deduper(settings.dedupe_hours * 3600)

    def ensure_user(self, chat_id: str, name: str) -> Signup:
        if self.repo.user_exists(chat_id):
            return Signup.OK
        if not self.settings.is_admin(chat_id):
            if not self.settings.open_signup:
                return Signup.CLOSED
            if self.repo.count_users() >= self.settings.max_users:
                return Signup.FULL
        self.repo.insert_user(chat_id, (name or "").strip()[:MAX_NAME_LEN])
        return Signup.OK

    def add_watch(self, user_id: str, term: str, exclude: str, max_price: float) -> str | None:
        """Cria a busca. Retorna None em caso de sucesso ou a mensagem de erro para o usuario."""
        term = (term or "").strip()[:MAX_TERM_LEN]
        if not term_tokens(term):
            return "Informe o item que deseja monitorar."
        if not self.repo.user_exists(user_id):
            return "Usuario nao encontrado."
        if self.repo.count_watches(user_id) >= self.settings.max_watches_per_user:
            limit = self.settings.max_watches_per_user
            return f"Limite de {limit} buscas atingido. Remova alguma para adicionar outra."
        price = min(max(max_price, 0.0), MAX_PRICE) if max_price == max_price else 0.0  # NaN -> 0
        self.repo.insert_watch(user_id, term, (exclude or "").strip()[:MAX_EXCLUDE_LEN], price)
        return None

    def can_manage_watch(self, user_id: str, watch_id: int) -> bool:
        if self.settings.is_admin(user_id):
            return self.repo.watch_exists(watch_id)
        return self.repo.owns_watch(user_id, watch_id)

    def remove_user(self, chat_id: str) -> bool:
        if self.settings.is_admin(chat_id):
            return False
        self.repo.delete_user_cascade(chat_id)
        return True

    def find_matches(self, text: str) -> list[Row]:
        """Buscas ativas (de todos os usuarios) que casam com o texto, sem repetir ofertas recentes."""
        prices = parse_prices(text)
        key = dedupe_key(text)
        index = TextIndex(text, self.settings.matcher)
        hits = []
        for watch in self.repo.active_watches():
            if not index.matches(watch["term"], watch["exclude"]):
                continue
            if watch["max_price"] and prices and min(prices) > watch["max_price"]:
                continue
            if self.deduper.seen(f"{watch['id']}:{key}"):
                continue
            hits.append(watch)
        return hits
