"""L'Assistant d'un projet : l'Assistant de l'Atelier, borné à un projet.

Contrat : `docs/vision/profils-acces.md`. Il répond du projet, en pilote les
agents, et rien d'autre : son profil (`assistant_projet`,
`commandes/profils.py`) est restreint comme celui d'un agent code, avec une
liste fermée un peu plus longue.

Son dossier vit **à côté** de celui de l'Assistant général, jamais dedans :

```
assistants/<projet>/
├── CLAUDE.md           son rôle, ses bornes, les adresses (généré avant chaque tour)
├── notes.md            ses engagements envers la personne, le seul fichier qu'il écrit
└── sessions/<id>/      le dossier de travail de chaque conversation
```

Tout dossier sous celui de l'Assistant général reçoit l'accès complet
(`_est_de_l_assistant`) : à côté, un oubli dans le code le laisse au plus
restreint.

Une seule conversation est **active** par projet : celle qui porte l'adresse
wikichat du projet. En ouvrir une neuve range la précédente et reprend
l'adresse. Le courrier suit donc l'Assistant, pas la conversation.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.identite_wikichat import adresse_de_l_assistant

log = logging.getLogger("atelier.assistant_projet")

KIND = "assistant_projet"
PREFIXE_DU_NOM = "Assistant"

_VERROU = threading.Lock()


class Occupe(ValueError):
    """L'Assistant du projet répond : on ne le range pas sous ses pieds."""


# ── Où il vit ────────────────────────────────────────────────────────────


def dossier(settings: Any, slug: str) -> Path:
    return Path(settings.assistants_dir) / slug


def dossier_des_conversations(settings: Any, slug: str) -> Path:
    return dossier(settings, slug) / "sessions"


def est_du_projet(settings: Any, fiche: Any) -> bool:
    """Vrai si cette fiche est celle de l'Assistant de son projet.

    Le type **et** le dossier doivent le dire, et personne ne doit l'avoir
    lancée. Tout ce qui manque ou ne se lit pas donne faux : le profil `code`.
    """
    slug = str(getattr(fiche, "slug", "") or "")
    cwd = str(getattr(fiche, "cwd", "") or "")
    if str(getattr(fiche, "kind", "") or "") != KIND or not slug or not cwd:
        return False
    if str(getattr(fiche, "lance_par", "") or ""):
        return False
    try:
        return Path(cwd).resolve().parent == dossier_des_conversations(settings, slug).resolve()
    except OSError:
        return False


# ── Comment il s'appelle ─────────────────────────────────────────────────


def nom_affiche(titre: str) -> str:
    """Le nom que la personne lit et dit : « Assistant Reconstitution »."""
    return f"{PREFIXE_DU_NOM} {' '.join((titre or '').split())}".strip()


# ── L'ouvrir, le reprendre ───────────────────────────────────────────────


def _projet(settings: Any, slug: str) -> Any:
    from mcp_gateway.atelier.projects import ProjectStore

    trouve = next((p for p in ProjectStore(settings).list_projects(include_archived=True) if p.slug == slug), None)
    if trouve is None or trouve.kind == "assistant":
        raise ValueError(f"projet inconnu : {slug[:60]!r}")
    if trouve.archived:
        raise ValueError(f"projet rangé : {slug} ; ressortez-le pour ouvrir son Assistant")
    return trouve


def _porteuses(store: Any, slug: str) -> list[Any]:
    """Les conversations qui portent l'adresse du projet, rangées comprises, la plus récente d'abord."""
    adresse = adresse_de_l_assistant(slug)
    return [
        r
        for r in store.list_sessions(slug, include_archived=True)
        if r.nom_wikichat == adresse and est_du_projet(store.settings, r)
    ]


def active(store: Any, slug: str) -> Any | None:
    """La conversation active de l'Assistant de ce projet, ou `None` s'il n'est pas ouvert."""
    return next((r for r in _porteuses(store, slug) if r.state != "archived"), None)


def ouvrir(store: Any, slug: str, *, neuve: bool = False) -> Any:
    """L'Assistant de ce projet : sa conversation active, ou une neuve.

    `neuve` range l'actuelle, sauf si elle répond (`Occupe`).
    """
    slug = (slug or "").strip()
    projet = _projet(store.settings, slug)
    nom = nom_affiche(projet.title or slug)
    with _VERROU:
        actuelle = active(store, slug)
        if actuelle is not None and not neuve:
            # Le titre suit le projet, sauf si la personne en a choisi un autre.
            if actuelle.title != nom and actuelle.title.startswith(f"{PREFIXE_DU_NOM} "):
                actuelle = store.patch(actuelle.session_id, title=nom)
            return actuelle
        if actuelle is not None and (actuelle.state == "running" or store.occupee(actuelle.session_id)):
            raise Occupe(f"« {actuelle.title} » répond encore : attendez la fin, ou arrêtez-le")
        rec = store.create(slug=slug, kind=KIND, title=nom)
        for ancienne in _porteuses(store, slug):
            ancienne.nom_wikichat = ""
            ancienne.state = "archived"
            store.save(ancienne)
        rec.nom_wikichat = adresse_de_l_assistant(slug)
        # Un nom posé : ni le premier message ni le CLI ne le remplacent.
        rec.title_source = "user"
        store.save(rec)
        log.info("Assistant du projet %s ouvert : %s", slug, rec.session_id[:8])
        return rec


__all__ = [
    "KIND",
    "Occupe",
    "active",
    "dossier",
    "dossier_des_conversations",
    "est_du_projet",
    "nom_affiche",
    "ouvrir",
]
