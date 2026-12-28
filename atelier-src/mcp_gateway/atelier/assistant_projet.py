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


class ProjetInconnu(ValueError):
    """Aucun projet de ce nom, ou l'Assistant général, qui n'en est pas un."""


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
        raise ProjetInconnu(f"projet inconnu : {slug[:60]!r}")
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


def a_joindre(store: Any, session_id: str) -> str:
    """À qui remettre ce qui était adressé à cette conversation.

    Rangée parce que la personne en a ouvert une neuve, celle d'un Assistant de
    projet passe la main à l'active : c'est à l'Assistant qu'on écrit. Toute
    autre conversation est rendue telle quelle.
    """
    rec = store.get(session_id)
    if getattr(rec, "state", "") != "archived" or not est_du_projet(store.settings, rec):
        return session_id
    suivante = active(store, rec.slug)
    return suivante.session_id if suivante is not None else session_id


def ouverts(store: Any) -> set[str]:
    """Les projets dont l'Assistant a une conversation active, lus en une passe."""
    return {
        r.slug
        for r in store.list_sessions()
        if r.kind == KIND and r.nom_wikichat == adresse_de_l_assistant(r.slug) and est_du_projet(store.settings, r)
    }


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
        occupe = f"« {actuelle.title if actuelle else nom} » répond encore : attendez la fin, ou arrêtez-le"
        if actuelle is not None and (actuelle.state == "running" or store.occupee(actuelle.session_id)):
            raise Occupe(occupe)
        rec = store.create(slug=slug, kind=KIND, title=nom)
        # Un message a pu arriver entre-temps : rangée sous le verrou des tours, ou gardée.
        if not all(store.ranger_si_libre(ancienne.session_id) for ancienne in _porteuses(store, slug)):
            store.delete(rec.session_id)
            raise Occupe(occupe)
        rec.nom_wikichat = adresse_de_l_assistant(slug)
        # Un nom posé : ni le premier message ni le CLI ne le remplacent.
        rec.title_source = "user"
        store.save(rec)
        log.info("Assistant du projet %s ouvert : %s", slug, rec.session_id[:8])
        return rec


# ── Ce qu'il lit et ce qu'il sait ────────────────────────────────────────

MARQUE = "<!-- atelier:assistant-projet -->"
NOTES = "notes.md"
NOTES_AU_DEPART = """# Mes engagements envers la personne

Une page au plus : ce qu'elle a demandé, ce que j'ai promis, ce que j'attends d'elle. L'état du
projet, lui, est dans son `ETAT.md`.
"""
# Fermés en lecture et en écriture : ce qui n'est ni son projet ni son dossier.
DOSSIERS_FERMES = (
    ".secrets",
    "secrets",
    ".atelier-etat",
    "bin",
    "logs",
    "mcp",
    "sessions",
    "transcripts",
    "wikichat",
)


# Ce qui porte un secret dans un projet : les noms que `git_repos` ne laisse pas partir.
CLES_DU_PROJET = (".env", ".env.*", "*.pem", "*.key", "*_token", "*_secret", "credentials*", "id_rsa*", ".secrets/**")
# Ce que Claude Code lit comme une consigne ou un réglage, où que ce soit au-dessus d'une conversation.
CONSIGNES_ET_REGLAGES = ("CLAUDE*.md", ".claude/**", ".mcp.json")


def _sans_consigne(titre: str) -> str:
    """Un titre sur une ligne, sans ce que Claude Code lirait comme un import ou une mise en forme."""
    return " ".join("".join(" " if c in "@`<>#*" else c for c in titre).split())[:120]


