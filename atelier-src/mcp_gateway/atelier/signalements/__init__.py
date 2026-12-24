"""Les signalements : ce que les agents et la personne remontent sur l'Atelier lui-même.

Conception : `docs/superpowers/specs/2026-12-24-signalements-design.md`.
"""

from mcp_gateway.atelier.signalements.fiches import (
    BUG,
    ECARTEE,
    ETATS,
    EVOLUTION,
    GENRES,
    NOUVELLE,
    ErreurDeSignalement,
    Fiche,
    RegistreDesSignalements,
    commit_en_service,
    dossier_des_signalements,
    empreinte_du_probleme,
)

__all__ = [
    "BUG",
    "ECARTEE",
    "ETATS",
    "EVOLUTION",
    "GENRES",
    "NOUVELLE",
    "ErreurDeSignalement",
    "Fiche",
    "RegistreDesSignalements",
    "commit_en_service",
    "dossier_des_signalements",
    "empreinte_du_probleme",
]
