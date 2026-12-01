from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from sqlalchemy import func
import uuid

from app.core.config import get_settings
from app.core.database import get_db
from app.core.limite_intentos import LimiteIntentos
from app.core.security import (
    hash_password, verify_password,
    create_access_token, create_reset_token,
    decode_token, get_current_user,
    poner_cookie_sesion, borrar_cookie_sesion,
)
from app.models.user import User, Role
from app.schemas.auth import (
    UserRegister, UserLogin, TokenResponse,
    ForgotPasswordRequest, ResetPasswordRequest, UserProfile,
    DeleteAccountRequest,
)
from app.services.mail import send_reset_email, send_welcome_email

router = APIRouter(prefix="/auth", tags=["Autenticación"])

_settings = get_settings()
_ventana = _settings.LOGIN_BLOQUEO_MINUTOS * 60
limite_por_correo = LimiteIntentos(_settings.LOGIN_MAX_INTENTOS_CORREO, _ventana)
limite_por_ip = LimiteIntentos(_settings.LOGIN_MAX_INTENTOS_IP, _ventana)


def _ip_cliente(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


def _rechazar_si_bloqueado(clave_correo: str, clave_ip: str) -> None:
    """429 Too Many Requests si el correo o la IP pasaron el límite.

    Se revisa ANTES de comprobar la contraseña: mientras dure el bloqueo,
    ni siquiera la contraseña correcta entra. Si no, el bloqueo no frenaría
    la fuerza bruta (el atacante sabría cuál acertó por la respuesta).
    """
    espera = max(
        limite_por_correo.segundos_bloqueado(clave_correo),
        limite_por_ip.segundos_bloqueado(clave_ip),
    )
    if espera:
        minutos = max(1, -(-espera // 60))  # redondeo hacia arriba
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Demasiados intentos fallidos. Intenta de nuevo en {minutos} minuto(s).",
            headers={"Retry-After": str(espera)},
        )


# ── Registro ──────────────────────────────────────────────────────────────────

@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(payload: UserRegister, db: Session = Depends(get_db)):
    # El correo no distingue mayúsculas: "Ana@x.com" y "ana@x.com" son la misma persona.
    # 409 Conflict: el dato es válido, pero choca con lo que ya está guardado.
    if db.query(User).filter(func.lower(User.email) == payload.email.lower()).first():
        raise HTTPException(status_code=409, detail="El correo ya está registrado")

    # Asignar rol 'usuario' / 'Cliente' por defecto
    default_role = (
        db.query(Role)
        .filter(Role.role_name.in_(["usuario", "Cliente", "cliente"]))
        .first()
    )
    if not default_role:
        raise HTTPException(status_code=500, detail="Rol por defecto no encontrado en BD")

    new_user = User(
        id_user       = str(uuid.uuid4()),
        id_role       = default_role.id_role,
        id_region     = payload.id_region,
        first_name    = payload.first_name,
        middle_name   = payload.middle_name,
        last_name     = payload.last_name,
        second_last_name = payload.second_last_name,
        phone         = payload.phone,
        address       = payload.address,
        city          = payload.city,
        email         = payload.email,
        password_hash = hash_password(payload.password),
    )
    db.add(new_user)

    # Log de acceso
    from app.models.session import AccessLog
    db.add(AccessLog(
        id_log      = str(uuid.uuid4()),
        id_user     = new_user.id_user,
        access_type = "login",
    ))

    db.commit()

    # Correo de bienvenida (no bloquea si falla)
    try:
        await send_welcome_email(new_user.email, new_user.first_name)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("No se pudo enviar correo de bienvenida: %s", exc)

    return {"message": "Usuario registrado exitosamente", "user_id": new_user.id_user}


# ── Login ─────────────────────────────────────────────────────────────────────

@router.post("/login", response_model=TokenResponse)
async def login(payload: UserLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    clave_correo = payload.email.lower()
    clave_ip = _ip_cliente(request)
    _rechazar_si_bloqueado(clave_correo, clave_ip)

    user = db.query(User).filter(
        func.lower(User.email) == payload.email.lower(),
        User.deleted_at.is_(None),
    ).first()

    from app.models.session import AccessLog

    if not user or not verify_password(payload.password, user.password_hash):
        # Log intento fallido
        if user:
            db.add(AccessLog(
                id_log      = str(uuid.uuid4()),
                id_user     = user.id_user,
                access_type = "failed_attempt",
            ))
            db.commit()
        # Se cuenta aunque el correo no exista: así el 429 no delata cuáles
        # correos están registrados.
        limite_por_correo.registrar_fallo(clave_correo)
        limite_por_ip.registrar_fallo(clave_ip)
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    # Cuenta desactivada por un administrador
    if not user.is_active:
        db.add(AccessLog(
            id_log      = str(uuid.uuid4()),
            id_user     = user.id_user,
            access_type = "blocked_attempt",
        ))
        db.commit()
        raise HTTPException(
            status_code=403,
            detail="Tu cuenta ha sido desactivada. Contacta al administrador.",
        )

    # Contraseña correcta: el contador de ese correo vuelve a cero.
    limite_por_correo.limpiar(clave_correo)

    # Log de acceso exitoso
    db.add(AccessLog(
        id_log      = str(uuid.uuid4()),
        id_user     = user.id_user,
        access_type = "login",
    ))
    db.commit()

    token = create_access_token({"sub": user.id_user})
    full_name = f"{user.first_name} {user.last_name}"

    # La aplicación web usa la cookie HttpOnly y no guarda el token en el
    # navegador. El token también va en el cuerpo para Postman y otros clientes.
    poner_cookie_sesion(response, token)

    return TokenResponse(
        access_token = token,
        user_id      = user.id_user,
        role         = user.role.role_name,
        full_name    = full_name,
    )


# ── Eliminar la cuenta propia (HU-21) ─────────────────────────────────────────

ROLES_ADMIN = ("administrador", "admin")


@router.delete("/me", status_code=200)
async def delete_my_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Elimina la cuenta del usuario autenticado.

    - Pide la contraseña actual como confirmación.
    - Los intentos con contraseña equivocada cuentan en el mismo límite del
      login (OWASP A07): con una sesión robada tampoco se puede adivinar la
      contraseña por aquí.
    - Borrado suave, como el resto del sistema: se marca `deleted_at` y
      `is_active = False`. El login la rechaza de inmediato y sus datos dejan
      de verse, pero las estadísticas globales no cambian.
    - El último administrador activo no se puede eliminar: el sistema se
      quedaría sin nadie que lo administre.
    - Borra la cookie de sesión.
    """
    clave_correo = current_user.email.lower()
    clave_ip = _ip_cliente(request)
    _rechazar_si_bloqueado(clave_correo, clave_ip)

    if not verify_password(payload.password, current_user.password_hash):
        limite_por_correo.registrar_fallo(clave_correo)
        limite_por_ip.registrar_fallo(clave_ip)
        raise HTTPException(status_code=401, detail="Contraseña incorrecta")

    if current_user.role.role_name.lower() in ROLES_ADMIN:
        otros_admins = (
            db.query(User)
            .join(Role, User.id_role == Role.id_role)
            .filter(
                func.lower(Role.role_name).in_(ROLES_ADMIN),
                User.id_user != current_user.id_user,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
            .count()
        )
        if otros_admins == 0:
            raise HTTPException(
                status_code=409,
                detail="Eres el único administrador: asigna otro antes de eliminar tu cuenta.",
            )

    from datetime import datetime, timezone

    current_user.deleted_at = datetime.now(timezone.utc)
    current_user.is_active = False
    db.commit()

    borrar_cookie_sesion(response)
    return {"message": "Tu cuenta ha sido eliminada."}


# ── Cerrar sesión ─────────────────────────────────────────────────────────────

@router.post("/logout", status_code=200)
async def logout(response: Response):
    """Borra la cookie de sesión. No pide estar autenticado: cerrar una sesión
    que ya venció tiene que funcionar igual."""
    borrar_cookie_sesion(response)
    return {"message": "Sesión cerrada"}


# ── Perfil del usuario autenticado ────────────────────────────────────────────

@router.get("/me", response_model=UserProfile)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserProfile(
        id_user   = current_user.id_user,
        full_name = f"{current_user.first_name} {current_user.last_name}",
        email     = current_user.email,
        role      = current_user.role.role_name,
        region    = current_user.region.region_name if current_user.region else None,
        phone     = current_user.phone,
        city      = current_user.city,
    )


# ── Recuperación de contraseña ────────────────────────────────────────────────

@router.post("/forgot-password", status_code=200)
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(
        User.email == payload.email,
        User.deleted_at.is_(None),
    ).first()

    if user:
        token = create_reset_token(user.email)
        # El correo no debe romper la petición si el SMTP no responde
        try:
            await send_reset_email(user.email, token)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("No se pudo enviar correo de restablecimiento: %s", exc)

    return {"message": "Si el correo existe, recibirás un enlace para restablecer tu contraseña"}

@router.post("/reset-password", status_code=200)
async def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    payload_data = decode_token(payload.token)

    if payload_data.get("type") != "reset":
        raise HTTPException(status_code=400, detail="Token inválido")

    email = payload_data.get("sub")
    user  = db.query(User).filter(User.email == email, User.deleted_at.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {
        "message": "¡Contraseña actualizada exitosamente! Ya puedes iniciar sesión con tu nueva contraseña.",
        "redirect": "/login",
    }
