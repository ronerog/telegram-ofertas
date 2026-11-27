"""Configuracao carregada uma unica vez a partir das variaveis de ambiente."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta, timezone, tzinfo
from pathlib import Path

from ofertas.matcher import MatcherConfig

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Mesmo caminho da versao antiga (main.py na raiz): nao mudar, ou o banco em producao "some".
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "ofertas.db"
BRT = timezone(timedelta(hours=-3))


class ConfigError(Exception):
    """Uma ou mais variaveis de ambiente estao ausentes ou invalidas."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass(frozen=True, slots=True)
class Settings:
    api_id: int
    api_hash: str
    session_string: str
    bot_token: str
    bot_username: str
    admin_chat_id: str
    public_url: str = ""
    groups: tuple[str, ...] = ()
    db_path: Path = DEFAULT_DB_PATH
    port: int = 80
    open_signup: bool = True
    max_users: int = 200
    max_watches_per_user: int = 15
    dedupe_hours: float = 6
    backup_hours: float = 24
    stats_minutes: float = 15
    fuzzy_threshold: float = 85
    fuzzy_max_gap: int = 3
    # Segredo das sessoes do painel. Vazio = derivado do BOT_TOKEN (compativel com a versao antiga).
    session_secret: str = ""
    # Validade maxima (segundos) dos dados de login vindos do Telegram.
    login_max_age: int = 3600
    tz: tzinfo = BRT

    def is_admin(self, chat_id: str | int) -> bool:
        return bool(self.admin_chat_id) and str(chat_id) == self.admin_chat_id

    @property
    def matcher(self) -> MatcherConfig:
        return MatcherConfig(threshold=self.fuzzy_threshold, max_gap=self.fuzzy_max_gap)


class _Reader:
    """Le valores do ambiente acumulando erros, para reportar todos de uma vez."""

    def __init__(self, env: Mapping[str, str]):
        self.env = env
        self.errors: list[str] = []

    def str(self, name: str, default: str | None = None) -> str:
        value = (self.env.get(name) or "").strip()
        if value:
            return value
        if default is None:
            self.errors.append(f"{name} e obrigatoria")
            return ""
        return default

    def int(self, name: str, default: int, lo: int | None = None, hi: int | None = None) -> int:
        raw = (self.env.get(name) or "").strip()
        try:
            value = int(raw) if raw else default
        except ValueError:
            self.errors.append(f"{name} deve ser um numero inteiro")
            return default
        return self._range(name, value, lo, hi)

    def float(self, name: str, default: float, lo: float | None = None, hi: float | None = None) -> float:
        raw = (self.env.get(name) or "").strip()
        try:
            value = float(raw) if raw else default
        except ValueError:
            self.errors.append(f"{name} deve ser um numero")
            return default
        return self._range(name, value, lo, hi)

    def _range(self, name, value, lo, hi):
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            limits = " e ".join(
                x for x in (f">= {lo}" if lo is not None else "", f"<= {hi}" if hi is not None else "") if x
            )
            self.errors.append(f"{name} fora do intervalo permitido ({limits})")
        return value


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    r = _Reader(env)
    if (env.get("API_ID") or "").strip():
        api_id = r.int("API_ID", 0, lo=1)
    else:
        api_id = 0
        r.errors.append("API_ID e obrigatoria")
    admin = (env.get("ADMIN_CHAT_ID") or env.get("NOTIFY_CHAT_ID") or "").strip()
    if not admin:
        r.errors.append("ADMIN_CHAT_ID e obrigatoria (seu chat id no Telegram)")
    elif not admin.lstrip("-").isdigit():
        r.errors.append("ADMIN_CHAT_ID deve ser numerico")
    db_raw = (env.get("DB_PATH") or "").strip()

    settings = Settings(
        api_id=api_id,
        api_hash=r.str("API_HASH"),
        session_string=r.str("SESSION_STRING"),
        bot_token=r.str("BOT_TOKEN"),
        bot_username=r.str("BOT_USERNAME").lstrip("@"),
        admin_chat_id=admin,
        public_url=r.str("PUBLIC_URL", "").rstrip("/"),
        groups=tuple(g.strip() for g in (env.get("GROUPS") or "").split(",") if g.strip()),
        db_path=Path(db_raw) if db_raw else DEFAULT_DB_PATH,
        port=r.int("PORT", 80, lo=1, hi=65535),
        open_signup=(env.get("OPEN_SIGNUP") or "1").strip() == "1",
        max_users=r.int("MAX_USERS", 200, lo=1),
        max_watches_per_user=r.int("MAX_WATCHES_PER_USER", 15, lo=1),
        dedupe_hours=r.float("DEDUPE_HOURS", 6, lo=0),
        backup_hours=r.float("BACKUP_HOURS", 24, lo=0),
        stats_minutes=r.float("STATS_MINUTES", 15, lo=0),
        fuzzy_threshold=r.float("FUZZY_THRESHOLD", 85, lo=0, hi=100),
        fuzzy_max_gap=r.int("FUZZY_MAX_GAP", 3, lo=0, hi=50),
        session_secret=r.str("SESSION_SECRET", ""),
        login_max_age=r.int("LOGIN_MAX_AGE", 3600, lo=60, hi=86400),
    )
    if settings.session_secret and len(settings.session_secret) < 32:
        r.errors.append("SESSION_SECRET deve ter pelo menos 32 caracteres")
    if r.errors:
        raise ConfigError(r.errors)
    return settings
