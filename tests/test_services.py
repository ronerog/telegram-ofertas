import sqlite3

from ofertas.bot.commands import handle_command, parse_add
from ofertas.db import init_schema
from ofertas.repository import Repository
from ofertas.services import Signup

from .conftest import ADMIN


class TestSignup:
    def test_open(self, svc):
        assert svc.ensure_user("1", "Ana") is Signup.OK
        assert svc.repo.user_exists("1")

    def test_closed(self, make_svc):
        assert make_svc(open_signup=False).ensure_user("1", "Ana") is Signup.CLOSED

    def test_full(self, make_svc):
        assert make_svc(max_users=1).ensure_user("1", "Ana") is Signup.FULL  # o admin ja ocupa a vaga

    def test_admin_always_allowed(self, make_svc):
        assert make_svc(open_signup=False).ensure_user(ADMIN, "Admin") is Signup.OK


class TestWatches:
    def test_add(self, svc):
        assert svc.add_watch(ADMIN, "  rx 7600 ", "xt", 1300) is None
        [w] = svc.repo.user_watches(ADMIN)
        assert (w["term"], w["exclude"], w["max_price"]) == ("rx 7600", "xt", 1300)

    def test_rejects_empty_term(self, svc):
        assert svc.add_watch(ADMIN, " !!! ", "", 0)

    def test_rejects_unknown_user(self, svc):
        assert svc.add_watch("999", "rx 7600", "", 0) == "Usuario nao encontrado."

    def test_limit(self, make_svc):
        svc = make_svc(max_watches_per_user=1)
        assert svc.add_watch(ADMIN, "a1", "", 0) is None
        assert "Limite" in svc.add_watch(ADMIN, "a2", "", 0)

    def test_nan_price(self, svc):
        assert svc.add_watch(ADMIN, "rx 7600", "", float("nan")) is None
        assert svc.repo.user_watches(ADMIN)[0]["max_price"] == 0

    def test_ownership(self, svc):
        svc.ensure_user("1", "Ana")
        svc.add_watch(ADMIN, "rx 7600", "", 0)
        wid = svc.repo.user_watches(ADMIN)[0]["id"]
        assert not svc.can_manage_watch("1", wid)
        assert svc.can_manage_watch(ADMIN, wid)

    def test_admin_cannot_be_removed(self, svc):
        assert not svc.remove_user(ADMIN)


class TestFindMatches:
    def test_filters_and_dedupes(self, svc):
        svc.add_watch(ADMIN, "rx 7600", "xt", 1500)
        msg = "Placa RX 7600 por R$ 1.299 https://loja.com/p/1"
        assert len(svc.find_matches(msg)) == 1
        assert svc.find_matches(msg) == []  # mesma oferta: nao repete
        assert svc.find_matches("RX 7600 XT por R$ 1.299") == []  # exclusao
        assert svc.find_matches("RX 7600 por R$ 1.999") == []  # acima do maximo

    def test_paused_watch_is_ignored(self, svc):
        svc.add_watch(ADMIN, "rx 7600", "", 0)
        svc.repo.set_active(svc.repo.user_watches(ADMIN)[0]["id"], False)
        assert svc.find_matches("RX 7600") == []


class TestCommands:
    def test_parse_add(self):
        assert parse_add("rx 7600 | ignorar: xt, usado | ate: 1.300") == ("rx 7600", "xt, usado", 1300.0)

    def test_requires_start(self, svc):
        assert "/start" in handle_command(svc, "1", "Ana", "/lista")

    def test_flow(self, svc):
        handle_command(svc, "1", "Ana", "/start")
        assert "adicionada" in handle_command(svc, "1", "Ana", "/add rx 7600 | ate: 1300")
        listing = handle_command(svc, "1", "Ana", "/lista")
        assert "rx 7600" in listing
        wid = listing.split()[0].lstrip("#")
        assert "pausada" in handle_command(svc, "1", "Ana", f"/pausar {wid}").lower()
        assert "removida" in handle_command(svc, "1", "Ana", f"/remover {wid}")

    def test_cannot_touch_others_watch(self, svc):
        svc.add_watch(ADMIN, "rx 7600", "", 0)
        wid = svc.repo.user_watches(ADMIN)[0]["id"]
        handle_command(svc, "1", "Ana", "/start")
        assert handle_command(svc, "1", "Ana", f"/remover {wid}") == "Busca nao encontrada."
        assert svc.repo.watch_exists(wid)

    def test_admin_only_commands(self, svc):
        handle_command(svc, "1", "Ana", "/start")
        assert "desconhecido" in handle_command(svc, "1", "Ana", "/usuarios")
        assert "Ana" in handle_command(svc, ADMIN, "Admin", "/usuarios")
        assert handle_command(svc, ADMIN, "Admin", f"/revogar {ADMIN}").startswith("Use")
        assert handle_command(svc, ADMIN, "Admin", "/revogar 1") == "Usuario removido."


def test_migrates_old_database(tmp_path):
    """Banco da primeira versao (sem user_id em watches) e migrado e as buscas passam para o admin."""
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE watches(id INTEGER PRIMARY KEY AUTOINCREMENT, term TEXT NOT NULL, "
            "exclude TEXT NOT NULL DEFAULT '', max_price REAL NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1)"
        )
        conn.execute("INSERT INTO watches(term) VALUES ('rx 7600')")
    init_schema(db, ADMIN)
    init_schema(db, ADMIN)  # idempotente
    assert [w["term"] for w in Repository(db).user_watches(ADMIN)] == ["rx 7600"]
