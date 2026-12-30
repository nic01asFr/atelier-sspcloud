"""Le service voix, lancé : `python -m atelier_voix`.

Il lui faut `ATELIER_VOIX_JETON`, que l'Atelier présente, et `ATELIER_VOIX_ATELIER`, l'adresse publique de l'Atelier.
Au besoin : `ATELIER_VOIX_MODELES` (le volume des modèles), `ATELIER_VOIX_POCKET` (le programme de la voix) et
`ATELIER_VOIX_FILS` (les processeurs de chaque transcription).

Il prend les modèles, les charge et les essaie une fois, puis écoute sur le port 8080 : y répondre, c'est être prêt.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import uvicorn

from . import contrat, modeles, serveur
from .echange import Echange, Reglages
from .moteurs import pocket, sherpa, tour
from .moteurs.base import OCTETS_BLOC, FinDeTour, Moteurs, Relecteur, Transcripteur, Voix

journal = logging.getLogger("atelier_voix.demarrage")

PORT = 8080


class Reglage(ValueError):
    """Une variable manque ou ne convient pas. Sa valeur n'est pas reprise : elle peut être un secret."""


@dataclass(frozen=True)
class Config:
    jeton: str
    atelier: str
    modeles: Path
    pocket: str
    fils: int


def lire_la_config(env: Mapping[str, str]) -> Config:
    jeton = env.get("ATELIER_VOIX_JETON", "").strip()
    if not jeton:
        raise Reglage("ATELIER_VOIX_JETON : le jeton du service manque")
    return Config(
        jeton=jeton,
        atelier=_adresse(env.get("ATELIER_VOIX_ATELIER", "").strip()),
        modeles=Path(env.get("ATELIER_VOIX_MODELES") or "/donnees/modeles"),
        pocket=env.get("ATELIER_VOIX_POCKET") or "/opt/pocket-tts/pocket-tts",
        fils=_fils(env.get("ATELIER_VOIX_FILS") or "4"),
    )


def _fils(brut: str) -> int:
    if not brut.strip().isdecimal() or int(brut) < 1:
        raise Reglage("ATELIER_VOIX_FILS : un nombre entier, 1 au moins")
    return int(brut)


def _adresse(brute: str) -> str:
    """L'adresse de l'Atelier, sans chemin. En clair, elle n'est admise que sur la machine même."""
    parties = urlsplit(brute)
    sure = parties.scheme == "https" or (parties.scheme == "http" and parties.hostname in ("127.0.0.1", "localhost"))
    if not sure or not parties.hostname or "@" in parties.netloc or parties.query or parties.fragment:
        raise Reglage("ATELIER_VOIX_ATELIER : l'adresse de l'Atelier, en https et sans chemin")
    if parties.path not in ("", "/"):
        raise Reglage("ATELIER_VOIX_ATELIER : l'adresse de l'Atelier, en https et sans chemin")
    return f"{parties.scheme}://{parties.netloc}"


def journaliser() -> None:
    """Les délais de chaque échange, et pas les adresses que `httpx` écrit à chaque demande."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    logging.getLogger("atelier_voix").setLevel(logging.INFO)
    for nom in ("httpx", "httpcore"):
        logging.getLogger(nom).setLevel(logging.WARNING)


def assembler(
    transcripteur: Transcripteur, relecteur: Relecteur, vad: Any, fin_de_tour: FinDeTour, voix: Voix
) -> Callable[[], Moteurs]:
    """Les moteurs d'un échange : partagés, sauf le détecteur de parole, dont l'état repart de zéro."""
    return lambda: Moteurs(transcripteur, relecteur, tour.Silero(vad), fin_de_tour, voix)


def fabrique(
    moteurs: Callable[[], Moteurs], reglages: Reglages, *, si_sourd: Callable[[], None] = lambda: None
) -> serveur.Fabrique:
    return lambda ouverture, acces, sortie: Echange(
        ouverture, acces, sortie, moteurs(), reglages, si_sourd=si_sourd
    )


def charger(dossier: Path, fils: int, voix: Voix) -> Callable[[], Moteurs]:
    transcripteur, relecteur = sherpa.charger(dossier / modeles.NEMOTRON, dossier / modeles.PARAKEET, fils)
    vad = tour.seance(dossier / modeles.SILERO)
    fin_de_tour = tour.SmartTurn(tour.seance(dossier / modeles.SMART_TURN))
    return assembler(transcripteur, relecteur, vad, fin_de_tour, voix)


async def chauffer(moteurs: Moteurs) -> None:
    """Un premier passage dans chacun : le premier est lent, et une panne se voit ici plutôt qu'en parlant."""
    silence = bytes(2 * contrat.CADENCE_ENTREE)
    flux = moteurs.transcripteur.flux()
    flux.ajouter(silence)
    flux.finir()
    moteurs.relecteur.relire(silence)
    moteurs.detecteur.parole(bytes(OCTETS_BLOC))
    moteurs.fin_de_tour.probabilite(silence)
    async for _ in moteurs.voix.dire("Bonjour."):
        pass


async def servir(config: Config) -> None:
    dossier_hf = config.modeles / modeles.POCKET
    voix = pocket.Pocket(pocket.commande(config.pocket), env=pocket.environnement(dossier_hf))
    try:
        moteurs = charger(config.modeles, config.fils, voix)
        await chauffer(moteurs())
        sourd = threading.Event()  # une écoute tombée en panne : seul un redémarrage la relève
        app = serveur.creer(
            fabrique(moteurs, Reglages(config.atelier), si_sourd=sourd.set),
            config.jeton,
            en_panne=lambda: voix.en_panne or sourd.is_set(),
        )
        reglages = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=PORT,
            log_config=None,
            access_log=False,
            ws_max_size=2 * contrat.TAILLE_TRAME_MAX,
            # Un téléphone qui disparaît sans un mot tient la voix jusqu'à ce qu'on s'en aperçoive.
            ws_ping_interval=10,
            ws_ping_timeout=10,
        )
        journal.info("La voix est prête.")
        await uvicorn.Server(reglages).serve()
    finally:
        await voix.fermer()


def _arreter(*_: object) -> None:
    sys.exit(0)


def main() -> None:
    journaliser()
    # Processus 1 du conteneur, Python ignorerait la demande d'arrêt pendant le téléchargement. Uvicorn la prend
    # ensuite à son compte, puis nous la rend.
    signal.signal(signal.SIGTERM, _arreter)
    try:
        config = lire_la_config(os.environ)
        modeles.assurer(config.modeles)
        asyncio.run(servir(config))
    except (Reglage, modeles.ModeleRefuse, pocket.PocketMort) as erreur:
        journal.error("La voix ne démarre pas : %s", erreur)
        sys.exit(1)


if __name__ == "__main__":
    main()
