"""Lancer un agent du Pilote avec des valeurs (docs/vision/agents-parametres.md, §4.2).

Une seule fonction, `lancer_l_agent`, que la commande `atelier_agent_lancer`
appelle et que l'étape `agent` des compositions appellera (lot 2) :

1. lire l'agent dans le Pilote : un agent du Pilote, dédié à un projet ;
2. vérifier les valeurs contre ses paramètres, champs inconnus refusés ;
3. remplir la consigne ;
4. tenir son budget (lancements par jour, pause) d'après le registre des
   lancements de l'Atelier, quel que soit le chemin d'arrivée ;
5. vérifier que son modèle est servi : refuser plutôt que remplacer ;
6. lancer par le lanceur de l'Atelier, avec sa durée.

Pas de branche par défaut : l'agent travaille dans le dossier du projet, dont
il lui faut les fichiers non suivis (point ouvert n° 1 de la note). Un tir du
Pilote (cron, son « Lancer ») apporte la sienne, avec ce que wikichat a tiré de
la définition (`reglages_du_pilote`).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.agents_parametres import RegistreDesParametres, remplir
from mcp_gateway.atelier.commandes.agents import definition_du_pilote
from mcp_gateway.atelier.commandes.creations import services_de
from mcp_gateway.atelier.commandes.modele import Refus
from mcp_gateway.atelier.fournisseurs import modele_sspcloud_nu
from mcp_gateway.atelier.models_catalog import modeles_de_l_api, modeles_des_fournisseurs
from mcp_gateway.compositions.entrees import EntreesInvalides, valider_les_entrees

ALIAS = ("", "sonnet", "opus", "haiku")


class HorsDuChemin(Refus):
    """L'agent ne se lance pas par cette voie : inconnu du Pilote, sans projet, ou Pilote muet.

    Seul ce refus laisse un appelant (cron, « Lancer » de la vue Agents) reprendre
    son chemin d'avant ; un refus ordinaire (valeurs, budget, modèle) ne se
    contourne jamais.
    """


def origine_de(ident: str) -> str:
    return f"agent:{ident}"


def modele_servi(settings: Any, modele: str) -> tuple[bool, str]:
    """(accepté, avertissement). Une liste illisible n'est pas un refus."""
    modele = (modele or "").strip()
    if modele in ALIAS:
        return True, ""
    try:
        servis = list(modeles_de_l_api(settings, en_direct=True))
        servis += [mid for mid, _ in modeles_des_fournisseurs(settings, en_direct=True)]
    except Exception:  # noqa: BLE001 — la passerelle muette : on lance, on le dit
        servis = []
    if not servis:
        return True, f"liste des modèles illisible : {modele} non vérifié"
    connus = {m for m in servis} | {modele_sspcloud_nu(m) for m in servis}
    if modele in connus or modele_sspcloud_nu(modele) in connus:
        return True, ""
    return False, ""


async def _agents_du_pilote(app: Any) -> list[dict[str, Any]]:
    acces = services_de(app).pilote
    if acces is None:
        raise HorsDuChemin("le Pilote de wikichat n'est pas joignable ici : aucun agent ne peut être lancé")
    try:
        donnees = await acces.lire()
    except Exception as exc:  # noqa: BLE001
        raise HorsDuChemin(f"Pilote de wikichat illisible : {type(exc).__name__}: {exc}") from None
    agents = (donnees.get("agents") if isinstance(donnees, dict) else None) or []
    return [a for a in agents if isinstance(a, dict)]


async def _agent_du_pilote(app: Any, ident: str) -> dict[str, Any]:
    for a in await _agents_du_pilote(app):
        if str(a.get("id") or "") == ident:
            return a
    raise HorsDuChemin(f"agent inconnu : {ident}")


async def agents_declares(app: Any) -> list[dict[str, Any]]:
    """Les agents dédiés à un projet, pour la liste des projets et leur fiche ; sans leur consigne."""
    settings = app.state.settings
    registre = RegistreDesParametres(settings)
    sortie = []
    for brut in await _agents_du_pilote(app):
        d = definition_du_pilote(brut)
        try:
            projet = _projet_de(settings, d["dossier"])
            parametres = registre.lire(d["id"]).get("parametres")
        except Refus:
            continue  # sans projet, ou d'un nom que l'Atelier ne lance pas
        sortie.append(
            {
                **{cle: d[cle] for cle in ("id", "nom", "description", "horaire", "actif")},
                "projet": projet,
                "parametres": parametres or None,
            }
        )
    return sortie


def _projet_de(settings: Any, dossier: str) -> str:
    try:
        parties = Path(dossier).resolve().relative_to(Path(settings.projects_dir).resolve()).parts
    except (ValueError, OSError):
        parties = ()
    if not dossier or not parties:
        raise HorsDuChemin("pas encore : un agent sans projet ne se lance pas par cette voie")
    return parties[0]


