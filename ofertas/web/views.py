"""Monta os dados que os templates exibem (sem HTML aqui)."""

from __future__ import annotations

from typing import Any

from ofertas.services import Services


def landing_context(svc: Services) -> dict[str, Any]:
    return {"bot_username": svc.settings.bot_username}


def panel_context(svc: Services, uid: str) -> dict[str, Any]:
    repo, settings = svc.repo, svc.settings
    is_admin = settings.is_admin(uid)
    users = repo.list_users() if is_admin else []
    return {
        "uid": uid,
        "is_admin": is_admin,
        "bot_username": settings.bot_username,
        "groups": ", ".join(settings.groups) or "todos os grupos e canais da conta leitora",
        "watches": repo.all_watches_with_user() if is_admin else repo.user_watches(uid),
        "matches": repo.recent_matches(None if is_admin else uid),
        "users": users,
        "admin_chat_id": settings.admin_chat_id,
        "max_watches": settings.max_watches_per_user,
    }
