"""Detección de la mano con MediaPipe 1.x (API de Tasks).

El modelo de manos (.task) no se carga en las pruebas: el detector se
reemplaza por un doble. Lo que se prueba es cómo usamos el resultado.
"""
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import traduccion

PUNTOS = [SimpleNamespace(x=0.1 * i, y=0.2, z=0.0) for i in range(21)]


class DetectorFalso:
    def __init__(self, manos):
        self.manos = manos
        self.imagenes = []

    def detect(self, imagen):
        self.imagenes.append(imagen)
        return SimpleNamespace(hand_landmarks=self.manos)


@pytest.fixture()
def detector(monkeypatch):
    def _usar(manos):
        falso = DetectorFalso(manos)
        monkeypatch.setattr(traduccion, "_detector", falso)
        return falso
    return _usar


def _frame():
    return np.zeros((8, 8, 3), dtype=np.uint8)


def test_devuelve_los_puntos_de_la_primera_mano(detector):
    detector([PUNTOS, [SimpleNamespace(x=9, y=9, z=9)] * 21])

    assert traduccion._puntos_de_la_mano(_frame()) is PUNTOS


def test_sin_manos_devuelve_none(detector):
    detector([])

    assert traduccion._puntos_de_la_mano(_frame()) is None


def test_le_pasa_al_detector_una_imagen_rgb_del_tamano_del_frame(detector):
    falso = detector([])

    traduccion._puntos_de_la_mano(_frame())

    imagen = falso.imagenes[0]
    assert (imagen.width, imagen.height) == (8, 8)
    assert imagen.image_format == traduccion.mp.ImageFormat.SRGB


def test_el_detector_se_crea_una_sola_vez(monkeypatch):
    creados = []

    def _crear():
        creados.append(1)
        return DetectorFalso([])

    monkeypatch.setattr(traduccion, "_detector", None)
    monkeypatch.setattr(traduccion, "_crear_detector", _crear)

    traduccion._puntos_de_la_mano(_frame())
    traduccion._puntos_de_la_mano(_frame())

    assert creados == [1]


def test_mediapipe_1x_no_depende_de_protobuf():
    """OWASP A06: MediaPipe 0.10 obligaba a usar protobuf<5, que tenía un aviso
    de seguridad sin arreglo (PYSEC-2026-1805). La 1.x ya no lo necesita."""
    from importlib.metadata import requires, version

    assert version("mediapipe").startswith("1.")
    assert not any(r.lower().startswith("protobuf") for r in requires("mediapipe") or [])


def test_la_ruta_del_modelo_de_manos_esta_en_app_ml():
    assert traduccion.RUTA_MODELO_MANOS.name == "hand_landmarker.task"
    assert traduccion.RUTA_MODELO_MANOS.parent.name == "ml"
