import re

from ofertas.web.security import SESSION_COOKIE

from .conftest import ADMIN, telegram_login_params


async def login(client, uid: str, name: str = "Teste") -> str:
    resp = await client.get("/auth/telegram", params=telegram_login_params(uid, first_name=name), allow_redirects=False)
    assert resp.status == 303
    # O cookie e "Secure" e o servidor de teste usa http: reenvia manualmente.
    client.session.cookie_jar.update_cookies({SESSION_COOKIE: resp.cookies[SESSION_COOKIE].value})
    page = await (await client.get("/")).text()
    return re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)


async def test_landing_and_headers(client):
    resp = await client.get("/")
    assert resp.status == 200
    assert "telegram-widget.js" in await resp.text()
    assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


async def test_static_and_404_have_headers(client):
    resp = await client.get("/static/style.css")
    assert resp.status == 200
    assert "Content-Security-Policy" in resp.headers
    resp = await client.get("/nao-existe")
    assert resp.status == 404
    assert resp.headers["X-Frame-Options"] == "DENY"


async def test_login_sets_secure_cookie(client):
    resp = await client.get("/auth/telegram", params=telegram_login_params("42"), allow_redirects=False)
    assert resp.status == 303
    cookie = resp.headers["Set-Cookie"]
    for flag in ("HttpOnly", "Secure", "SameSite=Lax"):
        assert flag in cookie


async def test_login_rejects_bad_hash(client):
    params = telegram_login_params("42")
    params["id"] = "1000"  # tentar virar admin
    resp = await client.get("/auth/telegram", params=params, allow_redirects=False)
    assert resp.status == 403


async def test_add_requires_csrf(client, svc):
    csrf = await login(client, "42")
    resp = await client.post("/add", data={"term": "rx 7600"}, allow_redirects=False)
    assert resp.status == 403
    resp = await client.post("/add", data={"term": "rx 7600", "csrf": csrf}, allow_redirects=False)
    assert resp.status == 303
    assert [w["term"] for w in svc.repo.user_watches("42")] == ["rx 7600"]


async def test_cross_origin_post_is_blocked(client):
    csrf = await login(client, "42")
    resp = await client.post(
        "/add", data={"term": "x", "csrf": csrf}, headers={"Origin": "https://evil.com"}, allow_redirects=False
    )
    assert resp.status == 403


async def test_user_cannot_delete_others_watch(client, svc):
    svc.add_watch(ADMIN, "rx 7600", "", 0)
    wid = svc.repo.user_watches(ADMIN)[0]["id"]
    csrf = await login(client, "42")
    await client.post(f"/delete/{wid}", data={"csrf": csrf}, allow_redirects=False)
    await client.post(f"/toggle/{wid}", data={"csrf": csrf}, allow_redirects=False)
    [w] = svc.repo.user_watches(ADMIN)
    assert w["active"] == 1


async def test_non_admin_cannot_add_for_others(client, svc):
    csrf = await login(client, "42")
    await client.post("/add", data={"term": "rx", "user_id": ADMIN, "csrf": csrf}, allow_redirects=False)
    assert svc.repo.user_watches(ADMIN) == []
    assert len(svc.repo.user_watches("42")) == 1


async def test_admin_flow(client, svc):
    svc.ensure_user("42", "Ana")
    csrf = await login(client, ADMIN, "Admin")
    resp = await client.post("/add", data={"term": "rx 7600", "user_id": "42", "csrf": csrf}, allow_redirects=False)
    assert resp.status == 303
    assert len(svc.repo.user_watches("42")) == 1
    await client.post("/user/delete/42", data={"csrf": csrf}, allow_redirects=False)
    assert not svc.repo.user_exists("42")
    await client.post(f"/user/delete/{ADMIN}", data={"csrf": csrf}, allow_redirects=False)
    assert svc.repo.user_exists(ADMIN)


async def test_html_is_escaped(client, svc):
    csrf = await login(client, "42", name="<b>x</b>")
    await client.post("/add", data={"term": "<script>alert(1)</script>", "csrf": csrf}, allow_redirects=False)
    page = await (await client.get("/")).text()
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


async def test_invalid_add_shows_error(client):
    csrf = await login(client, "42")
    resp = await client.post("/add", data={"term": "   ", "csrf": csrf}, allow_redirects=False)
    assert resp.status == 400
    assert "Informe o item" in await resp.text()


async def test_logout(client):
    csrf = await login(client, "42")
    resp = await client.post("/logout", data={"csrf": csrf}, allow_redirects=False)
    assert resp.status == 303
    assert f"{SESSION_COOKIE}=" in resp.headers["Set-Cookie"]


async def test_auth_rate_limit(client):
    statuses = [(await client.get("/auth/telegram", allow_redirects=False)).status for _ in range(12)]
    assert statuses[-1] == 429
