"""Les deux transcriptions, par sherpa-onnx : Nemotron en flux, puis Parakeet qui relit la phrase finie.

Nemotron affiche les mots à mesure qu'ils se disent ; il perd les plus courts (« oui », « stop »), que Parakeet
retrouve. Parakeet ne se règle pas sur une langue.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..contrat import CADENCE_ENTREE
from .tour import flottants

LANGUE = "fr-FR"


class Transcripteur:
    def __init__(self, reconnaisseur: Any) -> None:
        self._reconnaisseur = reconnaisseur

    def flux(self) -> _Flux:
        flux = self._reconnaisseur.create_stream()
        flux.set_option("language", LANGUE)
        return _Flux(self._reconnaisseur, flux)


class _Flux:
    def __init__(self, reconnaisseur: Any, flux: Any) -> None:
        self._reconnaisseur = reconnaisseur
        self._flux = flux

    def ajouter(self, pcm: bytes) -> str:
        self._flux.accept_waveform(CADENCE_ENTREE, flottants(pcm))
        return self._decoder()

    def finir(self) -> str:
        self._flux.input_finished()
        return self._decoder()

    def _decoder(self) -> str:
        while self._reconnaisseur.is_ready(self._flux):
            self._reconnaisseur.decode_stream(self._flux)
        texte = self._reconnaisseur.get_result(self._flux)
        return (texte if isinstance(texte, str) else texte.text).strip()


class Relecteur:
    def __init__(self, reconnaisseur: Any) -> None:
        self._reconnaisseur = reconnaisseur

    def relire(self, pcm: bytes) -> str:
        flux = self._reconnaisseur.create_stream()
        flux.accept_waveform(CADENCE_ENTREE, flottants(pcm))
        self._reconnaisseur.decode_stream(flux)
        return flux.result.text.strip()


def charger(nemotron: Path, parakeet: Path, fils: int) -> tuple[Transcripteur, Relecteur]:
    """Les deux modèles en mémoire : une dizaine de secondes. `fils` : les processeurs de chacun."""
    import sherpa_onnx

    def poids(dossier: Path) -> dict[str, str]:
        noms = {"encoder": "encoder.int8.onnx", "decoder": "decoder.int8.onnx", "joiner": "joiner.int8.onnx"}
        return {role: str(dossier / nom) for role, nom in noms.items()} | {"tokens": str(dossier / "tokens.txt")}

    flux = sherpa_onnx.OnlineRecognizer.from_transducer(**poids(nemotron), num_threads=fils, provider="cpu")
    relecture = sherpa_onnx.OfflineRecognizer.from_transducer(
        **poids(parakeet), num_threads=fils, provider="cpu", model_type="nemo_transducer"
    )
    return Transcripteur(flux), Relecteur(relecture)
