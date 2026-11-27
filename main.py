import asyncio
import hashlib
import hmac
import html
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import time
import unicodedata
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import aiohttp
from aiohttp import web
from rapidfuzz import fuzz, process

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ofertas")

DB_PATH = Path(os.getenv("DB_PATH") or Path(__file__).parent / "data" / "ofertas.db")
ADMIN_CHAT = os.getenv("ADMIN_CHAT_ID", os.getenv("NOTIFY_CHAT_ID", ""))
GROUPS = [g.strip() for g in os.getenv("GROUPS", "").split(",") if g.strip()]
DEDUPE_HOURS = float(os.getenv("DEDUPE_HOURS", "6"))
OPEN_SIGNUP = os.getenv("OPEN_SIGNUP", "1") == "1"
MAX_USERS = int(os.getenv("MAX_USERS", "200"))
MAX_WATCHES_PER_USER = int(os.getenv("MAX_WATCHES_PER_USER", "15"))
BACKUP_HOURS = float(os.getenv("BACKUP_HOURS", "24"))
PORT = int(os.getenv("PORT", "80"))
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
TZ = timezone(timedelta(hours=-3))

FUZZY_THRESHOLD = float(os.getenv("FUZZY_THRESHOLD", "85"))
FUZZY_MAX_GAP = int(os.getenv("FUZZY_MAX_GAP", "3"))

PRICE_RE = re.compile(r"R\$\s?(\d{1,3}(?:\.\d{3})*(?:,\d{2})?|\d+(?:,\d{2})?)")
URL_RE = re.compile(r"https?://\S+")
# Letras e numeros viram tokens separados: "RX7600" -> ["rx", "7600"], "1TB" -> ["1", "tb"]
TOKEN_RE = re.compile(r"[a-z]+|\d+(?:[.,]\d+)?")
seen: dict[str, float] = {}
stats: dict[str, int] = {}  # mensagens lidas por grupo desde o ultimo resumo
STATS_MINUTES = float(os.getenv("STATS_MINUTES", "15"))


# ---------------------------------------------------------------- banco

