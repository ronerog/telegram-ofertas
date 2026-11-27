"""Comandos recebidos pelo bot em conversa privada."""

from __future__ import annotations

from ofertas.prices import fmt_money, parse_money
from ofertas.repository import Row
from ofertas.services import Services, Signup

HELP = (
    "Comandos:\n"
    "/add item | ignorar: xt, usado | ate: 1300\n"
    "   (so o item e obrigatorio. Exemplo: /add rx 7600 | ate: 1300)\n"
    "/lista  mostra suas buscas\n"
    "/pausar ID  /ativar ID  /remover ID\n"
    "/painel  link do site"
)

EXCLUDE_KEYS = {"ignorar", "sem", "excluir"}
PRICE_KEYS = {"ate", "até", "max", "maximo", "máximo"}


def parse_add(arg: str) -> tuple[str, str, float]:
    """'rx 7600 | ignorar: xt | ate: 1300' -> ('rx 7600', 'xt', 1300.0)"""
    parts = [p.strip() for p in arg.split("|")]
    term, exclude, max_price = parts[0], "", 0.0
    for part in parts[1:]:
        key, _, value = part.partition(":")
        key = key.strip().lower()
        if key in EXCLUDE_KEYS:
            exclude = value.strip()
        elif key in PRICE_KEYS:
            max_price = parse_money(value)
    return term, exclude, max_price


def describe_watch(watch: Row) -> str:
    extra = []
    if watch["exclude"]:
        extra.append(f"ignorar: {watch['exclude']}")
    if watch["max_price"]:
        extra.append(f"ate {fmt_money(watch['max_price'])}")
    if not watch["active"]:
        extra.append("pausada")
    return f"#{watch['id']} {watch['term']}" + (f" ({'; '.join(extra)})" if extra else "")


def handle_command(svc: Services, chat_id: str, name: str, text: str) -> str:
    cmd, _, arg = text.strip().partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()
    repo, settings = svc.repo, svc.settings

    if cmd == "/start":
        status = svc.ensure_user(chat_id, name)
        if status is Signup.CLOSED:
            return "O cadastro esta fechado no momento."
        if status is Signup.FULL:
            return "Limite de usuarios atingido. Tente novamente mais tarde."
        return (
            f"Oi, {name or 'tudo bem'}! Eu aviso quando um item aparecer em promocao nos grupos de ofertas.\n\n{HELP}"
        )

    if not repo.user_exists(chat_id):
        return "Envie /start para comecar."

    if cmd in ("/ajuda", "/help"):
        return HELP
    if cmd == "/painel":
        return settings.public_url or "O painel web nao esta configurado."
    if cmd == "/add":
        term, exclude, max_price = parse_add(arg)
        return svc.add_watch(chat_id, term, exclude, max_price) or "Busca adicionada. Use /lista para ver."
    if cmd == "/lista":
        rows = repo.user_watches(chat_id)
        return "\n".join(describe_watch(w) for w in rows) if rows else "Voce nao tem buscas. Use /add."
    if cmd in ("/pausar", "/ativar", "/remover"):
        if not arg.isdigit():
            return f"Use: {cmd} ID (veja os IDs em /lista)"
        watch_id = int(arg)
        if not repo.owns_watch(chat_id, watch_id):
            return "Busca nao encontrada."
        if cmd == "/remover":
            repo.delete_watch(watch_id)
            return "Busca removida."
        repo.set_active(watch_id, cmd == "/ativar")
        return "Busca ativada." if cmd == "/ativar" else "Busca pausada."

    if settings.is_admin(chat_id):
        if cmd == "/usuarios":
            rows = repo.users_with_watch_count()
            return "\n".join(f"{r['chat_id']} {r['name']} ({r['n']} buscas)" for r in rows)
        if cmd == "/revogar":
            if not arg.lstrip("-").isdigit() or not svc.remove_user(arg):
                return "Use: /revogar CHAT_ID"
            return "Usuario removido."

    return "Comando desconhecido. Use /ajuda."
