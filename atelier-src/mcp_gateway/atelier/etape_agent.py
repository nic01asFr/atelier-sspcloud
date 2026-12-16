"""L'étape `agent` des compositions, branchée sur le lanceur de l'Atelier.

docs/vision/agents-parametres.md, §4.3 : une étape lance un agent du Pilote par
`lancer_l_agent` (valeurs, budget et modèle contrôlés comme pour la commande),
puis l'exécution attend. Le lanceur prévient à la fin du lancement (`fins`) et
l'exécution reprend avec le résultat. Au démarrage, une relecture reprend les
exécutions dont le lancement a fini pendant que l'Atelier était arrêté.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from mcp_gateway.compositions.executor import ETATS_FINAUX_D_AGENT

log = logging.getLogger(__name__)

TEXTE_MAX = 4000


def _duree_s(lancement: Any) -> int | None:
    ms = (lancement.fin or {}).get("duree_ms")
    if isinstance(ms, (int, float)) and not isinstance(ms, bool):
        return int(ms // 1000)
    try:
        ecart = datetime.fromisoformat(lancement.fini_le) - datetime.fromisoformat(lancement.cree_le)
    except (TypeError, ValueError):
        return None
    return int(ecart.total_seconds())


def resultat_du_lancement(lancement: Any) -> dict[str, Any] | None:
    """Le résultat de l'étape quand le lancement est fini ; None s'il joue ou attend encore."""
    if lancement is None or lancement.etat not in ETATS_FINAUX_D_AGENT:
        return None
    fin = lancement.fin or {}
    return {
        "etat": lancement.etat,
        "conversation": lancement.conversation,
        "lancement": lancement.id,
        "texte": (lancement.texte or "")[-TEXTE_MAX:],
        "conclusion": dict(lancement.conclusion or {}),
        "modeles": list(fin.get("modeles") or []),
        "tours": fin.get("tours"),
        "duree_s": _duree_s(lancement),
        "erreur": lancement.erreur or "",
    }


def brancher_l_etape_agent(app: Any) -> None:
    """Relie le service des compositions au lanceur. À appeler dans la boucle du service."""
    lanceur = getattr(app.state, "lancements", None)
    service = getattr(app.state, "compositions", None)
    if lanceur is None or service is None:
        return
    boucle = asyncio.get_running_loop()

    async def lancer(ident: str, valeurs: dict[str, Any], acteur: str) -> dict[str, Any]:
        from mcp_gateway.atelier.agents_lancement import lancer_l_agent

        # Pas d'aperçu ni de confirmation dans une composition : ce qui en tient
        # lieu est l'activation, réservée à la personne (§4.6).
        lancement = await lancer_l_agent(app, ident, valeurs, acteur=acteur, exiger_actif=True)
        return {"lancement": lancement.id, "conversation": lancement.conversation}

    def lire(identifiant: str) -> dict[str, Any] | None:
        return resultat_du_lancement(lanceur.lire(identifiant))

    def exposes() -> list[dict[str, Any]]:
        from mcp_gateway.atelier.agents_parametres import agents_exposes

        return agents_exposes(app.state.settings)

    service.brancher_les_agents(lancer, lire, exposes=exposes)

    def a_la_fin(lancement: Any) -> None:
        # Seuls les agents du Pilote sont lancés par une étape ; le fil du
        # lanceur n'est pas celui du service : la reprise passe par sa boucle.
        # Pendant l'arrêt, rien : l'exécution reste en attente, et la relecture
        # du prochain démarrage la reprend (pas de reprise sur une base qui ferme).
        if not str(lancement.origine or "").startswith("agent:") or boucle.is_closed():
            return
        if getattr(app.state, "arret_en_cours", False):
            return
        futur = asyncio.run_coroutine_threadsafe(service.lancement_fini(lancement.id), boucle)
        futur.add_done_callback(_journaliser_l_echec)

    lanceur.fins.append(a_la_fin)
    # La relecture des attentes n'est pas lancée ici : les serveurs d'outils ne
    # sont pas encore connectés. `gateway_runtime` l'appelle après eux.


def _journaliser_l_echec(futur: Any) -> None:
    if futur.cancelled():
        return
    erreur = futur.exception()
    if erreur is not None:
        log.error("reprise après la fin d'un agent en panne : %r", erreur)


__all__ = ["brancher_l_etape_agent", "resultat_du_lancement"]
