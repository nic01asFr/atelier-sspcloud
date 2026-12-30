"""Le démarrage : ses réglages, son journal, et la séance qu'il fabrique pour chaque échange."""

from __future__ import annotations

import asyncio
import logging
import signal
from pathlib import Path

import pytest

from atelier_voix import __main__ as demarrage
from atelier_voix import contrat
from atelier_voix.echange import Echange, Reglages
from atelier_voix.moteurs.base import OCTETS_BLOC, Moteurs
from atelier_voix.moteurs.faux import FauxDetecteur, FauxFinDeTour, FauxRelecteur, FauxTranscripteur, FauxVoix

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


def test_un_arret_demande_pendant_le_telechargement_sort_aussitot(monkeypatch: pytest.MonkeyPatch) -> None:
    """Processus 1 d'un conteneur, Python ignore SIGTERM tant que rien ne le prend."""
    monkeypatch.setenv("ATELIER_VOIX_JETON", "jeton-d-essai")
    monkeypatch.setenv("ATELIER_VOIX_ATELIER", "https://atelier.exemple.test")
    monkeypatch.setattr(demarrage, "journaliser", lambda: None)

    def assurer(dossier) -> None:
        assert signal.getsignal(signal.SIGTERM) not in (signal.SIG_DFL, signal.SIG_IGN), "SIGTERM n'est pas pris"
        signal.raise_signal(signal.SIGTERM)
        raise AssertionError("le téléchargement continue")

    monkeypatch.setattr(demarrage.modeles, "assurer", assurer)
    avant = signal.getsignal(signal.SIGTERM)
    try:
        with pytest.raises(SystemExit) as sortie:
            demarrage.main()
    finally:
        signal.signal(signal.SIGTERM, avant)
    assert sortie.value.code == 0


def test_sante_suit_le_programme_de_la_voix(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    recu = {}

    class Voix:
        en_panne = False

        async def fermer(self) -> None:
            pass

    voix = Voix()

    def creer(fabrique, jeton, *, en_panne):
        recu["en_panne"] = en_panne
        return object()

    async def rien(*arguments) -> None:
        pass

    monkeypatch.setattr(demarrage.pocket, "Pocket", lambda *a, **k: voix)
    monkeypatch.setattr(demarrage, "charger", lambda *a: lambda: None)
    monkeypatch.setattr(demarrage, "chauffer", rien)
    monkeypatch.setattr(demarrage.serveur, "creer", creer)
    monkeypatch.setattr(demarrage.uvicorn.Server, "serve", rien)
    asyncio.run(demarrage.servir(demarrage.Config("j", "https://a.exemple.test", tmp_path, "pocket", 1)))
    assert recu["en_panne"]() is False
    voix.en_panne = True
    assert recu["en_panne"]() is True


def test_sante_suit_aussi_l_ecoute(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Une écoute devenue sourde : le pod est à relancer, comme pour la voix en panne."""
    recu = {}

    class Detecteur(FauxDetecteur):
        def parole(self, bloc: bytes) -> float:
            raise RuntimeError("panne")

    class Voix(FauxVoix):
        async def fermer(self) -> None:
            pass

    moteurs = Moteurs(FauxTranscripteur(), FauxRelecteur(), Detecteur(), FauxFinDeTour(), Voix())

    def creer(fabrique, jeton, *, en_panne):
        recu.update(fabrique=fabrique, en_panne=en_panne)
        return object()

    async def rien(*arguments) -> None:
        pass

    class Sortie:
        async def message(self, type: str, **champs) -> None:
            pass

        async def terminer(self) -> None:
            pass

    monkeypatch.setattr(demarrage.pocket, "Pocket", lambda *a, **k: Voix())
    monkeypatch.setattr(demarrage, "charger", lambda *a: lambda: moteurs)
    monkeypatch.setattr(demarrage, "chauffer", rien)
    monkeypatch.setattr(demarrage.serveur, "creer", creer)
    monkeypatch.setattr(demarrage.uvicorn.Server, "serve", rien)
    asyncio.run(demarrage.servir(demarrage.Config("j", "https://a.exemple.test", tmp_path, "pocket", 1)))
    assert recu["en_panne"]() is False

    async def parler() -> None:
        seance = recu["fabrique"](contrat.Ouvrir("dictee", "page", 24000), "", Sortie())
        await seance.recevoir_son(bytes(OCTETS_BLOC * 40))
        await seance._oreille.attendre()
        await seance.fermer()

    asyncio.run(parler())
    assert recu["en_panne"]() is True
