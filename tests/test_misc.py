from pathlib import Path

import pytest

from ofertas.config import DEFAULT_DB_PATH, PROJECT_ROOT, ConfigError, load_settings
from ofertas.dedupe import Deduper, dedupe_key
from ofertas.ratelimit import RateLimiter

REQUIRED = {
    "API_ID": "123",
    "API_HASH": "abc",
    "SESSION_STRING": "s",
    "BOT_TOKEN": "1:x",
    "BOT_USERNAME": "@meu_bot",
    "ADMIN_CHAT_ID": "1000",
}


class TestConfig:
    def test_defaults(self):
        s = load_settings(REQUIRED)
        assert s.bot_username == "meu_bot"
        assert s.db_path == DEFAULT_DB_PATH == PROJECT_ROOT / "data" / "ofertas.db"
        assert s.fuzzy_threshold == 85
        assert s.groups == ()
        assert s.is_admin("1000")
        assert not s.is_admin("1001")

    def test_db_path_points_to_project_root(self):
        assert (PROJECT_ROOT / "main.py").is_file()

    def test_collects_all_errors(self):
        with pytest.raises(ConfigError) as exc:
            load_settings({"API_ID": "abc", "FUZZY_THRESHOLD": "150", "SESSION_SECRET": "curto"})
        joined = " ".join(exc.value.errors)
        for name in ["API_ID", "API_HASH", "BOT_TOKEN", "ADMIN_CHAT_ID", "FUZZY_THRESHOLD", "SESSION_SECRET"]:
            assert name in joined

    def test_legacy_notify_chat_id(self):
        env = {**REQUIRED, "ADMIN_CHAT_ID": "", "NOTIFY_CHAT_ID": "555"}
        assert load_settings(env).admin_chat_id == "555"

    def test_custom_values(self):
        env = {**REQUIRED, "GROUPS": "@a, @b ,", "DB_PATH": "/tmp/x.db", "OPEN_SIGNUP": "0"}  # noqa: S108
        s = load_settings(env)
        assert s.groups == ("@a", "@b")
        assert s.db_path == Path("/tmp/x.db")  # noqa: S108
        assert not s.open_signup


class TestDedupe:
    def test_same_links_same_key(self):
        assert dedupe_key("Oferta A https://a.co/1") == dedupe_key("outro texto https://a.co/1")
        assert dedupe_key("Texto  IGUAL") == dedupe_key("texto igual")

    def test_window(self):
        now = [0.0]
        d = Deduper(60, clock=lambda: now[0])
        assert not d.seen("k")
        assert d.seen("k")
        now[0] = 61
        assert not d.seen("k")


def test_rate_limiter():
    now = [0.0]
    limiter = RateLimiter(limit=2, period=10, clock=lambda: now[0])
    assert limiter.allow("a")
    assert limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")
    now[0] = 11
    assert limiter.allow("a")
