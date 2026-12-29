"""Le service de diffusion : les agents proposent et entretiennent, la personne accepte dans l'Atelier.

Deux adresses, comme la porte :

- **interne** (8090), pour l'Atelier et les pods de préparation : déposer une
  archive, proposer une version, lire un état, et faire les gestes que la
  personne a acceptés dans l'Atelier. C'est l'Atelier qui tient cet accord
  (`atelier/commandes/diffusion.py`) ; le service lui fait confiance.
- **publique** (8091), une page de secours pour la personne, avec sa clé.

Deux règles ne dépendent pas de l'Atelier : une version ne passe sans accord
que si la personne l'a permis et qu'elle ne demande rien de plus que celle en
service ; un accès public a un plafond par jour, et tout autre accès une fin.

Ce que la page montre d'une version (accès demandés, commande) est relu dans
l'archive qui sera installée, pas dans ce que l'Atelier en dit.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import tarfile
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from mcp_gateway.atelier.apps.manifeste import (
    DOSSIER_ARTEFACTS,
    FICHIER_MANIFESTE,
    ManifesteInvalide,
    lire_manifeste,
    nom_valide,
)
from mcp_gateway.diffusion import pages
from mcp_gateway.diffusion.installateur import (
    PORT,
    ErreurInstallation,
    Installateur,
    Version,
    dossier_de_travail,
    nom_du_service,
)

log = logging.getLogger("atelier.diffusion.service")

COOKIE = "__Host-diffusion"
SESSION_S = 3600
ARCHIVE_MAX = 200 * 2**20
PROPOSITIONS_MAX = 5
VERSIONS_GARDEES = 2
# Le temps laissé à l'ancienne version pour finir ses connexions.
VIDAGE_S = 600
MEMOIRES = (1024, 2048, 4096, 8192)
THEME = Path(__file__).resolve().parents[1] / "atelier" / "web" / "css" / "maison"

_EMPREINTE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
# La forme d'un projet dans l'Atelier (`artifacts.FORME_SLUG`).
_PROJET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class Refus(ValueError):
    """Une demande qu'on ne suit pas, avec la raison lisible."""


def _ecrire(chemin: Path, contenu: str) -> None:
    provisoire = chemin.with_name(chemin.name + ".tmp")
    provisoire.write_text(contenu, encoding="utf-8")
    os.replace(provisoire, chemin)


def _texte(brut: dict[str, Any], champ: str, maximum: int) -> str:
    valeur = brut.get(champ, "")
    if not isinstance(valeur, str) or len(valeur) > maximum:
        raise Refus(f"{champ} : un texte de {maximum} caractères au plus")
    return valeur.strip()


def _bearer(requete: Request) -> str:
    genre, _, valeur = (requete.headers.get("authorization") or "").partition(" ")
    return valeur.strip() if genre.lower() == "bearer" else ""


def _egal(a: str, b: str) -> bool:
    return bool(b) and hmac.compare_digest(a.encode("utf-8", "replace"), b.encode())


def lire_l_archive(chemin: Path, nom: str) -> tuple[dict[str, Any], str | None]:
    """Le manifeste et la commande de préparation, tels qu'ils seront installés."""

    def fichier(archive: tarfile.TarFile, relatif: str) -> Any:
        try:
            membre = archive.getmember(relatif)
        except KeyError:
            return None
        if not membre.isfile() or membre.size > 65536:
            raise Refus(f"{relatif} illisible dans l'archive")
        flux = archive.extractfile(membre)
        try:
            return json.loads(flux.read()) if flux is not None else None
        except ValueError:
            raise Refus(f"{relatif} n'est pas du JSON") from None

    try:
        with tarfile.open(chemin) as archive:
            manifeste = fichier(archive, f"{DOSSIER_ARTEFACTS}/{nom}/{FICHIER_MANIFESTE}")
            projet = fichier(archive, ".atelier/projet.json")
    except (tarfile.TarError, OSError, EOFError):
        raise Refus("archive illisible") from None
    if manifeste is None:
        raise Refus(f"{DOSSIER_ARTEFACTS}/{nom}/{FICHIER_MANIFESTE} n'est pas dans l'archive")
    try:
        lu = lire_manifeste(manifeste)
    except ManifesteInvalide as exc:
        raise Refus(f"manifeste invalide : {exc}") from None
    if not lu.service:
        raise Refus("seule une application serveur se met en service")
    commandes = projet.get("commandes") if isinstance(projet, dict) else None
    preparer = commandes.get("preparer") if isinstance(commandes, dict) else None
    return lu.model_dump(), preparer if isinstance(preparer, str) and preparer.strip() else None


