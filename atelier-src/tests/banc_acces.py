"""Un Atelier servi sur un vrai port, une conversation, et l'accès qui n'ouvre qu'elle.

Le flux en direct se lit par le réseau : le client d'essai de Starlette n'en rend rien avant sa fin.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

import httpx
import pytest
import uvicorn

from mcp_gateway.atelier import harness as module
from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.app import ServeurPrincipal
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.harness import ClaudeHarness, FakeHarness, Harness

FAUX = Path(__file__).with_name("faux_claude.py")
NOTE = "Reçu à la voix : note-que-personne-ne-lit."


def attendre(condition: Callable[[], Any], delai_s: float = 10.0) -> Any:
    limite = time.monotonic() + delai_s
    while time.monotonic() < limite:
        if rendu := condition():
            return rendu
        time.sleep(0.02)
    raise AssertionError("condition jamais remplie")


class Flux:
    """Un `/live` ouvert, lu dans un fil. À la construction, les en-têtes sont arrivés."""

    def __init__(self, base: str, jeton: str, depuis: int | None = None) -> None:
        self.evenements: list[dict[str, Any]] = []
        self.battements = 0
        self.statut = 0
        self.fini = threading.Event()
        self.rupture: Exception | None = None
        self._client = httpx.Client(base_url=base, timeout=30)
        entetes = threading.Event()

        def lire() -> None:
            try:
                parametres = {} if depuis is None else {"depuis": depuis}
                with self._client.stream(
                    "GET", "/v1/acces/live", params=parametres, headers={"Authorization": f"Bearer {jeton}"}
                ) as reponse:
                    self.statut = reponse.status_code
                    entetes.set()
                    for ligne in reponse.iter_lines():
                        if ligne == "data: {}":
                            self.battements += 1
                        elif ligne.startswith("data: "):
                            self.evenements.append(json.loads(ligne[6:]))
            except Exception as exc:  # noqa: BLE001 — l'essai la regarde
                self.rupture = exc
            finally:
                entetes.set()
                self.fini.set()

        self._fil = threading.Thread(target=lire, daemon=True)
        self._fil.start()
        assert entetes.wait(15)

    def causes(self) -> list[str]:
        return [e["cause"] or e["kind"] for e in list(self.evenements)]

    def de(self, cause: str) -> list[dict[str, Any]]:
        return [e for e in list(self.evenements) if cause in (e["cause"], e["kind"])]


class Banc:
    def __init__(self, reglages: AtelierSettings, harnais: Harness) -> None:
        self.reglages = reglages
        self.harnais = harnais
        self.app = build_app(settings=reglages, harness=harnais, use_fake=True)
        self.store = self.app.state.store
        self.acces = self.app.state.acces_conversation
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        self._serveur = ServeurPrincipal(
            # `log_config=None` : ses journaux remontent jusqu'à `caplog`.
            uvicorn.Config(self.app, host="127.0.0.1", port=port, log_config=None, timeout_graceful_shutdown=2)
        )
        self._fil = threading.Thread(target=self._serveur.run, daemon=True)
        self._fil.start()
        attendre(lambda: self._serveur.started, 30)
        self.client = httpx.Client(base_url=self.base, timeout=30)
        self.sid = self.store.create(slug="essai").session_id
        self.jeton = self.acces.ouvrir(self.sid)
        self._flux: list[Flux] = []

    @property
    def cle(self) -> dict[str, str]:
        cle = self.reglages.owner_key_path.read_text(encoding="utf-8").strip()
        return {"Authorization": f"Bearer {cle}"}

    def porteur(self, jeton: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.jeton if jeton is None else jeton}"}

    def dire(self, texte: str, note: str = NOTE, jeton: str | None = None) -> httpx.Response:
        return self.client.post("/v1/acces/message", headers=self.porteur(jeton), json={"texte": texte, "note": note})

    def interrompre(self) -> httpx.Response:
        return self.client.post("/v1/acces/interrompre", headers=self.porteur())

    def suivre(self, depuis: int | None = None, jeton: str | None = None) -> Flux:
        flux = Flux(self.base, self.jeton if jeton is None else jeton, depuis)
        self._flux.append(flux)
        return flux

    def libre(self, delai_s: float = 20.0) -> None:
        assert self.store.attendre_la_fin_du_tour(self.sid, delai_s)

    def abonnes(self) -> int:
        return len(self.app.state.diffusion._abonnes.get(self.sid) or [])

    def paroles(self) -> list[str]:
        """Ce que le fil montre de la personne, tel que l'écran le reçoit au rechargement."""
        fil = self.client.get(f"/v1/sessions/{self.sid}/transcript", headers=self.cle).json()["transcript"]
        rendu = []
        for ligne in filter(None, fil.split("\n")):
            entree = json.loads(ligne)
            contenu = (entree.get("message") or {}).get("content")
            if entree["type"] == "user":
                rendu.append(contenu if isinstance(contenu, str) else "".join(b.get("text", "") for b in contenu))
        return [parole for parole in rendu if parole]  # un résultat d'outil n'en est pas une

    def arreter(self) -> None:
        self.acces.fermer_la_conversation(self.sid)
        for flux in self._flux:
            flux.fini.wait(5)
        self.client.close()
        self._serveur.should_exit = True
        self._fil.join(15)


class HarnaisTenu(FakeHarness):
    """Le harnais factice, dont un tour dure tant qu'on ne le lâche pas."""

    def __init__(self, dossier: Path) -> None:
        super().__init__(dossier)
        self.lacher = threading.Event()
        self.lacher.set()

    def run_turn(self, session_id: str, message: str, **options: Any) -> Any:
        self._running[session_id] = True
        assert self.lacher.wait(20)
        return super().run_turn(session_id, message, **options)

    @property
    def recus(self) -> list[str]:
        return [a["message"] for a in self.appels]


def servir(reglages: AtelierSettings, harnais: Harness) -> Iterator[Banc]:
    banc = Banc(reglages, harnais)
    try:
        yield banc
    finally:
        banc.arreter()


def servir_le_claude_de_carton(reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Banc]:
    """Le vrai harnais, sur le `claude` de carton : une demande sans réponse endort le tour en une seconde."""
    popen = subprocess.Popen

    def lancer(cmd: Any, **options: Any) -> Any:
        if isinstance(cmd, list) and str(cmd[0]) == str(FAUX):
            cmd = [sys.executable, str(FAUX), *cmd[1:]]
        return popen(cmd, **options)

    monkeypatch.setattr(module.subprocess, "Popen", lancer)
    monkeypatch.setattr(ClaudeHarness, "_resolve_claude_bin", lambda self: FAUX)
    monkeypatch.setattr(ClaudeHarness, "BATTEMENT_ATTENTE", 0.1)
    reglages.compaction_seuil_jetons = 0
    reglages.veille_apres_s = 1
    harnais = ClaudeHarness(reglages)
    yield from servir(reglages, harnais)
    for sid in harnais.processus_vivants():
        harnais.interrupt(sid)
    harnais.attendre_le_menage()


def demande(session_id: str, **champs: Any) -> Demande:
    base = {
        "request_id": "demande-1",
        "session_id": session_id,
        "outil": "Bash",
        "arguments": {"command": "rm -r dossier"},
    }
    return Demande(**{**base, **champs})