def query(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with closing(sqlite3.connect(DB_PATH)) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(sql, args).fetchall()
        c.commit()
        return rows


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users(
                chat_id TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                created REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS watches(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT '',
                term TEXT NOT NULL,
                exclude TEXT NOT NULL DEFAULT '',
                max_price REAL NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS matches(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                watch_id INTEGER,
                ts REAL,
                chat TEXT,
                price REAL,
                link TEXT,
                text TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_watches_user ON watches(user_id);
            CREATE INDEX IF NOT EXISTS idx_matches_watch ON matches(watch_id);
            """
        )
        if "user_id" not in [r[1] for r in c.execute("PRAGMA table_info(watches)")]:
            c.execute("ALTER TABLE watches ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
        if ADMIN_CHAT:
            c.execute(
                "INSERT OR IGNORE INTO users(chat_id, name, created) VALUES (?, 'Admin', ?)",
                (ADMIN_CHAT, time.time()),
            )
            c.execute("UPDATE watches SET user_id = ? WHERE user_id = ''", (ADMIN_CHAT,))
        c.commit()


def ensure_user(chat_id: str, name: str) -> str:
    """Retorna 'ok' (ja existia ou criado), 'closed' (cadastro fechado) ou 'full' (limite de usuarios)."""
    if query("SELECT 1 FROM users WHERE chat_id = ?", (chat_id,)):
        return "ok"
    if chat_id != ADMIN_CHAT:
        if not OPEN_SIGNUP:
            return "closed"
        if query("SELECT COUNT(*) AS n FROM users")[0]["n"] >= MAX_USERS:
            return "full"
    query("INSERT INTO users(chat_id, name, created) VALUES (?, ?, ?)", (chat_id, name[:60], time.time()))
    return "ok"


def add_watch(user_id: str, term: str, exclude: str, max_price: float) -> str | None:
    """Retorna None se criou, ou a mensagem de erro."""
    term = term.strip()[:80]
    if not term or not term_tokens(term):
        return "Informe o item que deseja monitorar."
    if query("SELECT COUNT(*) AS n FROM watches WHERE user_id = ?", (user_id,))[0]["n"] >= MAX_WATCHES_PER_USER:
        return f"Limite de {MAX_WATCHES_PER_USER} buscas atingido. Remova alguma para adicionar outra."
    query(
        "INSERT INTO watches(user_id, term, exclude, max_price) VALUES (?, ?, ?, ?)",
        (user_id, term, exclude.strip()[:200], max(max_price, 0.0)),
    )
    return None


# ---------------------------------------------------------------- busca

def singular(word: str) -> str:
    """Plural simples do portugues: cupons->cupom, promocoes->promocao, notebooks->notebook."""
    if len(word) <= 4 or not word.isalpha():
        return word
    if word.endswith("ns"):
        return word[:-2] + "m"
    if word.endswith("oes"):
        return word[:-3] + "ao"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    """Minusculas, sem acento, no singular, separando letras de numeros."""
    s = unicodedata.normalize("NFKD", text.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return [singular(t.replace(",", ".")) for t in TOKEN_RE.findall(s)]


@lru_cache(maxsize=2048)
def term_tokens(term: str) -> tuple[str, ...]:
    return tuple(tokenize(term))


@lru_cache(maxsize=1024)
def exclude_terms(exclude: str) -> tuple[tuple[str, ...], ...]:
    return tuple(t for t in (term_tokens(p) for p in exclude.split(",")) if t)


class TextIndex:
    """Busca aproximada de termos em uma mensagem.

    - numeros e palavras de ate 3 letras precisam ser exatos ("7600" nao casa "7700", "xt" nao casa "x");
    - palavras maiores toleram erro de digitacao, plural e acento (fuzz.ratio >= FUZZY_THRESHOLD);
    - palavras quebradas tambem casam ("play station" ~ "playstation");
    - todos os tokens do termo precisam estar proximos (janela de len(termo) + FUZZY_MAX_GAP palavras).
    """

    def __init__(self, text: str):
        self.words = tokenize(text)
        # (posicao, palavra): palavras isoladas e pares de palavras alfabeticas concatenados
        cands = list(enumerate(self.words))
        cands += [
            (i, a + b)
            for i, (a, b) in enumerate(zip(self.words, self.words[1:]))
            if a.isalpha() and b.isalpha()
        ]
        self._exact: dict[str, set[int]] = {}
        for i, w in cands:
            self._exact.setdefault(w, set()).add(i)
        self._alpha = [(i, w) for i, w in cands if w.isalpha() and len(w) > 3]
        self._alpha_words = [w for _, w in self._alpha]
        self._cache: dict[str, set[int]] = {}

    def positions(self, tok: str) -> set[int]:
        if tok in self._cache:
            return self._cache[tok]
        pos = set(self._exact.get(tok, ()))
        if tok.isalpha() and len(tok) > 3 and self._alpha_words:
            for _, _, idx in process.extract(
                tok, self._alpha_words, scorer=fuzz.ratio, score_cutoff=FUZZY_THRESHOLD, limit=None
            ):
                pos.add(self._alpha[idx][0])
        self._cache[tok] = pos
        return pos

    def contains(self, tokens: tuple[str, ...]) -> bool:
        if not tokens:
            return False
        found = []
        for tok in tokens:
            pos = self.positions(tok)
            if not pos:
                return False
            found.append(pos)
        if len(found) == 1:
            return True
        span = len(tokens) + FUZZY_MAX_GAP
        starts = sorted(set().union(*found))
        return any(all(any(s <= p < s + span for p in pos) for pos in found) for s in starts)


def parse_prices(text: str) -> list[float]:
    prices = []
    for raw in PRICE_RE.findall(text):
        try:
            prices.append(float(raw.replace(".", "").replace(",", ".")))
        except ValueError:
            continue
    return prices


def parse_money(value: str) -> float:
    s = (value or "").replace("R$", "").strip()
    if not s:
        return 0.0
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return max(float(s), 0.0)
    except ValueError:
        return 0.0


def fmt_money(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def dedupe_key(text: str) -> str:
    urls = URL_RE.findall(text)
    base = "|".join(sorted(urls)) if urls else re.sub(r"\s+", " ", text.lower())
    return hashlib.sha1(base.encode()).hexdigest()


def is_duplicate(key: str) -> bool:
    now = time.time()
    for k in [k for k, t in seen.items() if now - t > DEDUPE_HOURS * 3600]:
        del seen[k]
    if key in seen:
        return True
    seen[key] = now
    return False


def find_matches(text: str) -> list[sqlite3.Row]:
    """Buscas ativas (de todos os usuarios) que casam com o texto, sem repetir ofertas recentes."""
    prices = parse_prices(text)
    key = dedupe_key(text)
    index = TextIndex(text)
    hits = []
    for w in query("SELECT * FROM watches WHERE active = 1"):
        if not index.contains(term_tokens(w["term"])):
            continue
        if any(index.contains(t) for t in exclude_terms(w["exclude"])):
            continue
        if w["max_price"] and prices and min(prices) > w["max_price"]:
            continue
        if is_duplicate(f"{w['id']}:{key}"):
            continue
        hits.append(w)
    return hits


# ---------------------------------------------------------------- comandos do bot

HELP = (
    "Comandos:\n"
    "/add item | ignorar: xt, usado | ate: 1300\n"
    "   (so o item e obrigatorio. Exemplo: /add rx 7600 | ate: 1300)\n"
    "/lista  mostra suas buscas\n"
    "/pausar ID  /ativar ID  /remover ID\n"
    "/painel  link do site"
)


def parse_add(arg: str) -> tuple[str, str, float]:
    parts = [p.strip() for p in arg.split("|")]
    term, exclude, max_price = parts[0], "", 0.0
    for p in parts[1:]:
        key, _, val = p.partition(":")
        key = key.strip().lower()
        if key in ("ignorar", "sem", "excluir"):
            exclude = val.strip()
        elif key in ("ate", "até", "max", "maximo", "máximo"):
            max_price = parse_money(val)
    return term, exclude, max_price


def describe_watch(w: sqlite3.Row) -> str:
    extra = []
    if w["exclude"]:
        extra.append(f"ignorar: {w['exclude']}")
    if w["max_price"]:
        extra.append(f"ate {fmt_money(w['max_price'])}")
    if not w["active"]:
        extra.append("pausada")
    return f"#{w['id']} {w['term']}" + (f" ({'; '.join(extra)})" if extra else "")


def handle_command(chat_id: str, name: str, text: str) -> str:
    cmd, _, arg = text.strip().partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()
    is_admin = chat_id == ADMIN_CHAT

    if cmd == "/start":
        status = ensure_user(chat_id, name)
        if status == "closed":
            return "O cadastro esta fechado no momento."
        if status == "full":
            return "Limite de usuarios atingido. Tente novamente mais tarde."
        return f"Oi, {name or 'tudo bem'}! Eu aviso quando um item aparecer em promocao nos grupos de ofertas.\n\n{HELP}"

    if not query("SELECT 1 FROM users WHERE chat_id = ?", (chat_id,)):
        return "Envie /start para comecar."

    if cmd in ("/ajuda", "/help"):
        return HELP
    if cmd == "/painel":
        return PUBLIC_URL or "O painel web nao esta configurado."
    if cmd == "/add":
        term, exclude, max_price = parse_add(arg)
        err = add_watch(chat_id, term, exclude, max_price)
        return err or "Busca adicionada. Use /lista para ver."
    if cmd == "/lista":
        rows = query("SELECT * FROM watches WHERE user_id = ? ORDER BY id", (chat_id,))
        return "\n".join(describe_watch(w) for w in rows) if rows else "Voce nao tem buscas. Use /add."
    if cmd in ("/pausar", "/ativar", "/remover"):
        if not arg.isdigit():
            return f"Use: {cmd} ID (veja os IDs em /lista)"
        wid = int(arg)
        if not query("SELECT 1 FROM watches WHERE id = ? AND user_id = ?", (wid, chat_id)):
            return "Busca nao encontrada."
        if cmd == "/remover":
            query("DELETE FROM watches WHERE id = ?", (wid,))
            return "Busca removida."
        query("UPDATE watches SET active = ? WHERE id = ?", (1 if cmd == "/ativar" else 0, wid))
        return "Busca ativada." if cmd == "/ativar" else "Busca pausada."
    if is_admin and cmd == "/usuarios":
        rows = query(
            "SELECT u.chat_id, u.name, COUNT(w.id) AS n FROM users u LEFT JOIN watches w "
            "ON w.user_id = u.chat_id GROUP BY u.chat_id ORDER BY u.created"
        )
        return "\n".join(f"{r['chat_id']} {r['name']} ({r['n']} buscas)" for r in rows)
    if is_admin and cmd == "/revogar":
        if not arg.isdigit() or arg == ADMIN_CHAT:
            return "Use: /revogar CHAT_ID"
        remove_user(arg)
        return "Usuario removido."
    return "Comando desconhecido. Use /ajuda."


def remove_user(chat_id: str) -> None:
    query("DELETE FROM watches WHERE user_id = ?", (chat_id,))
    query("DELETE FROM users WHERE chat_id = ?", (chat_id,))


# ---------------------------------------------------------------- web

STYLE = """
body{font-family:system-ui,sans-serif;background:#0f1115;color:#e6e6e6;max-width:900px;margin:2rem auto;padding:0 1rem}
h1{font-size:1.4rem} h2{font-size:1.1rem;margin-top:2rem}
table{width:100%;border-collapse:collapse} th,td{padding:.5rem;border-bottom:1px solid #2a2e37;text-align:left;vertical-align:top;font-size:.9rem}
input[type=text],select{background:#1a1d24;border:1px solid #333;color:#eee;padding:.5rem;border-radius:6px}
button{background:#2f6fed;color:#fff;border:0;padding:.5rem .8rem;border-radius:6px;cursor:pointer}
button.sec{background:#2a2e37} button.del{background:#b3261e}
form.inline{display:inline} .row{display:flex;gap:.5rem;flex-wrap:wrap;align-items:end}
label{display:flex;flex-direction:column;font-size:.8rem;gap:.2rem} .off{opacity:.45} a{color:#7aa7ff}
.muted{color:#8a8f9a;font-size:.85rem} .top{display:flex;justify-content:space-between;align-items:center}
"""


def page(body: str) -> str:
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Monitor de Ofertas</title><style>{STYLE}</style></head><body>{body}</body></html>"
    )


def render_landing(bot_username: str) -> str:
    e = html.escape
    return page(
        "<h1>Monitor de ofertas do Telegram</h1>"
        "<p>Diga qual item voce quer (ex: RX 7600, SSD NVMe 1TB) e o preco maximo. "
        "Quando ele aparecer em promocao nos grupos de ofertas, voce recebe um aviso no Telegram.</p>"
        "<p class='muted'>Entre com o Telegram. Nao pedimos telefone, senha nem acesso as suas conversas.</p>"
        f'<script async src="https://telegram.org/js/telegram-widget.js?22" '
        f'data-telegram-login="{e(bot_username)}" data-size="large" '
        'data-auth-url="/auth/telegram" data-request-access="write"></script>'
    )


def render_panel(uid: str, bot_username: str) -> str:
    e = html.escape
    is_admin = uid == ADMIN_CHAT
    if is_admin:
        watches = query(
            "SELECT w.*, COALESCE(u.name, '?') AS uname FROM watches w "
            "LEFT JOIN users u ON u.chat_id = w.user_id ORDER BY w.user_id, w.id"
        )
        matches = query(
            "SELECT m.*, w.term FROM matches m LEFT JOIN watches w ON w.id = m.watch_id "
            "ORDER BY m.id DESC LIMIT 30"
        )
    else:
        watches = query("SELECT *, '' AS uname FROM watches WHERE user_id = ? ORDER BY id", (uid,))
        matches = query(
            "SELECT m.*, w.term FROM matches m JOIN watches w ON w.id = m.watch_id "
            "WHERE w.user_id = ? ORDER BY m.id DESC LIMIT 30",
            (uid,),
        )
    users = query("SELECT * FROM users ORDER BY created") if is_admin else []
    ucol_h = "<th>Usuario</th>" if is_admin else ""
    ncols = 5 if is_admin else 4

    wrows = ""
    for w in watches:
        ucol = f"<td>{e(w['uname'])}</td>" if is_admin else ""
        wrows += (
            f"<tr class='{'' if w['active'] else 'off'}'>{ucol}<td><b>{e(w['term'])}</b></td>"
            f"<td>{e(w['exclude']) or '-'}</td>"
            f"<td>{fmt_money(w['max_price']) if w['max_price'] else 'sem limite'}</td>"
            f"<td><form class='inline' method='post' action='/toggle/{w['id']}'>"
            f"<button class='sec'>{'Pausar' if w['active'] else 'Ativar'}</button></form> "
            f"<form class='inline' method='post' action='/delete/{w['id']}' "
            f"onsubmit=\"return confirm('Remover esta busca?')\"><button class='del'>Remover</button></form></td></tr>"
        )
    if not wrows:
        wrows = f"<tr><td colspan='{ncols}' class='muted'>Nenhuma busca cadastrada.</td></tr>"

    mrows = ""
    for m in matches:
        when = datetime.fromtimestamp(m["ts"], TZ).strftime("%d/%m %H:%M")
        price = fmt_money(m["price"]) if m["price"] else "-"
        link = f"<a href='{e(m['link'])}' target='_blank' rel='noopener'>abrir</a>" if m["link"] else ""
        mrows += (
            f"<tr><td>{when}</td><td>{e(m['term'] or '?')}</td><td>{e(m['chat'] or '')}</td>"
            f"<td>{price}</td><td>{link}</td></tr>"
        )
    if not mrows:
        mrows = "<tr><td colspan='5' class='muted'>Nenhum alerta ainda.</td></tr>"

    user_select = ""
    admin_users = ""
    if is_admin:
        opts = "".join(
            f"<option value='{e(u['chat_id'])}'{' selected' if u['chat_id'] == uid else ''}>"
            f"{e(u['name'] or u['chat_id'])}</option>"
            for u in users
        )
        user_select = f"<label>Para<select name='user_id'>{opts}</select></label>"
        urows = ""
        for u in users:
            rm = ""
            if u["chat_id"] != ADMIN_CHAT:
                rm = (
                    f"<form class='inline' method='post' action='/user/delete/{e(u['chat_id'])}' "
                    "onsubmit=\"return confirm('Remover usuario e suas buscas?')\">"
                    "<button class='del'>Remover</button></form>"
                )
            urows += f"<tr><td>{e(u['name'] or '-')}</td><td class='muted'>{e(u['chat_id'])}</td><td>{rm}</td></tr>"
        admin_users = (
            f"<h2>Usuarios ({len(users)})</h2><table><tr><th>Nome</th><th>Chat ID</th><th></th></tr>{urows}</table>"
        )

    groups = ", ".join(GROUPS) if GROUPS else "todos os grupos e canais da conta leitora"
    return page(
        f"<div class='top'><h1>Monitor de ofertas</h1>"
        f"<form method='post' action='/logout'><button class='sec'>Sair</button></form></div>"
        f"<p class='muted'>Monitorando: {e(groups)}. Os avisos chegam no Telegram pelo bot "
        f"<a href='https://t.me/{e(bot_username)}'>@{e(bot_username)}</a>. "
        f"Se nao receber, abra o bot e envie /start.</p>"
        "<h2>Nova busca</h2>"
        "<form method='post' action='/add' class='row'>"
        f"{user_select}"
        "<label>Item<input type='text' name='term' placeholder='rx 7600' required></label>"
        "<label>Ignorar (separe por virgula)<input type='text' name='exclude' placeholder='xt, usado'></label>"
        "<label>Preco maximo (R$)<input type='text' name='max_price' placeholder='1300'></label>"
        "<button>Adicionar</button></form>"
        f"<h2>Suas buscas</h2><table><tr>{ucol_h}<th>Item</th><th>Ignorar</th><th>Maximo</th><th></th></tr>{wrows}</table>"
        f"<h2>Ultimos alertas</h2><table><tr><th>Quando</th><th>Busca</th><th>Grupo</th><th>Preco</th><th></th></tr>{mrows}</table>"
        f"{admin_users}"
    )


def verify_telegram_login(params: dict, bot_token: str) -> bool:
    data = dict(params)
    given = data.pop("hash", "")
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hashlib.sha256(bot_token.encode()).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    try:
        fresh = time.time() - int(data.get("auth_date", "0")) < 86400
    except ValueError:
        return False
    return hmac.compare_digest(calc, given) and fresh


def build_app(bot_token: str, bot_username: str) -> web.Application:
    key = hashlib.sha256(b"session:" + bot_token.encode()).digest()

    def sign(payload: str) -> str:
        return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()

    def make_session(uid: str) -> str:
        payload = f"{uid}.{int(time.time()) + 7 * 86400}"
        return f"{payload}.{sign(payload)}"

    def read_session(token: str) -> str | None:
        try:
            uid, exp, sig = token.split(".")
            if hmac.compare_digest(sig, sign(f"{uid}.{exp}")) and int(exp) > time.time():
                return uid
        except ValueError:
            pass
        return None

    @web.middleware
    async def session_mw(request: web.Request, handler):
        uid = read_session(request.cookies.get("s", ""))
        if uid and not query("SELECT 1 FROM users WHERE chat_id = ?", (uid,)):
            uid = None
        request["uid"] = uid
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and origin.split("://", 1)[-1] != request.host:
                return web.Response(status=403, text="Origem invalida")
        return await handler(request)

    def need_login(request: web.Request) -> str:
        if not request["uid"]:
            raise web.HTTPSeeOther("/")
        return request["uid"]

    async def index(request):
        uid = request["uid"]
        body = render_panel(uid, bot_username) if uid else render_landing(bot_username)
        return web.Response(text=body, content_type="text/html")

    async def auth_telegram(request):
        params = dict(request.query)
        if not verify_telegram_login(params, bot_token):
            return web.Response(status=403, text="Login invalido ou expirado")
        uid = str(params["id"])
        status = ensure_user(uid, params.get("first_name", ""))
        if status != "ok":
            return web.Response(status=403, text="Cadastro indisponivel no momento")
        resp = web.HTTPSeeOther("/")
        resp.set_cookie("s", make_session(uid), max_age=7 * 86400, httponly=True, secure=True, samesite="Lax")
        raise resp

    async def logout(request):
        resp = web.HTTPSeeOther("/")
        resp.del_cookie("s")
        raise resp

    async def add(request):
        uid = need_login(request)
        data = await request.post()
        target = uid
        if uid == ADMIN_CHAT and data.get("user_id"):
            target = str(data["user_id"])
        err = add_watch(target, str(data.get("term", "")), str(data.get("exclude", "")), parse_money(str(data.get("max_price", ""))))
        if err:
            log.info("add recusado: %s", err)
        raise web.HTTPSeeOther("/")

    def owned(uid: str, wid: int) -> bool:
        if uid == ADMIN_CHAT:
            return True
        return bool(query("SELECT 1 FROM watches WHERE id = ? AND user_id = ?", (wid, uid)))

    async def toggle(request):
        uid = need_login(request)
        wid = int(request.match_info["id"])
        if owned(uid, wid):
            query("UPDATE watches SET active = 1 - active WHERE id = ?", (wid,))
        raise web.HTTPSeeOther("/")

    async def delete(request):
        uid = need_login(request)
        wid = int(request.match_info["id"])
        if owned(uid, wid):
            query("DELETE FROM watches WHERE id = ?", (wid,))
        raise web.HTTPSeeOther("/")

    async def user_delete(request):
        uid = need_login(request)
        target = request.match_info["id"]
        if uid == ADMIN_CHAT and target != ADMIN_CHAT:
            remove_user(target)
        raise web.HTTPSeeOther("/")

    app = web.Application(middlewares=[session_mw])
    app["make_session"] = make_session
    app.add_routes(
        [
            web.get("/", index),
            web.get("/auth/telegram", auth_telegram),
            web.post("/logout", logout),
            web.post("/add", add),
            web.post("/toggle/{id:\\d+}", toggle),
            web.post("/delete/{id:\\d+}", delete),
            web.post("/user/delete/{id:\\d+}", user_delete),
        ]
    )
    return app


# ---------------------------------------------------------------- telegram

async def tg_send(http: aiohttp.ClientSession, token: str, chat_id: str, text: str) -> None:
    async with http.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text[:4000]},
    ) as resp:
        if resp.status != 200:
            log.warning("sendMessage %s para %s: %s", resp.status, chat_id, (await resp.text())[:200])


async def bot_loop(http: aiohttp.ClientSession, token: str) -> None:
    offset = 0
    while True:
        try:
            async with http.get(
                f"https://api.telegram.org/bot{token}/getUpdates",
                params={"timeout": 30, "offset": offset, "allowed_updates": '["message"]'},
                timeout=aiohttp.ClientTimeout(total=45),
            ) as resp:
                data = await resp.json()
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                text = msg.get("text")
                if not text or msg.get("chat", {}).get("type") != "private":
                    continue
                chat_id = str(msg["chat"]["id"])
                reply = handle_command(chat_id, msg.get("from", {}).get("first_name", ""), text)
                await tg_send(http, token, chat_id, reply)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Erro no bot_loop")
            await asyncio.sleep(5)


async def backup_loop(http: aiohttp.ClientSession, token: str) -> None:
    """Envia uma copia do banco para o admin no Telegram, para nao perder dados em um redeploy."""
    if not ADMIN_CHAT or BACKUP_HOURS <= 0:
        return
    await asyncio.sleep(300)
    while True:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dst = Path(tmp) / f"ofertas-{datetime.now(TZ):%Y%m%d-%H%M}.db"
                with closing(sqlite3.connect(DB_PATH)) as src, closing(sqlite3.connect(dst)) as out:
                    src.backup(out)
                form = aiohttp.FormData()
                form.add_field("chat_id", ADMIN_CHAT)
                form.add_field("document", dst.read_bytes(), filename=dst.name)
                async with http.post(
                    f"https://api.telegram.org/bot{token}/sendDocument",
                    data=form,
                    timeout=aiohttp.ClientTimeout(total=60),
                ) as resp:
                    if resp.status != 200:
                        log.warning("Backup falhou: %s", resp.status)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Erro no backup")
        await asyncio.sleep(BACKUP_HOURS * 3600)


async def stats_loop() -> None:
    """Registra no log quantas mensagens foram lidas de cada grupo, para saber se a leitura esta viva."""
    if STATS_MINUTES <= 0:
        return
    while True:
        await asyncio.sleep(STATS_MINUTES * 60)
        total = sum(stats.values())
        top = ", ".join(f"{t}: {n}" for t, n in sorted(stats.items(), key=lambda x: -x[1])[:10])
        log.info("Mensagens lidas nos ultimos %g min: %d%s", STATS_MINUTES, total, f" ({top})" if top else "")
        stats.clear()


async def main() -> None:
    from telethon import TelegramClient, events
    from telethon.sessions import StringSession
    from telethon.tl.types import Channel

    api_id = int(os.environ["API_ID"])
    api_hash = os.environ["API_HASH"]
    session_string = os.environ["SESSION_STRING"]
    bot_token = os.environ["BOT_TOKEN"]
    bot_username = os.environ["BOT_USERNAME"].lstrip("@")
    if not ADMIN_CHAT:
        raise SystemExit("Defina ADMIN_CHAT_ID (seu chat id no Telegram)")

    init_db()

    client = TelegramClient(StringSession(session_string), api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        raise SystemExit("SESSION_STRING invalida ou expirada. Gere de novo com gerar_sessao.py")
    me = await client.get_me()
    log.info("Conta leitora: %s", me.username or me.id)

    http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))

    @client.on(events.NewMessage(chats=GROUPS or None))
    async def handler(event):
        if event.is_private:
            return
        chat = await event.get_chat()
        title = getattr(chat, "title", None) or getattr(chat, "username", None) or "grupo"
        text = event.raw_text or ""
        stats[title] = stats.get(title, 0) + 1
        if not text:
            return
        hits = find_matches(text)
        if not hits:
            return

        username = getattr(chat, "username", None)
        if username:
            link = f"https://t.me/{username}/{event.id}"
        elif isinstance(chat, Channel):
            link = f"https://t.me/c/{chat.id}/{event.id}"
        else:
            link = ""
        prices = parse_prices(text)
        best = min(prices) if prices else 0.0

        for w in hits:
            query(
                "INSERT INTO matches(watch_id, ts, chat, price, link, text) VALUES (?, ?, ?, ?, ?, ?)",
                (w["id"], time.time(), title, best, link, text[:700]),
            )
            price_line = f"Menor preco detectado: {fmt_money(best)}\n" if best else ""
            msg = f"Oferta: {w['term']}\nGrupo: {title}\n{price_line}\n{text[:700]}\n\n{link}".strip()
            log.info("Match '%s' em %s", w["term"], title)
            await tg_send(http, bot_token, w["user_id"], msg)
            await asyncio.sleep(0.05)

    runner = web.AppRunner(build_app(bot_token, bot_username))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("Painel na porta %s | escutando %s", PORT, GROUPS or "todos os grupos")

    tasks = [
        asyncio.create_task(bot_loop(http, bot_token)),
        asyncio.create_task(backup_loop(http, bot_token)),
        asyncio.create_task(stats_loop()),
    ]
    try:
        await client.run_until_disconnected()
    finally:
        for t in tasks:
            t.cancel()


if __name__ == "__main__":
    asyncio.run(main())
