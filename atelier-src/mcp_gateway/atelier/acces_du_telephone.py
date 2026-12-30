"""Ce qu'une conversation du téléphone peut faire : lire et répondre ; modifier attend la personne, à l'écran.

Le numéro affiché d'un SMS ou d'un appel se falsifie. L'Assistant, lui, a d'ordinaire le droit de se servir de
toutes les commandes de l'Atelier : il pourrait donc écrire à un agent ou se servir d'un connecteur pour quelqu'un
d'autre. Ici, ses droits sont resserrés par des règles `ask` et `deny`, que Claude Code fait passer avant toute
autorisation, dans tous les modes (vérifié le 30/12/2026 sur le CLI 2.1.358).

Elles tiennent à la conversation, pas au tour d'un SMS : la suite d'un « Oui », un rappel ou un message tapé à
l'écran relisent le même fil, et ce qu'un inconnu y a écrit.

- **Demandé** : toute commande qui modifie, tout agent prêt à lancer, tout connecteur, toute composition, toute
  adresse à ouvrir. L'accord se donne à l'écran.
- **Refusé** : ce que l'Assistant écrit de lui-même (notes, wikichat, signalements). Le demander endormirait le
  SMS sur un accord que la personne n'attend pas.
- **Laissé tel quel** : une commande à aperçu montre d'abord, et n'agit qu'après un « Oui » vu par l'Atelier ;
  une commande réservée n'est jamais faite par un modèle.

La liste vient de ce que la passerelle annonce ; une famille d'outils qu'elle annoncerait en plus doit être ajoutée
ici (un essai compare les deux). Ouvrir ce fil dans VS Code ou au terminal n'applique pas ces règles : la
personne y est devant son écran.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from mcp_gateway.atelier.agents_parametres import agents_exposes
from mcp_gateway.atelier.commandes.catalogue import SIGNALER
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, LECTURE, RESERVEE
from mcp_gateway.atelier.gateway_tools import FAMILLE_PAR_OUTIL
from mcp_gateway.atelier.mcp_sync import SERVICE_ATELIER
from mcp_gateway.atelier.outils_d_agent import _connecteurs_du_dossier, _nom, _outils_du_pool
from mcp_gateway.meta_tools_defs import META_TOOLS
from mcp_gateway.tool_hints import gateway_tool_hints

WIKICHAT = "wikichat"
ECRITURES = ("Edit", "NotebookEdit", "Write")
# Mène à tous les connecteurs et aux commandes : l'accorder « Toujours » accorderait tout.
PORTE_DES_CONNECTEURS = f"mcp__{SERVICE_ATELIER}__gateway_call_tool"
OUVRIR_UNE_ADRESSE = "WebFetch"  # une adresse peut emporter ce qui a été lu
_CHERCHER = "gateway_find_tools"  # seul méta-outil de lecture sans déclaration dans `tool_hints`
# Dans wikichat, ce qui ne fait que lire ; le reste est refusé, un outil nouveau compris dès que la passerelle le connaît.
_LIRE_WIKICHAT = frozenset({
    "get_briefing", "get_idea", "list_channels", "list_ideas", "list_project_agents", "list_projects",
    "list_routines", "list_sessions", "list_spawned", "list_triggers", "read_messages", "recall", "search_knowledge",
})


def _meta_outil_qui_lit(nom: str) -> bool:
    return nom == _CHERCHER or (gateway_tool_hints(nom).get("annotations") or {}).get("readOnlyHint") is True


def _sans_accord(commande: Any) -> bool:
    """Vrai si la commande peut modifier quelque chose sans qu'un « Oui » de la personne soit vérifié ailleurs."""
    if commande.classe in (LECTURE, RESERVEE):
        return False
    return commande.classe != ENGAGEANTE or commande.allegement is not None


def reserves(
    *,
    commandes: Mapping[str, Any],
    compositions: Iterable[str],
    agents: Iterable[str],
    du_pool: Iterable[str],
    connecteurs: Iterable[str],
    de_wikichat: Iterable[str] = (),
) -> dict[str, list[str]]:
    """Les règles `ask` et `deny` d'une conversation du téléphone, triées : un ordre stable garde l'agent éveillé."""
    ici = f"mcp__{SERVICE_ATELIER}__"
    demander = {n for n, c in commandes.items() if c.exposee_mcp and _sans_accord(c)} - {SIGNALER}
    demander |= {str(t["name"]) for t in META_TOOLS if not _meta_outil_qui_lit(str(t["name"]))}
    demander |= {*compositions, *agents, *du_pool}
    ailleurs = {f"mcp__{_nom(c)}" for c in connecteurs if c not in (SERVICE_ATELIER, WIKICHAT)}
    coordination = ({*FAMILLE_PAR_OUTIL, *de_wikichat}) - _LIRE_WIKICHAT
    return {
        "ask": sorted({f"{ici}{_nom(n)}" for n in demander} | ailleurs | {OUVRIR_UNE_ADRESSE}),
        "deny": sorted({*ECRITURES, ici + SIGNALER, *(f"mcp__{WIKICHAT}__{_nom(n)}" for n in coordination)}),
    }


def pour_la_conversation(app: Any, rec: Any) -> dict[str, list[str]]:
    """Les réserves de cette conversation, relues à chaque tour : une composition ou un connecteur a pu s'ajouter."""
    settings = app.state.settings
    compositions = getattr(app.state, "compositions", None)
    connus = _outils_du_pool(str(settings.gateway_db_path))
    return reserves(
        commandes=app.state.commandes.commandes(),
        compositions=[str(t["name"]) for t in compositions.promoted_tools()] if compositions is not None else [],
        agents=[str(a["outil"]) for a in agents_exposes(settings)],
        du_pool=_annonces_du_pool(app, connus),
        connecteurs=_connecteurs_du_dossier(settings, Path(rec.cwd), rec.kind),
        de_wikichat=[o["short"] for source, outils in connus.items() if source.endswith(f":{WIKICHAT}") for o in outils],
    )


def _annonces_du_pool(app: Any, connus: dict[str, list[dict[str, str]]]) -> list[str]:
    """Les outils des connecteurs que la passerelle annonce elle-même : aucun quand elle les fait chercher."""
    passerelle = getattr(app.state, "mcp", None)
    if passerelle is None or passerelle._tool_exposure(None) == "discover":
        return []
    return [o["name"] for outils in connus.values() for o in outils]


def vaut_une_fois(store: Any, demande: Any) -> bool:
    """Au téléphone, « Toujours » sur la porte des connecteurs ne vaut que pour cette fois."""
    return demande.outil == PORTE_DES_CONNECTEURS and store.est_du_telephone(demande.session_id)


def brancher(app: Any) -> None:
    app.state.store.reserves_du_telephone = lambda rec: pour_la_conversation(app, rec)


__all__ = ["brancher", "pour_la_conversation", "reserves", "vaut_une_fois"]