class Diffusion:
    def __init__(
        self,
        dossier: Path,
        installateur: Installateur,
        *,
        jeton_atelier: str,
        cle_personne: str,
        porte: httpx.AsyncClient,
        jeton_porte: str,
        page: str,
        theme: Path = THEME,
    ) -> None:
        # 20 : la longueur des mots de passe que tire Onyxia, trop longs pour être devinés.
        if min(len(jeton_atelier), len(jeton_porte)) < 32 or len(cle_personne) < 20 or jeton_atelier == cle_personne:
            raise ValueError("jetons de 32 caractères au moins, clé de 20 au moins, et celle de la personne n'est qu'à elle")
        self.installateur = installateur
        self._dossier = dossier
        self._page = page.rstrip("/")
        self._archives = dossier / "archives"
        self._archives.mkdir(parents=True, exist_ok=True)
        self._jeton_atelier, self._cle, self._jeton_porte = jeton_atelier, cle_personne, jeton_porte
        self._porte = porte
        self._signature = secrets.token_bytes(32)
        self._jetons: dict[str, str] = {}  # empreinte de l'archive -> jeton d'une seule lecture
        self._taches: set[asyncio.Task[None]] = set()
        self.services: dict[str, dict[str, Any]] = self._relire()
        self.interne = Starlette(
            routes=[
                Route("/sante", self._sante),
                Route("/archives/{empreinte}", self._deposer, methods=["PUT"]),
                Route("/archives/{empreinte}", self._donner, methods=["GET"]),
                Route("/propositions", self._proposer, methods=["POST"]),
                Route("/etat", self._etats),
                Route("/etat/{projet}/{nom}", self._etat),
                Route("/etat/{projet}/{nom}/journal", self._journal),
                Route("/etat/{projet}/{nom}/gestes/{geste}", self._geste_depuis_l_atelier, methods=["POST"]),
                Route("/etat/{projet}/{nom}/fermer", self._fermer_depuis_l_atelier, methods=["POST"]),
            ]
        )
        self.publique = Starlette(
            routes=[
                Route("/", self._accueil),
                Route("/entrer", self._entrer, methods=["GET", "POST"]),
                Route("/sortir", self._sortir, methods=["POST"]),
                Route("/s/{service}", self._service),
                Route("/s/{service}/{geste}", self._geste, methods=["POST"]),
                Mount("/theme", StaticFiles(directory=theme)),
            ],
            lifespan=self._vie,
        )

    # ── État ──────────────────────────────────────────────────────────

    def _relire(self) -> dict[str, dict[str, Any]]:
        chemin = self._dossier / "etat.json"
        if not chemin.exists():
            return {}
        # Illisible, on ne démarre pas : repartir de rien ferait oublier ce qui tourne.
        return json.loads(chemin.read_text(encoding="utf-8"))

    def _garder(self) -> None:
        _ecrire(self._dossier / "etat.json", json.dumps(self.services, ensure_ascii=False, indent=1))

    @asynccontextmanager
    async def _vie(self, _: Any) -> AsyncIterator[None]:
        await self.reprendre()
        entretien = asyncio.create_task(self._entretenir())
        yield
        entretien.cancel()

    async def reprendre(self) -> None:
        """Après un arrêt au milieu d'une installation : ce qui était en service doit l'être."""
        for ident, s in self.services.items():
            for n, v in s["versions"].items():
                if v["etat"] == "installation":
                    self._lancer(self._defaire(ident, n, ecrivait=v["etape"] in ("démarrage", "bascule")))
                    v.update(
                        etat="gardee" if v["preparee"] else "echec", etape="",
                        raison="interrompue par un redémarrage du service de diffusion",
                    )
        self._garder()
        await self._prevenir_la_porte()

    async def _defaire(self, ident: str, numero: str, *, ecrivait: bool) -> None:
        s = self.services[ident]
        avant = self._version(ident, s["en_service"]) if s["en_service"] else None
        try:
            await self.installateur.reprendre(
                self._version(ident, numero), avant, preparee=s["versions"][numero]["preparee"], ecrivait=ecrivait
            )
        except (ErreurInstallation, httpx.HTTPError) as exc:
            log.error("reprise de %s : %s", ident, exc)

    async def _entretenir(self) -> None:
        while True:
            await asyncio.sleep(60)
            await self.vider()
            await self._prevenir_la_porte()

    async def vider(self) -> None:
        """Retire les versions remplacées, une fois leurs connexions finies."""
        for ident, s in self.services.items():
            gardees = sorted((int(n) for n, v in s["versions"].items() if v["etat"] == "gardee"), reverse=True)
            for rang, n in enumerate(gardees):
                v = s["versions"][str(n)]
                code = rang >= VERSIONS_GARDEES
                if v["tourne"] and time.time() < v["vider_le"] or not (v["tourne"] or code):
                    continue
                try:
                    await self.installateur.retirer(self._version(ident, n), code=code)
                except ErreurInstallation as exc:
                    log.warning("retrait de %s v%s : %s", ident, n, exc)
                    continue
                v["tourne"] = False
                if code:
                    v.update(etat="retiree", preparee=False)
        self._garder()
        self._menage_des_archives()

    def _menage_des_archives(self) -> None:
        utiles = {
            v["empreinte"]
            for s in self.services.values()
            for n, v in s["versions"].items()
            if v["etat"] in ("proposee", "installation") or (v["etat"] == "echec" and int(n) > (s["en_service"] or 0))
        }
        for f in self._archives.iterdir():
            # Une archive déposée il y a peu attend peut-être sa proposition.
            if f.stem not in utiles and f.stat().st_mtime < time.time() - 3600:
                f.unlink(missing_ok=True)

    def _version(self, ident: str, numero: int | str) -> Version:
        s = self.services[ident]
        v = s["versions"][str(numero)]
        return Version(
            service=ident, nom=s["nom"], numero=int(numero), commit=v["commit"], empreinte=v["empreinte"],
            manifeste=lire_manifeste(v["manifeste"]), preparer=v["preparer"], memoire_mo=v["memoire_mo"],
            sous_domaine=s["sous_domaine"],
        )

    def _adresse(self, ident: str) -> str:
        s = self.services[ident]
        return "https://" + self.installateur.reglages.hotes.format(nom=s["sous_domaine"]) + "/"

    # ── La porte ──────────────────────────────────────────────────────

    def registre(self) -> dict[str, Any]:
        """Ce que la porte doit savoir : des empreintes, jamais une clé."""
        partages, acces = {}, []
        for ident, s in self.services.items():
            if not s["en_service"]:
                continue
            nom = urlsplit(self._adresse(ident)).netloc
            partages[nom] = {
                "nom": s["titre"], "amont": f"http://{ident}:{PORT}", "ouvert": s["partage"]["ouvert"],
                "public": s["partage"]["public"], "par_jour": s["partage"]["par_jour"],
            }
            acces += [
                {"id": a["id"], "hote": nom, "sorte": a["sorte"], "empreinte": a["empreinte"],
                 "expire_le": a["expire_le"], "revoque": a["revoque"]}
                for a in s["acces"]
            ]
        return {"partages": partages, "acces": acces}

    async def _prevenir_la_porte(self) -> bool:
        try:
            r = await self._porte.put(
                "/registre", json=self.registre(), headers={"Authorization": f"Bearer {self._jeton_porte}"}
            )
        except httpx.HTTPError as exc:
            log.error("la porte ne répond pas : %s", type(exc).__name__)
            return False
        if r.status_code != 200:
            log.error("la porte refuse le registre : %s", r.text[:200])
        return r.status_code == 200

    async def _changer(self) -> None:
        """Garde l'état et le donne à la porte ; en cas de panne, l'entretien réessaie chaque minute."""
        self._garder()
        await self._prevenir_la_porte()

    # ── L'Atelier ─────────────────────────────────────────────────────

    async def _sante(self, _: Request) -> Response:
        return JSONResponse({"ok": True})

    def _est_l_atelier(self, requete: Request) -> bool:
        return _egal(_bearer(requete), self._jeton_atelier)

    async def _deposer(self, requete: Request) -> Response:
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        empreinte = requete.path_params["empreinte"]
        if not _EMPREINTE.match(empreinte):
            return JSONResponse({"erreur": "empreinte invalide"}, 422)
        provisoire = self._archives / f"{secrets.token_hex(8)}.partiel"
        vue, taille = hashlib.sha256(), 0
        try:
            with open(provisoire, "wb") as flux:
                async for bloc in requete.stream():
                    taille += len(bloc)
                    if taille > ARCHIVE_MAX:
                        return JSONResponse({"erreur": f"archive de plus de {ARCHIVE_MAX // 2**20} Mo"}, 413)
                    vue.update(bloc)
                    flux.write(bloc)
            if vue.hexdigest() != empreinte:
                return JSONResponse({"erreur": "l'archive reçue n'a pas cette empreinte"}, 422)
            os.replace(provisoire, self._archives / f"{empreinte}.tar")
        finally:
            provisoire.unlink(missing_ok=True)
        return JSONResponse({"empreinte": empreinte, "octets": taille}, 201)

    async def _donner(self, requete: Request) -> Response:
        """L'archive, une seule fois, au pod qui prépare la version confirmée."""
        empreinte = requete.path_params["empreinte"]
        attendu = self._jetons.get(empreinte, "")
        if not _egal(_bearer(requete), attendu):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        del self._jetons[empreinte]
        return FileResponse(self._archives / f"{empreinte}.tar", media_type="application/x-tar")

    async def _proposer(self, requete: Request) -> Response:
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        try:
            brut = await requete.json()
            if not isinstance(brut, dict):
                raise Refus("un objet est attendu")
            ident = await self.proposer(brut)
        except ValueError as exc:
            return JSONResponse({"erreur": str(exc) if isinstance(exc, Refus) else "JSON attendu"}, 422)
        s = self.services[ident]
        v = s["versions"][str(brut["numero"])]
        de_plus = self._de_plus(s, v)
        attente = ""
        if v["etat"] in ("proposee", "gardee") and s.get("mises_a_jour") == "agents" and not de_plus:
            try:
                await self._installer(ident, {"numero": str(brut["numero"])})
            except Refus as exc:
                attente = str(exc)
        return JSONResponse(
            {"service": ident, "page": f"{self._page}/s/{ident}", "etat": v["etat"], "de_plus": de_plus, "attente": attente,
             "mises_a_jour": s.get("mises_a_jour", "personne")},
            201,
        )

    @staticmethod
    def _de_plus(s: dict[str, Any], v: dict[str, Any]) -> list[str]:
        """Ce que cette version demande et que la personne n'a pas encore accepté."""
        if not s["en_service"]:
            return ["une première mise en service"]
        m, a = v["manifeste"], s["versions"][str(s["en_service"])]["manifeste"]
        plus = ["un accès à Internet"] if m.get("internet") and not a.get("internet") else []
        connus = a.get("secrets") or {}
        # Une autre référence sous le même nom est un autre secret.
        return plus + [f"le secret {n}" for n, ref in (m.get("secrets") or {}).items() if connus.get(n) != ref]

    async def proposer(self, brut: dict[str, Any]) -> str:
        projet, nom = brut.get("projet"), brut.get("nom")
        numero, commit, empreinte = brut.get("numero"), brut.get("commit"), brut.get("empreinte")
        if not isinstance(projet, str) or not _PROJET.match(projet) or not isinstance(nom, str) or not nom_valide(nom):
            raise Refus("projet ou nom invalide")
        if type(numero) is not int or not 0 < numero < 10000:
            raise Refus("numero : un entier")
        if not isinstance(commit, str) or not _COMMIT.match(commit):
            raise Refus("commit : 40 caractères hexadécimaux")
        if not isinstance(empreinte, str) or not _EMPREINTE.match(empreinte):
            raise Refus("empreinte invalide")
        archive = self._archives / f"{empreinte}.tar"
        if not archive.is_file():
            raise Refus("déposez l'archive d'abord")
        changements = brut.get("changements", [])
        if not isinstance(changements, list) or len(changements) > 50 or not all(isinstance(c, str) for c in changements):
            raise Refus("changements : une liste de 50 lignes au plus")
        textes = {c: _texte(brut, c, m) for c, m in (("resume", 300), ("tests", 200), ("par", 120))}
        manifeste, preparer = await asyncio.to_thread(lire_l_archive, archive, nom)

        ident = nom_du_service(projet, nom)
        s = self.services.get(ident)
        if s is not None and str(numero) in s["versions"]:
            connue = s["versions"][str(numero)]
            if connue["empreinte"] == empreinte and connue["etat"] in ("proposee", "gardee"):
                return ident
            # Un numéro désigne une version et une seule, même refusée.
            raise Refus(f"la version {numero} existe déjà ici ({pages.ETATS[connue['etat']]}) : figez-en une autre")
        if s is None and len(self.installateur.reglages.hotes.format(nom=nom).split(".")[0]) > 63:
            raise Refus(f"nom trop long pour une adresse : {nom}")
        version = {
            "etat": "proposee", "commit": commit, "empreinte": empreinte, "manifeste": manifeste, "preparer": preparer,
            "changements": [c[:200] for c in changements], "propose_le": time.time(), "memoire_mo": MEMOIRES[0],
            "raison": "", "etape": "", "preparee": False, "tourne": False, "vider_le": 0.0, **textes,
        }
        if s is None:
            pris = {autre["sous_domaine"] for autre in self.services.values()}
            s = {
                "projet": projet, "nom": nom, "titre": manifeste["titre"] or nom, "en_service": None, "versions": {},
                "sous_domaine": nom if nom not in pris else f"{nom[:30].rstrip('-')}-{ident[-4:]}",
                "partage": {"ouvert": True, "public": False, "par_jour": None}, "acces": [], "mises_a_jour": "personne",
            }
        elif s["en_service"]:
            version["memoire_mo"] = s["versions"][str(s["en_service"])]["memoire_mo"]
        s["versions"][str(numero)] = version
        try:
            essai = {**self.services, ident: s}
            anciens, self.services = self.services, essai
            dossier_de_travail(self._version(ident, numero))
        except ErreurInstallation as exc:
            self.services = anciens
            s["versions"].pop(str(numero))
            raise Refus(str(exc)) from None
        # Les propositions sans réponse ne s'accumulent pas.
        attend = sorted(int(n) for n, v in s["versions"].items() if v["etat"] == "proposee")
        for n in attend[:-PROPOSITIONS_MAX]:
            del s["versions"][str(n)]
        self._garder()
        return ident

    def _celui(self, requete: Request) -> str | None:
        ident = nom_du_service(requete.path_params["projet"], requete.path_params["nom"])
        return ident if ident in self.services else None

    async def _etat(self, requete: Request) -> Response:
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        ident = self._celui(requete)
        if ident is None:
            return JSONResponse({"erreur": "rien de proposé pour cette création"}, 404)
        return JSONResponse(self._resume(ident))

    def _resume(self, ident: str) -> dict[str, Any]:
        """Ce que l'Atelier peut lire d'une application : jamais une clé, ni son empreinte."""
        s = self.services[ident]
        ouverts = [a for a in s["acces"] if not a["revoque"] and a["expire_le"] > time.time()]
        return {
            "projet": s["projet"],
            "nom": s["nom"],
            "titre": s["titre"],
            "en_service": s["en_service"],
            "adresse": self._adresse(ident) if s["en_service"] else None,
            "partage": s["partage"],
            "mises_a_jour": s.get("mises_a_jour", "personne"),
            "acces": [{k: a[k] for k in ("id", "nom", "sorte", "expire_le")} for a in ouverts],
            "page": f"{self._page}/s/{ident}",
            "versions": {
                n: {
                    **{k: v[k] for k in ("etat", "etape", "raison", "commit", "resume", "tests", "changements", "memoire_mo")},
                    "demande": {
                        "internet": bool(v["manifeste"].get("internet")), "donnees": bool(v["manifeste"].get("donnees")),
                        "secrets": v["manifeste"].get("secrets") or {},
                    },
                    "de_plus": self._de_plus(s, v),
                }
                for n, v in s["versions"].items()
            },
        }

    async def _etats(self, requete: Request) -> Response:
        """Toutes les applications d'un projet."""
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        projet = requete.query_params.get("projet", "")
        return JSONResponse({"applications": [self._resume(i) for i, s in self.services.items() if s["projet"] == projet]})

    async def _journal(self, requete: Request) -> Response:
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        ident = self._celui(requete)
        if ident is None or not self.services[ident]["en_service"]:
            return JSONResponse({"erreur": "aucune version en service"}, 404)
        try:
            texte = await self.installateur.journal(self._version(ident, self.services[ident]["en_service"]))
        except ErreurInstallation as exc:
            return JSONResponse({"erreur": str(exc)}, 502)
        return JSONResponse({"version": self.services[ident]["en_service"], "journal": texte})

    async def _geste_depuis_l_atelier(self, requete: Request) -> Response:
        """Un geste que la personne a accepté dans l'Atelier.

        L'Atelier tient son accord (`commandes/catalogue.py`). Ce qui reste vrai ici quoi qu'il
        demande : un plafond pour le public, une fin pour chaque accès, une application isolée.
        """
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        ident = self._celui(requete)
        geste = self._gestes().get(requete.path_params["geste"])
        if ident is None or geste is None:
            return JSONResponse({"erreur": "rien de proposé pour cette création"}, 404)
        try:
            brut = await requete.json()
            if not isinstance(brut, dict) or not all(isinstance(v, str) for v in brut.values()):
                raise Refus("un objet de textes est attendu")
            valeur = await geste(ident, brut)
        except ValueError as exc:
            return JSONResponse({"erreur": str(exc) if isinstance(exc, Refus) else "JSON attendu"}, 409)
        return JSONResponse({**self._resume(ident), "valeur": valeur})

    async def _fermer_depuis_l_atelier(self, requete: Request) -> Response:
        if not self._est_l_atelier(requete):
            return JSONResponse({"erreur": "jeton requis"}, 401)
        ident = self._celui(requete)
        if ident is None:
            return JSONResponse({"erreur": "rien de proposé pour cette création"}, 404)
        self.services[ident]["partage"]["ouvert"] = False
        self._garder()
        return JSONResponse({"ouvert": False, "porte_prevenue": await self._prevenir_la_porte()})

    # ── La personne ───────────────────────────────────────────────────

    def _signer(self, texte: str) -> str:
        return hmac.new(self._signature, texte.encode(), hashlib.sha256).hexdigest()

    def _session(self, requete: Request) -> str:
        fin, _, sceau = (requete.cookies.get(COOKIE) or "").partition(".")
        if not fin.isdigit() or int(fin) < time.time() or not _egal(sceau, self._signer(f"session:{fin}")):
            return ""
        return fin

    @staticmethod
    def _meme_origine(requete: Request) -> bool:
        # Les autres services de l'hébergeur sont « du même site » : seule l'origine exacte compte.
        return urlsplit(requete.headers.get("origin") or "").netloc == (requete.headers.get("host") or "-")

    async def _entrer(self, requete: Request) -> Response:
        if requete.method == "GET":
            return RedirectResponse("/", 303) if self._session(requete) else pages.entrer()
        if not self._meme_origine(requete):
            return pages.entrer("Demande refusée : elle ne vient pas de cette page.", 403)
        async with requete.form(max_files=0, max_fields=2) as champs:
            cle = str(champs.get("cle") or "").strip()
        # Pas de blocage après N essais : la clé (20 caractères au moins) ne se devine pas,
        # et un inconnu pourrait s'en servir pour enfermer la personne dehors.
        if not _egal(cle, self._cle):
            return pages.entrer("Cette clé n'est pas la bonne.", 401)
        fin = str(int(time.time()) + SESSION_S)
        reponse = RedirectResponse("/", 303)
        reponse.set_cookie(
            COOKIE, f"{fin}.{self._signer(f'session:{fin}')}", max_age=SESSION_S, secure=True, httponly=True, samesite="strict"
        )
        return reponse

    async def _sortir(self, requete: Request) -> Response:
        reponse = RedirectResponse("/entrer", 303)
        reponse.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return reponse

    async def _accueil(self, requete: Request) -> Response:
        session = self._session(requete)
        return pages.accueil(self.services, self._signer(f"geste:{session}")) if session else RedirectResponse("/entrer", 303)

    async def _service(self, requete: Request) -> Response:
        session, ident = self._session(requete), requete.path_params["service"]
        if not session:
            return RedirectResponse("/entrer", 303)
        if ident not in self.services:
            return pages.page("Introuvable", '<p>Cette application n\'est pas connue ici. <a href="/">Retour</a></p>', 404)
        return self._montrer(ident, session)

    def _montrer(self, ident: str, session: str, secret_cree: str = "") -> Response:
        return pages.service(
            ident, self.services[ident], self._signer(f"geste:{session}"), adresse=self._adresse(ident), secret_cree=secret_cree
        )

    def _gestes(self) -> dict[str, Any]:
        return {
            "installer": self._installer, "refuser": self._refuser, "acces": self._creer_un_acces, "revoquer": self._revoquer,
            "public": self._ouvrir_a_tous, "fermer": self._couper, "rouvrir": self._rouvrir, "mises-a-jour": self._qui_met_a_jour,
        }

    async def _geste(self, requete: Request) -> Response:
        """Tout ce qui change quelque chose : session, origine et sceau du formulaire, puis le geste."""
        session, ident = self._session(requete), requete.path_params["service"]
        if not session:
            return RedirectResponse("/entrer", 303)
        async with requete.form(max_files=0, max_fields=60) as recus:
            champs = {k: str(v) for k, v in recus.items()}
        if not self._meme_origine(requete) or not _egal(champs.pop("sceau", ""), self._signer(f"geste:{session}")):
            return pages.page("Demande refusée", '<p>Elle ne vient pas de cette page. <a href="/">Retour</a></p>', 403)
        geste = self._gestes().get(requete.path_params["geste"])
        if ident not in self.services or geste is None:
            return pages.page("Introuvable", '<p><a href="/">Retour</a></p>', 404)
        try:
            cree = await geste(ident, champs)
        except Refus as exc:
            return pages.page("Impossible", f'<p class="erreur" role="alert">{pages.e(str(exc))}</p><p><a href="/s/{ident}">Retour</a></p>', 409)
        if cree:
            return self._montrer(ident, session, cree)
        return RedirectResponse(f"/s/{ident}", 303)

    def _version_nommee(self, ident: str, champs: dict[str, str], *etats: str) -> tuple[int, dict[str, Any]]:
        v = self.services[ident]["versions"].get(champs.get("numero", ""))
        if v is None or v["etat"] not in etats:
            raise Refus("cette version n'est plus à valider : rechargez la page")
        return int(champs["numero"]), v

    async def _installer(self, ident: str, champs: dict[str, str]) -> str | None:
        s = self.services[ident]
        numero, v = self._version_nommee(ident, champs, "proposee", "gardee", "echec")
        if v["etat"] == "echec" and not (self._archives / f"{v['empreinte']}.tar").is_file():
            raise Refus("l'archive de cette version n'est plus gardée : figez-en une autre")
        if any(x["etat"] == "installation" for x in s["versions"].values()):
            raise Refus("une installation est déjà en cours")
        memoire = champs.get("memoire_mo", str(v["memoire_mo"]))
        if memoire not in map(str, MEMOIRES):
            raise Refus(f"mémoire, en Mo : {', '.join(map(str, MEMOIRES))}")
        donnes = {k.removeprefix("secret:"): x.strip() for k, x in champs.items() if k.startswith("secret:") and x.strip()}
        actuelle = s["versions"][str(s["en_service"])]["manifeste"]["secrets"] if s["en_service"] else {}
        preparee = v["preparee"]
        manquants = sorted(set(v["manifeste"]["secrets"]) - set(donnes) - set(actuelle))
        if manquants and not preparee:
            raise Refus(f"secret à fournir : {', '.join(manquants)}")
        jeton = secrets.token_urlsafe(32)
        if not preparee:
            self._jetons[v["empreinte"]] = jeton
        v.update(etat="installation", etape="mise en route", raison="", memoire_mo=int(memoire))
        if champs.get("mises_a_jour"):
            await self._qui_met_a_jour(ident, champs)
        self._garder()
        self._lancer(self._mener(ident, numero, donnes, jeton, preparee))
        return None

    def _lancer(self, coro: Any) -> None:
        tache = asyncio.create_task(coro)
        self._taches.add(tache)
        tache.add_done_callback(self._taches.discard)

    async def finir(self) -> None:
        """Attend les installations lancées."""
        while self._taches:
            await asyncio.gather(*self._taches)

    async def _mener(self, ident: str, numero: int, donnes: dict[str, str], jeton: str, preparee: bool) -> None:
        s = self.services[ident]
        v, avant = s["versions"][str(numero)], s["en_service"]

        def noter(etape: str) -> None:
            v["etape"] = etape
            # Gardée : au redémarrage, c'est elle qui dit où l'on s'est arrêté.
            self._garder()

        try:
            await self.installateur.installer(
                self._version(ident, numero), precedente=self._version(ident, avant) if avant else None,
                secrets=donnes, jeton=jeton, preparee=preparee, noter=noter,
            )
        except Exception as exc:  # noqa: BLE001 - une version ne reste pas « en cours »
            if not isinstance(exc, ErreurInstallation):
                log.exception("installation de %s v%s", ident, numero)
            raison = str(exc) if isinstance(exc, ErreurInstallation) else f"erreur interne ({type(exc).__name__})"
            # Une version gardée le reste : sa copie est toujours là.
            v.update(etat="gardee" if preparee else "echec", raison=raison)
        else:
            if avant:
                s["versions"][str(avant)].update(etat="gardee", tourne=True, vider_le=time.time() + VIDAGE_S)
            v.update(etat="en_service", tourne=True, preparee=True)
            s.update(en_service=numero, titre=v["manifeste"]["titre"] or s["nom"])
        finally:
            v["etape"] = ""
            self._jetons.pop(v["empreinte"], None)
            await self._changer()

    async def _refuser(self, ident: str, champs: dict[str, str]) -> str | None:
        _, v = self._version_nommee(ident, champs, "proposee")
        v["etat"] = "refusee"
        self._garder()
        return None

    async def _creer_un_acces(self, ident: str, champs: dict[str, str]) -> str | None:
        s = self.services[ident]
        sorte, jours, nom = champs.get("sorte"), champs.get("jours"), champs.get("nom", "").strip()
        if not s["en_service"]:
            raise Refus("mettez d'abord une version en service")
        if sorte not in ("cle", "invitation") or jours not in ("7", "30", "90") or not 0 < len(nom) <= 60:
            raise Refus("accès : un nom, un genre et une durée de la liste")
        valeur = ("atp_" if sorte == "cle" else "ati_") + secrets.token_urlsafe(32)
        s["acces"].append({
            "id": secrets.token_hex(8), "nom": nom, "sorte": sorte, "revoque": False,
            "empreinte": hashlib.sha256(valeur.encode()).hexdigest(), "expire_le": time.time() + int(jours) * 86400,
        })
        await self._changer()
        return valeur if sorte == "cle" else f"{self._adresse(ident)}~porte/entrer#{valeur}"

    async def _revoquer(self, ident: str, champs: dict[str, str]) -> str | None:
        for a in self.services[ident]["acces"]:
            if a["id"] == champs.get("acces"):
                a["revoque"] = True
        await self._changer()
        return None

    async def _qui_met_a_jour(self, ident: str, champs: dict[str, str]) -> str | None:
        """`agents` : une version qui ne demande rien de plus passe sans accord."""
        if champs.get("mises_a_jour") not in ("agents", "personne"):
            raise Refus("mises à jour : agents ou personne")
        self.services[ident]["mises_a_jour"] = champs["mises_a_jour"]
        self._garder()
        return None

    async def _ouvrir_a_tous(self, ident: str, champs: dict[str, str]) -> str | None:
        if not self.services[ident]["en_service"]:
            raise Refus("mettez d'abord une version en service")
        par_jour = champs.get("par_jour", "")
        if not par_jour.isdigit() or not 0 < int(par_jour) <= 100000:
            raise Refus("demandes par jour : un nombre entre 1 et 100 000")
        self.services[ident]["partage"].update(public=champs.get("public") == "oui", par_jour=int(par_jour))
        await self._changer()
        return None

    async def _couper(self, ident: str, champs: dict[str, str]) -> str | None:
        self.services[ident]["partage"]["ouvert"] = False
        await self._changer()
        return None

    async def _rouvrir(self, ident: str, champs: dict[str, str]) -> str | None:
        self.services[ident]["partage"]["ouvert"] = True
        await self._changer()
        return None


