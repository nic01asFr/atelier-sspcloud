"""Ce qu'un agent qui en a lancé un autre peut autoriser à sa place.

Un lancement *supervisé* pose ses demandes d'autorisation au lieu de les
refuser en silence ; c'est le lanceur — un agent, pas la personne — qui répond
par `atelier_decider`. Il ne répond pas à tout : ce module trace la frontière,
et c'est l'Atelier qui l'applique, pas une consigne.

Dans le périmètre (le lanceur peut accepter) : lire et écrire **dans le dossier
du projet** (et lire, sans écrire, les bilans d'arrêt de l'Atelier), et lancer des commandes locales courantes sur ses fichiers.
Un Assistant peut aussi faire lire ou copier un fichier de **son propre dossier** de conversation : il l'a écrit, et il
pourrait en recopier le contenu dans sa consigne (`_fichier_du_lanceur`).
Hors périmètre (reste à la personne) : tout ce qui sort du projet, touche aux
clés (`.secrets`), au dépôt (`.git`), au réseau, aux envois (`git push`), aux
suppressions récursives, ou passe par un autre outil (Onyxia, wikichat, web).

Limite connue : un script du projet lancé par `python` ou `node` fait ce que son
code fait ; le périmètre le traite comme local, car l'agent l'écrit lui-même
avec les droits d'édition qu'on lui laisse. Installer des dépendances
(`pip`, `npm`, `uv`) sort du local : cela remonte à la personne.

La frontière est volontairement étroite : dans le doute, la demande reste posée
et la personne la voit dans l'Atelier. Refuser à tort coûte un clic ; accepter à
tort ne se rattrape pas.
"""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from mcp_gateway.atelier.decisions import Demande, chemins_vises

OUTILS_DE_LECTURE = frozenset({"Read", "Glob", "Grep", "LS", "NotebookRead"})
OUTILS_D_ECRITURE = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})

