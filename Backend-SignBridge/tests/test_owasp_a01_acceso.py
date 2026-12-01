"""OWASP A01 — Control de acceso roto.

Preparación para el ataque del 2 de diciembre. Dos usuarios normales: Ana (la
víctima) y Luis (el atacante). Luis tiene sesión válida y conoce los id de los
datos de Ana (por ejemplo, porque los adivinó o los vio en una URL). Ninguna
ruta le puede dejar leer, cambiar ni borrar nada de Ana.

Lo que se busca es IDOR (Insecure Direct Object Reference): cambiar un id en la
URL o en el cuerpo y llegar a datos ajenos. La respuesta esperada es 404, no
403: así el atacante ni siquiera confirma que el id existe.
"""
import base64
import json
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.security import create_access_token, create_reset_token, hash_password
from app.models.message import Message
from app.models.user import (
    FavoriteWords, Feedback, LexicalUnit, Notification, Support,
    TranslationSession, User,
)


def _usuario(db, rol, nombre, correo):
    user = User(
        id_user=str(uuid.uuid4()), id_role=rol.id_role, first_name=nombre,
        last_name="Prueba", phone="3001234567", email=correo,
        password_hash=hash_password("Password1!"), is_active=True,
    )
    db.add(user)
    db.commit()
    return user


def _auth(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.id_user})}"}


@pytest.fixture()
def escenario(db, seed_data):
    """Ana con un dato de cada tipo; Luis sin nada; Marta, con quien Ana chatea."""
    cliente = seed_data["role_cliente"]
    ana = seed_data["user"]
    luis = _usuario(db, cliente, "Luis", "luis@example.com")
    marta = _usuario(db, cliente, "Marta", "marta@example.com")

    palabra = LexicalUnit(id_lexicalunit=str(uuid.uuid4()), text="hola", language="es_CO")
    db.add(palabra)
    db.flush()
    datos = {
        "ticket": Support(id_support=str(uuid.uuid4()), id_user=ana.id_user,
                          subject="Mi problema", message="Detalle privado", status="pending"),
        "favorito": FavoriteWords(id_favorite=str(uuid.uuid4()), id_user=ana.id_user,
                                  id_lexicalunit=palabra.id_lexicalunit, times_used=3),
        "aviso": Notification(id_notification=str(uuid.uuid4()), id_user=ana.id_user,
                              type="ticket_resolved", title="Tu ticket quedó resuelto"),
        "sesion": TranslationSession(id_session=str(uuid.uuid4()), id_user=ana.id_user,
                                     status="done", translation_type="texto",
                                     date_time=datetime.now(timezone.utc).replace(tzinfo=None)),
        "mensaje": Message(id_message=str(uuid.uuid4()), id_sender=marta.id_user,
                           id_receiver=ana.id_user, content="Secreto para Ana"),
    }
    db.add_all(datos.values())
    db.flush()
    datos["valoracion"] = Feedback(id_feedback=str(uuid.uuid4()), id_user=ana.id_user,
                                   id_session=datos["sesion"].id_session, rating=5)
    db.add(datos["valoracion"])
    db.commit()
    return {"ana": ana, "luis": luis, "marta": marta, "palabra": palabra, **datos}


# ── Luis no puede cambiar ni borrar nada de Ana (IDOR) ───────────────────────

ATAQUES = [
    ("PUT", "/support/{ticket}", {"subject": "Hackeado", "message": "Cambiado por Luis"}),
    ("DELETE", "/support/{ticket}", None),
    ("PUT", "/favorites/{favorito}", {"times_used": 0}),
    ("DELETE", "/favorites/{favorito}", None),
    ("PATCH", "/notifications/{aviso}/read", None),
    ("DELETE", "/notifications/{aviso}", None),
    ("DELETE", "/stats/mias/historial/{sesion}", None),
]


def _ids(e):
    return {
        "ticket": e["ticket"].id_support,
        "favorito": e["favorito"].id_favorite,
        "aviso": e["aviso"].id_notification,
        "sesion": e["sesion"].id_session,
    }


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), ATAQUES,
                         ids=[f"{m} {r}" for m, r, _ in ATAQUES])
def test_luis_no_cambia_ni_borra_datos_de_ana(client, db, escenario, metodo, ruta, cuerpo):
    url = ruta.format(**_ids(escenario))

    res = client.request(metodo, url, json=cuerpo, headers=_auth(escenario["luis"]))

    assert res.status_code == 404


def test_los_datos_de_ana_siguen_intactos_despues_del_ataque(client, db, escenario):
    for metodo, ruta, cuerpo in ATAQUES:
        client.request(metodo, ruta.format(**_ids(escenario)), json=cuerpo,
                       headers=_auth(escenario["luis"]))

    for nombre in ("ticket", "favorito", "aviso", "sesion"):
        db.refresh(escenario[nombre])
        assert escenario[nombre].deleted_at is None, nombre
    assert escenario["ticket"].subject == "Mi problema"
    assert escenario["favorito"].times_used == 3
    assert escenario["aviso"].read_at is None


