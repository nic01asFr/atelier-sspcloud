"""Les vues qu'un service publie, déposées dans « À valider » : le texte, le dépôt, et la mise à jour.

Une proposition est figée au dépôt, alors que la règle du jeton (`apps/descripteur.jeton_du_connecteur`) et l'adresse
du connecteur peuvent changer ensuite. Sans mise à jour, la personne accepterait une déclaration périmée, puis irait la
corriger à la main : les propositions du 24/12/2026 demandaient encore un secret à part, un jour où le jeton du
connecteur suffisait. Au démarrage, `reprendre_les_propositions` recalcule donc celles qui attendent.

Rien n'est accepté ici : une proposition périmée est écartée, avec son motif, et la bonne attend la personne à sa place.
"""

from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import urlsplit

from mcp_gateway.atelier.apps.descripteur import JETON_DU_CONNECTEUR, jeton_du_connecteur, reference_du_secret
from mcp_gateway.atelier.commandes.a_valider import REFUSEE, ErreurAValider, FileAValider, Proposition

log = logging.getLogger("atelier.commandes.vues_proposees")

MODIFIER = "atelier_connecteur_modifier"
CLE_ATELIER = "atelier"
ACTEUR = "atelier"


def _prefixe(connecteur: str) -> str:
    return f"descripteur|{connecteur}|"


def _resume(nom: str, titres: str, secrets_a_creer: list[str], jeton_repris: list[str]) -> str:
    resume = f"{nom} propose d'ouvrir {titres} dans le panneau. Accepter pose la déclaration de ses vues."
    if jeton_repris:
        resume += (
            f" Le jeton de {nom} suffit, rien d'autre à créer : s'il ne l'a pas encore, donnez-le-lui"
            " (Connecteurs > « Accorder un secret »)."
        )
    if secrets_a_creer:
        resume += (
            " Avant d'ouvrir, créez le secret (Réglages > Secrets, pour « Bureaux et applications ») : "
            + " ; ".join(secrets_a_creer)
            + "."
        )
    return resume


def deposer_les_vues(file: FileAValider, nom: str, cle: dict[str, Any], *, acteur: str) -> Proposition:
    """Dépose la clé `atelier` d'un connecteur ; la proposition d'avant pour ce connecteur, si elle diffère, est écartée."""
    vues = cle["vues"]
    titres = ", ".join(str(v.get("titre") or v["nom"]) for v in vues)
    secrets_a_creer = [
        reference_du_secret(nom, v["nom"]) + (" (utilisateur:motdepasse)" if v["jeton"].get("schema") == "basic" else "")
        for v in vues
        if "jeton" in v and v["jeton"]["depuis"] != JETON_DU_CONNECTEUR
    ]
    jeton_repris = [v["nom"] for v in vues if v.get("jeton", {}).get("depuis") == JETON_DU_CONNECTEUR]
    proposition = file.deposer(
        "creation",
        f"{nom} : ouvrir {titres} dans le panneau",
        _resume(nom, titres, secrets_a_creer, jeton_repris),
        acteur=acteur,
        detail={
            "connecteur": nom,
            "vues": [{"nom": v["nom"], "genre": v["genre"], "amont": v["amont"]} for v in vues],
            "secrets": secrets_a_creer,
            "jeton_du_connecteur": jeton_repris,
        },
        action={"commande": MODIFIER, "arguments": {"nom": nom, CLE_ATELIER: cle}},
        empreinte=_prefixe(nom) + json.dumps(cle, sort_keys=True),
    )
    for ancienne in file.lister(source="creation"):
        if ancienne.id != proposition.id and ancienne.empreinte.startswith(_prefixe(nom)):
            try:
                file.trancher(ancienne.id, REFUSEE, par=ACTEUR, motif=f"remplacée par {proposition.id}, à jour")
            except ErreurAValider:  # la personne vient de trancher : sa décision l'emporte
                pass
    return proposition


def _a_jour(nom: str, url: str, cle: dict[str, Any]) -> dict[str, Any] | None:
    """La clé avec la règle du jeton d'aujourd'hui, ou `None` si rien ne change.

    Ne remplace que le secret nommé par l'Atelier lui-même, et seulement si la vue est servie à l'adresse du connecteur.
    """
    nouvelle = json.loads(json.dumps(cle))
    change = False
    connecteur = urlsplit(url)
    for vue in nouvelle.get("vues") or []:
        jeton = vue.get("jeton") or {}
        amont = urlsplit(str(vue.get("amont") or ""))
        if (
            jeton.get("depuis") == f"secret:{reference_du_secret(nom, vue['nom'])}"
            and amont.hostname == connecteur.hostname
            and jeton_du_connecteur(url, amont.port, jeton.get("schema"))
        ):
            jeton["depuis"] = JETON_DU_CONNECTEUR
            change = True
    return nouvelle if change else None


def reprendre_les_propositions(file: FileAValider, connecteurs: dict[str, dict[str, Any]]) -> list[str]:
    """Remet à jour les propositions de vues en attente ; rend les connecteurs concernés.

    `connecteurs` est le pool, par nom. Un connecteur absent, ou déjà déclaré, garde sa proposition telle quelle.
    """
    repris: list[str] = []
    for p in file.lister(source="creation"):
        arguments = (p.action or {}).get("arguments") or {}
        nom, cle = str(arguments.get("nom") or ""), arguments.get(CLE_ATELIER)
        cfg = connecteurs.get(nom)
        if not nom or not p.empreinte.startswith(_prefixe(nom)) or not isinstance(cle, dict) or not cfg:
            continue
        if not cfg.get("url") or CLE_ATELIER in cfg:
            continue
        try:
            nouvelle = _a_jour(nom, str(cfg["url"]), cle)
        except (KeyError, TypeError, ValueError) as exc:
            log.warning("proposition %s laissée telle quelle : %s", p.id, exc)
            continue
        if nouvelle is not None:
            deposer_les_vues(file, nom, nouvelle, acteur=p.acteur)
            repris.append(nom)
    return repris


__all__ = ["deposer_les_vues", "reprendre_les_propositions"]