# Commandes locales courantes ; tout autre programme remonte à la personne.
PROGRAMMES_LOCAUX = frozenset(
    {
        "ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "sort", "uniq", "diff", "tree",
        "echo", "printf", "pwd", "true", "false", "test", "which", "stat", "file", "du",
        "mkdir", "touch", "cp", "mv", "sed", "awk", "cut", "tr", "jq",
        "python", "python3", "node", "pytest", "ruff", "tsc",
        "git",
    }
)
# `git` : lire et préparer un commit, jamais envoyer ni réécrire.
SOUS_COMMANDES_GIT = frozenset(
    {"status", "diff", "log", "show", "branch", "add", "commit", "restore", "stash", "rev-parse", "ls-files", "blame"}
)
# Mettre à jour son propre clone depuis le dépôt d'origine : seul `git fetch origin [branche]` et
# `git merge --ff-only [origin/]branche` (ni option, ni autre dépôt, ni vraie fusion). Le reste
# de `git` réseau (`push`, `pull`, `remote`, `clone`) reste à la personne.
_NOM_DE_BRANCHE = re.compile(r"^(?:origin/)?[A-Za-z0-9][A-Za-z0-9._/-]*$")
# Options de `git` placées avant la sous-commande. `-C <dossier>` est vérifié à part ; toute autre
# option (`-c core.pager=…`, `--exec-path`, `--git-dir`) peut lancer un programme ou viser un autre
# dépôt : elle remonte à la personne.
OPTIONS_GIT_SANS_EFFET = frozenset({"--no-pager", "-P", "--no-optional-locks"})
# La seule cible hors du projet : y écrire ne garde rien, y lire ne rend rien.
CORBEILLE = "/dev/null"
# Ce qui sort du local, quel que soit le programme.
MOTIFS_INTERDITS = re.compile(
    r"(?:^|[\s/='\"])\.secrets(?:[/\s'\"]|$)"
    r"|(?:^|[\s/='\"])\.git(?:/|[\s'\"]|$)"
    r"|\b(?:curl|wget|ssh|scp|rsync|nc|ncat|sudo|su|kubectl|helm|docker|chmod|chown|kill|pkill|killall)\b"
    r"|\bgit\s+(?:push|reset|clean|checkout|rebase|remote|config|filter)\b"
    r"|\brm\s+-\w*[rf]"
    r"|\b(?:pip3?|npm|npx|yarn|pnpm|uv|apt|apt-get)\b"
    r"|\bpython3?\s+-m\s+(?:pip|venv|ensurepip)\b"
)
# `which curl` cherche un programme sans le lancer : son nom n'est pas un appel au réseau. Seule une
# commande entière faite de noms simples est reconnue ; un chemin, une variable ou une adresse, non.
_RECHERCHE_DE_PROGRAMMES = re.compile(
    r"(?:^|(?<=[;&|\n]))[ \t]*which(?:[ \t]+[A-Za-z0-9][A-Za-z0-9._+-]*)+(?=[ \t]*(?:$|[;&|\n]|2?>[ \t]*/dev/null(?:\s|[;&|]|$)))"
)
_REDIRECTION_DE_FLUX = re.compile(r"\d*>&\d+")
_ECRIT_TOUT = re.compile(r"&>>?")
_SEPARATEURS = re.compile(r"\|\||&&|[;|&\n]|\$\(|`|\)")
_REDIRECTION = re.compile(r"^\d*(?:>>?|<)(.*)$")
# Un `.` initial n'est jamais couvert par `*`, `?` ou `[` : seul un composant qui
# commence par `.` et porte un joker peut viser `.secrets` ou `.git`.
_JOKER_CACHE = re.compile(r"(?:^|/)\.[^/]*[*?\[]")
_SUBSTITUTION = re.compile(r"[<>]\(")
# Du code écrit dans la commande même : on ne sait pas ce qu'il fait.
_CODE_EN_LIGNE = {
    "python": {"-c"},
    "python3": {"-c"},
    "node": {"-e", "-p", "--eval", "--print"},
}
# Ce qui lit un fichier sans pouvoir l'écrire ni le déplacer, et les options de `cp` qui ne changent
# ni la destination ni la nature de la copie (`-t` la déplace, `-s` et `-l` posent un lien).
LECTEURS = frozenset({"cat", "head", "tail", "wc", "grep", "diff", "stat", "file"})
OPTIONS_DE_CP = frozenset({"-f", "-n", "-p", "-v"})
_ACTIONS_DE_FIND = {"-exec", "-execdir", "-ok", "-okdir", "-delete"}


def _dedans(chemin: str, racine: Path) -> bool:
    """Le chemin, résolu, est dans le projet (et pas dans un dossier réservé)."""
    if not chemin or "\x00" in chemin:
        return False
    brut = os.path.expanduser(chemin)
    candidat = Path(brut) if os.path.isabs(brut) else racine / brut
    try:
        reel = candidat.resolve()
        base = racine.resolve()
    except OSError:
        return False
    if reel != base and base not in reel.parents:
        return False
    relatif = reel.relative_to(base).parts
    return not (relatif and relatif[0] in {".secrets", ".git"})


def dossier_des_arrets(racine: Path) -> Path | None:
    """Le dossier où l'Atelier note ce qui s'est passé à l'arrêt : `<work>/.atelier-etat/arrets`.

    Seule exception à « dans le projet », et en **lecture seule** : c'est ce qui permet à un lanceur de
    constater un arrêt (identifiants de conversations, durées, jamais de contenu ni de clé). Le reste de
    `.atelier-etat/` n'en fait pas partie : il porte des jetons (`gardiens/pilotage.jeton`).
    `None` si la racine n'est pas un dossier de `<work>/projects/`.
    """
    if racine.parent.name != "projects":
        return None
    return racine.parent.parent / ".atelier-etat" / "arrets"


def _dans_les_arrets(chemin: str, racine: Path) -> bool:
    """Le chemin, résolu, est dans le dossier des bilans d'arrêt (liens et `..` suivis)."""
    dossier = dossier_des_arrets(racine)
    if dossier is None or not chemin or "\x00" in chemin:
        return False
    brut = os.path.expanduser(chemin)
    candidat = Path(brut) if os.path.isabs(brut) else racine / brut
    try:
        reel = candidat.resolve()
        base = dossier.resolve()
    except OSError:
        return False
    return base in reel.parents


