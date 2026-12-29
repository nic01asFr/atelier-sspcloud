"""Les versions figées d'une application : la copie d'un commit, qui ne change plus.

Sans version, l'adresse d'une application montre les fichiers de travail du
projet : un agent qui modifie le code modifie ce que la personne utilise. Une
version est une copie de ce code, préparée et testée à part, que l'on met en
service et à laquelle on peut revenir (`docs/vision/diffusion.md`).

Tout vit hors du projet, sous `~/work/.atelier-prod/<projet>/<nom>/` :

- `v<n>/` : la copie du commit, avec ses dépendances, en lecture seule ;
- `v<n>.json`, `v<n>.fichiers.json`, `v<n>.log` : ce qu'elle est, l'empreinte
  de chacun de ses fichiers, la sortie de la préparation et des tests ;
- `etat.json` : la version en service ; absent, ce sont les fichiers du projet ;
- `sauvegardes/` : les données, avant chaque changement de version.

Les choix, et leur raison :

- La préparation et les tests (`commandes` de `.atelier/projet.json`) tournent
  **dans la copie** : un fichier oublié au commit fait échouer la version, au
  lieu de manquer le jour où l'on déplace le projet.
- Ils n'ont aucun secret dans leur environnement : installer des dépendances
  exécute du code venu d'Internet.
- Ce que les tests ont modifié est remis comme avant eux.
- L'empreinte porte sur les fichiers du commit, relus avant chaque lancement.
  Elle voit une retouche par mégarde ; ce n'est pas une barrière contre un
  agent, qui tourne sous le même compte que l'Atelier. Les dépendances
  installées sont en lecture seule, sans empreinte.
- Une version ne se corrige pas : on en fige une autre.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import stat
import subprocess
import tarfile
import time
from pathlib import Path
from typing import Any, Callable

from mcp_gateway.atelier.apps.manifeste import (
    DOSSIER_ARTEFACTS,
    ArtefactInconnu,
    ManifesteInvalide,
    charger_manifeste,
    dossier_artefact,
    nom_valide,
)
from mcp_gateway.atelier.apps.superviseur import ErreurApplication, _signaler_groupe, environnement_de_base
from mcp_gateway.atelier.config import AtelierSettings

log = logging.getLogger("atelier.apps.versions")

EN_COURS = "en_cours"
PRETE = "prete"
ECHEC = "echec"

DOSSIER_VERSIONS = ".atelier-prod"
DOSSIER_DONNEES = "donnees"
DOSSIER_DONNEES_BROUILLON = "donnees-brouillon"

_COMMIT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
_META = re.compile(r"^v(\d+)\.json$")
SORTIE_MAX = 3000
HORS_VERSION_MAX = 50


class ErreurDeVersion(ErreurApplication):
    """Une version qu'on ne peut ni figer ni servir, avec la raison lisible."""


class _Echec(Exception):
    """La fabrication d'une version s'arrête là ; le message va dans `raison`."""


def _ecrire_json(chemin: Path, donnees: Any) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(chemin.name + ".tmp")
    provisoire.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(provisoire, chemin)


