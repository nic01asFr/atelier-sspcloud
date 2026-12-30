"""Ce que le service voix fait d'une conversation : lui écrire, la suivre en direct, l'interrompre.

Seul l'accès remis pour cette conversation ouvre ces routes (`acces_conversation`) : ni la clé du propriétaire, ni le
cookie de l'interface. Et il n'ouvre qu'elles : ni décision, ni réglage, ni autre conversation. La conversation n'est
jamais dans l'adresse, c'est l'accès qui la dit.

Une phrase dite n'est pas la personne : elle n'entre pas dans `messages_humains`, part sans les accords donnés
d'avance, jamais en mode libre, et laisse posée une demande endormie.
"""

from __future__ import annotations

import json
import queue
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from mcp_gateway.atelier.acces_conversation import AccesConversation
from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.events import AtelierEvent
from mcp_gateway.atelier.modes_permission import BYPASS, mode_resolu
from mcp_gateway.auth import bearer_from_header

# À elles deux, moins des 15 s que le service attend entre deux battements.
BATTEMENT_S = 10.0
CONTROLE_S = 1.0  # entre deux regards sur la conversation, et sur l'accès quand rien ne passe


class PhraseDite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texte: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    note: str = Field(default="", max_length=2000)


@dataclass(frozen=True, repr=False)
class _Ouvert:
    jeton: str
    session_id: str


class _Flux(StreamingResponse):
    """Un flux qui rend son abonnement quoi qu'il arrive, même si le client part avant le premier octet."""

    def __init__(self, contenu: AsyncIterator[str], au_terme: Callable[[], None]) -> None:
        super().__init__(contenu, media_type="text/event-stream")
        self._au_terme = au_terme

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._au_terme()


def _mode(app: Any, rec: Any) -> str:
    """Celui de la conversation, sauf le mode libre : un mot mal compris ne doit pas agir sans question."""
    mode, _source = mode_resolu(app.state.settings, rec.cwd, app.state.store.identifiant_claude(rec))
    return "default" if mode == BYPASS else mode


def _deja_la(app: Any, session_id: str) -> list[AtelierEvent]:
    """Ce qui attend déjà : les demandes posées, vives ou endormies, puis la file. Sans numéro, hors de la reprise."""
    harnais = app.state.harness

    def posee(demande: Demande, kind: Any, cause: str = "") -> AtelierEvent:
        return AtelierEvent(
            kind=kind,
            cause=cause,
            session_id=session_id,
            text=json.dumps(demande.to_dict(), ensure_ascii=False),
            tool=demande.outil,
            tool_id=demande.request_id,
        )

    vives = [posee(d, "decision_attendue") for d in harnais.decisions.en_attente(session_id)]
    endormies = [
        posee(d, "systeme", "veille")
        for d in harnais.decisions.orphelines()
        if d.session_id == session_id and d.veille and not d.vive
    ]
    en_file = [
        AtelierEvent(kind="systeme", cause="message_en_file", session_id=session_id, text=m["texte"], tool_id=m["id"])
        for m in harnais.messages.en_attente(session_id)
    ]
    return vives + endormies + en_file


def construire_le_routeur(app: Any) -> APIRouter:
    router = APIRouter(prefix="/v1/acces")
    acces: AccesConversation = app.state.acces_conversation
    store, diffusion = app.state.store, app.state.diffusion

    def la_conversation(session_id: str) -> Any:
        rec = store.get(session_id)
        if rec is None or rec.state == "archived":
            raise HTTPException(410, "la conversation est rangée ou supprimée")
        return rec

    def ouvert(authorization: Annotated[str | None, Header()] = None) -> _Ouvert:
        jeton = bearer_from_header(authorization)
        session_id = acces.conversation(jeton)
        if jeton is None or session_id is None:
            raise HTTPException(401, "accès inconnu, fermé ou périmé")
        la_conversation(session_id)
        return _Ouvert(jeton, session_id)

    @router.post("/message")
    def dire(corps: PhraseDite, ici: _Ouvert = Depends(ouvert)) -> dict[str, str]:
        """`parti` : la phrase ouvre un tour. `en_file` : un tour travaille, l'agent la lira à la prochaine étape."""
        if not acces.compter_un_message(ici.jeton):
            raise HTTPException(429, "trop de messages en une minute")
        try:
            identifiant = store.envoyer(
                ici.session_id,
                corps.texte,
                note=corps.note,
                mode=_mode(app, la_conversation(ici.session_id)),
                garder_la_demande=True,
            )
        except KeyError:
            raise HTTPException(410, "la conversation est rangée ou supprimée") from None
        return {"etat": "en_file" if identifiant else "parti", "message_id": identifiant}

    @router.post("/interrompre")
    def interrompre(ici: _Ouvert = Depends(ouvert)) -> dict[str, bool]:
        """Arrête la réponse en cours. Sans tour, rien ne bouge : une demande endormie reste posée."""
        try:
            _rec, arrete = store.interrompre(ici.session_id, doux=True, seulement_un_tour=True)
        except KeyError:
            raise HTTPException(410, "la conversation est rangée ou supprimée") from None
        return {"interrompu": arrete}

    @router.get("/live")
    def suivre(ici: _Ouvert = Depends(ouvert), depuis: int | None = None) -> StreamingResponse:
        """Le flux en direct, comme celui de l'écran ; il finit avec l'accès ou la conversation.

        Abonné ici, avant que les en-têtes ne partent : un message envoyé dès la réponse ne perd aucun événement.
        """
        session_id = ici.session_id
        file = diffusion.souscrire(session_id, depuis)
        try:
            deja_la = _deja_la(app, session_id)
        except BaseException:
            diffusion.resilier(session_id, file)
            raise

        def toujours_la() -> bool:
            rec = store.get(session_id)
            return rec is not None and rec.state != "archived"

        def suivant() -> AtelierEvent | None:
            try:
                return file.get(timeout=CONTROLE_S)
            except queue.Empty:
                return None

        async def trames() -> AsyncIterator[str]:
            yield "retry: 1000\n\n"
            if depuis is None:
                for ev in deja_la:
                    yield ev.as_sse()
            ecrit = controle = time.monotonic()
            while True:
                ev = await run_in_threadpool(suivant)
                if acces.conversation(ici.jeton) is None:
                    return
                maintenant = time.monotonic()
                if ev is None or maintenant - controle >= CONTROLE_S:  # celui-ci lit le disque
                    if not await run_in_threadpool(toujours_la):
                        return
                    controle = maintenant
                if ev is not None:
                    yield ev.as_sse()
                    if ev.cause == "relire":  # ce qui manque ne reviendra pas : l'état du moment en tient lieu
                        for attend in deja_la:
                            yield attend.as_sse()
                elif maintenant - ecrit < BATTEMENT_S:
                    continue
                else:
                    yield "event: battement\ndata: {}\n\n"
                ecrit = maintenant

        return _Flux(trames(), lambda: diffusion.resilier(session_id, file))

    return router


def enregistrer_l_acces(app: Any) -> None:
    app.state.acces_conversation = AccesConversation()
    app.include_router(construire_le_routeur(app))


__all__ = ["enregistrer_l_acces"]
