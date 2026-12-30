"""Un faux Atelier derrière httpx : les trois routes d'accès, et le flux en direct tel que l'Atelier le rend.

Il reprend de l'Atelier ce dont le service dépend : la forme des événements (`events.py`), leurs numéros, le journal
qui permet de reprendre et l'effacement des fragments une fois le bloc entier publié (`DiffusionDesTours`), la file
des messages écrits pendant un tour (`harness.py`). Le tour, lui, n'avance que quand l'essai le dit.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import httpx

ACCES = "acces-secret-1"
FRAGMENTS = ("content_block_start", "content_block_delta", "thinking_delta", "input_json_delta")
CHAMPS = {
    "kind": "",
    "session_id": "conversation-1",
    "text": "",
    "tool": "",
    "cause": "",
    "raw_type": "",
    "tool_id": "",
    "message_id": "",
    "uuid": "",
    "envoi": "",
    "erreur": False,
    "raison_fin": "",
    "sous_type": "",
    "bilan": {},
    "seq": 0,
}
COUPURE = object()
FIN = object()


class _Ligne(httpx.AsyncByteStream):
    """Le corps d'un `/live` ouvert."""

    def __init__(self) -> None:
        self.file: asyncio.Queue = asyncio.Queue()
        self.fermee = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"retry: 1000\n\n"
        while (trame := await self.file.get()) is not FIN:
            if trame is COUPURE:
                raise httpx.ReadError("ligne coupée")
            # En deux morceaux : un réseau ne respecte pas les trames.
            milieu = len(trame) // 2
            yield trame[:milieu]
            yield trame[milieu:]

    async def aclose(self) -> None:
        self.fermee = True