def _maintenant() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _git(racine: Path, *args: str, sortie: Any = subprocess.PIPE) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(  # noqa: S603 - arguments fixés ici, pas de shell
            ["git", "-C", str(racine), "-c", "core.fsmonitor=false", *args],
            stdin=subprocess.DEVNULL,
            stdout=sortie,
            stderr=subprocess.PIPE,
            env={**environnement_de_base(racine), "GIT_TERMINAL_PROMPT": "0"},
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ErreurDeVersion(f"git : {exc}") from None


def _texte(fini: subprocess.CompletedProcess[bytes]) -> str:
    return (fini.stdout or b"").decode("utf-8", "replace").strip()


def _parcourir(racine: Path) -> list[Path]:
    """Tout ce que contient un dossier, liens compris mais jamais suivis."""
    chemins = [racine]
    for base, dossiers, fichiers in os.walk(racine, followlinks=False):
        chemins += [Path(base) / n for n in (*dossiers, *fichiers)]
    return chemins


def _droits(racine: Path, *, ecriture: bool) -> None:
    for chemin in _parcourir(racine):
        # `chmod` suit les liens : celui de `.venv/bin/python` toucherait au
        # Python du système.
        if chemin.is_symlink():
            continue
        mode = stat.S_IMODE(chemin.stat().st_mode)
        os.chmod(chemin, mode | stat.S_IWUSR if ecriture else mode & ~0o222)


def _effacer(dossier: Path) -> None:
    if dossier.is_dir() and not dossier.is_symlink():
        _droits(dossier, ecriture=True)
        shutil.rmtree(dossier)


def _empreinte_du_fichier(chemin: Path) -> str:
    if chemin.is_symlink():
        return "lien:" + os.readlink(chemin)
    h = hashlib.sha256()
    with open(chemin, "rb") as flux:
        for bloc in iter(lambda: flux.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _resume(empreintes: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(sorted(empreintes.items())).encode("utf-8")).hexdigest()


class Versions:
    """Les versions des applications de tous les projets."""

    def __init__(self, settings: AtelierSettings, racine_projet: Callable[[str], Path]) -> None:
        self.settings = settings
        self.racine_projet = racine_projet
        self.delai_s = 1800.0
        self.copies_gardees = 5
        self.sauvegardes_gardees = 10
        self._taches: dict[tuple[str, str, int], asyncio.Task[None]] = {}
        self._verrous: dict[tuple[str, str], asyncio.Lock] = {}
        # Une préparation à la fois : elle partage le pod avec les conversations.
        self._place = asyncio.Semaphore(1)

    # ── Emplacements ──────────────────────────────────────────────────

    def dossier(self, slug: str, nom: str) -> Path:
        self.racine_projet(slug)
        if not nom_valide(nom):
            raise ErreurDeVersion(f"nom d'artefact invalide : {nom!r}")
        return self.settings.work_dir / DOSSIER_VERSIONS / slug / nom

    def copie(self, slug: str, nom: str, numero: int) -> Path:
        return self.dossier(slug, nom) / f"v{int(numero)}"

    def _fichier(self, slug: str, nom: str, numero: int, suffixe: str) -> Path:
        return self.dossier(slug, nom) / f"v{int(numero)}{suffixe}"

    def verrou(self, slug: str, nom: str) -> asyncio.Lock:
        """Tenu par ce qui change la version servie, et par le ménage des copies."""
        return self._verrous.setdefault((slug, nom), asyncio.Lock())

    # ── Lire ──────────────────────────────────────────────────────────

    def _ecrire(self, slug: str, nom: str, version: dict[str, Any]) -> None:
        _ecrire_json(self._fichier(slug, nom, version["numero"], ".json"), version)

    def _lire(self, slug: str, nom: str, numero: int) -> dict[str, Any] | None:
        try:
            version = json.loads(self._fichier(slug, nom, numero, ".json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise ErreurDeVersion(f"fiche de la version {numero} illisible : {exc}") from None
        tache = self._taches.get((slug, nom, numero))
        if version.get("etat") == EN_COURS and (tache is None or tache.done()):
            # Sa préparation est morte avec l'Atelier qui la menait.
            version.update(etat=ECHEC, raison="interrompue par un redémarrage de l'Atelier : figez-la à nouveau")
        return version

    def _numeros(self, slug: str, nom: str) -> list[int]:
        dossier = self.dossier(slug, nom)
        if not dossier.is_dir():
            return []
        return sorted(int(m[1]) for f in dossier.iterdir() if (m := _META.match(f.name)))

    def lister(self, slug: str, nom: str) -> list[dict[str, Any]]:
        """Les versions, de la plus ancienne à la plus récente."""
        servie = self.en_service(slug, nom)
        sortie = []
        for numero in self._numeros(slug, nom):
            version = self._lire(slug, nom, numero)
            if version is not None:
                version["en_service"] = numero == servie
                version["copie"] = self.copie(slug, nom, numero).is_dir()
                sortie.append(version)
        return sortie

    def noms_servis(self, slug: str) -> list[str]:
        """Les applications du projet dont une version figée tient l'adresse."""
        base = self.settings.work_dir / DOSSIER_VERSIONS / slug
        if not base.is_dir():
            return []
        noms = sorted(d.name for d in base.iterdir() if d.is_dir() and nom_valide(d.name))
        return [n for n in noms if self.en_service(slug, n) is not None]

    def etat(self, slug: str, nom: str) -> dict[str, Any]:
        try:
            donnees = json.loads((self.dossier(slug, nom) / "etat.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            # Servir les fichiers de travail à la place exposerait du code que
            # personne n'a mis en service.
            raise ErreurDeVersion(f"état des versions de {slug}/{nom} illisible : {exc}") from None
        return donnees if isinstance(donnees, dict) else {}

    def en_service(self, slug: str, nom: str) -> int | None:
        numero = self.etat(slug, nom).get("en_service")
        return int(numero) if numero else None

    def noter_en_service(self, slug: str, nom: str, numero: int | None, par: str = "") -> None:
        _ecrire_json(
            self.dossier(slug, nom) / "etat.json",
            {
                "en_service": numero,
                "precedente": self.en_service(slug, nom),
                "depuis": _maintenant(),
                "par": par,
            },
        )

    def etiquette(self, slug: str, nom: str, numero: int) -> str:
        """Ce que l'application lit d'elle-même : `3 1a2b3c4d5e6f`."""
        version = self._lire(slug, nom, numero) or {}
        return f"{numero} {str(version.get('commit') or '')[:12]}".strip()

    # ── Vérifier ──────────────────────────────────────────────────────

    def prete(self, slug: str, nom: str, numero: int) -> dict[str, Any]:
        """La fiche d'une version prête ; `ErreurDeVersion` sinon."""
        version = self._lire(slug, nom, numero)
        if version is None:
            raise ErreurDeVersion(f"la version {numero} de {slug}/{nom} n'existe pas")
        if version["etat"] != PRETE:
            raise ErreurDeVersion(f"la version {numero} n'est pas prête : {version.get('raison') or version['etat']}")
        return version

    def archiver(self, slug: str, nom: str, numero: int, vers: Path) -> str:
        """Écrit dans `vers` l'archive du commit figé, et rend son empreinte.

        Du dépôt et non de la copie : elle porte des dépendances installées pour
        ce pod-ci, et l'archive d'un commit est la même à chaque fois.
        """
        version = self.prete(slug, nom, numero)
        with open(vers, "wb") as flux:
            fini = _git(self._depot(slug), "archive", "--format=tar", version["commit"], sortie=flux)
        if fini.returncode != 0:
            raise ErreurDeVersion("archive impossible : " + (fini.stderr or b"").decode("utf-8", "replace")[-300:])
        return _empreinte_du_fichier(vers)

    def verifier(self, slug: str, nom: str, numero: int) -> dict[str, Any]:
        """La version, si elle peut être servie ; `ErreurDeVersion` sinon."""
        version = self.prete(slug, nom, numero)
        copie = self.copie(slug, nom, numero)
        if not copie.is_dir():
            raise ErreurDeVersion(
                f"la copie de la version {numero} n'est plus là ; figez à nouveau le commit {version['commit'][:12]}"
            )
        try:
            attendues = json.loads(self._fichier(slug, nom, numero, ".fichiers.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ErreurDeVersion(f"empreintes de la version {numero} illisibles : {exc}") from None
        if _resume(attendues) != version["empreinte"]:
            raise ErreurDeVersion(f"la liste des empreintes de la version {numero} a été modifiée")
        for relatif, attendue in attendues.items():
            try:
                lue = _empreinte_du_fichier(copie / relatif)
            except OSError:
                lue = ""
            if lue != attendue:
                raise ErreurDeVersion(
                    f"la copie de la version {numero} a été modifiée ({relatif}) : elle ne sera pas servie"
                )
        return version

    # ── Figer ─────────────────────────────────────────────────────────

    def _depot(self, slug: str) -> Path:
        racine = self.racine_projet(slug)
        if not (racine / ".git").exists():
            raise ErreurDeVersion(f"{slug} n'a pas d'historique git : une version se fige à partir d'un commit")
        return racine

    def _resoudre(self, racine: Path, commit: str) -> str:
        if not _COMMIT.match(commit):
            raise ErreurDeVersion(f"commit invalide : {commit!r}")
        fini = _git(racine, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
        if fini.returncode != 0:
            raise ErreurDeVersion(f"commit introuvable dans le projet : {commit}")
        return _texte(fini)

    def _hors_version(self, racine: Path) -> list[str]:
        """Ce qui n'est pas commité, donc pas dans la version."""
        fini = _git(racine, "status", "--porcelain", "-z", "--no-renames")
        entrees = (fini.stdout or b"").decode("utf-8", "replace").split("\0")
        return [e[3:] for e in entrees if len(e) > 3][:HORS_VERSION_MAX]

    def commits(self, slug: str, nom: str, avant: int | None, apres: int, maximum: int) -> dict[str, list[str]]:
        """Les commits qu'un changement de version ajoute et retire ; rien sans version avant."""
        a, b = (self._lire(slug, nom, n) if n else None for n in (avant, apres))
        if a is None or b is None:
            return {}
        racine = self.racine_projet(slug)

        def entre(de: str, a: str) -> list[str]:
            fini = _git(racine, "log", "--format=%h %s", f"--max-count={maximum}", f"{de}..{a}")
            return _texte(fini).splitlines() if fini.returncode == 0 else []

        return {"ajoutes": entre(a["commit"], b["commit"]), "retires": entre(b["commit"], a["commit"])}

    def _numero_suivant(self, racine: Path, slug: str, nom: str) -> int:
        # Les étiquettes comptent aussi : elles survivent, avec le dépôt, à un
        # volume restauré sans ses copies.
        prefixe = f"service/{nom}/"
        etiquettes = _texte(_git(racine, "tag", "--list", f"{prefixe}*")).splitlines()
        connus = [int(t[len(prefixe):]) for t in etiquettes if t[len(prefixe):].isdigit()]
        return max([0, *connus, *self._numeros(slug, nom)]) + 1

    async def figer(
        self, slug: str, nom: str, *, commit: str = "HEAD", resume: str = "", par: str = ""
    ) -> dict[str, Any]:
        """Réserve un numéro et lance la préparation ; rend la main tout de suite."""
        racine = self._depot(slug)
        self.dossier(slug, nom)
        with contextlib.suppress(ArtefactInconnu, ManifesteInvalide):
            actuel = charger_manifeste(racine, nom)
            if actuel is None or not actuel.service:
                raise ErreurDeVersion(f"{nom} n'est pas un artefact serveur : il n'y a pas de programme à figer")
        sha = await asyncio.to_thread(self._resoudre, racine, commit or "HEAD")
        hors_version = await asyncio.to_thread(self._hors_version, racine)
        async with self.verrou(slug, nom):
            for connue in reversed(self.lister(slug, nom)):
                if connue["commit"] == sha and (
                    connue["etat"] == EN_COURS or (connue["etat"] == PRETE and connue["copie"])
                ):
                    return {**connue, "deja_figee": True, "hors_version": hors_version}
            numero = await asyncio.to_thread(self._numero_suivant, racine, slug, nom)
            version = {
                "numero": numero,
                "etat": EN_COURS,
                "commit": sha,
                "resume": resume.strip()[:300],
                "par": par,
                "date": _maintenant(),
                "hors_version": hors_version,
                "raison": "",
                "sortie": "",
                "tests": "",
            }
            self._ecrire(slug, nom, version)
            cle = (slug, nom, numero)
            self._taches[cle] = asyncio.create_task(self._fabriquer(racine, slug, nom, dict(version)))
        return version

    async def attendre(self, slug: str, nom: str, numero: int) -> dict[str, Any]:
        """La version une fois sa préparation finie."""
        tache = self._taches.get((slug, nom, numero))
        if tache is not None:
            await asyncio.shield(tache)
        version = self._lire(slug, nom, numero)
        if version is None:
            raise ErreurDeVersion(f"la version {numero} de {slug}/{nom} n'existe pas")
        return version

    async def _fabriquer(self, racine: Path, slug: str, nom: str, version: dict[str, Any]) -> None:
        numero = version["numero"]
        copie = self.copie(slug, nom, numero)
        journal = self._fichier(slug, nom, numero, ".log")
        archive = self._fichier(slug, nom, numero, ".tar")
        try:
            async with self._place:
                suivis = await asyncio.to_thread(self._extraire, racine, version["commit"], archive, copie)
                self._verifier_le_manifeste(copie, nom)
                commandes = self._commandes(copie)
                if commandes.preparer:
                    await self._executer("préparation", commandes.preparer, copie, journal)
                empreintes = await asyncio.to_thread(self._empreintes, copie, suivis)
                if commandes.tests:
                    await asyncio.to_thread(self._garder, copie, suivis, archive)
                    await self._executer("tests du projet", commandes.tests, copie, journal)
                    await asyncio.to_thread(self._remettre, copie, suivis, archive)
                if await asyncio.to_thread(self._empreintes, copie, suivis) != empreintes:
                    raise _Echec("les fichiers de la version ont changé pendant les tests")
                await asyncio.to_thread(_droits, copie, ecriture=False)
                _ecrire_json(self._fichier(slug, nom, numero, ".fichiers.json"), empreintes)
                etiquette = f"service/{nom}/{numero}"
                if _git(racine, "tag", etiquette, version["commit"]).returncode != 0:
                    raise _Echec(f"l'étiquette {etiquette} n'a pas pu être posée sur le commit")
            version.update(
                etat=PRETE,
                etiquette=etiquette,
                empreinte=_resume(empreintes),
                tests="réussis" if commandes.tests else "aucun test déclaré (commandes.tests de .atelier/projet.json)",
            )
        except (_Echec, ErreurDeVersion) as exc:
            version.update(etat=ECHEC, raison=str(exc))
        except Exception as exc:  # noqa: BLE001 - une version ne reste pas « en cours »
            log.exception("version %s de %s/%s", numero, slug, nom)
            version.update(etat=ECHEC, raison=f"erreur interne : {exc}")
        finally:
            archive.unlink(missing_ok=True)
        version["sortie"] = self._fin_du_journal(journal)
        if version["etat"] == ECHEC:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(_effacer, copie)
        version["finie"] = _maintenant()
        self._ecrire(slug, nom, version)
        if version["etat"] == PRETE:
            await self._menage(slug, nom)

    @staticmethod
    def _extraire(racine: Path, commit: str, archive: Path, copie: Path) -> list[str]:
        """La copie du commit ; rend les fichiers qu'il contient."""
        _effacer(copie)
        with open(archive, "wb") as flux:
            fini = _git(racine, "archive", "--format=tar", commit, sortie=flux)
        if fini.returncode != 0:
            raise _Echec("copie du commit impossible : " + (fini.stderr or b"").decode("utf-8", "replace")[-300:])
        copie.mkdir(parents=True)
        try:
            with tarfile.open(archive) as tar:
                # `data` refuse les liens et les chemins qui sortiraient de la copie.
                tar.extractall(copie, filter="data")
                return sorted(m.name for m in tar.getmembers() if m.isfile() or m.issym() or m.islnk())
        except tarfile.TarError as exc:
            raise _Echec(f"copie du commit refusée : {exc}") from None

    @staticmethod
    def _verifier_le_manifeste(copie: Path, nom: str) -> None:
        try:
            manifeste = charger_manifeste(copie, nom)
        except ArtefactInconnu:
            raise _Echec(f"{DOSSIER_ARTEFACTS}/{nom}/ n'est pas dans ce commit : commitez-le d'abord") from None
        except ManifesteInvalide as exc:
            raise _Echec(f"manifeste invalide dans ce commit : {exc}") from None
        if manifeste is None or not manifeste.service:
            raise _Echec(f"{nom} n'est pas un artefact serveur dans ce commit")

    @staticmethod
    def _commandes(copie: Path) -> Any:
        from mcp_gateway.atelier.commandes import structure

        try:
            fiche = structure.lire(copie)
        except structure.ErreurProjetJson as exc:
            raise _Echec(str(exc)) from None
        return fiche.commandes if fiche is not None else structure.CommandesDuProjet()

    async def _executer(self, quoi: str, commande: str, copie: Path, journal: Path) -> None:
        with open(journal, "ab") as flux:
            flux.write(f"$ {commande}\n".encode("utf-8"))
            flux.flush()
            processus = await asyncio.create_subprocess_exec(
                "sh",
                "-c",
                commande,
                cwd=str(copie),
                env=environnement_de_base(copie),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=flux,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
                preexec_fn=(lambda: os.nice(10) and None) if hasattr(os, "nice") else None,
            )
            try:
                code = await asyncio.wait_for(processus.wait(), self.delai_s)
            except asyncio.TimeoutError:
                raise _Echec(f"{quoi} : coupé après {self.delai_s:g} s") from None
            finally:
                # Le groupe entier : un serveur laissé par les tests tiendrait
                # un port, et des fichiers de la copie.
                _signaler_groupe(processus.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        if code != 0:
            raise _Echec(f"{quoi} : échec (code {code})")

    @staticmethod
    def _empreintes(copie: Path, suivis: list[str]) -> dict[str, str]:
        empreintes = {}
        for relatif in suivis:
            chemin = copie / relatif
            if chemin.is_symlink() or chemin.is_file():
                empreintes[relatif] = _empreinte_du_fichier(chemin)
        return empreintes

    @staticmethod
    def _garder(copie: Path, suivis: list[str], archive: Path) -> None:
        with tarfile.open(archive, "w") as tar:
            for relatif in suivis:
                if os.path.lexists(copie / relatif):
                    tar.add(copie / relatif, arcname=relatif, recursive=False)

    @staticmethod
    def _remettre(copie: Path, suivis: list[str], archive: Path) -> None:
        for relatif in suivis:
            (copie / relatif).unlink(missing_ok=True)
        with tarfile.open(archive) as tar:
            tar.extractall(copie, filter="data")

    @staticmethod
    def _fin_du_journal(journal: Path) -> str:
        try:
            with open(journal, "rb") as flux:
                flux.seek(max(0, journal.stat().st_size - SORTIE_MAX))
                return flux.read().decode("utf-8", "replace").strip()
        except OSError:
            return ""

    async def _menage(self, slug: str, nom: str) -> None:
        """Garde les dernières copies, et celles qui servent ou viennent de servir."""
        async with self.verrou(slug, nom):
            etat = self.etat(slug, nom)
            copies = [v for v in self.lister(slug, nom) if v["copie"]]
            presentes = [v["numero"] for v in copies if v["etat"] == PRETE]
            gardees = {*presentes[-self.copies_gardees:], etat.get("en_service"), etat.get("precedente")}
            # Celles qu'un arrêt de l'Atelier a laissées à moitié faites partent aussi.
            for numero in (v["numero"] for v in copies if v["etat"] != EN_COURS):
                if numero not in gardees:
                    await asyncio.to_thread(_effacer, self.copie(slug, nom, numero))

    # ── Données ───────────────────────────────────────────────────────

    def dossier_donnees(self, slug: str, nom: str, *, brouillon: bool = False) -> Path:
        """Le dossier que l'application garde d'une version à l'autre, hors de git."""
        racine = self.racine_projet(slug)
        dossier = dossier_artefact(racine, nom) / (DOSSIER_DONNEES_BROUILLON if brouillon else DOSSIER_DONNEES)
        if racine.resolve() not in dossier.resolve().parents:
            raise ErreurDeVersion(f"le dossier de données de {slug}/{nom} sort du projet")
        dossier.mkdir(parents=True, exist_ok=True)
        exclusion = dossier / ".gitignore"
        if not exclusion.exists():
            exclusion.write_text("*\n", encoding="utf-8")
        return dossier.resolve()

    def sauvegarder_les_donnees(self, slug: str, nom: str) -> Path | None:
        """Une archive des données ; None s'il n'y en a pas."""
        dossier = dossier_artefact(self.racine_projet(slug), nom) / DOSSIER_DONNEES
        if not dossier.is_dir() or not any(e.name != ".gitignore" for e in dossier.iterdir()):
            return None
        sauvegardes = self.dossier(slug, nom) / "sauvegardes"
        sauvegardes.mkdir(parents=True, exist_ok=True)
        chemin = sauvegardes / f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{time.time_ns() % 10**6:06d}.tar.gz"
        provisoire = chemin.with_suffix(".tmp")
        with tarfile.open(provisoire, "w:gz") as tar:
            tar.add(dossier, arcname=".")
        os.replace(provisoire, chemin)
        for ancienne in sorted(sauvegardes.glob("*.tar.gz"))[: -self.sauvegardes_gardees]:
            ancienne.unlink()
        return chemin

    def restaurer_les_donnees(self, slug: str, nom: str, sauvegarde: Path) -> None:
        """Remet les données d'avant un changement de version qui n'a pas abouti."""
        dossier = dossier_artefact(self.racine_projet(slug), nom) / DOSSIER_DONNEES
        neuf, ancien = dossier.with_name(DOSSIER_DONNEES + ".neuf"), dossier.with_name(DOSSIER_DONNEES + ".ancien")
        for reste in (neuf, ancien):
            _effacer(reste)
        neuf.mkdir()
        with tarfile.open(sauvegarde) as tar:
            tar.extractall(neuf, filter="tar")
        if dossier.exists():
            os.replace(dossier, ancien)
        os.replace(neuf, dossier)
        _effacer(ancien)


__all__ = ["ECHEC", "EN_COURS", "PRETE", "ErreurDeVersion", "Versions"]
