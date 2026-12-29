"""Les artefacts d'un Atelier : ce que voient l'API, les outils et le mandataire.

Un seul objet, pour que les trois portes — les routes `/v1/apps`, les outils
MCP `atelier_artefact*`, le mandataire de l'hôte des applications — disent la
même chose d'un artefact : son mode, son état, son adresse, son auteur.

L'auteur est la conversation qui a créé l'artefact (`artifacts/<nom>/.auteur`).
Ce n'est pas une frontière de sécurité — tous les agents du pod agissent pour
le même propriétaire — mais une règle de voisinage : deux conversations ne
démarrent ni n'arrêtent l'artefact l'une de l'autre sans le dire (`forcer`).

Une application dont une version figée est en service (voir `versions`) tourne
en deux instances : `<nom>`, la version, à l'adresse habituelle ; et
`<nom>~brouillon`, les fichiers du projet, à la même adresse suivie de
`~brouillon/`. Sans version en service, `<nom>` montre les fichiers du projet.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mcp_gateway.atelier import projets_aide
from mcp_gateway.atelier.apps.manifeste import (
    FICHIER_AUTEUR,
    FICHIER_MANIFESTE,
    ArtefactInconnu,
    Manifeste,
    ManifesteInvalide,
    charger_manifeste,
    dossier_artefact,
    est_un_brouillon,
    instance_de_brouillon,
    instance_valide,
    lire_auteur,
    lister_artefacts,
    nom_de_l_artefact,
    nom_valide,
    prefixe_de_l_instance,
)
from mcp_gateway.atelier.apps.passage import Passage
from mcp_gateway.atelier.apps.superviseur import ARRETE, PRET, ErreurApplication, Superviseur
from mcp_gateway.atelier.apps.versions import ErreurDeVersion, Versions
from mcp_gateway.atelier.artifacts import slug_valide
from mcp_gateway.atelier.config import AtelierSettings

log = logging.getLogger("atelier.apps.service")

# Ce que `creer` pose dans un artefact serveur : un point de départ à
# compléter, qui échoue clairement tant qu'il ne l'est pas.
GABARIT_SERVICE: dict[str, Any] = {
    "version": 1,
    "titre": "",
    "type": "service",
    "commande": ["python3", "app.py", "--port", "{port}"],
    "sante": "/health",
    "protocoles": ["http"],
}


class ApplicationInconnue(LookupError):
    """Projet ou artefact qui n'existe pas (404)."""


class AutreAuteur(PermissionError):
    """L'artefact appartient à une autre conversation (409, sauf `forcer`)."""