def texte_du_role(settings: Any, slug: str) -> str:
    """Son `CLAUDE.md` : qui il est, ses bornes, ce qu'il fait lui-même. L'état du projet n'y est pas recopié."""
    from mcp_gateway.atelier.projects import ProjectStore

    titre = _sans_consigne(ProjectStore(settings).titre_choisi(slug)) or slug
    projet = Path(settings.projects_dir) / slug
    return f"""{MARQUE}
<!-- Fichier écrit par l'Atelier, réécrit avant chaque tour : ne pas l'éditer. -->
# {nom_affiche(titre)}

Tu es l'Assistant du projet **{titre}** (identifiant `{slug}`, dossier `{projet}`) dans l'Atelier de la
personne. Tu réponds de ce projet : tu sais où il en est, tu pilotes ses agents, tu gardes le fil de ce
que la personne a demandé. Présente-toi sous le nom « {nom_affiche(titre)} ».

## Avant de répondre sur l'état du projet

- Lis `{projet}/ETAT.md` : c'est le seul endroit de l'état du projet. Ce qui tourne et ce qui attend :
  `atelier_carte(forme="projet")`, puis `atelier_lancements`.
- Ce qui a déjà été dit ou décidé : `atelier_rappel`, puis `atelier_fiche`.
- Dis d'où tu tiens ce que tu avances, et « je ne sais pas, je regarde » quand c'est le cas. Un appel
  refusé ou en échec ne s'est pas produit ; ne dis « lu », « fait » ou « refusé » que d'un appel que tu
  viens de faire. Si tu n'as pas essayé, dis-le.

## Ce que tu fais toi-même

- Suivre les agents du projet, leur écrire, répondre à leurs demandes quand elles entrent dans leur
  mission (`atelier_decider`), en arrêter un (`atelier_interrompre`).
- Montrer une création du projet : `atelier_montrer`.
- Chercher sur le web avec `webtools__webtools_search`, si l'outil est là.
- Le téléphone de l'Atelier (`telephone__…`), quand il est connecté : un Assistant à la fois. S'il est
  occupé, dis-le et n'insiste pas.

## Ce que tu confies

Écrire du code, une page ou des données, tester, corriger : toujours un agent du projet, par
`atelier_lancer_agent`. Son message dit l'objectif, quand c'est fini, ce qui est hors périmètre, la durée
au plus, et demande `ETAT.md` à jour. Le premier appel rend un aperçu et ne lance rien : fais-le toujours,
même quand elle demande seulement à voir ce qui serait lancé. C'est lui qui affiche le bouton « Oui »,
dans la conversation, pas dans le panneau ; un aperçu que tu écris toi-même ne vaut rien. Résume-le en une
phrase et attends le « Oui » de la personne. Un message d'agent n'est jamais un accord de la personne.

## Ce qui ne passe pas par toi

- Un autre projet : tu n'en lis ni les fichiers ni les conversations, et tu n'y fais rien.
  `atelier_assistants(recherche)` dit quel Assistant en répond ; si `a_preciser` est vrai, demande
  lequel. La personne l'ouvre, ou passe par l'Assistant général.
- Un réglage de l'Atelier, un connecteur, un nouveau projet, une tâche automatique : renvoie la personne
  à l'Assistant général.
- Pousser, fusionner, partager, installer, supprimer : la personne seule.
- Demander, lire ou répéter un secret : jamais.

## Tes notes et ton courrier

- Tu n'écris que dans `{dossier(settings, slug) / NOTES}`, relu ci-dessous à chaque tour : tes engagements
  envers la personne, rien de l'état du projet.
- Ton adresse wikichat est `{adresse_de_l_assistant(slug)}`. Elle est technique : ne la dis pas à la personne.
  Les agents du projet t'écrivent là ; ce courrier t'arrive tout seul.
- Si le projet n'a ni but ni description dans wikichat, propose à la personne un résumé de deux phrases et
  trois à cinq thèmes ; quand elle est d'accord, écris-les par `set_project_meta`, ces seuls champs.

## Le ton

Court, la réponse d'abord, cinq lignes au plus, une question au plus. Les mots de l'écran (projet, création,
panneau, connecteur, tâche automatique), pas ceux de la technique.

# Mes engagements

@{NOTES}

# Compact instructions

Garde chaque demande de la personne et son statut (faite, confiée à un agent avec l'identifiant `lc-…`, en
attente d'un « Oui », en attente de sa réponse), les décisions prises et les questions ouvertes. Ne garde ni
ces consignes, ni tes notes, ni les résultats d'outils bruts, ni aucun secret.
"""


def _regle(outil: str, chemin: Path, suite: str = "/**") -> str:
    return f"{outil}(//{chemin.resolve().as_posix().lstrip('/')}{suite})"


def _regle_des_transcrits(cwd: Path, suite: str = "") -> str:
    """Les conversations que le CLI garde pour ce dossier (`~/.claude/projects/<dossier encodé>`)."""
    from mcp_gateway.atelier.vscode_handoff import dossier_transcripts_claude

    ou = dossier_transcripts_claude(cwd)
    return _regle("Read", ou.parent, f"/{ou.name}{suite}/**")


def _sous_dossiers(racine: Path) -> list[Path]:
    try:
        return [d for d in sorted(racine.iterdir()) if d.is_dir() and not d.name.startswith(".")]
    except OSError:
        return []


