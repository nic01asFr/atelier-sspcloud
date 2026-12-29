"""Figer une version d'une application, la mettre en service, y revenir.

Trois commandes sur `apps/versions.py` (`docs/vision/diffusion.md`) :

- `atelier_version_figer` : un agent peut le faire, rien de ce qui est servi ne
  change ;
- `atelier_versions` : ce qui existe, ce qui est en service ;
- `atelier_version_servir` : change ce que voit la personne, donc un aperçu et
  son accord. Son inverse est elle-même, avec ce qui était servi avant.
"""

from __future__ import annotations

import subprocess
from typing import Any

from mcp_gateway.atelier.apps.manifeste import ManifesteInvalide, charger_manifeste, nom_valide
from mcp_gateway.atelier.apps.service import ApplicationInconnue, ErreurApplication, ServiceApps
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, LECTURE, REVERSIBLE, Commande, Contexte, Effet, Refus

FIGER = "atelier_version_figer"
LISTER = "atelier_versions"
SERVIR = "atelier_version_servir"
BROUILLON = "brouillon"
COMMITS_MONTRES = 20
VERSIONS_MONTREES = 10

_ERREURS = (ApplicationInconnue, ErreurApplication, ManifesteInvalide, OSError, subprocess.SubprocessError)


def _nomme(version: int | None) -> str:
    return "les fichiers du projet" if version is None else f"la version {version}"


def _pour_lire(version: dict[str, Any]) -> dict[str, Any]:
    vue = {k: v for k, v in version.items() if v not in ("", [], None) and k != "empreinte"}
    if version["etat"] == "prete":
        vue.pop("sortie", None)
    return vue


def _differences(avant: Any, apres: Any) -> dict[str, Any]:
    """Ce que la version demande de plus ou de moins que ce qui est servi."""
    a, b = (m.model_dump() if m is not None else {} for m in (avant, apres))
    differences: dict[str, Any] = {}
    for champ in sorted(set(a) | set(b)):
        # Les secrets se comparent par leur variable et leur référence, jamais par leur valeur.
        if a.get(champ) != b.get(champ):
            differences[champ] = {"avant": a.get(champ), "apres": b.get(champ)}
    return differences