def _fichier_du_lanceur(chemin: str, dossier: Path | None) -> bool:
    """Un fichier existant du dossier de la conversation qui a lancé, liens et `..` suivis.

    Fichier par fichier : ni dossier entier, ni joker, ni nom caché (`.claude`
    porte les réglages de la conversation).
    """
    if dossier is None or "\x00" in chemin or not os.path.isabs(chemin):
        return False
    try:
        reel = Path(chemin).resolve()
        base = dossier.resolve()
        relatif = reel.relative_to(base).parts
        return bool(relatif) and not any(p.startswith(".") for p in relatif) and reel.is_file()
    except (OSError, ValueError):
        return False


def _mots_lus(mots: list[str]) -> set[int]:
    """Les rangs des mots que la commande ne fait que lire ; vide si l'on n'en est pas sûr."""
    rangs = [i for i, m in enumerate(mots) if i and not m.startswith("-")]
    if mots[0] in LECTEURS:
        return {i for i in rangs if not mots[i - 1].endswith((">", "<"))}
    if any(">" in m or "<" in m for m in mots):
        return set()  # une redirection cacherait lequel est la destination
    options = {m for m in mots[1:] if m.startswith("-")}
    if mots[0] == "cp" and options <= OPTIONS_DE_CP and len(rangs) > 1:
        return set(rangs[:-1])  # le dernier est la destination
    return set()


def _mot_local(mot: str, racine: Path) -> str | None:
    """None si ce mot de la commande reste dans le projet ; sinon pourquoi."""
    if mot.startswith("-"):
        # `--sortie=/ailleurs` : la valeur d'une option est un chemin comme un autre.
        mot = mot.partition("=")[2]
        if not mot:
            return None
    if mot == CORBEILLE:
        return None
    if "$" in mot and mot.replace("$?", "") .count("$"):
        return f"variable non résolue : {mot}"
    if _JOKER_CACHE.search(mot):
        return f"joker sur un nom caché : {mot}"
    if mot.startswith(("/", "~")) or "/" in mot or ".." in mot.split("/"):
        if not _dedans(mot.rstrip("*?[") or ".", racine):
            return f"chemin hors du projet : {mot}"
    return None


def _git_sans_ses_options(mots: list[str], racine: Path) -> tuple[list[str], str | None]:
    """`git -C <projet> status` devient `git status`, si le dossier est dans le projet.

    Rend la commande sans ses options globales, et la raison du refus s'il y en a une.
    """
    reste = mots[1:]
    while reste and reste[0].startswith("-"):
        option = reste.pop(0)
        if option in OPTIONS_GIT_SANS_EFFET:
            continue
        if option != "-C":
            return mots, f"option de git à vérifier : {option}"
        dossier = reste.pop(0) if reste else ""
        if not _dedans(dossier, racine) or _mot_local(dossier, racine):
            return mots, f"git visant un dossier hors du projet : {dossier or '?'}"
    return [mots[0], *reste], None


def _synchronisation_du_clone(mots: list[str]) -> bool:
    """`git fetch origin [branche]` ou `git merge --ff-only [origin/]branche`, rien d'autre."""
    if len(mots) < 2:
        return False
    sous, reste = mots[1], mots[2:]
    if sous == "fetch":
        return (
            bool(reste)
            and reste[0] == "origin"
            and len(reste) <= 2
            and all(_NOM_DE_BRANCHE.match(m) and ".." not in m for m in reste[1:])
        )
    if sous == "merge":
        return (
            len(reste) == 2
            and reste[0] == "--ff-only"
            and bool(_NOM_DE_BRANCHE.match(reste[1]))
            and ".." not in reste[1]
        )
    return False


