"""Laisser finir les tours en cours avant d'éteindre le service.

Un redémarrage coupait net ce qu'un agent était en train de faire. Ici, à l'arrêt, on attend — un temps
borné — que les conversations dont un tour travaille aient fini, puis on éteint. Rien n'est forcé :
passé le délai, on éteint quand même, et le journal dit ce qui a été coupé (identifiants seulement,
jamais le contenu).

Ce que cela ne fait pas : garder un tour en vie à travers un redémarrage. Le CLI parle au service par
des tubes ; un service qui meurt les rompt. Seule la bascule bleu/vert (l'ancien service finit ses tours
pendant que le nouveau sert) évite la coupure, et elle se règle au lancement du pod.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

log = logging.getLogger("atelier.drain")


def sessions_en_tour(harness: Any, store: Any) -> list[str]:
    """Les conversations dont le harnais confirme qu'un tour travaille vraiment."""
    try:
        fiches = store.list_sessions(include_archived=True)
    except Exception as exc:  # noqa: BLE001 — l'arrêt ne doit pas dépendre d'une fiche illisible
        log.warning("drain : conversations non listées (%s)", type(exc).__name__)
        return []
    en_tour = []
    for fiche in fiches:
        try:
            if harness.tour_en_cours(fiche.id):
                en_tour.append(fiche.id)
        except Exception:  # noqa: BLE001
            continue
    return en_tour


async def attendre_les_tours(
    harness: Any, store: Any, delai_s: float, *, pas_s: float = 0.5, horloge: Any = time.monotonic
) -> dict[str, Any]:
    """Attend la fin des tours, au plus `delai_s`. Rend ce qui s'est passé : terminé ou coupé."""
    debut = horloge()
    restants = await asyncio.to_thread(sessions_en_tour, harness, store)
    au_depart = len(restants)
    while restants and horloge() - debut < delai_s:
        await asyncio.sleep(pas_s)
        restants = await asyncio.to_thread(sessions_en_tour, harness, store)
    bilan = {
        "au_depart": au_depart,
        "coupes": len(restants),
        "attente_s": round(horloge() - debut, 1),
        "sessions_coupees": restants[:20],
    }
    if au_depart:
        log.info(
            "drain : %d tour(s) en cours à l'arrêt, %d coupé(s) après %.1f s",
            au_depart, len(restants), bilan["attente_s"],
        )
    return bilan
