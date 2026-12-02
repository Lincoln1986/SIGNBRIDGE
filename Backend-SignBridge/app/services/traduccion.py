# app/services/traduccion.py
"""
Servicio de traducción para SignBridge.

Responsabilidades:
  - Decodificar y preprocesar frames (H03).
  - Procesar texto a secuencia de señas LSC (H08 y H16).
  - Consultar la tabla LexicalUnit en PostgreSQL.
  - Registrar logs de errores del sistema.

Nota sobre detección de señas (H03):
  La detección real con MediaPipe requiere el paquete 'mediapipe' instalado y
  un modelo entrenado (.task).  Esta implementación incluye la infraestructura
  completa con un fallback basado en landmarks de manos (MediaPipe Hands)
  para entornos donde el modelo entrenado no esté disponible.
"""
from __future__ import annotations

import base64
import io
import logging
import re
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import List, Optional, Tuple

import numpy as np
from fastapi import HTTPException, status
from PIL import Image
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.services.abecedario import describir_pose, medir_pose
# El modelo entrenado; si no se puede usar, recurre solo a las reglas geométricas.
from app.services.abecedario_modelo import clasificar_letra
from app.models.user import (
    LexicalUnit,
    SignInput,
    SystemErrorLog,
    TranslationDetail,
    TranslationSession,
)

logger = logging.getLogger(__name__)

# ── MediaPipe Hand Landmarker (API de Tasks, MediaPipe 1.x) ──────────────────
# MediaPipe 1.x ya no trae la API vieja (mp.solutions.hands) ni depende de
# protobuf, que tenía un aviso de seguridad sin arreglo compatible con la
# 0.10 (PYSEC-2026-1805, OWASP A06). La API nueva necesita el modelo de manos
# en un archivo .task, que va en app/ml/ (lo publica Google en
# storage.googleapis.com/mediapipe-models/hand_landmarker/).
RUTA_MODELO_MANOS = Path(__file__).resolve().parents[1] / "ml" / "hand_landmarker.task"

try:
    import mediapipe as mp  # type: ignore
    from mediapipe.tasks.python import BaseOptions, vision  # type: ignore

    MEDIAPIPE_AVAILABLE = RUTA_MODELO_MANOS.exists()
    if MEDIAPIPE_AVAILABLE:
        logger.info("MediaPipe disponible — detección de señas habilitada.")
    else:
        logger.warning("Falta el modelo de manos %s: no se pueden procesar frames.", RUTA_MODELO_MANOS)
except (ImportError, OSError):  # OSError: falta una librería del sistema (libGL)
    MEDIAPIPE_AVAILABLE = False
    logger.warning("MediaPipe no se pudo importar: no se pueden procesar frames.")

# El detector se crea una sola vez (cargar el modelo tarda) y se usa con un
# candado: FastAPI atiende peticiones en varios hilos y el detector no está
# hecho para usarse desde dos a la vez.
_detector = None
_candado_detector = Lock()


def _crear_detector():
    opciones = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(RUTA_MODELO_MANOS)),
        running_mode=vision.RunningMode.IMAGE,
        num_hands=1,
        min_hand_detection_confidence=0.5,
    )
    return vision.HandLandmarker.create_from_options(opciones)


def _puntos_de_la_mano(frame_array: np.ndarray):
    """Los 21 puntos (x, y, z) de la primera mano del frame, o None si no hay mano."""
    global _detector
    imagen = mp.Image(
        image_format=mp.ImageFormat.SRGB,
        data=np.ascontiguousarray(frame_array, dtype=np.uint8),
    )
    with _candado_detector:
        if _detector is None:
            _detector = _crear_detector()
        resultado = _detector.detect(imagen)
    return resultado.hand_landmarks[0] if resultado.hand_landmarks else None


# ─────────────────────────────────────────────────────────────────────────────
# Utilidades internas
# ─────────────────────────────────────────────────────────────────────────────

def _log_system_error(db: Session, error_type: str, module: str, message: str) -> None:
    """Persiste un registro en SystemErrorLog sin relanzar excepciones."""
    try:
        entry = SystemErrorLog(
            id_error=str(uuid.uuid4()),
            error_type=error_type,
            module=module,
            message=message,
            date=datetime.utcnow(),
        )
        db.add(entry)
        db.commit()
    except Exception as exc:  # pragma: no cover
        logger.error("No se pudo guardar SystemErrorLog: %s", exc)


