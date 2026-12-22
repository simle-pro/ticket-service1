import pytest

from app.createsuperuser import InputError, create_superuser
from tests.conftest import login, signup


async def test_creates_a_new_admin(app, client):
    sm = app.state.svc.sm
    r = await create_superuser(sm, "Chief", "chief-password-1")
    assert (r.created, r.password_changed) == (True, True)
    me = await client.get("/api/auth/me", headers=await login(client, "chief", "chief-password-1"))
    assert me.json()["role"] == "admin" and me.json()["username"] == "Chief"


async def test_promotes_existing_user_and_keeps_password(app, client):
    await signup(client, "alice", "alice-password-1")
    admin_headers = await login(client, "boss", "boss-password-1")
    users = (await client.get("/api/admin/users", headers=admin_headers)).json()["users"]
    alice_id = next(u["id"] for u in users if u["username"] == "alice")
    await client.patch(f"/api/admin/users/{alice_id}", json={"blocked": True}, headers=admin_headers)

    r = await create_superuser(app.state.svc.sm, "ALICE", None)
    assert (r.created, r.promoted, r.password_changed) == (False, True, False)
    me = await client.get("/api/auth/me", headers=await login(client, "alice", "alice-password-1"))
    assert me.json()["role"] == "admin" and me.json()["blocked"] is False

    r = await create_superuser(app.state.svc.sm, "alice", "new-password-2")
    assert (r.promoted, r.password_changed) == (False, True)
    await login(client, "alice", "new-password-2")


async def test_rejects_bad_input(app):
    sm = app.state.svc.sm
    with pytest.raises(InputError):
        await create_superuser(sm, "ab", "long-enough-1")
    with pytest.raises(InputError):
        await create_superuser(sm, "newbie", "short")
    with pytest.raises(InputError):
        await create_superuser(sm, "newbie", None)
