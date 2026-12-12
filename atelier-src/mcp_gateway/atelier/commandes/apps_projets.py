"""Les fichiers d'un projet entre l'Atelier et ses applications de bureau.

`atelier_app_rapatrier` et `atelier_app_deposer` (docs/vision/apps-bureau-contrat.md,
section 4). Le projet est toujours celui de la conversation qui appelle, jamais
un argument. Le jeton du service n'apparaît ni dans la réponse ni au journal.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.apps.bureaux import DeclarationInvalide, jeton_de_l_entree
from mcp_gateway.atelier.apps.echange import DOSSIER_DES_APPS, BilanSynchro, ClientEchange, deposer, rapatrier
from mcp_gateway.atelier.apps.services_par_projet import services_par_projet
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import REVERSIBLE, Commande, Contexte, Effet, Refus

RAPATRIER = "atelier_app_rapatrier"
DEPOSER = "atelier_app_deposer"
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")
_MAX_FICHIERS = 200


def _bureaux(app: Any) -> Any:
    bureaux = getattr(getattr(app.state, "apps", None), "bureaux", None)
    if bureaux is None:
        raise Refus("les applications de bureau ne sont pas montées ici")
    return bureaux


def client_pour(app: Any, connecteur: str) -> ClientEchange:
    """Le client d'échange d'un connecteur qui travaille par projet ; `Refus` sinon."""
    bureaux = _bureaux(app)
    pool = bureaux.pool()
    services, erreurs = services_par_projet(pool, boucle_locale=bureaux.boucle_locale)
    service = services.get(connecteur)
    if service is None:
        raison = next((e["raison"] for e in erreurs if e.get("connecteur") == connecteur), "")
        raise Refus(
            f"{connecteur} : ce connecteur ne travaille pas par projet"
            + (f" (déclaration refusée : {raison})" if raison else " (pas de atelier.projets dans son entrée)")
        )
    valeur = ""
    if service.jeton is not None:
        try:
            valeur = jeton_de_l_entree(
                pool.get(connecteur) or {}, service.jeton, bureaux.dossier_secrets, bureaux.variables(),
                connecteur=connecteur,
            )
        except DeclarationInvalide as exc:
            raise Refus(str(exc)) from None
    return ClientEchange(service, valeur, transport=getattr(app.state, "transport_des_apps", None))


def projet_appelant(app: Any) -> tuple[str, Path]:
    """Le slug et le dossier du projet de la conversation qui appelle ; `Refus` sinon."""
    from mcp_gateway.atelier.commandes.profils import PROJET_ANNONCE, HorsProfil, projet_de_la_conversation
    from mcp_gateway.atelier.outils_conversation import CONVERSATION_APPELANTE

    try:
        slug = projet_de_la_conversation(
            getattr(app.state, "store", None), CONVERSATION_APPELANTE.get(), PROJET_ANNONCE.get()
        )
    except HorsProfil as exc:
        raise Refus(f"pas de projet pour cet appel : {exc}") from None
    dossier = Path(app.state.settings.projects_dir) / slug
    if not _SLUG.match(slug) or not dossier.is_dir():
        raise Refus(f"projet introuvable : {slug[:60]}")
    return slug, dossier


def _connecteur(args: dict[str, Any]) -> str:
    nom = args.get("connecteur")
    if not isinstance(nom, str) or not nom.strip():
        raise Refus("connecteur : le nom du connecteur (blender, qgis…)")
    return nom.strip()


def _chemins(args: dict[str, Any], cle: str, *, requis: bool) -> list[str]:
    valeur = args.get(cle)
    if valeur is None and not requis:
        return []
    if not isinstance(valeur, list) or not all(isinstance(v, str) for v in valeur):
        raise Refus(f"{cle} : une liste de chemins relatifs")
    if len(valeur) > _MAX_FICHIERS:
        raise Refus(f"{cle} : {_MAX_FICHIERS} chemins au plus par appel")
    return list(valeur)


def _effet(titre: str, slug: str, connecteur: str, bilan: BilanSynchro) -> Effet:
    charge = {**bilan.as_dict(), "projet": slug, "dossier": f"{DOSSIER_DES_APPS}/{connecteur}/"}
    resume = (
        f"{len(bilan.copies)} copié(s), {len(bilan.inchanges)} inchangé(s), "
        f"{len(bilan.laisses)} laissé(s), {len(bilan.refuses)} refusé(s)"
        + (f" — {bilan.erreur}" if bilan.erreur else "")
    )
    return Effet(charge=charge, objet_id=slug, titre=titre, resume=resume, apres={"copies": bilan.copies})


def _connecteurs_declarants(app: Any) -> set[str]:
    bureaux = _bureaux(app)
    return set(services_par_projet(bureaux.pool(), boucle_locale=bureaux.boucle_locale)[0])


def brancher_la_synchro_de_fin_de_tour(app: Any) -> None:
    """Le magasin des conversations rapatrie en fin de tour (`SessionStore._synchroniser_les_apps`)."""
    from mcp_gateway.atelier.apps.synchro_fin_de_tour import SynchroFinDeTour

    store = getattr(app.state, "store", None)
    if store is None:
        return
    store.synchro_des_apps = SynchroFinDeTour(
        lambda connecteur: client_pour(app, connecteur),
        lambda: _connecteurs_declarants(app),
    )


def inscrire_l_echange_des_apps(app: Any, catalogue: Catalogue) -> None:
    brancher_la_synchro_de_fin_de_tour(app)

    async def rapatrier_cmd(ctx: Contexte, args: dict[str, Any]) -> Effet:
        connecteur = _connecteur(args)
        demandes = _chemins(args, "demandes", requis=False)
        slug, dossier = projet_appelant(app)
        client = client_pour(app, connecteur)
        try:
            bilan = await asyncio.to_thread(rapatrier, client, slug, dossier, connecteur, demandes=demandes)
        finally:
            client.fermer()
        return _effet(f"Fichiers de {connecteur} rapatriés", slug, connecteur, bilan)

    async def deposer_cmd(ctx: Contexte, args: dict[str, Any]) -> Effet:
        connecteur = _connecteur(args)
        fichiers = _chemins(args, "fichiers", requis=True)
        slug, dossier = projet_appelant(app)
        client = client_pour(app, connecteur)
        try:
            bilan = await asyncio.to_thread(deposer, client, slug, dossier, fichiers)
        finally:
            client.fermer()
        return _effet(f"Fichiers déposés chez {connecteur}", slug, connecteur, bilan)

    regles = [
        "le projet est celui de la conversation, jamais un argument",
        "rien n'est écrit hors de apps/<connecteur>/ ; rien n'est lu hors du projet",
        "le jeton du service n'apparaît ni dans la réponse ni au journal",
    ]
    catalogue.ajouter(
        Commande(
            nom=RAPATRIER,
            description=(
                "Rapatrie dans apps/<connecteur>/ de ton projet les fichiers que l'application de "
                "bureau (Blender, QGIS…) a pour ce projet. C'est un miroir : le service gagne dans "
                "apps/<connecteur>/, une retouche locale y est écrasée. Les fichiers au-delà du seuil "
                "(50 Mo par défaut) sont laissés : nomme-les dans demandes pour les avoir."
            ),
            objet="projet",
            classe=REVERSIBLE,
            regles=regles,
            executer=rapatrier_cmd,
            schema={
                "type": "object",
                "properties": {
                    "connecteur": {"type": "string", "description": "Le connecteur de l'application (blender…)."},
                    "demandes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Fichiers lourds à rapatrier quand même, par leur chemin.",
                    },
                },
                "required": ["connecteur"],
            },
        )
    )
    catalogue.ajouter(
        Commande(
            nom=DEPOSER,
            description=(
                "Dépose chez l'application de bureau des fichiers de ton projet, sous le même chemin "
                "dans son dossier du projet (ex. sources/facade.jpg). Chemins relatifs au projet ; un "
                "chemin qui en sort est refusé."
            ),
            objet="projet",
            classe=REVERSIBLE,
            regles=regles,
            executer=deposer_cmd,
            schema={
                "type": "object",
                "properties": {
                    "connecteur": {"type": "string", "description": "Le connecteur de l'application (blender…)."},
                    "fichiers": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Chemins relatifs au dossier du projet.",
                    },
                },
                "required": ["connecteur", "fichiers"],
            },
        )
    )


__all__ = ["DEPOSER", "RAPATRIER", "client_pour", "inscrire_l_echange_des_apps", "projet_appelant"]
