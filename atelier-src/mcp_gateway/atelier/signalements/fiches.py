"""Le registre des signalements : une fiche par problème, dans `~/work/.atelier-etat/signalements/`.

Un agent qui bute sur un défaut le dit une fois ; dix agents qui butent sur le
même défaut font une fiche et dix occurrences. Le rapprochement est prudent,
car une fiche de trop se regroupe au tri, une demande fondue dans une autre se
perd : même genre, même outil, et la même erreur ou un résumé fait des mêmes
mots. Chaque occurrence garde les siens, qu'on lit avant d'écarter la fiche.

Ce module ne connaît ni le service ni le catalogue, et ne retire aucun secret :
l'appelant filtre ce qu'il lui confie (`commandes/signalements.py`).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.commandes.journal import empreinte, maintenant

BUG = "bug"
EVOLUTION = "evolution"
GENRES = (BUG, EVOLUTION)

NOUVELLE = "nouvelle"
ECARTEE = "ecartee"
ETATS = (NOUVELLE, ECARTEE)

RESUME_MAX = 200
TEXTE_MAX = 2000
OUTIL_MAX = 120
OCCURRENCES_GARDEES = 20
# En dessous, « rien » ou « erreur » ne désigne pas un problème : le résumé s'y ajoute.
MOTS_D_UNE_ERREUR = 4

FICHIER_DE_VERSION = Path("/opt/atelier/VERSION")

_ID = re.compile(r"^sg-[0-9]{8}-[0-9a-f]{8}$")
_CHEMIN = re.compile(r"(?:[a-z]:)?(?:[\\/][^\s\\/:'\"()]+)+")
# Un identifiant : au moins six chiffres hexadécimaux, dont un chiffre (« facade » est un mot).
_HEXADECIMAL = re.compile(r"\b(?=[0-9a-f-]*[0-9])[0-9a-f][0-9a-f-]{5,}\b")
_NOMBRE = re.compile(r"[0-9]+")
_HORS_MOT = re.compile(r"[^a-z#]+")
_MOT = re.compile(r"[a-z0-9]+")
_MOTS_VIDES = frozenset(
    "a au aux avec ce ces cette d dans de des du elle en est et il je l la le les leur ma mes mon n ne on ou par pas "
    "plus pour qu que qui s sa se ses si son sont sur un une".split()
) - {"pas", "plus", "sur", "ne"}
COUPE = " […] "
# D'une trace d'appel, l'erreur est à la fin : on en garde plus que du début.
PART_DU_DEBUT = 0.3


class ErreurDeSignalement(ValueError):
    """Un signalement mal formé, ou une fiche inconnue."""


@dataclass
class Fiche:
    id: str
    genre: str
    resume: str
    attendu: str
    obtenu: str
    contexte: str = ""
    outil: str = ""
    bloquant: bool = False
    etat: str = NOUVELLE
    motif: str = ""
    empreinte: str = ""
    creee_le: str = ""
    modifiee_le: str = ""
    # `occurrences` ne garde que les dernières ; `total` les compte toutes.
    total: int = 0
    occurrences: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fiche(brut: Any) -> Fiche | None:
    """La fiche d'un fichier, ou None s'il est abîmé : une fiche illisible ne cache pas les autres."""
    if not isinstance(brut, dict) or not isinstance(brut.get("occurrences"), list):
        return None
    champs = set(Fiche.__dataclass_fields__)
    try:
        fiche = Fiche(**{k: v for k, v in brut.items() if k in champs})
    except TypeError:
        return None
    textes = (fiche.id, fiche.genre, fiche.resume, fiche.outil, fiche.empreinte, fiche.etat, fiche.modifiee_le)
    if not all(isinstance(t, str) for t in textes) or not isinstance(fiche.total, int):
        return None
    if not all(isinstance(o, dict) for o in fiche.occurrences):
        return None
    return fiche


def _couper(texte: Any, maximum: int) -> str:
    texte = str(texte or "").strip()
    return texte if len(texte) <= maximum else texte[:maximum] + "…"


def _couper_au_milieu(texte: Any, maximum: int = TEXTE_MAX) -> str:
    texte = str(texte or "").strip()
    if len(texte) <= maximum:
        return texte
    debut = int(maximum * PART_DU_DEBUT)
    return texte[:debut] + COUPE + texte[-(maximum - debut):]


def _sans_accents(texte: str) -> str:
    return unicodedata.normalize("NFKD", texte.casefold()).encode("ascii", "ignore").decode("ascii")


def _memes_mots(resume_a: str, resume_b: str) -> bool:
    """La même phrase, à l'ordre, aux petits mots et au pluriel près. Un seul mot différent suffit à dire non."""
    a, b = (
        {m.rstrip("sx") or m for m in _MOT.findall(_sans_accents(r)) if m not in _MOTS_VIDES}
        for r in (resume_a, resume_b)
    )
    return len(a) >= 2 and a == b


def _normaliser(texte: str) -> str:
    """Le texte sans ce qui change d'une fois à l'autre : casse, accents, chemins, identifiants, nombres."""
    t = _sans_accents(texte)
    for motif in (_CHEMIN, _HEXADECIMAL, _NOMBRE):
        t = motif.sub("#", t)
    return " ".join(m for m in _HORS_MOT.split(t) if m)


def empreinte_du_probleme(genre: str, outil: str, obtenu: str, resume: str = "") -> str:
    erreur = _normaliser(obtenu)
    # Une évolution n'a pas d'erreur : deux demandes peuvent partir du même constat.
    if genre == EVOLUTION or len(erreur.split()) < MOTS_D_UNE_ERREUR:
        erreur = f"{erreur} | {_normaliser(resume)}"
    return empreinte(genre, outil.casefold(), erreur)