class FauxAtelier(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requetes: list[tuple[str, object]] = []  # (route, `depuis` ou corps), dans l'ordre d'arrivée
        self.statuts: dict[str, int] = {}  # par route, ce qu'elle refuse
        self.panne: dict[str, Exception] = {}
        self.lignes: list[_Ligne] = []
        self.rang = 1_000_000
        self.depart = self.rang
        self.journal: list[dict] = []
        self.perdu = 0
        self.tour = False
        self.interrompu = False
        self.arret_lent = False  # l'arrêt ne rend la fin du tour qu'à `finir`
        self.file: list[tuple[str, str]] = []
        self.numero = 0
        self.porte = asyncio.Event()  # fermée, un message reste sans réponse
        self.porte.set()

    # -- les routes ---------------------------------------------------------------------------------------------------

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        methode, chemin = request.method, request.url.path
        route = {
            ("GET", "/v1/acces/live"): "live",
            ("POST", "/v1/acces/message"): "message",
            ("POST", "/v1/acces/interrompre"): "interrompre",
        }.get((methode, chemin))
        assert route, f"le service n'appelle que ses trois routes, pas {methode} {chemin}"
        if request.headers.get("authorization") != f"Bearer {ACCES}":
            return httpx.Response(401, json={"detail": "accès inconnu"})
        corps = json.loads(await request.aread() or b"null")
        depuis = request.url.params.get("depuis")
        self.requetes.append((route, corps if route == "message" else depuis))
        if route in self.panne:
            raise self.panne[route]
        if route in self.statuts:
            return httpx.Response(self.statuts[route], json={"detail": "refusé"})
        if route == "live":
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, stream=self._souscrire(depuis)
            )
        if route == "interrompre":
            self._interrompre()
            return httpx.Response(200, json={"interrompu": True})
        await self.porte.wait()
        return httpx.Response(200, json=self._recevoir(corps["texte"].strip()))

    def _souscrire(self, depuis: str | None) -> _Ligne:
        ligne = _Ligne()
        if depuis is not None:
            rang = int(depuis)
            if rang < self.perdu or 0 < rang < self.depart:
                ligne.file.put_nowait(self._trame({**CHAMPS, "kind": "systeme", "cause": "relire"}))
            else:
                for ev in self.journal:
                    if ev["seq"] > rang:
                        ligne.file.put_nowait(self._trame(ev))
        self.lignes.append(ligne)
        return ligne

    def _recevoir(self, texte: str) -> dict:
        self.numero += 1
        identifiant = f"message-{self.numero}"
        if self.tour:
            self.file.append((identifiant, texte))
            self.publier("systeme", cause="message_en_file", text=texte, tool_id=identifiant)
            return {"etat": "en_file", "message_id": identifiant}
        self.ouvrir_un_tour(texte, identifiant)
        return {"etat": "parti", "message_id": ""}

    def _interrompre(self) -> None:
        if self.tour:
            self.interrompu = True
            if not self.arret_lent:
                self.finir()

    # -- le flux ------------------------------------------------------------------------------------------------------

    def publier(self, kind: str, **champs) -> None:
        self.rang += 1
        ev = {**CHAMPS, "kind": kind, **champs, "seq": self.rang}
        if kind != "heartbeat":
            self._retenir(ev)
        self._envoyer(self._trame(ev))

    def _retenir(self, ev: dict) -> None:
        if ev["cause"] == "message_parti" and self.journal:
            self.perdu = self.journal[-1]["seq"]
            self.journal.clear()
        if ev["kind"] in ("texte", "outil_debut") and ev["raw_type"] not in FRAGMENTS:
            self.journal = [e for e in self.journal if e["raw_type"] not in FRAGMENTS]
        self.journal.append(ev)

    def _envoyer(self, trame: object) -> None:
        for ligne in self.lignes:
            if not ligne.fermee:
                ligne.file.put_nowait(trame)

    @staticmethod
    def _trame(ev: dict) -> bytes:
        rang = f"id: {ev['seq']}\n" if ev["seq"] else ""
        return f"{rang}event: {ev['kind']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n".encode()

    def battement(self) -> None:
        self._envoyer(b"event: battement\ndata: {}\n\n")

    def couper_la_ligne(self) -> None:
        self._envoyer(COUPURE)

    def clore_la_ligne(self) -> None:
        self._envoyer(FIN)

    def redemarrer(self) -> None:
        """Tous les numéros d'avant sont dépassés, le journal est vide."""
        self.journal.clear()
        self.rang = self.depart = self.rang + 1_000_000
        self.couper_la_ligne()

    # -- le tour ------------------------------------------------------------------------------------------------------

    def ouvrir_un_tour(self, texte: str, identifiant: str = "a-l-ecran") -> None:
        self.tour = True
        self.publier("systeme", cause="message_parti", text=texte, tool_id=identifiant)

    def penser(self, texte: str) -> None:
        self.publier("texte", text=texte, raw_type="thinking_delta")
        self.publier("texte", text=texte, raw_type="thinking")
        self.publier("outil_fin", raw_type="content_block_stop")

    def ecrire(self, *fragments: str) -> None:
        """Des morceaux du bloc de texte en cours."""
        for fragment in fragments:
            self.publier("texte", text=fragment, raw_type="content_block_delta")

    def finir_le_bloc(self, entier: str) -> None:
        self.publier("texte", text=entier, raw_type="assistant")
        self.publier("outil_fin", raw_type="content_block_stop")

    def repondre(self, texte: str) -> None:
        """Un bloc de texte complet, mot à mot."""
        self.ecrire(*texte.replace(" ", " \0").split("\0"))
        self.finir_le_bloc(texte)

    def outil(self, nom: str, identifiant: str = "outil-1", **entree) -> None:
        """L'outil est annoncé deux fois, comme par le CLI : à son début, puis en entier."""
        self.publier("outil_debut", tool=nom, tool_id=identifiant, text="{}", raw_type="content_block_start")
        self.publier("outil_debut", text="{", raw_type="input_json_delta")
        entree_json = json.dumps(entree, ensure_ascii=False)
        self.publier("outil_debut", tool=nom, tool_id=identifiant, text=entree_json, raw_type="assistant")
        self.publier("outil_fin", raw_type="content_block_stop")

    def resultat(self, identifiant: str = "outil-1") -> None:
        self.publier("outil_fin", tool_id=identifiant, text="le résultat.", raw_type="tool_result")

    def ecrire_a_l_ecran(self, texte: str) -> None:
        """Quelqu'un écrit pendant un tour : son message attend comme les nôtres."""
        assert self.tour
        self._recevoir(texte)

    def retirer_de_la_file(self) -> None:
        identifiant, _ = self.file.pop(0)
        self.publier("systeme", cause="message_retire", tool_id=identifiant)

    def prendre_en_plein_tour(self) -> None:
        """Entre deux outils, l'agent lit le message qui attendait : le tour continue avec lui."""
        identifiant, texte = self.file.pop(0)
        self.publier(
            "systeme", cause="message_suivant", text=texte, tool_id=identifiant, raw_type="pendant_le_tour"
        )

    def _demande(self, outil: str, arguments: dict, identifiant: str) -> str:
        genre = "question" if outil == "AskUserQuestion" else "autorisation"
        demande = {
            "request_id": identifiant,
            "session_id": "conversation-1",
            "outil": outil,
            "arguments": arguments,
            "affichage": outil,
            "description": "",
            "raison": "",
            "raison_type": "",
            "suggestions": [],
            "tool_use_id": "outil-1",
            "posee_le": "2026-01-05T10:00:00+00:00",
            "vive": True,
            "veille": False,
            "genre": genre,
        }
        return json.dumps(demande, ensure_ascii=False)

    def demander_l_accord(self, outil: str, identifiant: str = "demande-1", **arguments) -> None:
        texte = self._demande(outil, arguments, identifiant)
        self.publier("decision_attendue", tool=outil, tool_id=identifiant, text=texte)

    def endormir(self, outil: str, identifiant: str = "demande-1", **arguments) -> None:
        """Personne n'a répondu : la question reste posée, et le tour s'arrête."""
        texte = self._demande(outil, arguments, identifiant)
        self.publier("systeme", cause="veille", tool=outil, tool_id=identifiant, text=texte)
        self.tour = False
        self.publier("fin", cause="veille")

    def repondre_a_l_endormie(self, outil: str, identifiant: str = "demande-1") -> None:
        """La réponse donnée à l'écran est publiée, puis relance l'agent."""
        self.rendre_la_decision(outil, identifiant)
        self.publier(
            "systeme", cause="message_systeme", text="Reprise : l'agent repart là où il attendait votre réponse."
        )
        self.ouvrir_un_tour("[Atelier] Tu attendais l'accord de la personne pour : WebSearch — actus. Elle l'a accordé.")

    def rendre_la_decision(self, outil: str, identifiant: str = "demande-1", cause: str = "allow") -> None:
        self.publier("decision_rendue", tool=outil, tool_id=identifiant, cause=cause)

    def finir(self, texte: str = "") -> None:
        """La ligne `result` : le tour se termine, ou enchaîne sur le message qui attend."""
        if texte:
            self.publier("texte", text=texte, raw_type="result_text")
        interrompu, self.interrompu = self.interrompu, False
        if self.file:
            if interrompu:
                self.publier("systeme", cause="interrompu")
            identifiant, suivant = self.file.pop(0)
            self.publier("systeme", cause="message_suivant", text=suivant, tool_id=identifiant)
            return
        self.tour = False
        self.publier("fin", cause="interrompu" if interrompu else "success", raw_type="result")

    def echouer(self, cause: str) -> None:
        self.tour = False
        self.publier("erreur", cause=cause, raw_type="result")

    # -- ce que l'essai regarde ---------------------------------------------------------------------------------------

    @property
    def messages(self) -> list[str]:
        return [corps["texte"] for route, corps in self.requetes if route == "message"]

    @property
    def notes(self) -> list[str]:
        return [corps["note"] for route, corps in self.requetes if route == "message"]

    @property
    def actions(self) -> list[str]:
        """Les demandes faites, abonnements à part : le texte envoyé, ou « (interrompre) »."""
        return [
            corps["texte"] if route == "message" else "(interrompre)"
            for route, corps in self.requetes
            if route != "live"
        ]
