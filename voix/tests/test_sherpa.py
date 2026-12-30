"""Les deux transcriptions par sherpa-onnx : ce qu'on donne au moteur, ce qu'on lui reprend."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from atelier_voix.moteurs import sherpa

PCM = np.array([0, 16384, -32768], "<i2").tobytes()
FLOTTANTS = [0.0, 0.5, -1.0]


class FauxFluxSherpa:
    def __init__(self) -> None:
        self.options: dict[str, str] = {}
        self.sons: list[list[float]] = []
        self.prets = 0
        self.decodes = 0
        self.fini = False
        self.result = SimpleNamespace(text=" Relue. ")

    def set_option(self, nom: str, valeur: str) -> None:
        self.options[nom] = valeur

    def accept_waveform(self, cadence: int, son: np.ndarray) -> None:
        assert cadence == 16000 and son.dtype == np.float32
        self.sons.append(son.tolist())
        self.prets += 2

    def input_finished(self) -> None:
        self.fini = True
        self.prets += 1


class FauxReconnaisseur:
    def __init__(self) -> None:
        self.flux: list[FauxFluxSherpa] = []

    def create_stream(self) -> FauxFluxSherpa:
        self.flux.append(FauxFluxSherpa())
        return self.flux[-1]

    def is_ready(self, flux: FauxFluxSherpa) -> bool:
        return flux.prets > 0

    def decode_stream(self, flux: FauxFluxSherpa) -> None:
        flux.prets -= 1 if flux.prets else 0
        flux.decodes += 1

    def get_result(self, flux: FauxFluxSherpa) -> str:
        return f" {flux.decodes} morceaux "


def test_la_transcription_en_flux_est_demandee_en_francais() -> None:
    reconnaisseur = FauxReconnaisseur()
    flux = sherpa.Transcripteur(reconnaisseur).flux()
    assert flux.ajouter(PCM) == "2 morceaux"
    assert flux.finir() == "3 morceaux"
    (moteur,) = reconnaisseur.flux
    assert moteur.options == {"language": "fr-FR"}
    assert moteur.sons == [FLOTTANTS] and moteur.fini


def test_la_relecture_prend_la_phrase_entiere() -> None:
    reconnaisseur = FauxReconnaisseur()
    assert sherpa.Relecteur(reconnaisseur).relire(PCM) == "Relue."
    (moteur,) = reconnaisseur.flux
    assert moteur.sons == [FLOTTANTS] and moteur.decodes == 1
