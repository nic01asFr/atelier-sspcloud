"""Parler et dicter depuis la page : `/v1/voix`.

La page parle `voix/1` ; l'Atelier relaie au service sans lire. Il lui remet, pour un échange, l'accès à la seule
conversation dont il s'agit (`acces_conversation`), et le reprend à la fin, quoi qu'il arrive. La page ne voit ni cet
accès, ni le jeton du service.

Fermetures lues par la page : 4401 session finie, 4403 refusé, 4409 remplacé par un échange plus récent, 1011 voix
injoignable ou ligne rompue. Tout échange est donc accepté d'abord : refusé avant, un navigateur ne lit que 1006. Et le
serveur coupe une poignée de main de plus de 10 s, moins que ce que le service peut mettre à rendre sa place.
"""

from __future__ import annotations

import contextlib
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from mcp_gateway.atelier.assistant_projet import est_du_projet
from mcp_gateway.atelier.auth import ENTETE_INTERFACE
from mcp_gateway.atelier.commandes.profils import est_de_l_assistant
from mcp_gateway.atelier.relais_ws import (
    FERME_AMONT_INJOIGNABLE,
    FERME_ORIGINE_REFUSEE,
    refus_websocket,
    relayer,
)
from mcp_gateway.atelier.voix import FERME_REMPLACE, ServiceVoix, UnSeulEchange
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME
from mcp_gateway.auth import bearer_from_header

FERMETURE_S = 2.0  # une page disparue ne rend pas la fermeture : son retour n'attend pas plus


class Preparer(BaseModel):
    session_id: str


def _verifier_l_assistant(store: Any, session_id: str) -> None:
    """On ne parle qu'à un Assistant, et jamais dans la conversation d'un agent lancé : son lanceur y attend la fin."""
    rec = store.get(session_id)
    if rec is None:
        raise HTTPException(404, "Conversation introuvable")
    if rec.lance_par or not (est_de_l_assistant(store, rec) or est_du_projet(store.settings, rec)):
        raise HTTPException(409, "Parler s'adresse à l'Assistant du projet")
    if rec.state == "archived":
        raise HTTPException(409, "Cette conversation est rangée")


async def _refuser(websocket: WebSocket, code: int, phrase: str = "") -> None:
    with contextlib.suppress(Exception):  # la page est partie entre-temps
        if phrase:
            await websocket.send_text(json.dumps({"type": "erreur", "code": "refuse", "phrase": phrase}))
        await websocket.close(code)


def construire_le_routeur(app: Any) -> APIRouter:
    router = APIRouter(prefix="/v1/voix")
    store, acces = app.state.store, app.state.acces_conversation
    service: ServiceVoix = app.state.voix
    echanges = UnSeulEchange()

    def la_personne(request: Request) -> str:
        return app.state.auth.check_api(
            bearer_from_header(request.headers.get("authorization")),
            request.cookies.get(COOKIE_NAME),
            request.headers.get(ENTETE_INTERFACE) == "1",
        )

    async def relayer_un_echange(websocket: WebSocket, session_id: str = "") -> None:
        if not service.installe:
            await _refuser(websocket, FERME_AMONT_INJOIGNABLE)
            return
        async with echanges.prendre() as arret:
            if not arret.done():
                async with service.occuper(arret):
                    jeton = acces.ouvrir(session_id) if session_id else ""
                    try:
                        await relayer(
                            websocket,
                            service.echange,
                            entetes=service.entetes(jeton),
                            journal="voix",
                            arret=arret,
                            fermeture_s=FERMETURE_S,
                            par_le_proxy=False,
                            code_rompu=FERME_AMONT_INJOIGNABLE,  # la page revient d'elle-même
                        )
                    finally:
                        acces.fermer(jeton)
                return
        await _refuser(websocket, FERME_REMPLACE)

    @router.get("/etat")
    async def etat(_qui: str = Depends(la_personne)) -> dict[str, bool]:
        return await service.etat()

    @router.post("/preparer")
    def preparer(corps: Preparer, _qui: str = Depends(la_personne)) -> dict[str, bool]:
        """Réveille l'agent pendant que la page ouvre le micro. `reveille` faux : il travaille, ou n'a pas pu l'être."""
        _verifier_l_assistant(store, corps.session_id)
        try:
            return {"ok": True, "reveille": store.reveiller(corps.session_id)}
        except KeyError:
            raise HTTPException(404, "Conversation introuvable") from None

    @router.websocket("/conversation/{session_id}")
    async def conversation(websocket: WebSocket, session_id: str) -> None:
        await websocket.accept()
        if (code := refus_websocket(websocket)) is not None:
            await _refuser(websocket, code)
            return
        try:
            await run_in_threadpool(_verifier_l_assistant, store, session_id)
        except HTTPException as refus:
            await _refuser(websocket, FERME_ORIGINE_REFUSEE, str(refus.detail))
            return
        await relayer_un_echange(websocket, session_id)

    @router.websocket("/dictee")
    async def dictee(websocket: WebSocket) -> None:
        await websocket.accept()
        if (code := refus_websocket(websocket)) is not None:
            await _refuser(websocket, code)
            return
        await relayer_un_echange(websocket)

    return router


def enregistrer_la_voix(app: Any) -> None:
    """Après `enregistrer_l_acces`, qui tient les accès."""
    app.state.voix = ServiceVoix(app.state.settings.voix_url, app.state.settings.voix_jeton)
    app.include_router(construire_le_routeur(app))


__all__ = ["enregistrer_la_voix"]
