"""Le vrai serveur du service voix, sur un vrai port, avec une séance de carton à la place des moteurs."""

from __future__ import annotations

import asyncio
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "voix"))

from atelier_voix import contrat, serveur  # noqa: E402

JETON = "jeton-du-service-a-ne-montrer-nulle-part"


class SeanceDeCarton:
    """Dit ce qu'elle entend. `accès` : ce que l'Atelier a remis pour cet échange."""

    def __init__(self, service: ServiceDeTest, ouverture: contrat.Ouvrir, acces: str, sortie: Any) -> None:
        self.service, self.mode, self.acces, self.sortie = service, ouverture.mode, acces, sortie
        self.fermee = threading.Event()
        self._premier = asyncio.ensure_future(sortie.message("etat", etat="ecoute"))

    async def recevoir_son(self, pcm: bytes) -> None:
        await self.sortie.son(1, pcm)

    async def recevoir(self, message: contrat.Message) -> None:
        if isinstance(message, contrat.Couper):
            await self.sortie.terminer()

    def accueillir(self) -> None:
        self._accueil = asyncio.ensure_future(self.sortie.message("texte", qui="assistant", texte="Bonjour.", fini=True))

    def prevenir_de_la_fin(self) -> None:
        raise AssertionError("aucun essai ne dure 29 minutes")

    async def fermer(self) -> None:
        await asyncio.sleep(self.service.fermeture_s)
        self.fermee.set()


class ServiceDeTest:
    """`with ServiceDeTest() as voix:` ; `vus` : les demandes reçues, (chemin, en-têtes)."""

    def __init__(self) -> None:
        self.seances: list[SeanceDeCarton] = []
        self.vus: list[tuple[str, dict[str, str]]] = []
        self.fermeture_s = 0.0
        self.en_panne = False
        app = serveur.creer(self._ouvrir, JETON, en_panne=lambda: self.en_panne)
        self.place = app.state.place

        async def noter(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] != "lifespan":
                self.vus.append((scope["path"], {k.decode(): v.decode() for k, v in scope["headers"]}))
            await app(scope, receive, send)

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self._serveur = uvicorn.Server(
            uvicorn.Config(noter, host="127.0.0.1", port=port, log_config=None, timeout_graceful_shutdown=2)
        )
        self._fil = threading.Thread(target=self._serveur.run, daemon=True)

    def _ouvrir(self, ouverture: contrat.Ouvrir, acces: str, sortie: Any) -> SeanceDeCarton:
        self.seances.append(SeanceDeCarton(self, ouverture, acces, sortie))
        return self.seances[-1]

    def __enter__(self) -> ServiceDeTest:
        self._fil.start()
        limite = time.monotonic() + 20
        while not self._serveur.started:
            assert time.monotonic() < limite, "service voix non démarré"
            time.sleep(0.02)
        return self

    def __exit__(self, *exc: Any) -> None:
        self.arreter()

    def rompre(self) -> None:
        """Toutes les lignes tombent sans trame de fermeture, comme quand le service est tué."""
        for ligne in list(self._serveur.server_state.connections):
            ligne.loop.call_soon_threadsafe(ligne.transport.abort)

    def arreter(self) -> None:
        self._serveur.should_exit = True
        self._fil.join(15)
