"""La voix sort à 24 kHz ; le téléphone l'attend à 16 kHz, sans claquement d'un bloc au suivant."""

from __future__ import annotations

import random

import numpy as np
import pytest

from atelier_voix.cadence import Vers16k

AMPLITUDE = 10000


def sinus(frequence: float, cadence: int = 24000, duree_s: float = 1.0) -> bytes:
    temps = np.arange(int(cadence * duree_s)) / cadence
    return (AMPLITUDE * np.sin(2 * np.pi * frequence * temps)).astype("<i2").tobytes()


def echantillons(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, "<i2").astype(float)


def efficace(valeurs: np.ndarray) -> float:
    return float(np.sqrt(np.mean(valeurs**2)))


def decoupe(pcm: bytes, *, graine: int = 1) -> list[bytes]:
    """Des blocs de 1 à 700 échantillons."""
    hasard, blocs, debut = random.Random(graine), [], 0
    while debut < len(pcm):
        fin = debut + 2 * hasard.choice((1, 2, 3, hasard.randint(4, 700)))
        blocs.append(pcm[debut:fin])
        debut = fin
    return blocs


@pytest.mark.parametrize("frequence", [200, 1000, 3400, 6000])
def test_la_hauteur_et_le_niveau_restent(frequence: int) -> None:
    sortie = echantillons(Vers16k().passer(sinus(frequence)))
    assert len(sortie) == 16000
    milieu = sortie[1000:-1000]
    spectre = np.abs(np.fft.rfft(milieu))
    assert np.argmax(spectre) * 16000 / len(milieu) == pytest.approx(frequence, abs=2)
    assert efficace(milieu) == pytest.approx(AMPLITUDE / np.sqrt(2), rel=0.03)


def test_sans_claquement_entre_deux_blocs() -> None:
    entree = sinus(1000)
    entier = Vers16k().passer(entree)
    filtre = Vers16k()
    par_blocs = b"".join(filtre.passer(bloc) for bloc in decoupe(entree))
    assert par_blocs == entier, "la découpe ne change pas un échantillon"
    # La pente d'un sinus de 1 kHz à 16 kHz : un saut plus grand serait un claquement.
    sauts = np.abs(np.diff(echantillons(par_blocs)[100:]))
    assert sauts.max() <= AMPLITUDE * 2 * np.pi * 1000 / 16000 * 1.05


def test_ce_qui_depasse_8_khz_ne_se_replie_pas() -> None:
    sortie = echantillons(Vers16k().passer(sinus(10000)))[1000:-1000]
    assert efficace(sortie) < AMPLITUDE / 100  # 40 dB au moins


def test_les_bords_du_son_ne_debordent_pas() -> None:
    plein = np.full(2400, 32767, "<i2")
    plein[1200:] = -32768
    sortie = echantillons(Vers16k().passer(plein.tobytes()))
    assert sortie[100:700].min() > 30000 and sortie[900:1500].max() < -30000, "aucun retour par l'autre bord"


def test_rien_donne_rien() -> None:
    filtre = Vers16k()
    assert filtre.passer(b"") == b""
    assert len(filtre.passer(bytes(2))) in (0, 2)
