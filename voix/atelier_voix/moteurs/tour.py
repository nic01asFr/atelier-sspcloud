"""Qui parle, et qui a fini : Silero (détection de parole) et Smart Turn v3.2 (fin de tour), par onnxruntime.

Silero a un état, qui court d'un bloc au suivant : il en faut un neuf par échange. La session, elle, se partage.

Smart Turn lit le spectre des huit dernières secondes, calculé ici comme le calcule l'extracteur de Whisper
(`transformers`, à 80 bandes), dont le service se passe ainsi.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from ..contrat import CADENCE_ENTREE

_CONTEXTE = 64  # échantillons du bloc précédent que Silero relit

_FENETRE = 400
_PAS = 160
_BANDES = 80
_ECOUTE = 8 * CADENCE_ENTREE


def flottants(pcm: bytes) -> np.ndarray:
    """Du PCM int16 aux échantillons entre -1 et 1."""
    return np.frombuffer(pcm, "<i2").astype(np.float32) / 32768


def seance(chemin: Path) -> Any:
    """Un modèle ONNX sur un seul fil : ils sont petits, et appelés tous les 32 ms."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return onnxruntime.InferenceSession(str(chemin), options, providers=["CPUExecutionProvider"])


class Silero:
    """Un `Detecteur`, pour un échange. Il reçoit des blocs de 512 échantillons à 16 kHz."""

    def __init__(self, modele: Any) -> None:
        self._modele = modele
        self._contexte = np.zeros(_CONTEXTE, np.float32)
        self._etat = np.zeros((2, 1, 128), np.float32)

    def parole(self, bloc: bytes) -> float:
        son = flottants(bloc)
        entrees = {
            "input": np.concatenate((self._contexte, son))[None],
            "state": self._etat,
            "sr": np.array(CADENCE_ENTREE, np.int64),
        }
        probabilite, self._etat = self._modele.run(None, entrees)
        self._contexte = son[-_CONTEXTE:]
        return float(probabilite[0][0])


class SmartTurn:
    """Une `FinDeTour`."""

    def __init__(self, modele: Any) -> None:
        self._modele = modele

    def probabilite(self, pcm: bytes) -> float:
        mel = caracteristiques(flottants(pcm[-2 * _ECOUTE :]))
        return float(self._modele.run(None, {"input_features": mel[None]})[0][0][0])


def _en_mels(hertz: float) -> float:
    """L'échelle de Slaney : droite jusqu'à 1 kHz, logarithmique au-delà."""
    return 3 * hertz / 200 if hertz < 1000 else 15 + np.log(hertz / 1000) * 27 / np.log(6.4)


def _bandes() -> np.ndarray:
    """Les 80 filtres triangulaires de 0 à 8 kHz, chacun d'aire égale."""
    mels = np.linspace(_en_mels(0), _en_mels(CADENCE_ENTREE / 2), _BANDES + 2)
    bords = np.where(mels < 15, 200 * mels / 3, 1000 * np.exp((mels - 15) * np.log(6.4) / 27))
    pentes = bords[None, :] - np.linspace(0, CADENCE_ENTREE / 2, _FENETRE // 2 + 1)[:, None]
    montee = -pentes[:, :-2] / np.diff(bords)[:-1]
    descente = pentes[:, 2:] / np.diff(bords)[1:]
    filtres = np.maximum(0, np.minimum(montee, descente))
    return (filtres * (2 / (bords[2:] - bords[:-2]))).T


_FILTRES = _bandes()
_HANN = np.hanning(_FENETRE + 1)[:-1]


def caracteristiques(son: np.ndarray) -> np.ndarray:
    """Le spectre logarithmique (80, 800) des huit dernières secondes, complétées devant par du silence."""
    son = np.asarray(son[-_ECOUTE:], np.float64)
    son = np.pad(son, (_ECOUTE - len(son), 0))
    son = (son - son.mean()) / np.sqrt(son.var() + 1e-7)
    bords = np.pad(son, _FENETRE // 2, mode="reflect")
    trames = np.lib.stride_tricks.sliding_window_view(bords, _FENETRE)[::_PAS] * _HANN
    puissance = np.abs(np.fft.rfft(trames, axis=1)) ** 2
    mel = np.log10(np.maximum(_FILTRES @ puissance.T, 1e-10))[:, :-1]
    mel = np.maximum(mel, mel.max() - 8)
    return ((mel + 4) / 4).astype(np.float32)
