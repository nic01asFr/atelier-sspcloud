"""Proposer une version à la diffusion, lire où elle en est, couper un partage.

L'Atelier ne met rien en service hors de lui et n'ouvre rien : il dépose une
archive et la propose. La personne confirme sur la page du service de
diffusion, avec une clé qui n'est pas ici (`docs/vision/diffusion.md`).

Sans `ATELIER_DIFFUSION_URL` ni `ATELIER_DIFFUSION_JETON`, ces commandes ne
s'inscrivent pas : un agent ne voit pas un outil qui ne mène nulle part.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

from mcp_gateway.atelier.apps.manifeste import nom_valide
from mcp_gateway.atelier.apps.service import ApplicationInconnue, ErreurApplication, ServiceApps
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, LECTURE, REVERSIBLE, Commande, Contexte, Effet, Refus

PROPOSER = "atelier_diffusion_proposer"
ETAT = "atelier_diffusion_etat"
COUPER = "atelier_diffusion_couper"
CHANGEMENTS = 50


async def _lire(chemin: Path) -> AsyncIterator[bytes]:
    with open(chemin, "rb") as flux:
        while bloc := await asyncio.to_thread(flux.read, 1 << 20):
            yield bloc


def inscrire_la_diffusion(app: Any, catalogue: Catalogue, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
    reglages = app.state.settings
    url, jeton = reglages.diffusion_url.strip(), reglages.diffusion_jeton.strip()
    if not url or not jeton:
        return

    async def demander(methode: str, chemin: str, *, absent: Any = Refus, **k: Any) -> Any:
        """La réponse du service ; un refus lisible s'il ne la donne pas. `absent` : quoi rendre pour un 404."""
        try:
            async with httpx.AsyncClient(base_url=url, transport=transport, timeout=120, trust_env=False) as client:
                r = await client.request(methode, chemin, headers={"Authorization": f"Bearer {jeton}"}, **k)
            charge = r.json()
        except httpx.HTTPError as exc:
            raise Refus(f"le service de diffusion ne répond pas ({type(exc).__name__})") from None
        except ValueError:
            raise Refus(f"réponse illisible du service de diffusion (HTTP {r.status_code})") from None
        if r.status_code == 404 and absent is not Refus:
            return absent
        if r.status_code == 401:
            raise Refus("le service de diffusion refuse le jeton de l'Atelier (ATELIER_DIFFUSION_JETON)")
        if r.status_code >= 400:
            raise Refus(f"le service de diffusion refuse : {charge.get('erreur') or r.status_code}")
        return charge

    def cible(args: dict[str, Any]) -> tuple[ServiceApps, str, str]:
        apps = getattr(app.state, "apps", None)
        if apps is None:
            raise Refus("les applications ne sont pas disponibles ici")
        slug, nom = (str(args.get(c) or "").strip() for c in ("projet", "nom"))
        try:
            apps.racine_projet(slug)
        except ApplicationInconnue as exc:
            raise Refus(str(exc)) from None
        if not nom_valide(nom):
            raise Refus(f"nom de création invalide : {nom}")
        return apps, slug, nom

    async def proposer(ctx: Contexte, args: dict[str, Any]) -> Effet:
        apps, slug, nom = cible(args)
        brut = args.get("version")
        if isinstance(brut, bool) or not str(brut or "").isdigit():
            raise Refus("version : le numéro d'une version figée (atelier_versions les liste)")
        numero = int(str(brut))
        try:
            version = apps.versions.prete(slug, nom, numero)
            actuel = await demander("GET", f"/etat/{slug}/{nom}", absent={})
            changements = await asyncio.to_thread(
                apps.versions.commits, slug, nom, actuel.get("en_service"), numero, CHANGEMENTS
            )
            with tempfile.TemporaryDirectory(prefix="diffusion-") as dossier:
                archive = Path(dossier) / "version.tar"
                empreinte = await asyncio.to_thread(apps.versions.archiver, slug, nom, numero, archive)
                await demander("PUT", f"/archives/{empreinte}", content=_lire(archive))
        except (ErreurApplication, OSError) as exc:
            raise Refus(str(exc)) from None
        rendu = await demander("POST", "/propositions", json={
            "projet": slug, "nom": nom, "numero": numero, "commit": version["commit"], "empreinte": empreinte,
            "resume": version["resume"], "tests": version["tests"][:200], "par": ctx.acteur[:120],
            "changements": changements.get("ajoutes", []),
        })
        return Effet(
            charge={
                "projet": slug, "nom": nom, "version": numero, "etat": rendu["etat"], "page": rendu["page"],
                "suite": (
                    "Rien n'est en service. Donnez la page à la personne : elle y voit ce que la version demande, "
                    f"et la met en service ou la refuse. {ETAT} dit ensuite où elle en est."
                ),
            },
            objet_id=f"{slug}/{nom}",
            titre=f"Version {numero} proposée à la diffusion",
            resume=f"{nom} : à confirmer sur la page de diffusion",
            voir=rendu["page"],
            preuve={"commit": version["commit"], "empreinte": empreinte},
            apres={"proposee": numero},
        )

    async def etat(ctx: Contexte, args: dict[str, Any]) -> Effet:
        _, slug, nom = cible(args)
        return Effet(charge={"projet": slug, "nom": nom, **await demander("GET", f"/etat/{slug}/{nom}")})

    async def apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        _, slug, nom = cible(args)
        actuel = await demander("GET", f"/etat/{slug}/{nom}")
        return {
            "projet": slug, "nom": nom, "adresse": actuel["adresse"], "ouvert_a_tous": actuel["partage"]["public"],
            "acces_ouverts": actuel["acces_ouverts"],
            "effet": "Plus personne n'entre, même avec une clé. Rouvrir se fait sur la page de diffusion, par la personne.",
        }

    async def couper(ctx: Contexte, args: dict[str, Any]) -> Effet:
        _, slug, nom = cible(args)
        actuel = await demander("GET", f"/etat/{slug}/{nom}")
        rendu = await demander("POST", f"/etat/{slug}/{nom}/fermer")
        charge = {"projet": slug, "nom": nom, "ouvert": False, "page": actuel["page"]}
        if not rendu["porte_prevenue"]:
            charge["attention"] = "La porte n'a pas répondu : la coupure est enregistrée et réessayée chaque minute."
        return Effet(
            charge=charge,
            objet_id=f"{slug}/{nom}",
            titre="Partage coupé",
            resume=f"{nom} : plus personne n'entre",
            voir=actuel["page"],
            avant={"ouvert": actuel["partage"]["ouvert"]},
            apres={"ouvert": False},
        )

    ou = {
        "projet": {"type": "string", "description": "Slug du projet."},
        "nom": {"type": "string", "description": "Nom de la création serveur (dossier artifacts/<nom>/)."},
    }
    catalogue.ajouter(Commande(
        nom=PROPOSER,
        description=(
            "Propose une version figée à la diffusion : des personnes ou des programmes hors de l'Atelier pourront s'en "
            "servir, dans son propre pod. Ne met rien en service : rend la page où la personne confirme."
        ),
        objet="creation",
        classe=REVERSIBLE,
        regles=[
            "n'envoie que le commit figé, jamais les fichiers en cours ni un secret",
            "la personne seule met en service et ouvre un accès, sur la page de diffusion",
        ],
        executer=proposer,
        schema={
            "type": "object",
            "properties": {**ou, "version": {"type": "integer", "description": "Numéro d'une version prête."}},
            "required": ["projet", "nom", "version"],
        },
    ))
    catalogue.ajouter(Commande(
        nom=ETAT,
        description=(
            "Où en est la diffusion d'une application : version en service, adresse, accès ouverts, et pour chaque version "
            "proposée son état (proposee, installation, en_service, refusee, echec) et la raison d'un échec."
        ),
        objet="creation",
        classe=LECTURE,
        executer=etat,
        schema={"type": "object", "properties": ou, "required": ["projet", "nom"]},
    ))
    catalogue.ajouter(Commande(
        nom=COUPER,
        description="Coupe tout accès à une application diffusée : personne n'entre plus, même avec une clé.",
        objet="creation",
        classe=ENGAGEANTE,
        regles=["l'application et ses données restent", "rouvrir est un geste de la personne, sur la page de diffusion"],
        executer=couper,
        apercu=apercu,
        schema={"type": "object", "properties": ou, "required": ["projet", "nom"]},
    ))


__all__ = ["COUPER", "ETAT", "PROPOSER", "inscrire_la_diffusion"]
