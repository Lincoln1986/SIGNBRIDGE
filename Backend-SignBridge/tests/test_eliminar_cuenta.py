"""HU-21 · Eliminar la cuenta propia (DELETE /auth/me)."""
import uuid

from app.core.security import COOKIE_SESION, create_access_token, hash_password
from app.models.user import User

CLAVE = "Password1!"


def _auth(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.id_user})}"}


def _eliminar(client, user, clave=CLAVE):
    return client.request("DELETE", "/auth/me", json={"password": clave}, headers=_auth(user))


def _admin(db, seed_data, correo):
    admin = User(
        id_user=str(uuid.uuid4()), id_role=seed_data["role_admin"].id_role,
        first_name="Admin", last_name="Prueba", phone="3001234567", email=correo,
        password_hash=hash_password(CLAVE), is_active=True,
    )
    db.add(admin)
    db.commit()
    return admin


def test_con_la_contrasena_correcta_se_elimina(client, db, seed_data):
    ana = seed_data["user"]

    res = _eliminar(client, ana)

    assert res.status_code == 200
    assert res.json() == {"message": "Tu cuenta ha sido eliminada."}
    db.refresh(ana)
    assert ana.deleted_at is not None
    assert ana.is_active is False


def test_despues_no_puede_volver_a_entrar(client, seed_data):
    ana = seed_data["user"]
    _eliminar(client, ana)

    login = client.post("/auth/login", json={"email": ana.email, "password": CLAVE})

    assert login.status_code == 401
    assert client.get("/auth/me", headers=_auth(ana)).status_code == 401


def test_borra_la_cookie_de_sesion(client, seed_data):
    res = _eliminar(client, seed_data["user"])

    assert f'{COOKIE_SESION}=""' in res.headers["set-cookie"]


def test_con_contrasena_equivocada_no_se_elimina(client, db, seed_data):
    ana = seed_data["user"]

    res = _eliminar(client, ana, "Equivocada1!")

    assert res.status_code == 401
    db.refresh(ana)
    assert ana.deleted_at is None and ana.is_active is True


def test_sin_contrasena_da_422(client, seed_data):
    res = client.request("DELETE", "/auth/me", json={"password": ""}, headers=_auth(seed_data["user"]))

    assert res.status_code == 422


def test_sin_sesion_da_401(client, seed_data):
    assert client.request("DELETE", "/auth/me", json={"password": CLAVE}).status_code == 401


def test_adivinar_la_contrasena_por_aqui_tambien_se_bloquea(client, db, seed_data):
    """OWASP A07: con una sesión robada no se puede probar contraseñas aquí."""
    ana = seed_data["user"]
    for _ in range(5):
        assert _eliminar(client, ana, "Equivocada1!").status_code == 401

    res = _eliminar(client, ana)

    assert res.status_code == 429
    db.refresh(ana)
    assert ana.deleted_at is None


def test_el_unico_administrador_no_se_puede_eliminar(client, db, seed_data):
    unico = _admin(db, seed_data, "admin1@example.com")

    res = _eliminar(client, unico)

    assert res.status_code == 409
    assert "único administrador" in res.json()["detail"]
    db.refresh(unico)
    assert unico.deleted_at is None


def test_un_administrador_si_se_elimina_si_hay_otro(client, db, seed_data):
    primero = _admin(db, seed_data, "admin1@example.com")
    _admin(db, seed_data, "admin2@example.com")

    assert _eliminar(client, primero).status_code == 200


def test_eliminar_la_cuenta_no_toca_a_otros_usuarios(client, db, seed_data):
    otro = _admin(db, seed_data, "admin1@example.com")

    _eliminar(client, seed_data["user"])

    db.refresh(otro)
    assert otro.deleted_at is None and otro.is_active is True