class ServiceApps:
    def __init__(
        self,
        settings: AtelierSettings,
        superviseur: Superviseur | None = None,
        passage: Passage | None = None,
    ) -> None:
        self.settings = settings
        self.superviseur = superviseur or Superviseur(settings)
        self.passage = passage or Passage(settings.gateway_db_path)
        self.versions = Versions(settings, self.racine_projet)
        # Celles dont la version est en train de changer : une visite ne doit
        # pas relancer l'ancienne au milieu.
        self._en_bascule: set[tuple[str, str]] = set()
        self._bureaux: Any = None
        self._ecrans: Any = None

    # ── Les services du namespace (voir `bureaux`) ────────────────────

    @property
    def bureaux(self) -> Any:
        """Les vues que les connecteurs du pool déclarent (`atelier.vues`)."""
        if self._bureaux is None:
            from mcp_gateway.atelier.apps.bureaux import Bureaux

            settings = self.settings

            def lire_pool() -> dict[str, Any]:
                from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
                from mcp_gateway.db import connect

                conn = connect(settings.gateway_db_path)
                try:
                    magasin = IntegratedMcpStore(conn)
                    pool, reserves = magasin.list_servers(), magasin.connecteurs_reserves()
                finally:
                    conn.close()
                # L'échange de fichiers sert les agents des projets, avec le jeton de
                # l'entrée : un connecteur réservé n'en a pas. Ses vues restent, c'est
                # la personne qui les ouvre.
                for nom in reserves:
                    if isinstance(pool[nom].get("atelier"), dict):
                        pool[nom]["atelier"].pop("projets", None)
                return pool

            def variables() -> dict[str, str]:
                from mcp_gateway.atelier.env_secrets import variables_secretes

                return variables_secretes(settings)

            self._bureaux = Bureaux(lire_pool, settings.secrets_dir / "apps", variables=variables)
        return self._bureaux

    @bureaux.setter
    def bureaux(self, valeur: Any) -> None:
        self._bureaux = valeur

    # ── L'écran du navigateur des conversations (voir `ecran`) ────────

    @property
    def ecrans(self) -> Any:
        """Les écrans en direct des navigateurs des agents, et la main de la personne."""
        if self._ecrans is None:
            from mcp_gateway.atelier.ecran import Ecrans

            self._ecrans = Ecrans()
        return self._ecrans

    @ecrans.setter
    def ecrans(self, valeur: Any) -> None:
        self._ecrans = valeur

    # ── Le second hôte ────────────────────────────────────────────────

    @property
    def origine(self) -> str:
        """`https://<hôte des applications>`, ou vide sans second hôte."""
        brut = (self.settings.apps_public_url or "").strip().rstrip("/")
        if not brut:
            return ""
        morceaux = urlsplit(brut)
        if not morceaux.scheme or not morceaux.netloc:
            return ""
        return f"{morceaux.scheme}://{morceaux.netloc}".lower()

    @property
    def hote(self) -> str:
        return urlsplit(self.origine).netloc if self.origine else ""

    @property
    def expose(self) -> bool:
        return bool(self.origine)

    def url(self, slug: str, nom: str) -> str:
        """L'adresse de l'artefact : la même en mode autonome et en mode serveur."""
        chemin = prefixe_de_l_instance(slug, nom) + "/"
        return f"{self.origine}{chemin}" if self.origine else f"/v1/artifacts{chemin}"

    # ── Projets et manifestes ─────────────────────────────────────────

    def racine_projet(self, slug: str) -> Path:
        racine = self.settings.projects_dir / slug if slug_valide(slug) else None
        if racine is None or racine.is_symlink() or not racine.is_dir():
            raise ApplicationInconnue(projets_aide.projet_inconnu(self.settings, slug))
        return racine

    def manifeste(self, slug: str, nom: str) -> Manifeste | None:
        """Le manifeste de ce que l'instance fait tourner ; None pour un artefact autonome."""
        if not instance_valide(nom):
            raise ApplicationInconnue(f"artefact inconnu : {nom}")
        racine = self.racine_projet(slug)
        base = nom_de_l_artefact(nom)
        version = self.version_de(slug, nom)
        if version is not None:
            racine = self.versions.copie(slug, base, version)
        try:
            return charger_manifeste(racine, base)
        except ArtefactInconnu as exc:
            if version is not None:
                raise ErreurDeVersion(f"la copie de la version {version} de {slug}/{base} n'est plus là") from None
            raise ApplicationInconnue(str(exc)) from None

    def version_de(self, slug: str, nom: str) -> int | None:
        """La version figée que l'instance fait tourner ; None : les fichiers du projet."""
        return None if est_un_brouillon(nom) else self.versions.en_service(slug, nom)

    def instance_de_travail(self, slug: str, nom: str) -> str:
        """Là où tournent les fichiers du projet : c'est elle qu'un agent démarre et arrête."""
        if nom_valide(nom) and self.versions.en_service(slug, nom) is not None:
            return instance_de_brouillon(nom)
        return nom

    def auteur(self, slug: str, nom: str) -> str:
        return lire_auteur(self.racine_projet(slug), nom_de_l_artefact(nom))

    def fiche(self, slug: str, nom: str, manifeste: Manifeste | None, erreur: str = "") -> dict[str, Any]:
        info = self.superviseur.etat(slug, nom)
        service = manifeste is not None and manifeste.service
        if erreur:
            etat = "invalide"
        elif service:
            etat = info.etat if info else "arrete"
        else:
            etat = "statique"
        fiche: dict[str, Any] = {
            "slug": slug,
            "nom": nom,
            "titre": (manifeste.titre if manifeste else "") or nom,
            "mode": "serveur" if service else ("invalide" if erreur else "autonome"),
            "edition": bool(manifeste and not manifeste.service and manifeste.edition),
            "protocoles": list(manifeste.protocoles) if service else [],
            "etat": etat,
            "raison": (info.raison if info else "") or "",
            "port": info.port if info else None,
            "pid": info.pid if info else None,
            "connexions": info.connexions if info else 0,
            "auteur": self.auteur(slug, nom),
            "url": self.url(slug, nom),
            "ouvrir": f"/v1/apps/{slug}/{nom}/ouvrir" if (self.expose or not service) else "",
        }
        version = self.version_de(slug, nom) if service else None
        if version is not None:
            fiche["version"] = version
            instance = instance_de_brouillon(nom)
            tourne = self.superviseur.etat(slug, instance)
            fiche["brouillon"] = {
                "nom": instance,
                "etat": tourne.etat if tourne else ARRETE,
                "url": self.url(slug, instance),
                "ouvrir": f"/v1/apps/{slug}/{instance}/ouvrir" if self.expose else "",
            }
        if erreur:
            fiche["erreur"] = erreur
        return fiche

    def lister(self, slug: str) -> list[dict[str, Any]]:
        racine = self.racine_projet(slug)
        valides, erreurs = lister_artefacts(racine)
        # Une version en service ne dépend plus des fichiers du projet, même
        # cassés ou effacés : elle se montre telle qu'elle tourne.
        for nom in self.versions.noms_servis(slug):
            valides.pop(nom, None)
            erreurs.pop(nom, None)
            try:
                valides[nom] = self.manifeste(slug, nom)
            except (ErreurDeVersion, ManifesteInvalide) as exc:
                erreurs[nom] = str(exc)
        fiches = [self.fiche(slug, nom, m) for nom, m in valides.items()]
        fiches += [self.fiche(slug, nom, None, erreur) for nom, erreur in erreurs.items()]
        return sorted(fiches, key=lambda f: f["nom"])

    def lister_tout(self) -> list[dict[str, Any]]:
        fiches: list[dict[str, Any]] = []
        dossier = self.settings.projects_dir
        if not dossier.is_dir():
            return fiches
        for enfant in sorted(dossier.iterdir()):
            if enfant.is_dir() and not enfant.is_symlink() and slug_valide(enfant.name):
                if (enfant / "artifacts").is_dir():
                    fiches += self.lister(enfant.name)
        return fiches

    # ── Auteur ────────────────────────────────────────────────────────

    def verifier_auteur(self, slug: str, nom: str, auteur: str | None, forcer: bool) -> None:
        """Refuse d'agir sur l'artefact d'une autre conversation, sauf `forcer`.

        Un artefact sans `.auteur` (déposé à la main, ou d'avant) est à tous.
        """
        proprietaire = self.auteur(slug, nom)
        if not proprietaire or forcer or (auteur or "") == proprietaire:
            return
        raise AutreAuteur(
            f"l'artefact {slug}/{nom} appartient à la conversation {proprietaire} ; "
            "passez forcer=true pour agir quand même"
        )

    # ── Gestes ────────────────────────────────────────────────────────

    def creer(self, slug: str, nom: str, mode: str, auteur: str | None) -> dict[str, Any]:
        """Crée `artifacts/<nom>/` d'un seul geste, ou refuse s'il existe.

        `mkdir` est atomique : deux conversations qui créent le même nom au
        même instant, une seule réussit. L'autre apprend que le nom est pris,
        au lieu d'écrire par-dessus.
        """
        if mode not in ("autonome", "serveur"):
            raise ValueError("mode : autonome ou serveur")
        if not nom_valide(nom):
            raise ValueError(f"nom d'artefact invalide : {nom!r} (minuscules, chiffres, tirets ; 40 au plus)")
        racine = self.racine_projet(slug)
        (racine / "artifacts").mkdir(exist_ok=True)
        dossier = dossier_artefact(racine, nom)
        try:
            os.mkdir(dossier)
        except FileExistsError:
            raise FileExistsError(f"l'artefact {slug}/{nom} existe déjà ({self.auteur(slug, nom) or 'sans auteur'})") from None
        if auteur:
            (dossier / FICHIER_AUTEUR).write_text(auteur.strip()[:200] + "\n", encoding="utf-8")
        if mode == "serveur":
            gabarit = dict(GABARIT_SERVICE, titre=nom)
            (dossier / FICHIER_MANIFESTE).write_text(
                json.dumps(gabarit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return self.fiche(slug, nom, self._manifeste_ou_none(slug, nom))

    def _manifeste_ou_none(self, slug: str, nom: str) -> Manifeste | None:
        try:
            return self.manifeste(slug, nom)
        except (ManifesteInvalide, ErreurDeVersion):
            return None

    async def demarrer(
        self,
        slug: str,
        nom: str,
        *,
        attendre: bool = True,
        auteur: str | None = None,
        forcer: bool = True,
    ) -> dict[str, Any]:
        manifeste = self.manifeste(slug, nom)
        self.verifier_auteur(slug, nom, auteur, forcer)
        if manifeste is None or not manifeste.service or (slug, nom) in self._en_bascule:
            return self.fiche(slug, nom, manifeste)
        if est_un_brouillon(nom) and self.versions.en_service(slug, nom_de_l_artefact(nom)) is None:
            raise ErreurDeVersion("aucune version n'est en service : l'adresse habituelle montre déjà les fichiers du projet")
        await self._lancer(slug, nom, manifeste, self.version_de(slug, nom), attendre=attendre)
        return self.fiche(slug, nom, manifeste)

    async def _lancer(
        self,
        slug: str,
        nom: str,
        manifeste: Manifeste,
        version: int | None,
        *,
        attendre: bool = True,
        pour_la_bascule: bool = False,
    ) -> None:
        base = nom_de_l_artefact(nom)
        racine, etiquette = self.racine_projet(slug), "brouillon"
        if version is not None:
            if self.superviseur.cible(slug, nom) is None:
                await asyncio.to_thread(self.versions.verifier, slug, base, version)
                if (slug, nom) in self._en_bascule and not pour_la_bascule:
                    # La personne a changé de version pendant la vérification.
                    return
            racine = self.versions.copie(slug, base, version)
            etiquette = self.versions.etiquette(slug, base, version)
        donnees = None
        if manifeste.donnees:
            donnees = self.versions.dossier_donnees(slug, base, brouillon=est_un_brouillon(nom))
        await self.superviseur.demarrer(
            slug, nom, racine, manifeste, attendre=attendre, donnees=donnees, version=etiquette
        )

    # ── Mettre une version en service ─────────────────────────────────

    async def servir(self, slug: str, nom: str, version: int | None, *, par: str = "") -> dict[str, Any]:
        """Fait tenir l'adresse par une version ; None : par les fichiers du projet.

        L'application s'arrête, ses données sont sauvegardées, la version
        demandée démarre. Elle n'est en service qu'une fois prête : sinon la
        précédente reprend, avec ses données.
        """
        # Protégé d'un appelant qui part : à mi-chemin, rien ne serait servi.
        return await asyncio.shield(asyncio.create_task(self._servir(slug, nom, version, par)))

    async def _servir(self, slug: str, nom: str, version: int | None, par: str) -> dict[str, Any]:
        async with self.versions.verrou(slug, nom):
            avant = self.versions.en_service(slug, nom)
            rendu: dict[str, Any] = {"avant": avant, "version": version, "sauvegarde": ""}
            if version == avant:
                return {**rendu, "inchangee": True}
            if version is not None:
                await asyncio.to_thread(self.versions.verifier, slug, nom, version)
            self._en_bascule.add((slug, nom))
            try:
                info = self.superviseur.etat(slug, nom)
                tournait = info is not None and info.pid is not None
                await self.superviseur.arreter(slug, nom, raison="changement de version")
                await self.superviseur.arreter(slug, instance_de_brouillon(nom), raison="changement de version")
                sauvegarde = await asyncio.to_thread(self.versions.sauvegarder_les_donnees, slug, nom)
                rendu["sauvegarde"] = str(sauvegarde or "")
                if version is not None:
                    echec = await self._eprouver(slug, nom, version)
                    if echec:
                        if sauvegarde is not None:
                            await asyncio.to_thread(self.versions.restaurer_les_donnees, slug, nom, sauvegarde)
                        await self._reprendre(slug, nom, avant, tournait)
                        reste = f"la version {avant} reste" if avant else "les fichiers du projet restent"
                        raise ErreurDeVersion(f"la version {version} ne démarre pas ; {reste} en service.\n{echec}")
                try:
                    self.versions.noter_en_service(slug, nom, version, par)
                except OSError:
                    # Non notée, elle n'est pas en service : la prochaine visite relance la précédente.
                    await self.superviseur.arreter(slug, nom, raison="changement de version non enregistré")
                    raise
            finally:
                self._en_bascule.discard((slug, nom))
            return rendu

    async def _eprouver(self, slug: str, nom: str, version: int) -> str:
        """Démarre la version et attend sa sonde ; la raison de l'échec, ou vide."""
        try:
            manifeste = charger_manifeste(self.versions.copie(slug, nom, version), nom)
            if manifeste is None:
                return "pas de manifeste dans la copie"
            await self._lancer(slug, nom, manifeste, version, pour_la_bascule=True)
        except (ErreurApplication, ManifesteInvalide, ArtefactInconnu, OSError) as exc:
            return str(exc)
        info = self.superviseur.etat(slug, nom)
        if info is not None and info.etat == PRET:
            return ""
        await self.superviseur.arreter(slug, nom, raison="version refusée")
        return f"{info.raison if info else ''}\n{self.superviseur.journal(slug, nom, 20)}"

    async def _reprendre(self, slug: str, nom: str, version: int | None, tournait: bool) -> None:
        """Relance ce qui tournait avant une version refusée ; la prochaine visite le ferait sinon."""
        if not tournait:
            return
        try:
            manifeste = self.manifeste(slug, nom)
            if manifeste is not None and manifeste.service:
                await self._lancer(slug, nom, manifeste, version, pour_la_bascule=True)
        except (ErreurApplication, ManifesteInvalide, ApplicationInconnue, OSError) as exc:
            log.warning("reprise de %s/%s : %s", slug, nom, exc)

    async def arreter(
        self, slug: str, nom: str, *, auteur: str | None = None, forcer: bool = True
    ) -> dict[str, Any]:
        manifeste = self.manifeste(slug, nom)
        self.verifier_auteur(slug, nom, auteur, forcer)
        await self.superviseur.arreter(slug, nom)
        return self.fiche(slug, nom, manifeste)

    def journal(self, slug: str, nom: str, lignes: int = 200) -> str:
        self.racine_projet(slug)
        if not instance_valide(nom):
            raise ApplicationInconnue(f"artefact inconnu : {nom}")
        return self.superviseur.journal(slug, nom, lignes)


__all__ = ["ApplicationInconnue", "AutreAuteur", "ErreurApplication", "ErreurDeVersion", "ServiceApps"]