def _commande_locale(commande: str, racine: Path, du_lanceur: Path | None = None) -> str | None:
    """None si la commande est locale ; sinon, pourquoi elle remonte à la personne."""
    commande = _RECHERCHE_DE_PROGRAMMES.sub(" which ", commande)
    if MOTIFS_INTERDITS.search(commande) or _SUBSTITUTION.search(commande):
        return "sort du local (réseau, clés, dépôt, envoi, suppression récursive)"
    nette = _ECRIT_TOUT.sub(">", _REDIRECTION_DE_FLUX.sub(" ", commande))
    for morceau in _SEPARATEURS.split(nette):
        morceau = morceau.strip()
        if not morceau:
            continue
        try:
            mots = shlex.split(morceau)
        except ValueError:
            return "commande illisible"
        # Les guillemets recollent `.s''ecrets` : on relit la commande une fois dénouée.
        if MOTIFS_INTERDITS.search(" ".join(mots)):
            return "sort du local (réseau, clés, dépôt, envoi, suppression récursive)"
        while mots and "=" in mots[0] and not mots[0].startswith(("-", "/", ".")):
            mots = mots[1:]  # VAR=valeur devant la commande
        if not mots:
            continue
        programme = os.path.basename(mots[0])
        if programme not in PROGRAMMES_LOCAUX:
            return f"programme hors de la liste locale : {programme}"
        if programme == "git":
            mots, raison = _git_sans_ses_options(mots, racine)
            if raison:
                return raison
            sous = mots[1] if len(mots) > 1 else ""
            if _synchronisation_du_clone(mots):
                continue
            if sous not in SOUS_COMMANDES_GIT:
                return f"git {sous or '?'} n'est pas une commande locale de lecture ou de commit"
        if programme == "find" and _ACTIONS_DE_FIND & set(mots):
            return "find lance une autre commande ou supprime"
        if _CODE_EN_LIGNE.get(programme, set()) & set(mots[1:]):
            return f"{programme} exécute du code écrit dans la commande"
        lus = _mots_lus(mots)
        suite = enumerate(mots[1:], 1)
        for rang, mot in suite:
            if rang in lus and _fichier_du_lanceur(mot, du_lanceur):
                continue
            redirection = _REDIRECTION.match(mot)
            if redirection:
                mot = redirection.group(1) or next(suite, (0, ""))[1]
                if not mot:
                    return "redirection sans cible"
                if mot.startswith("-"):
                    mot = "./" + mot
            raison = _mot_local(mot, racine)
            if raison:
                return raison
    return None


def hors_perimetre(demande: Demande, racine: Path, du_lanceur: Path | None = None) -> str | None:
    """None si le lanceur peut autoriser cette demande ; sinon la raison, en une phrase.

    `du_lanceur` : le dossier de la conversation de l'Assistant qui a lancé,
    dont il peut faire lire les fichiers ; `None` pour tout autre lanceur.

    Une question posée à la personne (`AskUserQuestion`) n'est jamais au
    lanceur : elle lui est adressée.
    """
    if demande.genre == "question":
        return "c'est une question pour la personne"
    outil = demande.outil
    chemins = chemins_vises(demande)
    if outil in OUTILS_DE_LECTURE or outil in OUTILS_D_ECRITURE:
        for chemin in chemins:
            if _dedans(chemin, racine):
                continue
            if outil in OUTILS_DE_LECTURE and _dans_les_arrets(chemin, racine):
                continue
            if outil == "Read" and _fichier_du_lanceur(chemin, du_lanceur):
                continue
            return f"chemin hors du projet ou réservé : {chemin}"
        return None
    if outil == "Bash":
        commande = str(demande.arguments.get("command") or "")
        if not commande.strip():
            return "commande vide"
        return _commande_locale(commande, racine, du_lanceur)
    return f"l'outil {outil} n'est pas du périmètre du lanceur"


def resume_de_la_demande(demande: Demande) -> str:
    """Une ligne qui dit ce que l'agent veut faire, pour la liste du lanceur."""
    if demande.outil == "Bash":
        return "Bash : " + str(demande.arguments.get("command") or "")[:200]
    chemins = chemins_vises(demande)
    return f"{demande.outil}" + (f" : {chemins[0]}" if chemins else "")
