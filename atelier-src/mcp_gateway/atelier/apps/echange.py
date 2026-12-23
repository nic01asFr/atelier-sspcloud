"""L'échange de fichiers entre l'Atelier et un service de bureau (docs/vision/apps-bureau-contrat.md).

Tout passe en flux : un fichier n'est jamais entier en mémoire. Les fichiers
venus du service vont sous `<projet>/apps/<connecteur>/`, un miroir où le
service gagne. Le jeton du service n'apparaît dans aucun bilan ni message.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote

import httpx

from mcp_gateway.atelier.apps.bureaux import poser_jeton
from mcp_gateway.atelier.apps.services_par_projet import MARQUE_SLUG, ServiceParProjet

MORCEAU = 1024 * 1024
DOSSIER_DES_APPS = "apps"
_LECTEUR = re.compile(r"^[A-Za-z]:")
# Pendant un tour, au-delà : la fin du tour s'en charge (une scène enregistrée
# à chaque appel ne se recopie pas à chaque appel). Une image passe toujours :
# c'est elle que l'agent regarde.
LEGER_OCTETS = 10 * 1024 * 1024
_IMAGES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".exr", ".hdr"})


class CheminRefuse(ValueError):
    """Un chemin qui sortirait du dossier du projet."""


class ErreurEchange(Exception):
    """Une requête d'échange qui n'a pas abouti. Le message ne porte jamais le jeton."""


def chemin_sur(chemin: str) -> str:
    """Un chemin relatif, `/` comme séparateur, sans `..`, `.`, morceau vide, ni racine."""
    if not isinstance(chemin, str) or not chemin or "\\" in chemin or "\x00" in chemin:
        raise CheminRefuse(f"chemin refusé : {chemin!r}")
    if chemin.startswith("/") or _LECTEUR.match(chemin):
        raise CheminRefuse(f"chemin absolu refusé : {chemin!r}")
    morceaux = chemin.split("/")
    if any(m in ("", ".", "..") for m in morceaux):
        raise CheminRefuse(f"chemin refusé : {chemin!r}")
    return "/".join(morceaux)


def est_une_image(chemin: str) -> bool:
    return os.path.splitext(chemin)[1].lower() in _IMAGES


@dataclass(frozen=True)
class FichierDistant:
    chemin: str
    taille: int
    sha256: str


@dataclass
class BilanSynchro:
    copies: list[str] = field(default_factory=list)
    inchanges: list[str] = field(default_factory=list)
    laisses: list[dict[str, int | str]] = field(default_factory=list)
    refuses: list[str] = field(default_factory=list)
    erreur: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sha_du_fichier(chemin: Path) -> str:
    empreinte = hashlib.sha256()
    with chemin.open("rb") as flux:
        for morceau in iter(lambda: flux.read(MORCEAU), b""):
            empreinte.update(morceau)
    return empreinte.hexdigest()


# Les empreintes du miroir : relire chaque fichier à chaque outil coûterait
# autant que de le recopier. Un fichier retouché change de taille ou de date.
_EMPREINTES: dict[str, tuple[int, int, str]] = {}
_EMPREINTES_MAX = 5000
_VERROU_EMPREINTES = threading.Lock()


def _sha_du_miroir(chemin: Path) -> str:
    etat = chemin.stat()
    cle = str(chemin)
    with _VERROU_EMPREINTES:
        connue = _EMPREINTES.get(cle)
    if connue is not None and connue[:2] == (etat.st_size, etat.st_mtime_ns):
        return connue[2]
    sha = _sha_du_fichier(chemin)
    with _VERROU_EMPREINTES:
        if len(_EMPREINTES) >= _EMPREINTES_MAX:
            _EMPREINTES.clear()
        _EMPREINTES[cle] = (etat.st_size, etat.st_mtime_ns, sha)
    return sha


def _morceaux(chemin: Path) -> Iterator[bytes]:
    with chemin.open("rb") as flux:
        yield from iter(lambda: flux.read(MORCEAU), b"")


class ClientEchange:
    """L'interface d'échange d'un service, vue de l'Atelier."""

    def __init__(
        self,
        service: ServiceParProjet,
        jeton: str,
        *,
        transport: httpx.BaseTransport | None = None,
        delai_s: float = 30.0,
    ) -> None:
        self.service = service
        self._jeton = jeton
        self._client = httpx.Client(transport=transport, timeout=delai_s, follow_redirects=False)

    @property
    def seuil(self) -> int:
        return self.service.lourds_au_dela_octets

    def fermer(self) -> None:
        self._client.close()

    def _requete(self, slug: str, chemin: str = "") -> tuple[str, dict[str, str], str]:
        base = self.service.amont.rstrip("/") + self.service.echange.replace(MARQUE_SLUG, quote(slug, safe=""))
        url = base + ("/" + quote(chemin, safe="/") if chemin else "")
        entetes: list[tuple[str, str]] = []
        requete = ""
        if self.service.jeton is not None and self._jeton:
            entetes, requete = poser_jeton([], "", self.service.jeton, self._jeton)
        return url, dict(entetes), requete

    def ouvrir(self, slug: str) -> dict[str, Any]:
        """Demande au service d'ouvrir le projet (Blender : sa scène), pour que le bureau le montre.

        L'adresse suit celle de l'échange : `…/{slug}/fichiers` → `…/{slug}/ouvrir`
        (docs/vision/apps-bureau-contrat.md, section 5). Un service dont l'échange
        n'a pas cette forme n'a pas d'ouverture : rien n'est appelé.
        Rend `{"ouvert": True, …}`, ou `{"ouvert": False, "occupe_par", "reessayer_dans_s", "message"}`
        quand un autre projet a la main ; `ErreurEchange` (sans le jeton) sinon.
        """
        if not self.service.echange.endswith(f"{MARQUE_SLUG}/fichiers"):
            return {"ouvert": False, "sans_ouverture": True}
        url, entetes, requete = self._requete(slug)
        url = url[: -len("/fichiers")] + "/ouvrir"
        try:
            reponse = self._client.post(url, headers=entetes, params=requete or None)
        except httpx.HTTPError as exc:
            raise self._echec("POST", "ouvrir", type(exc).__name__) from None
        try:
            corps = reponse.json()
        except ValueError:
            corps = {}
        corps = corps if isinstance(corps, dict) else {}
        if reponse.status_code == 200:
            return {"ouvert": True, **{k: corps[k] for k in ("fichier", "bascule") if k in corps}}
        if reponse.status_code == 409 and corps.get("occupe_par"):
            return {
                "ouvert": False,
                "occupe_par": str(corps.get("occupe_par"))[:100],
                "reessayer_dans_s": corps.get("reessayer_dans_s"),
                "message": str(corps.get("erreur") or "")[:300],
            }
        raise self._echec("POST", "ouvrir", f"HTTP {reponse.status_code}")

    def _echec(self, methode: str, chemin: str, raison: str) -> ErreurEchange:
        texte = f"{self.service.connecteur} : {methode} {chemin or '(liste)'} — {raison}"
        return ErreurEchange(texte.replace(self._jeton, "***") if self._jeton else texte)

    def lister(self, slug: str, *, enregistrer: bool = True) -> list[FichierDistant]:
        """Les fichiers du projet chez le service.

        `enregistrer=False` : sans enregistrer d'abord le document ouvert. Un
        agent travaille dessus, et la demande attendrait la fin de son script.
        """
        url, entetes, requete = self._requete(slug)
        if not enregistrer:
            requete = f"{requete}&enregistrer=non" if requete else "enregistrer=non"
        try:
            reponse = self._client.get(url, headers=entetes, params=requete or None)
        except httpx.HTTPError as exc:
            raise self._echec("GET", "", type(exc).__name__) from None
        if reponse.status_code != 200:
            raise self._echec("GET", "", f"HTTP {reponse.status_code}")
        try:
            brut = reponse.json().get("fichiers")
        except (ValueError, AttributeError):
            raise self._echec("GET", "", "réponse illisible") from None
        if not isinstance(brut, list):
            raise self._echec("GET", "", "réponse sans liste de fichiers")
        fichiers: list[FichierDistant] = []
        for f in brut:
            if not isinstance(f, dict):
                continue
            taille = f.get("taille")
            fichiers.append(
                FichierDistant(
                    chemin=str(f.get("chemin") if f.get("chemin") is not None else ""),
                    taille=taille if isinstance(taille, int) and not isinstance(taille, bool) else 0,
                    sha256=str(f.get("sha256") or ""),
                )
            )
        return fichiers

    def telecharger(self, slug: str, chemin: str, cible: Path, *, attendu: str = "") -> str:
        """Écrit en flux dans un fichier provisoire voisin, vérifie le sha256, puis remplace la cible."""
        chemin = chemin_sur(chemin)
        url, entetes, requete = self._requete(slug, chemin)
        cible.parent.mkdir(parents=True, exist_ok=True)
        provisoire = cible.with_name(f".{cible.name}.{uuid.uuid4().hex}.partiel")
        empreinte = hashlib.sha256()
        try:
            with self._client.stream("GET", url, headers=entetes, params=requete or None) as reponse:
                if reponse.status_code != 200:
                    raise self._echec("GET", chemin, f"HTTP {reponse.status_code}")
                annonce = attendu or reponse.headers.get("x-sha256", "")
                with provisoire.open("wb") as flux:
                    for morceau in reponse.iter_bytes(MORCEAU):
                        empreinte.update(morceau)
                        flux.write(morceau)
            sha = empreinte.hexdigest()
            if annonce and sha != annonce.lower():
                raise self._echec("GET", chemin, "sha256 différent de celui annoncé")
            os.replace(provisoire, cible)
            return sha
        except httpx.HTTPError as exc:
            raise self._echec("GET", chemin, type(exc).__name__) from None
        finally:
            provisoire.unlink(missing_ok=True)

    def envoyer(self, slug: str, source: Path, chemin: str) -> None:
        """Dépose `source` chez le service sous `chemin`, en flux, avec `X-Sha256`."""
        chemin = chemin_sur(chemin)
        url, entetes, requete = self._requete(slug, chemin)
        entetes["X-Sha256"] = _sha_du_fichier(source)
        try:
            reponse = self._client.put(url, headers=entetes, params=requete or None, content=_morceaux(source))
        except httpx.HTTPError as exc:
            raise self._echec("PUT", chemin, type(exc).__name__) from None
        if reponse.status_code not in (200, 201, 204):
            raise self._echec("PUT", chemin, f"HTTP {reponse.status_code}")


def _assurer_gitignore(dossier_projet: Path) -> None:
    chemin = dossier_projet / ".gitignore"
    if chemin.is_symlink():
        return
    texte = chemin.read_text(encoding="utf-8", errors="replace") if chemin.is_file() else ""
    lignes = {l.strip() for l in texte.splitlines()}
    if {f"{DOSSIER_DES_APPS}/", f"/{DOSSIER_DES_APPS}/", DOSSIER_DES_APPS, f"/{DOSSIER_DES_APPS}"} & lignes:
        return
    if texte and not texte.endswith("\n"):
        texte += "\n"
    chemin.write_text(f"{texte}{DOSSIER_DES_APPS}/\n", encoding="utf-8")


def _sous(racine: Path, chemin: Path) -> bool:
    try:
        chemin.resolve().relative_to(racine.resolve())
        return True
    except ValueError:
        return False


def rapatrier(
    client: ClientEchange,
    slug: str,
    dossier_projet: Path,
    connecteur: str,
    *,
    demandes: list[str] | None = None,
    pendant_le_tour: bool = False,
) -> BilanSynchro:
    """Le miroir `<projet>/apps/<connecteur>/` remis à l'état du service, par différence.

    `pendant_le_tour` : le service n'enregistre pas son document avant, et les
    fichiers de plus de `LEGER_OCTETS` autres que des images sont laissés.
    """
    bilan = BilanSynchro()
    try:
        distants = client.lister(slug, enregistrer=not pendant_le_tour)
    except ErreurEchange as exc:
        bilan.erreur = str(exc)
        return bilan
    racine = dossier_projet / DOSSIER_DES_APPS / connecteur
    attendue = dossier_projet.resolve() / DOSSIER_DES_APPS / connecteur
    try:
        racine.mkdir(parents=True, exist_ok=True)
        if racine.resolve() != attendue:
            # `apps` ou `apps/<connecteur>` est un lien : rien n'y est écrit.
            bilan.erreur = f"{DOSSIER_DES_APPS}/{connecteur} n'est pas un dossier du projet (lien) : rien copié"
            return bilan
        _assurer_gitignore(dossier_projet)
    except OSError as exc:
        bilan.erreur = f"{DOSSIER_DES_APPS}/{connecteur} : {type(exc).__name__}"
        return bilan
    voulus = set(demandes or [])
    erreurs: list[str] = []
    for distant in distants:
        try:
            chemin = chemin_sur(distant.chemin)
        except CheminRefuse:
            bilan.refuses.append(distant.chemin)
            continue
        cible = racine.joinpath(*chemin.split("/"))
        try:
            # Avant de créer quoi que ce soit : le plus proche ancêtre qui existe
            # doit rester dans le miroir (un lien posé dedans n'y mène pas dehors).
            ancetre = cible.parent
            while not ancetre.exists() and ancetre != racine:
                ancetre = ancetre.parent
            if not _sous(attendue, ancetre) or (cible.exists() and not _sous(attendue, cible)):
                bilan.refuses.append(distant.chemin)
                continue
            if cible.is_file() and _sha_du_miroir(cible) == distant.sha256.lower():
                bilan.inchanges.append(chemin)
                continue
            seuil = client.seuil
            if pendant_le_tour and not est_une_image(chemin):
                seuil = min(seuil, LEGER_OCTETS)
            if distant.taille > seuil and chemin not in voulus:
                bilan.laisses.append({"chemin": chemin, "taille": distant.taille})
                continue
            cible.parent.mkdir(parents=True, exist_ok=True)
            if not _sous(attendue, cible.parent):
                bilan.refuses.append(distant.chemin)
                continue
            client.telecharger(slug, chemin, cible, attendu=distant.sha256)
            bilan.copies.append(chemin)
        except ErreurEchange as exc:
            erreurs.append(str(exc))
        except OSError as exc:
            # Un fichier qui ne s'écrit pas (un dossier à sa place, disque plein…) n'arrête pas les autres.
            erreurs.append(f"{connecteur} : {chemin} — {type(exc).__name__}")
    bilan.erreur = " ; ".join(erreurs)
    return bilan


def deposer(
    client: ClientEchange,
    slug: str,
    dossier_projet: Path,
    fichiers: list[str],
) -> BilanSynchro:
    """Envoie au service des fichiers du projet, sous le même chemin chez lui."""
    bilan = BilanSynchro()
    racine = dossier_projet.resolve()
    erreurs: list[str] = []
    for demande in fichiers:
        try:
            chemin = chemin_sur(demande)
        except CheminRefuse:
            bilan.refuses.append(demande)
            continue
        source = dossier_projet.joinpath(*chemin.split("/"))
        reel = source.resolve()
        if not _sous(racine, reel) or not reel.is_file():
            bilan.refuses.append(demande)
            continue
        try:
            client.envoyer(slug, reel, chemin)
            bilan.copies.append(chemin)
        except ErreurEchange as exc:
            erreurs.append(str(exc))
        except OSError as exc:
            erreurs.append(f"{chemin} — {type(exc).__name__}")
    bilan.erreur = " ; ".join(erreurs)
    return bilan


__all__ = [
    "BilanSynchro",
    "CheminRefuse",
    "ClientEchange",
    "ErreurEchange",
    "FichierDistant",
    "LEGER_OCTETS",
    "chemin_sur",
    "deposer",
    "est_une_image",
    "rapatrier",
]
