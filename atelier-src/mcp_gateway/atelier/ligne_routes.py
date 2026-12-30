"""Régler la ligne téléphonique : l'adresse du relais, son jeton, les SMS et les appels.

Lire est ouvert à qui a la clé ; écrire, à la personne seule, depuis
l'interface : un agent lit la clé du propriétaire, et ne doit pouvoir ni ouvrir
la ligne, ni la détourner vers un autre relais, ni faire décrocher un appel. Le
jeton part une fois et ne revient jamais ; la clé de liaison du téléphone se
montre une fois, à sa création.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from mcp_gateway.atelier import acces_du_telephone, ce_qui_attend, ligne_sms
from mcp_gateway.atelier.appels import AppelRefuse, Appels
from mcp_gateway.atelier.auth import ENTETE_INTERFACE
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME
from mcp_gateway.auth import bearer_from_header

SANS_ADRESSE = "Le service voix n'a pas d'adresse publique : le téléphone ne pourrait pas le joindre (ATELIER_VOIX_TELEPHONE)."


class CorpsDeLaLigne(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sms: bool | None = None
    appels: bool | None = None
    adresse: str | None = None
    jeton: str | None = None


def _noter(app: Any, action: str, objet: str = "sms", **details: Any) -> None:
    """Une ligne au journal unique : jamais le jeton, seulement qu'il a été donné."""
    journal = getattr(app.state, "journal_unique", None)
    if journal is None:
        return
    from mcp_gateway.atelier.commandes.journal import Evenement, nouvel_identifiant

    try:
        journal.ecrire(
            Evenement(
                id=nouvel_identifiant(),
                source="commande",
                acteur="personne",
                objet={"type": "ligne", "id": objet},
                action={"commande": action, "origine": "interface", "arguments": details},
                resultat="fait",
            )
        )
    except OSError:
        pass


def construire_le_routeur(app: Any) -> APIRouter:
    router = APIRouter(prefix="/v1/ligne")
    settings = app.state.settings
    ligne: ligne_sms.LigneSMS = app.state.ligne
    appels: Appels = app.state.appels

    def proprietaire(request: Request, authorization: Annotated[str | None, Header()] = None) -> str:
        return app.state.auth.check_api(
            bearer_from_header(authorization),
            request.cookies.get(COOKIE_NAME),
            request.headers.get(ENTETE_INTERFACE) == "1",
        )

    def personne(qui: str = Depends(proprietaire)) -> None:
        if qui != "session":
            raise HTTPException(403, "La ligne téléphonique se règle par la personne, depuis l'interface.")

    def etat() -> dict[str, Any]:
        return {
            **ligne_sms.lire_les_reglages(settings),
            "jeton_present": bool(ligne_sms.lire_le_jeton(settings)),
            **ligne.etat(),
            "appels": appels.etat(),
        }

    @router.get("")
    def lire(_qui: str = Depends(proprietaire)) -> dict[str, Any]:
        return etat()

    @router.put("")
    def regler(corps: CorpsDeLaLigne, _: None = Depends(personne)) -> dict[str, Any]:
        avant = ligne_sms.lire_les_reglages(settings)
        apres = dict(avant)
        try:
            if corps.adresse is not None:
                apres["adresse"] = ligne_sms.adresse_valide(corps.adresse)
            jeton = ligne_sms.jeton_valide(corps.jeton) if corps.jeton is not None else ""
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        garde = ligne_sms.lire_le_jeton(settings)
        if garde and not jeton and apres["adresse"] != avant["adresse"]:
            raise HTTPException(422, "Nouvelle adresse : redonnez aussi le jeton, l'ancien n'est pas envoyé à un autre relais.")
        if corps.sms is not None:
            apres["sms"] = corps.sms
            apres["appels"] = apres["appels"] and corps.sms
        if apres["sms"] and not (apres["adresse"] and (jeton or garde)):
            raise HTTPException(422, "Il faut l'adresse du relais et son jeton avant d'ouvrir les SMS.")
        if corps.appels is not None:
            apres["appels"] = corps.appels
        if corps.appels:
            if not apres["sms"]:
                raise HTTPException(422, "Il faut ouvrir les SMS avant les appels : ils passent par la même ligne.")
            if not appels.possibles:
                raise HTTPException(422, SANS_ADRESSE)
            if not appels.lie:
                raise HTTPException(422, "Le téléphone n'est pas encore relié : créez son lien et collez-le dans l'application Ligne.")
        if jeton:
            ligne_sms.ecrire_le_jeton(settings, jeton)
        ligne_sms.ecrire_les_reglages(settings, apres)
        _noter(app, "ligne_regler", sms=apres["sms"], appels=apres["appels"], adresse=apres["adresse"], jeton_change=bool(jeton))
        if jeton or apres != avant:
            appels.couper()
        if corps.model_fields_set != {"appels"}:  # la relève repartirait pour rien, et la ligne se dirait fermée 25 s
            ligne.appliquer()
        return etat()

    @router.delete("/jeton")
    def oublier_le_jeton(_: None = Depends(personne)) -> dict[str, Any]:
        """Coupe la ligne et retire le jeton d'ici ; il reste à révoquer sur le relais."""
        ligne_sms.ecrire_les_reglages(settings, {"sms": False})
        ligne_sms.retirer_le_jeton(settings)
        _noter(app, "ligne_oublier_le_jeton")
        appels.couper()
        ligne.appliquer()
        return etat()

    @router.post("/liaison")
    def relier(reponse: Response, _: None = Depends(personne)) -> dict[str, str]:
        """Le lien à coller dans le téléphone, montré cette seule fois. Le refaire remplace la clé d'avant."""
        if not appels.possibles:
            raise HTTPException(409, SANS_ADRESSE)
        reponse.headers["Cache-Control"] = "no-store"
        lien = appels.relier()
        _noter(app, "ligne_relier_le_telephone", "appels")
        return {"lien": lien}

    @router.post("/attente")
    async def attendre_un_appel(_: None = Depends(personne)) -> dict[str, float]:
        """L'appel qui arrive dans les deux minutes sera décroché."""
        voix = await app.state.voix.etat()
        try:
            jusqu_a = await run_in_threadpool(appels.attendre, voix)
        except AppelRefuse as refus:
            raise HTTPException(409, str(refus)) from None
        await run_in_threadpool(_noter, app, "ligne_attendre_un_appel", "appels")
        return {"jusqu_a": jusqu_a}

    @router.delete("/attente", status_code=204)
    def ne_plus_attendre(_: None = Depends(personne)) -> None:
        appels.annuler()
        _noter(app, "ligne_ne_plus_attendre", "appels")

    return router


def enregistrer_la_ligne(app: Any) -> None:
    acces_du_telephone.brancher(app)
    app.state.appels = Appels(app)
    app.state.ligne = ligne_sms.LigneSMS(
        app.state.settings,
        app.state.store,
        ce_qui_attend=lambda: ce_qui_attend.relever(app),
        sur_appel=app.state.appels.prendre,
    )
    app.include_router(construire_le_routeur(app))


__all__ = ["enregistrer_la_ligne"]