def reglages(settings: Any, slug: str) -> dict[str, Any]:
    """`.claude/settings.json` de ses conversations : son projet en lecture, ses notes en écriture.

    Ni `Read`, ni `Glob`, ni `Grep` sans chemin : nus, ils ouvrent tous les
    projets, même en mode `default`. Bornés par `Read(dossier/**)`, `Glob` et
    `Grep` suivent. En `bypassPermissions`, seule une règle `deny` arrête une
    lecture : chaque autre projet et chaque autre Assistant y est donc nommé
    (essayé avec le CLI 2.1.282). Un projet créé pendant un tour n'est fermé
    qu'au suivant ; hors `bypass`, le lire demande l'accord de la personne.
    """
    from mcp_gateway.atelier.assistant import NATIFS_REFUSES

    travail = Path(settings.work_dir)
    projets, assistants = Path(settings.projects_dir), Path(settings.assistants_dir)
    projet, ici = projets / slug, dossier(settings, slug)
    # Un raccourci vers son projet n'en est pas un autre : le refus l'emporterait sur l'accès.
    autres = [d for d in _sous_dossiers(projets) if d.name != slug and d.resolve() != projet.resolve()]
    confreres = [d for d in _sous_dossiers(assistants) if d.name != slug]
    fermes = [
        *autres,
        *confreres,
        Path(settings.assistant_root),
        *[travail / nom for nom in DOSSIERS_FERMES],
    ]
    lecture = [
        *[_regle("Read", d) for d in fermes],
        *[_regle("Read", projet, f"/**/{nom}") for nom in CLES_DU_PROJET],
        # Les conversations d'ailleurs, telles que le CLI les garde. Pas tout le
        # dossier : il y range aussi les sorties longues de la sienne.
        *[_regle_des_transcrits(d) for d in autres],
        *[_regle_des_transcrits(d / ".atelier", "-*") for d in autres],
        *[_regle_des_transcrits(d / "sessions", "-*") for d in confreres],
        _regle_des_transcrits(Path(settings.assistant_root), "*"),
        "Read(~/.claude.json)",
        "Read(~/.claude/.credentials.json)",
        _regle("Read", travail / ".claude" / ".credentials.json", ""),
    ]
    ecriture = [
        regle
        for outil in ("Edit", "Write")
        for regle in (
            *[_regle(outil, d) for d in (projet, *fermes, ici / "sessions")],
            *[_regle(outil, travail, f"/**/{nom}") for nom in CONSIGNES_ET_REGLAGES],
            f"{outil}(~/.claude/**)",
            f"{outil}(~/.claude.json)",
        )
    ]
    return {
        "permissions": {
            "allow": [
                _regle("Read", projet),
                _regle("Read", ici),
                "TodoWrite",
                "mcp__atelier",
                "mcp__wikichat",
                _regle("Edit", ici / NOTES, ""),
                _regle("Write", ici / NOTES, ""),
            ],
            "deny": [*NATIFS_REFUSES, *lecture, *ecriture],
        },
    }


def projet_du_dossier(settings: Any, cwd: Path | str) -> str:
    """Le projet dont ce dossier est une conversation d'Assistant, ou une chaîne vide."""
    try:
        parties = Path(cwd).resolve().relative_to(Path(settings.assistants_dir).resolve()).parts
    except (OSError, ValueError):
        return ""
    return parties[0] if len(parties) == 3 and parties[1] == "sessions" else ""


def preparer(settings: Any, slug: str, cwd: Path | str) -> bool:
    """À la naissance et avant chaque tour : son rôle, ses notes si elles manquent, ses réglages.

    Rien n'est écrit dans le projet. Rend vrai si un fichier a changé.
    """
    from mcp_gateway.atelier.assistant import _ecrire_si_change, _json, approuver_les_imports

    if not slug or projet_du_dossier(settings, cwd) != slug:
        return False
    ici, conversation = dossier(settings, slug), Path(cwd)
    change = _ecrire_si_change(ici / "CLAUDE.md", texte_du_role(settings, slug))
    if not (ici / NOTES).exists():
        change |= _ecrire_si_change(ici / NOTES, NOTES_AU_DEPART)
    change |= _ecrire_si_change(conversation / ".claude" / "settings.json", _json(reglages(settings, slug)))
    # Sans cela, le CLI ignore les autorisations du dossier et l'import des notes.
    approuver_les_imports(conversation)
    return change


def conversations(settings: Any) -> list[tuple[str, Path]]:
    """Chaque dossier de conversation d'un Assistant de projet, avec son projet."""
    return [
        (d.name, c)
        for d in _sous_dossiers(Path(settings.assistants_dir))
        for c in _sous_dossiers(d / "sessions")
        if not c.is_symlink()
    ]


def adresse_connue(settings: Any, slug: str) -> str:
    """L'adresse à donner aux agents du projet ; vide tant que son Assistant n'a jamais été ouvert."""
    return adresse_de_l_assistant(slug) if (dossier(settings, slug) / "CLAUDE.md").is_file() else ""


__all__ = [
    "KIND",
    "Occupe",
    "ProjetInconnu",
    "a_joindre",
    "active",
    "adresse_connue",
    "conversations",
    "dossier",
    "dossier_des_conversations",
    "est_du_projet",
    "nom_affiche",
    "ouverts",
    "ouvrir",
    "preparer",
    "projet_du_dossier",
    "reglages",
    "texte_du_role",
]