def _quand(texte: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(texte)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _tenir_le_budget(lanceur: Any, ident: str, budget: dict[str, Any]) -> None:
    origine = origine_de(ident)
    # `lister` filtre par préfixe : `agent:x` couvrirait `agent:x-2`.
    passes = [l for l in lanceur.lister(origine=origine, limite=500) if l.origine == origine]
    maintenant = datetime.now(timezone.utc)
    par_jour = budget.get("par_jour")
    if isinstance(par_jour, int):
        aujourd_hui = maintenant.date().isoformat()
        du_jour = [l for l in passes if (l.cree_le or "")[:10] == aujourd_hui]
        if len(du_jour) >= par_jour:
            raise Refus(f"{ident} a atteint ses {par_jour} lancements par jour : réessayez demain (UTC)")
    pause = budget.get("pause_s")
    moments = [m for m in (_quand(l.cree_le) for l in passes) if m is not None]
    if isinstance(pause, int) and moments:
        ecoule = (maintenant - max(moments)).total_seconds()
        if ecoule < pause:
            raise Refus(f"{ident} est en pause entre deux lancements : réessayez dans {int(pause - ecoule) + 1} s")


# Ce que la personne demande cette fois : après la consigne de l'agent, qui reste son rôle.
TITRE_DE_LA_PRECISION = "--- Demande pour cette conversation ---"


async def preparer_le_lancement(
    app: Any, ident: str, valeurs: Any, *, exiger_actif: bool = False, precision: str = ""
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """La demande au lanceur, l'avertissement sur le modèle et le budget ; `Refus` sinon.

    `precision` : la demande propre à cette conversation, ajoutée telle quelle
    après la consigne remplie. Seule la commande `atelier_agent_lancer`, dont la
    personne voit l'aperçu, en porte une : ni jeton, ni composition, ni horaire.

    `exiger_actif` : sans aperçu confirmé (une étape de composition), seul un
    agent que la personne a activé part.
    """
    settings = app.state.settings
    definition = definition_du_pilote(await _agent_du_pilote(app, ident))
    if exiger_actif and not definition.get("actif"):
        raise Refus(f"{ident} n'est pas activé : seule la personne peut l'activer pour qu'une composition le lance")
    projet = _projet_de(settings, definition["dossier"])
    propre = RegistreDesParametres(settings).lire(ident)
    schema = propre.get("parametres") or {}
    try:
        remplies = valider_les_entrees(schema, valeurs if valeurs is not None else {}, inconnus_refuses=True, strict=True)
    except EntreesInvalides as exc:
        raise Refus(str(exc)) from None
    consigne = remplir(definition["consigne"], schema, remplies)
    lanceur = getattr(app.state, "lancements", None)
    if lanceur is None:
        raise Refus("le lanceur de l'Atelier n'est pas disponible")
    _tenir_le_budget(lanceur, ident, definition["budget"])
    modele = definition["modele"]
    accepte, avertissement = await asyncio.to_thread(modele_servi, settings, modele)
    if not accepte:
        raise Refus(f"le modèle {modele} n'est pas servi : choisissez-en un autre ({ident})")
    demande: dict[str, Any] = {
        "projet": projet,
        "message": consigne,
        "nom": ident,
        "modele": modele,
        "outils": list(definition["outils"]),
    }
    precision = precision.strip()
    if precision:
        demande["message"] = f"{consigne.rstrip()}\n\n{TITRE_DE_LA_PRECISION}\n{precision}"
        demande["titre"] = precision.splitlines()[0][:80]
    if propre.get("profils"):
        demande["profils"] = list(propre["profils"])
    duree_min = propre.get("duree_min")
    if isinstance(duree_min, int):
        demande["plafonds"] = {"duree_s": duree_min * 60}
    return demande, avertissement, definition["budget"]


async def lancer_l_agent(
    app: Any,
    ident: str,
    valeurs: Any,
    *,
    acteur: str,
    demandeur: str = "",
    exiger_actif: bool = False,
    branche: str = "",
    reglages_du_pilote: dict[str, Any] | None = None,
    precision: str = "",
    supervise: bool = False,
) -> Any:
    """Le `Lancement` d'un agent du Pilote, valeurs vérifiées ; `Refus` sinon.

    `branche` : celle qu'un tir planifié du Pilote a choisie (J-b3) ; sans elle,
    l'agent travaille dans le dossier du projet.

    `reglages_du_pilote` : ce que wikichat a résolu de la définition du trigger
    et que l'Atelier ne sait pas relire — les outils en lecture seule
    (`expandTools` : le Pilote ne montre que la sélection grossière des
    serveurs), le mode, l'identité wikichat, et la durée quand l'agent n'en
    déclare pas. La consigne, le modèle, le budget et `duree_min` restent ceux
    de l'Atelier.

    `precision` : voir `preparer_le_lancement`. `supervise` : ses demandes
    d'autorisation sont posées, au lieu d'être refusées.
    """
    demande, avertissement, budget = await preparer_le_lancement(
        app, ident, valeurs, exiger_actif=exiger_actif, precision=precision
    )
    if supervise:
        demande["supervise"] = True
    if branche:
        demande["branche"] = branche
    for cle, valeur in (reglages_du_pilote or {}).items():
        if cle in ("nom", "outils", "mode", "mode_de_la_definition") and valeur not in (None, "", []):
            demande[cle] = valeur
        elif cle == "plafonds" and isinstance(valeur, dict) and "plafonds" not in demande:
            demande["plafonds"] = dict(valeur)
    # Revérifié sans attente avant de lancer : un lancement concurrent, entré
    # pendant la vérification du modèle, compte. `lancer` est synchrone.
    _tenir_le_budget(app.state.lancements, ident, budget)
    lancement = app.state.lancements.lancer(
        demande, acteur=acteur, origine=origine_de(ident), exiger_duree=False, demandeur=demandeur
    )
    if avertissement:
        lancement.avertissements.append(avertissement)
    return lancement


__all__ = ["HorsDuChemin", "agents_declares", "lancer_l_agent", "modele_servi", "origine_de", "preparer_le_lancement"]
