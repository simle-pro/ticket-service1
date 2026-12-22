import jwt

from app.main import create_app
from tests.conftest import ADMIN, login, settings, signup


async def test_register_login_me(client):
    headers = await signup(client, "Alice")
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "Alice" and me.json()["role"] == "buyer"
    # login is case-insensitive, the name keeps its spelling
    assert (await client.post("/api/auth/login", json={"username": "alice", "password": "password-123"})).status_code == 200


async def test_register_rules(client):
    await signup(client, "bob")
    dup = await client.post("/api/auth/register", json={"username": "BOB", "password": "password-123"})
    assert dup.status_code == 409
    for body in ({"username": "ab", "password": "password-123"},
                 {"username": "bad name", "password": "password-123"},
                 {"username": "carol", "password": "short"}):
        assert (await client.post("/api/auth/register", json=body)).status_code == 422


async def test_wrong_password_and_limit(client):
    await signup(client, "dave")
    for _ in range(5):
        r = await client.post("/api/auth/login", json={"username": "dave", "password": "nope-nope"})
        assert r.status_code == 401
    r = await client.post("/api/auth/login", json={"username": "dave", "password": "password-123"})
    assert r.status_code == 429  # even the right password waits a minute after 5 failures
    assert (await client.post("/api/auth/login", json={"username": "ghost", "password": "x"})).status_code == 401


async def test_bad_tokens(client):
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"})).status_code == 401
    forged = jwt.encode({"sub": "00000000-0000-4000-8000-000000000000", "exp": 9999999999}, "y" * 40, algorithm="HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    expired = jwt.encode({"sub": "00000000-0000-4000-8000-000000000000", "exp": 1}, "x" * 40, algorithm="HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})).status_code == 401


async def test_admin_is_created_and_kept(client, hall, pay):
    headers = await login(client, *ADMIN)
    assert (await client.get("/api/auth/me", headers=headers)).json()["role"] == "admin"
    # a second start must not create a duplicate nor change the password
    app2 = create_app(settings(admin_password="another-password"))
    async with app2.router.lifespan_context(app2):
        pass
    await login(client, *ADMIN)
