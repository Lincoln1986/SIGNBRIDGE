# app/schemas/auth.py
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional
from datetime import datetime
from urllib.parse import urlparse
import re


# ── Validador de contraseña segura (reutilizable) ─────────────────────────────

def _validate_strong_password(v: str) -> list[str]:
    """
    Devuelve lista de errores. Lista vacía = contraseña válida.
    Reglas: mín. 8 chars, mayúscula, minúscula, número, carácter especial.
    """
    errors = []
    if len(v) < 8:
        errors.append('Debe tener al menos 8 caracteres')
    if not re.search(r'[A-ZÁÉÍÓÚÜÑ]', v):
        errors.append('Debe incluir al menos una letra mayúscula')
    if not re.search(r'[a-záéíóúüñ]', v):
        errors.append('Debe incluir al menos una letra minúscula')
    if not re.search(r'\d', v):
        errors.append('Debe incluir al menos un número')
    if not re.search(r'[!@#$%^&*()\-_=+\[\]{};:\'",.<>/?\\|`~]', v):
        errors.append('Debe incluir al menos un carácter especial (!@#$%...)')
    return errors


# ── Validador de URL de video (reutilizable) ──────────────────────────────────

def _validate_video_url(v: str) -> str:
    """Solo acepta http/https con host.

    Rechaza vacío, rutas relativas y otros esquemas como `javascript:`.
    """
    v = v.strip()
    parsed = urlparse(v)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError('El video_url debe ser una URL http o https válida')
    return v


# ── Registro ──────────────────────────────────────────────────────────────────

class UserRegister(BaseModel):
    first_name:       str
    middle_name:      Optional[str] = None
    last_name:        str
    second_last_name: Optional[str] = None
    phone:            str
    city:             str
    address:          str
    id_region:        Optional[str] = None
    email:            EmailStr
    password:         str

    @field_validator('first_name', 'last_name')
    @classmethod
    def capitalize_and_strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError('Este campo es obligatorio')
        return re.sub(r'(^|\s)\S', lambda m: m.group().upper(), v)

    @field_validator('phone')
    @classmethod
    def validate_phone(cls, v: str) -> str:
        digits = re.sub(r'\D', '', v)
        if len(digits) != 10:
            raise ValueError('El teléfono debe tener exactamente 10 dígitos')
        if not digits.startswith('3'):
            raise ValueError('El teléfono colombiano debe empezar con 3')
        return digits

    @field_validator('address')
    @classmethod
    def validate_address(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError('La dirección es obligatoria')
        return v

    @field_validator('password')
    @classmethod
    def validate_password(cls, v: str) -> str:
        errors = _validate_strong_password(v)
        if errors:
            raise ValueError('; '.join(errors))
        return v


# ── Login ─────────────────────────────────────────────────────────────────────

class UserLogin(BaseModel):
    email:    EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type:   str = "bearer"
    role:         str
    user_id:      str
    full_name:    str


# ── Perfil ────────────────────────────────────────────────────────────────────

class UserProfile(BaseModel):
    id_user:   str
    full_name: str
    email:     str
    role:      str
    region:    Optional[str] = None
    phone:     Optional[str] = None
    city:      Optional[str] = None


# ── Password recovery ─────────────────────────────────────────────────────────

class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class DeleteAccountRequest(BaseModel):
    """Eliminar la cuenta propia pide la contraseña: con la sesión abierta en
    un equipo compartido, otra persona no puede borrarla de un clic."""
    password: str = Field(..., min_length=1, max_length=128)


class ResetPasswordRequest(BaseModel):
    token:        str
    new_password: str

    @field_validator('new_password')
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        errors = _validate_strong_password(v)
        if errors:
            raise ValueError('; '.join(errors))
        return v


# ── Dashboard ─────────────────────────────────────────────────────────────────

class AdminDashboardRow(BaseModel):
    full_name:          str
    email:              str
    role_name:          str
    region:             Optional[str] = None
    total_translations: int = 0
    support_tickets:    int = 0
    feedback_count:     int = 0


class UserDashboardRow(BaseModel):
    full_name:         str
    email:             str
    translations_made: int   = 0
    favorite_words:    int   = 0
    average_rating:    float = 0.0
    support_requests:  int   = 0


class SystemStats(BaseModel):
    total_users:            int
    total_translations:     int
    total_support_requests: int
    total_feedback:         int
    average_rating:         Optional[float] = None


# ── Vocabulario ───────────────────────────────────────────────────────────────

class LexicalUnitOut(BaseModel):
    id_lexicalunit: str
    text:           str
    language:       str
    video_url:      Optional[str] = None
    created_at:     Optional[datetime] = None
    updated_at:     Optional[datetime] = None

    model_config = {"from_attributes": True}


class LexicalUnitCreate(BaseModel):
    text:      str
    language:  str = "es_Co"
    video_url: Optional[str] = None

    @field_validator('text')
    @classmethod
    def validate_text_length(cls, v: str) -> str:
        """La columna es VARCHAR(100): se rechaza antes de llegar a la base de datos."""
        if len(v) > 100:
            raise ValueError('El texto no puede superar los 100 caracteres')
        return v

    @field_validator('video_url')
    @classmethod
    def validate_video_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return _validate_video_url(v)


class LexicalUnitVideoUpdate(BaseModel):
    video_url: str

    @field_validator('video_url')
    @classmethod
    def validate_video_url(cls, v: str) -> str:
        return _validate_video_url(v)

# ── Gestión de usuarios (admin) ───────────────────────────────────────────────

class UserAdminRow(BaseModel):
    id_user:    str
    full_name:  str
    email:      str
    role_name:  str
    region:     Optional[str] = None
    is_active:  bool = True
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class UserRoleUpdate(BaseModel):
    role_name: str


class UserRoleUpdateById(BaseModel):
    """Cambia rol usando id_role directamente."""
    id_role: str


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserAdminCreate(UserRegister):
    """Alta de usuario desde el panel de administración.

    Hereda toda la validación de UserRegister (teléfono colombiano, fuerza de
    la contraseña, capitalización) y suma el rol: el registro público siempre
    crea Clientes, mientras que el admin necesita poder crear Soporte también.
    """
    id_role: Optional[str] = None    # si va vacío, se asigna el rol Cliente

