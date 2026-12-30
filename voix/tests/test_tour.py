"""Silero et Smart Turn : ce qu'on leur donne, et ce qu'ils gardent d'un bloc à l'autre."""

from __future__ import annotations

import numpy as np

from atelier_voix.moteurs import tour
from atelier_voix.moteurs.base import OCTETS_BLOC


class FausseSeance:
    """Une session d'inférence : elle garde ce qu'elle reçoit et rend une probabilité croissante."""

    def __init__(self) -> None:
        self.entrees: list[dict[str, np.ndarray]] = []

    def run(self, sorties, entrees):
        self.entrees.append(entrees)
        probabilite = np.array([[0.1 * len(self.entrees)]], "float32")
        if "state" not in entrees:
            return [probabilite]
        return [probabilite, entrees["state"] + 1]


def pcm(valeur: int, echantillons: int = OCTETS_BLOC // 2) -> bytes:
    return np.full(echantillons, valeur, "<i2").tobytes()


def test_silero_garde_son_etat_et_la_fin_du_bloc_precedent() -> None:
    seance = FausseSeance()
    detecteur = tour.Silero(seance)
    assert detecteur.parole(pcm(16384)) == np.float32(0.1)
    detecteur.parole(pcm(-8192))
    premier, second = seance.entrees
    assert premier["input"].shape == (1, 64 + 512) and premier["input"].dtype == np.float32
    assert not premier["input"][0, :64].any() and not premier["state"].any()
    assert (second["input"][0, :64] == 0.5).all() and (second["input"][0, 64:] == -0.25).all()
    assert (second["state"] == 1).all() and second["state"].shape == (2, 1, 128)
    assert second["sr"] == 16000


def test_un_silero_neuf_ne_sait_rien_du_precedent() -> None:
    """Un détecteur par échange, sur la même session : rien ne passe d'une personne à la suivante."""
    seance = FausseSeance()
    tour.Silero(seance).parole(pcm(16384))
    tour.Silero(seance).parole(pcm(100))
    assert not seance.entrees[1]["state"].any() and not seance.entrees[1]["input"][0, :64].any()


def test_smart_turn_lit_les_huit_dernieres_secondes() -> None:
    seance = FausseSeance()
    fin = tour.SmartTurn(seance)
    hasard = np.random.default_rng(1)
    recent = (hasard.standard_normal(8 * 16000) * 3000).astype("<i2").tobytes()
    assert fin.probabilite(pcm(20000, 16000) + recent) == np.float32(0.1)
    fin.probabilite(recent)
    avec, sans = (e["input_features"] for e in seance.entrees)
    assert avec.shape == (1, 80, 800) and avec.dtype == np.float32
    assert np.array_equal(avec, sans), "ce qui précède les 8 s ne compte pas"


def test_les_caracteristiques_d_un_son_court() -> None:
    """Complété devant par du silence : la parole est à la fin."""
    temps = np.arange(16000) / 16000
    son = (0.5 * np.sin(2 * np.pi * 440 * temps)).astype("float32")
    mel = tour.caracteristiques(son)
    assert mel.shape == (80, 800)
    assert mel[:, -50:].max() > mel[:, :600].max() + 1.0
    # Le plancher : 8 décades sous le plus fort, ramenées à (x + 4) / 4.
    assert np.isclose(mel.max() - mel.min(), 2.0)
