"""De 24 kHz, la cadence de la voix, à 16 kHz, celle du téléphone.

Trois échantillons en donnent deux : on en glisse un nul entre deux (48 kHz), on coupe ce qui dépasse 8 kHz, qui se
replierait, puis on en garde un sur trois. Le filtre retient la fin de chaque bloc pour le suivant : sans cela, chaque
raccord claquerait. Il retarde le son d'une milliseconde.
"""

from __future__ import annotations

import numpy as np

_PRISES = 97  # à 48 kHz
_COUPURE_HZ = 7400.0


def _filtre() -> np.ndarray:
    rang = np.arange(_PRISES) - (_PRISES - 1) / 2
    coefficients = np.sinc(2 * _COUPURE_HZ / 48000 * rang) * np.kaiser(_PRISES, 6.0)
    return coefficients * (2 / coefficients.sum())  # les zéros glissés ont divisé le niveau par deux


_FILTRE = _filtre()


class Vers16k:
    """Un son continu, donné par blocs d'échantillons entiers."""

    def __init__(self) -> None:
        self._queue = np.zeros(_PRISES - 1)
        self._saut = 0  # échantillons à 48 kHz à passer avant le prochain gardé

    def passer(self, pcm: bytes) -> bytes:
        if not pcm:
            return b""
        entree = np.frombuffer(pcm, "<i2")
        double = np.zeros(2 * len(entree))
        double[::2] = entree
        tout = np.concatenate((self._queue, double))
        garde = np.convolve(tout, _FILTRE, "valid")[self._saut :: 3]
        self._saut = (self._saut - len(double)) % 3
        self._queue = tout[-(_PRISES - 1) :]
        return np.clip(np.rint(garde), -32768, 32767).astype("<i2").tobytes()