def inscrire_les_versions(app: Any, catalogue: Catalogue) -> None:
    def service() -> ServiceApps:
        apps = getattr(app.state, "apps", None)
        if apps is None:
            raise Refus("les applications ne sont pas disponibles ici")
        return apps

    def cible(args: dict[str, Any]) -> tuple[ServiceApps, str, str]:
        apps = service()
        slug, nom = (str(args.get(c) or "").strip() for c in ("projet", "nom"))
        if not slug or not nom:
            raise Refus("projet et nom requis (atelier_artefacts liste les créations d'un projet)")
        try:
            apps.racine_projet(slug)
        except ApplicationInconnue as exc:
            raise Refus(str(exc)) from None
        if not nom_valide(nom):
            raise Refus(f"nom de création invalide : {nom}")
        return apps, slug, nom

    def voulue(args: dict[str, Any]) -> int | None:
        brut = args.get("version")
        if brut == BROUILLON:
            return None
        if isinstance(brut, bool) or not str(brut or "").isdigit() or int(str(brut)) < 1:
            raise Refus(f'version : un numéro (atelier_versions les liste), ou "{BROUILLON}" pour les fichiers du projet')
        return int(str(brut))

    async def figer(ctx: Contexte, args: dict[str, Any]) -> Effet:
        apps, slug, nom = cible(args)
        try:
            version = await apps.versions.figer(
                slug, nom, commit=str(args.get("commit") or "HEAD").strip(),
                resume=str(args.get("resume") or ""), par=ctx.acteur,
            )
        except _ERREURS as exc:
            raise Refus(str(exc)) from None
        numero = version["numero"]
        charge = {**_pour_lire(version), "projet": slug, "nom": nom}
        if version.get("deja_figee"):
            charge["suite"] = f"Ce commit est déjà la version {numero}."
        else:
            charge["suite"] = (
                f'Préparation et tests en cours. {LISTER}(projet="{slug}", nom="{nom}") dit quand la version '
                f"est prête, ou pourquoi elle échoue. L'adresse ne change pas avant {SERVIR}."
            )
        if version["hors_version"]:
            charge["attention"] = "hors_version : ces fichiers ne sont pas commités, ils ne sont pas dans la version."
        return Effet(
            charge=charge,
            objet_id=f"{slug}/{nom}",
            titre=f"Version {numero} figée" if version.get("deja_figee") else f"Version {numero} en préparation",
            resume=f"{nom} : commit {version['commit'][:12]}",
            voir=f"/?slug={slug}",
            preuve={"commit": version["commit"], "version": numero},
            apres={"version": numero},
        )

    def lister(ctx: Contexte, args: dict[str, Any]) -> Effet:
        apps, slug, nom = cible(args)
        try:
            versions = apps.versions.lister(slug, nom)
            etat = apps.versions.etat(slug, nom)
        except _ERREURS as exc:
            raise Refus(str(exc)) from None
        servie = etat.get("en_service")
        return Effet(
            charge={
                "projet": slug,
                "nom": nom,
                "en_service": servie or BROUILLON,
                "depuis": etat.get("depuis"),
                "adresse": apps.url(slug, nom),
                "adresse_du_brouillon": apps.url(slug, apps.instance_de_travail(slug, nom)),
                "versions": [_pour_lire(v) for v in reversed(versions)][:VERSIONS_MONTREES],
                "total": len(versions),
            }
        )

    def apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        apps, slug, nom = cible(args)
        version = voulue(args)
        try:
            avant = apps.versions.en_service(slug, nom)
            racine = apps.racine_projet(slug)
            if version == avant:
                raise Refus(f"{_nomme(version)} : c'est déjà ce que montre l'adresse")
            fiche = apps.versions.verifier(slug, nom, version) if version is not None else None
            source = apps.versions.copie(slug, nom, version) if version is not None else racine
            info = apps.superviseur.etat(slug, nom)
            try:
                servi = apps.manifeste(slug, nom)
            except (ManifesteInvalide, ErreurApplication, ApplicationInconnue):
                servi = None
            vue: dict[str, Any] = {
                "projet": slug,
                "nom": nom,
                "adresse": apps.url(slug, nom),
                "avant": _nomme(avant),
                "apres": _nomme(version),
                "reglages_changes": _differences(servi, charger_manifeste(source, nom)),
                "connexions_coupees": info.connexions if info else 0,
                "effet": (
                    "L'application s'arrête le temps du changement ; ses données sont sauvegardées. "
                    "Si la version ne démarre pas, ce qui est servi reprend."
                    if version is not None
                    else "L'adresse montre à nouveau les fichiers du projet, tels que les agents les modifient."
                ),
            }
            if fiche is not None:
                vue["tests"] = fiche["tests"]
                vue["resume"] = fiche["resume"]
                vue["changements"] = apps.versions.commits(slug, nom, avant, version, COMMITS_MONTRES)
        except (*_ERREURS, LookupError) as exc:
            raise Refus(str(exc)) from None
        return vue

    async def servir(ctx: Contexte, args: dict[str, Any]) -> Effet:
        apps, slug, nom = cible(args)
        version = voulue(args)
        try:
            rendu = await apps.servir(slug, nom, version, par=ctx.demandeur or ctx.acteur)
        except _ERREURS as exc:
            raise Refus(str(exc)) from None
        avant = rendu["avant"]
        change = not rendu.get("inchangee")
        return Effet(
            charge={
                "projet": slug,
                "nom": nom,
                "en_service": version or BROUILLON,
                "avant": avant or BROUILLON,
                "adresse": apps.url(slug, nom),
                "donnees_sauvegardees": bool(rendu["sauvegarde"]),
            },
            objet_id=f"{slug}/{nom}",
            titre="Version en service" if version else "Fichiers du projet en service",
            resume=f"{nom} : {_nomme(version)}, à la place de {_nomme(avant)}" if change else f"{nom} : rien à changer",
            voir=f"/?slug={slug}",
            preuve={"sauvegarde": rendu["sauvegarde"]} if rendu["sauvegarde"] else {},
            avant={"version": avant or BROUILLON},
            apres={"version": version or BROUILLON},
            inverse_arguments={"projet": slug, "nom": nom, "version": avant or BROUILLON} if change else None,
        )

    projet = {"type": "string", "description": "Slug du projet."}
    nom = {"type": "string", "description": "Nom de la création serveur (dossier artifacts/<nom>/)."}
    catalogue.ajouter(
        Commande(
            nom=FIGER,
            description=(
                "Fige une version numérotée d'une application du projet : copie d'un commit, préparée puis testée à "
                "part (commandes.preparer et commandes.tests de .atelier/projet.json, sans secret). Commitez d'abord. "
                "Rend la main tout de suite ; ne change pas ce qui est servi."
            ),
            objet="creation",
            classe=REVERSIBLE,
            regles=[
                "ne prend que ce qui est commité, et le dit",
                "une version ne change plus : pour corriger, en figer une autre",
                "ne met rien en service",
            ],
            executer=figer,
            schema={
                "type": "object",
                "properties": {
                    "projet": projet,
                    "nom": nom,
                    "resume": {"type": "string", "description": "Ce qui change pour la personne, en une phrase."},
                    "commit": {"type": "string", "description": "Défaut : le dernier commit."},
                },
                "required": ["projet", "nom"],
            },
        )
    )
    catalogue.ajouter(
        Commande(
            nom=LISTER,
            description=(
                "Les versions figées d'une application : numéro, état (en_cours, prete, echec et pourquoi), tests, "
                "et laquelle est en service."
            ),
            objet="creation",
            classe=LECTURE,
            executer=lister,
            schema={"type": "object", "properties": {"projet": projet, "nom": nom}, "required": ["projet", "nom"]},
        )
    )
    catalogue.ajouter(
        Commande(
            nom=SERVIR,
            description=(
                "Met une version figée en service à l'adresse de l'application, ou revient à une version précédente. "
                f'version="{BROUILLON}" : l\'adresse montre à nouveau les fichiers du projet.'
            ),
            objet="creation",
            classe=ENGAGEANTE,
            inverse=SERVIR,
            regles=[
                "données sauvegardées avant le changement ; revenir en arrière ne les ramène pas",
                "une version qui ne démarre pas n'est pas mise en service : la précédente reprend",
                "les fichiers du projet restent ouverts à côté, à l'adresse suivie de ~brouillon/",
            ],
            executer=servir,
            apercu=apercu,
            schema={
                "type": "object",
                "properties": {
                    "projet": projet,
                    "nom": nom,
                    "version": {
                        "type": ["integer", "string"],
                        "description": f'Numéro de version, ou "{BROUILLON}".',
                    },
                },
                "required": ["projet", "nom", "version"],
            },
        )
    )


__all__ = ["FIGER", "LISTER", "SERVIR", "inscrire_les_versions"]
