"""Pocket TTS : un programme à côté, à qui on demande le son d'un texte, et qu'on relance quand il meurt."""

from __future__ import annotations

import asyncio
import os
import socket
import sys
import time
from pathlib import Path

import httpx
import pytest
from faux_pocket import son

from atelier_voix.moteurs import pocket

FAUX = str(Path(__file__).with_name("faux_pocket.py"))


def un_port() -> int:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


def essai(scenario, *options: str, commande: list[str] | None = None) -> None:
    async def jouer() -> None:
        port = un_port()
        voix = pocket.Pocket(commande or [sys.executable, FAUX, "--port", str(port), *options], port, delai_pret_s=20)
        try:
            await asyncio.wait_for(scenario(voix), 30)
        finally:
            await voix.fermer()
        assert voix.pid is None

    asyncio.run(jouer())


async def entendre(voix: pocket.Pocket, texte: str) -> bytes:
    morceaux = [morceau async for morceau in voix.dire(texte)]
    assert all(morceau and len(morceau) % 2 == 0 for morceau in morceaux), "des échantillons entiers"
    return b"".join(morceaux)


def test_l_en_tete_wav_n_est_pas_joue() -> None:
    async def scenario(voix) -> None:
        assert await entendre(voix, "Bonjour.") == son("Bonjour.")

    essai(scenario)


def test_un_autre_format_est_refuse() -> None:
    async def scenario(voix) -> None:
        with pytest.raises(pocket.FormatInattendu):
            await entendre(voix, "Bonjour.")

    essai(scenario, "--cadence", "16000")


def test_pocket_relance_s_il_meurt() -> None:
    """La phrase en cours est perdue, la suivante est dite."""

    async def scenario(voix) -> None:
        await voix.demarrer()
        premier = voix.pid
        with pytest.raises(httpx.HTTPError):
            await entendre(voix, "meurs")
        assert await entendre(voix, "Encore.") == son("Encore.")
        assert voix.pid != premier

    essai(scenario)


def test_pocket_mort_entre_deux_phrases_est_relance() -> None:
    async def scenario(voix) -> None:
        assert await entendre(voix, "Un.") == son("Un.")
        premier = voix.pid
        os.kill(premier, 9)
        await asyncio.sleep(0.5)
        assert await entendre(voix, "Deux.") == son("Deux.")
        assert voix.pid != premier

    essai(scenario)


def test_deux_phrases_en_meme_temps() -> None:
    async def scenario(voix) -> None:
        rendus = await asyncio.gather(entendre(voix, "La première."), entendre(voix, "La seconde."))
        assert rendus == [son("La première."), son("La seconde.")]

    essai(scenario)


def test_fermee_en_cours_de_phrase_elle_cede_vite() -> None:
    async def scenario(voix) -> None:
        await voix.demarrer()
        commence = asyncio.Event()

        async def ecouter() -> None:
            async for _ in voix.dire("lent"):
                commence.set()

        ecoute = asyncio.create_task(ecouter())
        await asyncio.wait_for(commence.wait(), 10)
        debut = time.monotonic()
        ecoute.cancel()
        with pytest.raises(asyncio.CancelledError):
            await ecoute
        assert time.monotonic() - debut < 0.5
        premier = voix.pid
        assert await entendre(voix, "La suivante.") == son("La suivante.")
        assert voix.pid == premier, "se taire ne relance rien"

    essai(scenario)


def test_un_programme_qui_ne_demarre_pas_se_dit() -> None:
    async def scenario(voix) -> None:
        with pytest.raises(pocket.PocketMort, match="code 3.*introuvable"):
            await entendre(voix, "Bonjour.")

    essai(scenario, commande=[sys.executable, "-c", "import sys; print('poids introuvables'); sys.exit(3)"])


def test_deux_demarrages_rates_de_suite_mettent_la_voix_en_panne(tmp_path: Path) -> None:
    """Un démarrage réussi remet le compte à zéro."""
    repare = tmp_path / "repare"
    port = un_port()
    lanceur = (
        "import os, runpy, sys\n"
        f"if not os.path.exists({str(repare)!r}):\n"
        "    sys.exit(3)\n"
        f"sys.argv = [{FAUX!r}, '--port', '{port}']\n"
        f"runpy.run_path({FAUX!r}, run_name='__main__')\n"
    )

    async def scenario(voix) -> None:
        async def rater() -> None:
            with pytest.raises(pocket.PocketMort):
                await voix.demarrer()

        assert not voix.en_panne
        await rater()
        assert not voix.en_panne
        await rater()
        assert voix.en_panne
        repare.touch()
        await voix.demarrer()
        assert not voix.en_panne
        repare.unlink()
        os.kill(voix.pid, 9)
        await asyncio.sleep(0.5)
        await rater()
        assert not voix.en_panne, "le compte est reparti de zéro"

    async def jouer() -> None:
        voix = pocket.Pocket([sys.executable, "-c", lanceur], port, delai_pret_s=20)
        try:
            await asyncio.wait_for(scenario(voix), 30)
        finally:
            await voix.fermer()

    asyncio.run(jouer())


def test_apres_fermer_un_demarrage_qui_attendait_ne_relance_rien() -> None:
    async def scenario(voix) -> None:
        premier = asyncio.create_task(voix.demarrer())
        second = asyncio.create_task(voix.demarrer())
        await asyncio.sleep(0)  # le premier a lancé le programme et tient le verrou
        assert voix.pid is not None
        await voix.fermer()
        rendus = await asyncio.gather(premier, second, return_exceptions=True)
        assert all(isinstance(rendu, pocket.PocketMort) for rendu in rendus), rendus
        assert voix.pid is None
        with pytest.raises(pocket.PocketMort):
            await voix.demarrer()
        assert voix.pid is None and not voix.en_panne, "fermer n'est pas une panne"

    essai(scenario)


def test_la_voix_et_le_programme() -> None:
    commande = pocket.commande("/opt/pocket-tts", 8765)
    assert commande[:2] == ["/opt/pocket-tts", "serve"]
    assert commande[commande.index("--default-voice") + 1] == "estelle"
    assert commande[commande.index("--language") + 1] == "french"
    assert commande[commande.index("--host") + 1] == "127.0.0.1"


def test_le_programme_ne_recoit_ni_le_jeton_ni_le_reseau(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ATELIER_VOIX_JETON", "jeton-secret")
    monkeypatch.setenv("HF_TOKEN", "hf-secret")
    env = pocket.environnement(tmp_path)
    assert not any("secret" in valeur for valeur in env.values())
    assert env["HF_HOME"] == str(tmp_path)
    # Le programme ignore HF_HUB_OFFLINE (vu sur le pod) : c'est l'adresse morte qui lui coupe le réseau.
    assert env["HF_ENDPOINT"] == "http://127.0.0.1:9"
    assert env["HF_HUB_OFFLINE"] == "1"
