"""Pendant le tour : ce qu'une application de bureau vient d'écrire revient à l'agent.

La copie de fin de tour (`synchro_fin_de_tour`) ne suffit pas : un agent qui
fait un rendu puis ouvre l'image dans son projet regardait celle du tour
d'avant. Un hook `PostToolUse` de Claude Code (`crochet_apres_outil.py`) appelle
la route d'ici après chaque outil d'un connecteur qui travaille par projet ;
le modèle attend le hook, donc la copie est à jour quand il reprend, sous-agents
compris. Contrat : docs/vision/apps-bureau-contrat.md, section 4.
"""

from __future__ import annotations

import logging
import re
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Iterable

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel

from mcp_gateway.atelier.apps.echange import DOSSIER_DES_APPS, est_une_image

log = logging.getLogger("atelier.apps")

SCRIPT = Path(__file__).resolve().parent / "crochet_apres_outil.py"
EVENEMENT = "PostToolUse"
# Un peu plus que le délai du script, qui abandonne donc de lui-même.
DELAI_DU_HOOK_S = 15
_MAX_ANNONCES = 10
_SAUVEGARDE = re.compile(r"(\.blend\d+|~|\.bak)$", re.IGNORECASE)


def _nom_dans_un_outil(connecteur: str) -> str:
    """Le nom d'un serveur MCP tel que Claude Code l'écrit dans `mcp__<serveur>__<outil>`."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", connecteur)


def connecteur_de_l_outil(outil: str, connecteurs: Iterable[str]) -> str:
    """Le connecteur déclarant à qui appartient cet outil, ou vide."""
    for connecteur in sorted(connecteurs, key=len, reverse=True):
        if outil.startswith(f"mcp__{_nom_dans_un_outil(connecteur)}__"):
            return connecteur
    return ""


def texte_pour_l_agent(
    connecteur: str, dossier: Path, copies: list[str], laisses: list[dict[str, Any]]
) -> str:
    """Ce que l'agent lit à côté du résultat de son outil ; vide s'il n'y a rien à savoir.

    Le texte dit qui parle, de quel outil et à quelle heure : sans cela, un agent
    l'a pris pour une note du début de session et a conclu n'avoir rien reçu (23/12).
    """
    racine = dossier / DOSSIER_DES_APPS / connecteur
    neufs = [c for c in copies if not _SAUVEGARDE.search(c)]
    lourdes = [str(x["chemin"]) for x in laisses if est_une_image(str(x["chemin"]))]
    lignes: list[str] = []
    if neufs:
        lignes.append(
            f"[Atelier] L'outil {connecteur} que tu viens d'appeler a écrit ces fichiers. "
            f"Ils sont recopiés dans ton projet, à jour ({datetime.now(timezone.utc):%H:%M:%S} UTC) :"
        )
        lignes += [f"- {(racine / c).as_posix()}" for c in neufs[:_MAX_ANNONCES]]
        if len(neufs) > _MAX_ANNONCES:
            lignes.append(f"- et {len(neufs) - _MAX_ANNONCES} autre(s) sous {racine.as_posix()}")
        if any(est_une_image(c) for c in neufs):
            lignes.append("Avant de dire qu'un rendu est bon, ouvre l'image avec Read et regarde-la.")
    if lourdes:
        lignes.append(
            "[Atelier] Images trop lourdes pour être recopiées (une copie déjà là est périmée) : "
            + ", ".join(lourdes[:_MAX_ANNONCES])
            + ". Fais un rendu plus petit pour le regarder."
        )
    return "\n".join(lignes)


# ── La route ───────────────────────────────────────────────────────────────


class CorpsApresOutil(BaseModel):
    outil: str
    conversation: str = ""
    dossier: str = ""


def _projet(app: Any, conversation: str, dossier: str) -> tuple[str, Path] | None:
    """Le projet de la conversation ; à défaut, celui dont `dossier` fait partie."""
    from mcp_gateway.atelier.commandes.profils import fiche_de_la_conversation

    settings = app.state.settings
    racine = Path(settings.projects_dir)
    fiche = fiche_de_la_conversation(app.state.store, conversation)
    slug = str(getattr(fiche, "slug", "") or "")
    if not slug and dossier:
        try:
            morceaux = Path(dossier).resolve().relative_to(racine.resolve()).parts
        except (ValueError, OSError):
            morceaux = ()
        slug = morceaux[0] if morceaux else ""
    if not slug or settings.masque_par_l_assistant(slug) or not (racine / slug).is_dir():
        return None
    return slug, racine / slug


def routeur_apres_outil(app: Any) -> APIRouter:
    routeur = APIRouter(prefix="/v1/crochets")

    @routeur.post("/apres-outil")
    def apres_outil(
        request: Request, corps: CorpsApresOutil, authorization: Annotated[str | None, Header()] = None
    ) -> dict[str, str]:
        """Sans `async` : la copie se fait dans un fil, l'Atelier continue de répondre."""
        from mcp_gateway.atelier.auth import ENTETE_INTERFACE
        from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME
        from mcp_gateway.auth import bearer_from_header

        app.state.auth.check_api(
            bearer_from_header(authorization),
            request.cookies.get(COOKIE_NAME),
            request.headers.get(ENTETE_INTERFACE) == "1",
        )
        synchro = getattr(app.state.store, "synchro_des_apps", None)
        if synchro is None:
            return {"texte": ""}
        connecteur = connecteur_de_l_outil(corps.outil, synchro.declarants())
        projet = _projet(app, corps.conversation, corps.dossier) if connecteur else None
        if projet is None:
            return {"texte": ""}
        slug, dossier = projet
        bilan = synchro.pendant_le_tour(slug, dossier, connecteur)
        if bilan is None:
            return {"texte": ""}
        return {"texte": texte_pour_l_agent(connecteur, dossier, bilan.copies, bilan.laisses)}

    return routeur