def _normalize_word(word: str) -> str:
    """Convierte a minúsculas y elimina tildes para comparación flexible."""
    nfkd = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _tokenize(text: str) -> List[str]:
    """Divide el texto en tokens (palabras), eliminando puntuación."""
    tokens = re.findall(r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ']+", text)
    return [t for t in tokens if t]


# ─────────────────────────────────────────────────────────────────────────────
# Gestión de sesión de traducción
# ─────────────────────────────────────────────────────────────────────────────

def resolve_session(
    session_id: str | None,
    user_id: str,
    translation_type: str,
    db: Session,
) -> str:
    """
    Devuelve un id_session válido para la traducción actual.

    Lógica:
    - session_id llega y es una sesión activa del usuario  → reutiliza.
    - session_id no llega, no existe, o es de otro usuario → crea una nueva
      y persiste en TranslationSession sin interrumpir la traducción.

    Args:
        session_id:       ID recibido del frontend (puede ser None).
        user_id:          ID del usuario autenticado.
        translation_type: "texto" | "voz" — se guarda en translation_type.
        db:               Sesión SQLAlchemy.

    Returns:
        id_session listo para incluir en la respuesta.
    """
    if session_id:
        existing = (
            db.query(TranslationSession)
            .filter(
                TranslationSession.id_session == session_id,
                TranslationSession.id_user    == user_id,
                TranslationSession.deleted_at.is_(None),
            )
            .first()
        )
        if existing:
            logger.debug("Sesión reutilizada: %s", session_id)
            return existing.id_session
        logger.warning(
            "session_id '%s' no encontrado o no pertenece al usuario '%s' — se crea sesión nueva",
            session_id,
            user_id,
        )

    new_session = TranslationSession(
        id_session       = str(uuid.uuid4()),
        id_user          = user_id,
        date_time        = datetime.utcnow(),
        translation_type = translation_type,
        status           = "active",
    )
    db.add(new_session)
    db.commit()
    logger.debug("Sesión nueva creada: %s (tipo=%s)", new_session.id_session, translation_type)
    return new_session.id_session


# ─────────────────────────────────────────────────────────────────────────────
# H03 — Detección de señas desde frame
# ─────────────────────────────────────────────────────────────────────────────

def decode_base64_frame(frame_base64: str) -> np.ndarray:
    """
    Decodifica un frame en Base64 y lo convierte a array NumPy (RGB).

    Raises:
        HTTPException 400: Si los datos no son una imagen válida.
    """
    try:
        image_bytes = base64.b64decode(frame_base64, validate=True)
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return np.array(image)
    except (base64.binascii.Error, Exception) as exc:
        logger.error("Error decodificando frame: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El frame recibido no es una imagen válida en Base64.",
        )


def detect_sign_from_frame(
    frame_array: np.ndarray,
    db: Session,
) -> Tuple[Optional[str], Optional[float]]:
    """
    Intenta detectar una seña en el frame usando MediaPipe Hand Landmarker.

    Retorna:
        (detected_sign, confidence) — ambos None si no se detecta nada.

    Estrategia:
      1. Si MediaPipe está disponible, extrae landmarks de manos.
      2. Con los landmarks se consulta la BD buscando coincidencia
         con el clasificador ligero (placeholder extensible con modelo .task).
      3. Si MediaPipe no está disponible, retorna (None, None) con advertencia.
    """
    if not MEDIAPIPE_AVAILABLE:
        logger.warning("MediaPipe no disponible; no se puede procesar el frame.")
        return None, None

    try:
        mano = _puntos_de_la_mano(frame_array)
        if mano is None:
            return None, None

        # ── Clasificación del abecedario dactilológico ───────────────────────
        # Un SVM entrenado con el dataset LSC70 clasifica los 21 puntos de la
        # mano (app/services/abecedario_modelo.py). Si el modelo no se puede
        # usar, se recurre a las reglas geométricas de app/services/abecedario.py.
        #
        # El reconocimiento de señas completas (con movimiento) necesita un
        # dataset etiquetado y está documentado como HU-28.
        letra, confianza = clasificar_letra(mano)

        if letra is None:
            # Se detectó una mano pero la pose no corresponde a ninguna letra
            # conocida. Es preferible no responder a devolver una letra
            # incorrecta: el usuario prefiere reintentar antes que leer algo
            # que no señó.
            logger.info(
                "Mano detectada pero sin letra reconocida (%s)",
                describir_pose(mano),
            )
            return None, None

        return letra, confianza

    except Exception as exc:
        logger.error("Error en detección MediaPipe: %s", exc)
        _log_system_error(
            db,
            error_type="MEDIAPIPE_ERROR",
            module="services.traduccion.detect_sign_from_frame",
            message=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al procesar el frame.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# H08 / H16 — Traducción de texto a LSC
# ─────────────────────────────────────────────────────────────────────────────

def translate_text_to_lsc(
    text: str,
    db: Session,
) -> Tuple[List[dict], List[str]]:
    """
    Traduce un texto libre a secuencia de señas LSC consultando LexicalUnit.

    Retorna:
        signs          -- lista de dicts con campos SignUnit (word, found, video_url, id_lexicalunit)
        untranslated   -- lista de palabras sin entrada en la BD

    Estrategia de simplificación lingüística básica para LSC:
      - LSC omite cópulas, artículos y preposiciones simples.
      - El orden SVO se mantiene para oraciones simples.
      - Las palabras sin traducción directa se intentan como letras deletreadas.
    """
    # Palabras funcionales que LSC suele omitir
    LSC_OMIT = {
        "el", "la", "los", "las", "un", "una", "unos", "unas",
        "de", "del", "al", "a", "en", "con", "por", "para",
        "que", "es", "son", "está", "están", "se",
    }

    tokens = _tokenize(text)
    if not tokens:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No se encontraron palabras válidas en el texto.",
        )

    signs: List[dict] = []
    untranslated: List[str] = []

    # El diccionario se consulta UNA vez, no dentro del bucle: antes se hacía
    # un SELECT completo por cada palabra del texto.
    lexical_units: List[LexicalUnit] = (
        db.query(LexicalUnit)
        .filter(LexicalUnit.deleted_at.is_(None))
        .all()
    )

    # Índice normalizado -> seña. Muchas entradas del diccionario son frases de
    # varias palabras ("buenas noches", "buenos días"), así que se guarda además
    # de cuántas palabras se compone cada clave.
    indice = {}
    max_palabras = 1
    for lu in lexical_units:
        if not lu.text:
            continue
        clave = _normalize_word(lu.text)
        if not clave:
            continue
        indice[clave] = lu
        max_palabras = max(max_palabras, len(clave.split()))

    i = 0
    total = len(tokens)
    while i < total:
        # Coincidencia por frase, de la más larga a la más corta.
        #
        # Antes se recorría palabra por palabra, así que una entrada como
        # "buenas noches" nunca se encontraba: se buscaba "buenas" y "noches"
        # por separado y ambas caían en "sin seña". Ahora se prueba primero el
        # grupo más largo posible y recién después se baja a una sola palabra.
        match = None
        longitud = 0
        for n in range(min(max_palabras, total - i), 0, -1):
            grupo = tokens[i:i + n]
            clave = " ".join(_normalize_word(t) for t in grupo).strip()
            if not clave:
                continue
            candidato = indice.get(clave)
            if candidato:
                match = candidato
                longitud = n
                break

        if match:
            signs.append(
                {
                    "word": " ".join(tokens[i:i + longitud]),
                    "found": True,
                    "video_url": match.video_url,
                    "id_lexicalunit": match.id_lexicalunit,
                }
            )
            i += longitud
            continue

        # Sin coincidencia: se procesa esta palabra sola
        token = tokens[i]
        normalized = _normalize_word(token)
        i += 1

        # Omitir palabras funcionales que LSC no representa. La omisión va
        # DESPUÉS de intentar la frase: si no, "buenas noches" perdería
        # palabras antes de poder buscarse completa.
        if normalized in LSC_OMIT:
            continue

        # Intentar deletrear letra a letra (fallback LSC)
        letter_signs = _try_fingerspell(token, lexical_units)
        if letter_signs:
            signs.extend(letter_signs)
        else:
            untranslated.append(token)
            signs.append(
                {
                    "word": token,
                    "found": False,
                    "video_url": None,
                    "id_lexicalunit": None,
                }
            )

    return signs, untranslated


def record_sign_input(db: Session, id_session: str, texto: str) -> bool:
    """Guarda en SignInput la palabra/frase que el usuario terminó de deletrear.

    La tabla existía en el modelo (igual que TranslationDetail antes) pero
    nunca se escribía. Esto es lo que hace que el historial muestre "vida"
    como una sola traducción en vez de una fila por cada letra (V, I, D, A):
    las letras se siguen guardando en TranslationDetail para las estadísticas
    de uso del abecedario, pero lo que se le muestra al usuario en su
    historial es la palabra completa de acá.

    Nunca lanza excepción: una falla acá no puede tumbarle la traducción al
    usuario, igual que record_translation_details.
    """
    texto = texto.strip()
    if not texto:
        return False
    try:
        sesion = (
            db.query(TranslationSession)
            .filter(TranslationSession.id_session == id_session)
            .first()
        )
        if sesion is None:
            return False

        db.add(
            SignInput(
                id_sign_input  = str(uuid.uuid4()),
                id_session     = id_session,
                generated_text = texto,
            )
        )
        db.commit()
        return True
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("No se pudo registrar la palabra deletreada '%s': %s", texto, exc)
        _log_system_error(db, "SignInput", "services.traduccion.record_sign_input", str(exc))
        return False


def record_frame_detail(db: Session, id_session: str, letra: str) -> None:
    """Registra en TranslationDetail la letra detectada en H03 (seña → texto).

    A diferencia de H08/H16, acá llegan muchos frames por segundo con la
    misma letra mientras el usuario mantiene la pose (CAPTURE_INTERVAL_MS en
    el frontend). Si se guardara cada frame, una sola letra sostenida 2
    segundos generaría 5 registros y las estadísticas de "palabras más
    usadas" quedarían infladas. Por eso solo se guarda cuando la letra es
    distinta a la última registrada en esta sesión.

    Nunca lanza excepción: igual que record_translation_details, una falla
    acá no puede tumbarle la traducción al usuario.
    """
    try:
        unidad = (
            db.query(LexicalUnit)
            .filter(
                func.upper(LexicalUnit.text) == letra.upper(),
                LexicalUnit.deleted_at.is_(None),
            )
            .first()
        )
        if unidad is None:
            return

        ultimo_detalle = (
            db.query(TranslationDetail)
            .filter(TranslationDetail.id_session == id_session)
            .order_by(TranslationDetail.order.desc())
            .first()
        )
        if ultimo_detalle and ultimo_detalle.id_lexicalunit == unidad.id_lexicalunit:
            return  # misma letra que el frame anterior — no duplicar

        siguiente_orden = (ultimo_detalle.order + 1) if ultimo_detalle else 1
        db.add(
            TranslationDetail(
                id_detail      = str(uuid.uuid4()),
                id_session     = id_session,
                id_lexicalunit = unidad.id_lexicalunit,
                order          = siguiente_orden,
            )
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("No se pudo registrar el detalle de la letra '%s': %s", letra, exc)
        _log_system_error(db, "TranslationDetail", "services.traduccion.record_frame_detail", str(exc))


def record_translation_details(
    db: Session,
    id_session: str,
    signs: List[dict],
) -> int:
    """Guarda en TranslationDetail qué palabras se tradujeron en esta sesión.

    La tabla ya existía en el modelo pero nunca se escribía, así que no había
    forma de saber qué palabras usa la gente. Sin estos registros no se pueden
    calcular las estadísticas de "frases más usadas".

    Solo se guardan las señas que SÍ se encontraron en el diccionario (las que
    traen id_lexicalunit). Las que no existen se siguen reportando aparte en
    `untranslated_words`.

    Devuelve cuántos detalles se guardaron. Nunca lanza excepción: si algo
    falla se registra el error pero la traducción se le entrega igual al
    usuario, porque una estadística no puede romper la funcionalidad.
    """
    guardados = 0
    try:
        # Continuar la numeración si la sesión ya tenía traducciones previas
        ultimo = (
            db.query(func.max(TranslationDetail.order))
            .filter(TranslationDetail.id_session == id_session)
            .scalar()
        ) or 0

        for sign in signs:
            id_lexicalunit = sign.get("id_lexicalunit")
            if not id_lexicalunit:
                continue
            ultimo += 1
            db.add(
                TranslationDetail(
                    id_detail      = str(uuid.uuid4()),
                    id_session     = id_session,
                    id_lexicalunit = id_lexicalunit,
                    order          = ultimo,
                )
            )
            guardados += 1

        if guardados:
            db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("No se pudo registrar el detalle de la traducción: %s", exc)
        _log_system_error(db, "TranslationDetail", "services.traduccion", str(exc))

    return guardados


def _try_fingerspell(
    word: str,
    lexical_units: List[LexicalUnit],
) -> List[dict]:
    """
    Intenta deletrear una palabra letra por letra usando el alfabeto dactilológico LSC.
    Retorna lista vacía si alguna letra no tiene entrada en la BD.
    """
    letter_signs: List[dict] = []
    for char in word.upper():
        if not char.isalpha():
            continue
        match = next(
            (lu for lu in lexical_units if lu.text.upper() == char),
            None,
        )
        if match is None:
            return []  # Si falta alguna letra, no se puede deletrear
        letter_signs.append(
            {
                "word": char,
                "found": True,
                "video_url": match.video_url,
                "id_lexicalunit": match.id_lexicalunit,
            }
        )
    return letter_signs


def medir_mano_en_frame(frame_array: np.ndarray) -> Optional[dict]:
    """Devuelve las mediciones geométricas de la mano en el frame.

    Sirve para calibrar los umbrales del clasificador con manos reales. Los
    valores de `app/services/abecedario.py` son un punto de partida razonable,
    pero la anatomía y la forma de señar varían entre personas: esta función
    permite ver los números concretos y ajustarlos con evidencia en lugar de
    adivinar.

    Devuelve None si MediaPipe no está disponible o no hay manos en el frame.
    """
    if not MEDIAPIPE_AVAILABLE:
        return None

    try:
        mano = _puntos_de_la_mano(frame_array)
        if mano is None:
            return None

        letra, confianza = clasificar_letra(mano)

        return {
            "letra_detectada": letra,
            "confianza": confianza,
            "descripcion": describir_pose(mano),
            "mediciones": medir_pose(mano),
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo medir la mano: %s", exc)
        return None