def main() -> None:  # pragma: no cover - lancement
    """Deux adresses dans un seul processus : 8090 dans l'espace, 8091 pour la personne."""
    import uvicorn

    from mcp_gateway.diffusion.installateur import Kubernetes, Reglages

    logging.basicConfig(level=logging.INFO)
    # httpx note chaque adresse qu'il appelle, paramètres compris.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    os.umask(0o077)
    e = os.environ
    reglages = Reglages(
        espace=e["DIFFUSION_ESPACE"], image=e["DIFFUSION_IMAGE"], hotes=e["DIFFUSION_HOTES"], adresse=e["DIFFUSION_ADRESSE"],
        selecteur=json.loads(e["DIFFUSION_SELECTEUR"]), selecteur_porte=json.loads(e["PORTE_SELECTEUR"]),
        service_porte=e["PORTE_SERVICE"], classe_ingress=e.get("DIFFUSION_CLASSE_INGRESS", "onyxia"),
        resolveur=e.get("DIFFUSION_RESOLVEUR", "169.254.25.10/32"),
        volume_code=e.get("DIFFUSION_TAILLE_CODE", "2Gi"), volume_donnees=e.get("DIFFUSION_TAILLE_DONNEES", "2Gi"),
    )
    diffusion = Diffusion(
        Path(e.get("DIFFUSION_DOSSIER", "/donnees")), Installateur(reglages, Kubernetes.du_pod(reglages.espace)),
        jeton_atelier=e["DIFFUSION_JETON_ATELIER"], cle_personne=e["DIFFUSION_CLE"], jeton_porte=e["PORTE_ADMIN"],
        page=e["DIFFUSION_PAGE"],
        porte=httpx.AsyncClient(base_url=f"http://{e['PORTE_SERVICE']}:8081", timeout=10, trust_env=False),
    )
    commun: dict[str, Any] = {"host": "0.0.0.0", "access_log": False, "server_header": False, "proxy_headers": False}

    async def deux() -> None:
        serveurs = [
            uvicorn.Server(uvicorn.Config(diffusion.interne, port=8090, **commun)),
            uvicorn.Server(uvicorn.Config(diffusion.publique, port=8091, **commun)),
        ]
        await asyncio.gather(*(s.serve() for s in serveurs))

    asyncio.run(deux())


__all__ = ["Diffusion", "Refus", "lire_l_archive"]


if __name__ == "__main__":  # pragma: no cover
    main()