# ── La pose du hook ────────────────────────────────────────────────────────


def _groupe(connecteurs: set[str], adresse: str) -> dict[str, Any]:
    noms = "|".join(re.escape(_nom_dans_un_outil(c)) for c in sorted(connecteurs))
    commande = " ".join(shlex.quote(m) for m in (Path(sys.executable).as_posix(), SCRIPT.as_posix(), adresse))
    return {
        "matcher": f"mcp__(?:{noms})__.*",
        "hooks": [{"type": "command", "command": commande, "timeout": DELAI_DU_HOOK_S}],
    }


def _est_le_mien(groupe: Any) -> bool:
    crochets = groupe.get("hooks") if isinstance(groupe, dict) else None
    return isinstance(crochets, list) and any(
        isinstance(h, dict) and SCRIPT.name in str(h.get("command", "")) for h in crochets
    )


def poser_le_crochet(reglages: Path, connecteurs: set[str], adresse: str) -> bool:
    """Pose, met à jour ou retire le hook dans les réglages de Claude Code. Vrai si le fichier a changé.

    Les hooks des autres auteurs ne bougent pas. Un fichier absent ou illisible
    n'est ni créé ni écrasé. Rien n'est écrit quand tout est déjà en place.
    """
    from mcp_gateway.atelier.claude_home import _ecrire_reglages, _lire_reglages

    physique = reglages.resolve()
    donnees = _lire_reglages(physique)
    if donnees is None:
        return False
    hooks = donnees.get("hooks") if isinstance(donnees.get("hooks"), dict) else {}
    presents = hooks.get(EVENEMENT) if isinstance(hooks.get(EVENEMENT), list) else []
    voulus = [g for g in presents if not _est_le_mien(g)]
    if connecteurs:
        voulus.append(_groupe(connecteurs, adresse))
    if voulus == presents:
        return False
    hooks = {k: v for k, v in hooks.items() if k != EVENEMENT}
    if voulus:
        hooks[EVENEMENT] = voulus
    _ecrire_reglages(physique, {**donnees, "hooks": hooks})
    return True


def brancher_le_crochet(app: Any) -> None:
    """Monte la route, pose le hook, et le remet à jour quand la liste des applications change."""
    from mcp_gateway.atelier.claude_home import reglages_durables

    app.include_router(routeur_apres_outil(app))
    synchro = getattr(app.state.store, "synchro_des_apps", None)
    if synchro is None:
        return
    settings = app.state.settings

    def poser(connecteurs: set[str]) -> None:
        try:
            if poser_le_crochet(reglages_durables(settings), connecteurs, f"http://127.0.0.1:{settings.port}"):
                log.info("hook des applications de bureau : %s", ", ".join(sorted(connecteurs)) or "retiré")
        except OSError as exc:
            log.warning("hook des applications de bureau non posé : %s", type(exc).__name__)

    synchro.au_releve = poser
    poser(synchro.declarants())


__all__ = [
    "SCRIPT",
    "brancher_le_crochet",
    "connecteur_de_l_outil",
    "poser_le_crochet",
    "routeur_apres_outil",
    "texte_pour_l_agent",
]