def dossier_des_signalements(work_dir: Path) -> Path:
    return Path(work_dir) / ".atelier-etat" / "signalements"


def commit_en_service() -> str:
    """Le commit de l'Atelier qui tourne ; vide si rien ne le dit (poste de développement)."""
    commit = (os.environ.get("ATELIER_COMMIT") or "").strip()
    if commit:
        return commit
    try:
        return FICHIER_DE_VERSION.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


class RegistreDesSignalements:
    def __init__(self, dossier: Path) -> None:
        self.dossier = Path(dossier)
        self._verrou = threading.Lock()

    # ── Stockage ────────────────────────────────────────────────────────

    def _ecrire(self, fiche: Fiche) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        chemin = self.dossier / f"{fiche.id}.json"
        temporaire = chemin.with_name(f"{chemin.name}.{secrets.token_hex(4)}.tmp")
        temporaire.write_text(json.dumps(fiche.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporaire, chemin)

    def _lire_le_fichier(self, chemin: Path) -> Fiche | None:
        try:
            fiche = _fiche(json.loads(chemin.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None
        return fiche if fiche is not None and fiche.id == chemin.stem else None

    def lire(self, identifiant: str) -> Fiche | None:
        if not _ID.match(str(identifiant or "")):
            return None
        return self._lire_le_fichier(self.dossier / f"{identifiant}.json")

    def lister(self, *, etat: str = "", genre: str = "") -> list[Fiche]:
        """Les fiches lisibles : les bloquantes d'abord, puis les plus récemment vues."""
        if not self.dossier.is_dir():
            return []
        fiches = [f for f in map(self._lire_le_fichier, self.dossier.glob("sg-*.json")) if f is not None]
        fiches = [f for f in fiches if (not etat or f.etat == etat) and (not genre or f.genre == genre)]
        fiches.sort(key=lambda f: (f.modifiee_le, f.id), reverse=True)
        fiches.sort(key=lambda f: not f.bloquant)
        return fiches

    # ── Écriture ────────────────────────────────────────────────────────

    def _deja_connue(self, genre: str, outil: str, resume: str, cle: str) -> Fiche | None:
        fiches = self.lister(genre=genre)
        for fiche in fiches:
            if fiche.empreinte == cle:
                return fiche
        for fiche in fiches:
            # Une fiche écartée ne reprend que la même erreur : un même résumé
            # ne doit pas faire taire un problème nouveau.
            if fiche.etat == ECARTEE or fiche.outil.casefold() != outil.casefold():
                continue
            if _memes_mots(fiche.resume, resume):
                return fiche
        return None

    def signaler(
        self,
        *,
        genre: str,
        resume: str,
        attendu: str,
        obtenu: str,
        contexte: str = "",
        outil: str = "",
        bloquant: bool = False,
        acteur: str = "",
        projet: str = "",
        conversation: str = "",
        commit: str = "",
    ) -> tuple[Fiche, bool]:
        """Ouvre une fiche, ou ajoute une occurrence à celle qui existe. Rend (fiche, neuve)."""
        if genre not in GENRES:
            raise ErreurDeSignalement(f"genre : {' ou '.join(GENRES)}")
        resume = _couper(" ".join(str(resume or "").split()), RESUME_MAX)
        attendu, obtenu, contexte = map(_couper_au_milieu, (attendu, obtenu, contexte))
        for nom, valeur in (("resume", resume), ("attendu", attendu), ("obtenu", obtenu)):
            if not valeur:
                raise ErreurDeSignalement(f"{nom} requis")
        outil = _couper(" ".join(str(outil or "").split()), OUTIL_MAX)
        cle = empreinte_du_probleme(genre, outil, obtenu, resume)
        quand = maintenant()
        occurrence = {
            "quand": quand,
            "acteur": acteur,
            "projet": projet,
            "conversation": conversation,
            "commit": commit,
            "resume": resume,
            "attendu": attendu,
            "obtenu": obtenu,
            "contexte": contexte,
        }
        with self._verrou:
            fiche = self._deja_connue(genre, outil, resume, cle)
            neuve = fiche is None
            if fiche is None:
                fiche = Fiche(
                    id=f"sg-{quand[:10].replace('-', '')}-{secrets.token_hex(4)}",
                    genre=genre,
                    resume=resume,
                    attendu=attendu,
                    obtenu=obtenu,
                    contexte=contexte,
                    outil=outil,
                    empreinte=cle,
                    creee_le=quand,
                )
            fiche.bloquant = fiche.bloquant or bool(bloquant)
            fiche.modifiee_le = quand
            fiche.total += 1
            fiche.occurrences = [*fiche.occurrences, occurrence][-OCCURRENCES_GARDEES:]
            self._ecrire(fiche)
        return fiche, neuve

    def _changer(self, identifiant: str, etat: str, motif: str) -> Fiche:
        with self._verrou:
            fiche = self.lire(identifiant)
            if fiche is None:
                raise ErreurDeSignalement(f"signalement inconnu : {str(identifiant)[:60]}")
            fiche.etat, fiche.motif = etat, _couper(motif, RESUME_MAX)
            fiche.modifiee_le = maintenant()
            self._ecrire(fiche)
        return fiche

    def ecarter(self, identifiant: str, motif: str = "") -> Fiche:
        return self._changer(identifiant, ECARTEE, motif)

    def rouvrir(self, identifiant: str) -> Fiche:
        return self._changer(identifiant, NOUVELLE, "")
