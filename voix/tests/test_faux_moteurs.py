"""Les faux moteurs : ils rendent ce que l'essai leur dicte, et gardent ce qu'ils ont reçu."""

from __future__ import annotations

import asyncio

import pytest

from atelier_voix.moteurs.faux import (
    FauxDetecteur,
    FauxFinDeTour,
    FauxRelecteur,
    FauxTranscripteur,
    FauxVoix,
)


def test_la_transcription_suit_son_scenario() -> None:
    transcripteur = FauxTranscripteur((["bon", "bonjour"], "Bonjour."))
    flux = transcripteur.flux()
    assert [flux.ajouter(b"a"), flux.ajouter(b"b"), flux.ajouter(b"c")] == ["bon", "bonjour", "bonjour"]
    assert flux.finir() == "Bonjour."
    assert bytes(flux.recu) == b"abc"
    # Scénario épuisé : un flux muet.
    assert transcripteur.flux().finir() == ""
    assert len(transcripteur.ouverts) == 2


def test_relecture_parole_et_fin_de_tour() -> None:
    relecteur = FauxRelecteur("oui")
    assert [relecteur.relire(b"x"), relecteur.relire(b"y")] == ["oui", ""]
    assert relecteur.recus == [b"x", b"y"]

    detecteur = FauxDetecteur(0.9, 0.2)
    assert [detecteur.parole(b"1"), detecteur.parole(b"2"), detecteur.parole(b"3")] == [0.9, 0.2, 0.0]
    assert detecteur.blocs == [b"1", b"2", b"3"]

    fin = FauxFinDeTour(0.1)
    assert [fin.probabilite(b"p"), fin.probabilite(b"q")] == [0.1, 1.0]
    assert fin.recus == [b"p", b"q"]


def test_la_voix_rend_ses_morceaux_et_peut_echouer() -> None:
    voix = FauxVoix(b"\x01\x00", b"\x02\x00", echecs=["raté"])

    async def dire(texte: str) -> list[bytes]:
        return [morceau async for morceau in voix.dire(texte)]

    assert asyncio.run(dire("Bonjour.")) == [b"\x01\x00", b"\x02\x00"]
    with pytest.raises(RuntimeError):
        asyncio.run(dire("raté"))
    assert voix.demandees == ["Bonjour.", "raté"]
    assert voix.finies == ["Bonjour."]
