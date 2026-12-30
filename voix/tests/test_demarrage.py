"""Le démarrage : ses réglages, son journal, et la séance qu'il fabrique pour chaque échange."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest

from atelier_voix import __main__ as demarrage
from atelier_voix import contrat
from atelier_voix.echange import Echange, Reglages
from atelier_voix.moteurs.faux import FauxFinDeTour, FauxRelecteur, FauxTranscripteur, FauxVoix

ENV = {"ATELIER_VOIX_JETON": "jeton-d-essai\n", "ATELIER_VOIX_ATELIER": "https://atelier.exemple.test/"}


def assemblage():
    voix = FauxVoix()
    partages = (FauxTranscripteur(), FauxRelecteur(), object(), FauxFinDeTour(), voix)
    return demarrage.assembler(*partages), partages


def test_les_reglages() -> None:
    config = demarrage.lire_la_config(ENV)
    assert (config.jeton, config.atelier) == ("jeton-d-essai", "https://atelier.exemple.test")
    assert (config.modeles, config.pocket, config.fils) == (
        Path("/donnees/modeles"),
        "/opt/pocket-tts/pocket-tts",
        4,
    )
    autre = demarrage.lire_la_config(ENV | {"ATELIER_VOIX_MODELES": "/ailleurs", "ATELIER_VOIX_FILS": "2"})
    assert (autre.modeles, autre.fils) == (Path("/ailleurs"), 2)


@pytest.mark.parametrize("manque", sorted(ENV))
def test_sans_jeton_ni_atelier_il_ne_demarre_pas(manque: str) -> None:
    with pytest.raises(demarrage.Reglage, match=manque):
        demarrage.lire_la_config(ENV | {manque: "  "})


@pytest.mark.parametrize(
    "adresse",
    [
        "http://atelier.exemple.test",  # l'accès à la conversation ne part pas en clair
        "atelier.exemple.test",
        "https://qui:secret@atelier.exemple.test",
        "https://atelier.exemple.test/chemin",
        "https://atelier.exemple.test/?jeton=1",
    ],
)
def test_l_adresse_de_l_atelier(adresse: str) -> None:
    with pytest.raises(demarrage.Reglage) as refus:
        demarrage.lire_la_config(ENV | {"ATELIER_VOIX_ATELIER": adresse})
    assert "secret" not in str(refus.value)


@pytest.mark.parametrize("fils", ["quatre", "0", "-2"])
def test_des_fils_impossibles_sont_refuses(fils: str) -> None:
    with pytest.raises(demarrage.Reglage, match="ATELIER_VOIX_FILS"):
        demarrage.lire_la_config(ENV | {"ATELIER_VOIX_FILS": fils})


def test_un_essai_sur_la_machine_admet_http() -> None:
    config = demarrage.lire_la_config(ENV | {"ATELIER_VOIX_ATELIER": "http://127.0.0.1:8787"})
    assert config.atelier == "http://127.0.0.1:8787"


def test_le_journal(monkeypatch: pytest.MonkeyPatch) -> None:
    noms = ("atelier_voix", "httpx", "httpcore")
    avant = {nom: logging.getLogger(nom).level for nom in noms}
    try:
        demarrage.journaliser()
        assert logging.getLogger("atelier_voix.echange").isEnabledFor(logging.INFO)
        assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
        assert not logging.getLogger("httpcore.connection").isEnabledFor(logging.INFO)
    finally:
        for nom, niveau in avant.items():
            logging.getLogger(nom).setLevel(niveau)


def test_un_detecteur_neuf_a_chaque_echange() -> None:
    moteurs, _ = assemblage()
    premier, second = moteurs(), moteurs()
    assert premier.detecteur is not second.detecteur
    assert premier.transcripteur is second.transcripteur and premier.voix is second.voix


def test_la_fabrique_rend_un_echange() -> None:
    class Sortie:
        async def message(self, type: str, **champs) -> None:
            pass

        async def son(self, generation: int, pcm: bytes) -> None:
            pass

        async def terminer(self) -> None:
            pass

    async def scenario() -> None:
        moteurs, _ = assemblage()
        fabrique = demarrage.fabrique(moteurs, Reglages("https://atelier.exemple.test"))
        seance = fabrique(contrat.Ouvrir("dictee", "page", 24000), "", Sortie())
        assert isinstance(seance, Echange)
        await seance.fermer()

    asyncio.run(scenario())