def test_la_misma_ruta_si_funciona_para_la_duena(client, escenario):
    """Control: el 404 de Luis es por el dueño, no porque la ruta esté rota."""
    url = f"/support/{escenario['ticket'].id_support}"

    res = client.put(url, json={"subject": "Corregido", "message": "Lo escribí mal"},
                     headers=_auth(escenario["ana"]))

    assert res.status_code == 200


def test_luis_no_puede_valorar_la_sesion_de_ana(client, escenario):
    res = client.post("/feedback", json={"id_session": escenario["sesion"].id_session, "rating": 1},
                      headers=_auth(escenario["luis"]))

    assert res.status_code == 404


def test_luis_no_escribe_en_el_historial_de_ana(client, db, escenario):
    res = client.post("/api/traduccion/frame/palabra",
                      json={"session_id": escenario["sesion"].id_session, "texto": "hackeado"},
                      headers=_auth(escenario["luis"]))

    assert res.json()["guardado"] is False


# ── Las listas de Luis no traen nada de Ana ──────────────────────────────────

@pytest.mark.parametrize("ruta", [
    "/support/my", "/favorites/my", "/notifications", "/feedback/my", "/stats/mias/historial",
])
def test_las_listas_de_luis_no_traen_datos_de_ana(client, escenario, ruta):
    res = client.get(ruta, headers=_auth(escenario["luis"]))

    assert res.status_code == 200
    texto = res.text
    for valor in _ids(escenario).values():
        assert valor not in texto
    assert escenario["valoracion"].id_feedback not in texto


def test_luis_no_lee_la_conversacion_de_ana_con_marta(client, escenario):
    res = client.get(f"/messages/conversation/{escenario['marta'].id_user}",
                     headers=_auth(escenario["luis"]))

    assert res.status_code == 200
    assert "Secreto para Ana" not in res.text


def test_luis_no_marca_como_leidos_los_mensajes_de_ana(client, db, escenario):
    client.patch(f"/messages/conversation/{escenario['marta'].id_user}/read",
                 headers=_auth(escenario["luis"]))

    db.refresh(escenario["mensaje"])
    assert escenario["mensaje"].read_at is None


# ── Nadie se sube de rol ─────────────────────────────────────────────────────

def test_registrarse_con_un_rol_en_el_cuerpo_no_da_ese_rol(client, db, seed_data):
    """Asignación masiva: los campos que no están en el esquema se ignoran."""
    admin = seed_data["role_admin"]
    client.post("/auth/register", json={
        "first_name": "Eva", "last_name": "Mala", "phone": "3001234567",
        "city": "Bogotá", "address": "Calle 1", "email": "eva@example.com",
        "password": "Password1!", "id_role": admin.id_role, "role": "Administrador",
        "is_active": True,
    })

    eva = db.query(User).filter(User.email == "eva@example.com").one()
    assert eva.id_role != admin.id_role
    assert eva.role.role_name == "Cliente"


def test_un_cliente_no_entra_a_rutas_de_admin_ni_de_soporte(client, escenario):
    luis = _auth(escenario["luis"])

    assert client.get("/admin/users", headers=luis).status_code == 403
    assert client.patch(f"/support/{escenario['ticket'].id_support}/status",
                        json={"status": "resolved", "solution": "x"}, headers=luis).status_code == 403


# ── Tokens falsificados ──────────────────────────────────────────────────────

def _b64(datos: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b"=").decode()


def test_un_token_firmado_con_otra_clave_no_sirve(client, escenario):
    falso = jwt.encode({"sub": escenario["ana"].id_user,
                        "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                       "clave-que-adivino-el-atacante", algorithm="HS256")

    assert client.get("/auth/me", headers={"Authorization": f"Bearer {falso}"}).status_code == 401


def test_un_token_sin_firma_alg_none_no_sirve(client, escenario):
    sin_firma = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64({'sub': escenario['ana'].id_user})}."

    assert client.get("/auth/me", headers={"Authorization": f"Bearer {sin_firma}"}).status_code == 401


def test_cambiar_el_usuario_dentro_de_un_token_valido_no_sirve(client, escenario):
    """Luis toma su propio token y le cambia el sub por el de Ana sin volver a firmar."""
    cabecera, _, firma = create_access_token({"sub": escenario["luis"].id_user}).split(".")
    cuerpo = _b64({"sub": escenario["ana"].id_user,
                   "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())})

    res = client.get("/auth/me", headers={"Authorization": f"Bearer {cabecera}.{cuerpo}.{firma}"})

    assert res.status_code == 401


def test_el_token_de_recuperar_contrasena_no_sirve_para_entrar(client, escenario):
    reset = create_reset_token(escenario["ana"].email)

    assert client.get("/auth/me", headers={"Authorization": f"Bearer {reset}"}).status_code == 401
