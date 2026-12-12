"""Les services de bureau qui travaillent par projet (docs/vision/apps-bureau-contrat.md).

Une entrée du pool déclare, sous sa clé `atelier` (jamais écrite dans un
`.mcp.json`), comment l'Atelier échange les fichiers d'un projet avec elle :

    "atelier": {"projets": {
      "amont": "http://blender-remote-mcp:8100",
      "echange": "/v1/projets/{slug}/fichiers",
      "lourds_au_dela_mo": 50,
      "jeton": {"depuis": "entete:Authorization", "pose": "entete:Authorization"}
    }}

Les règles d'`amont` et de `jeton` sont celles des vues (`bureaux`) : une
adresse interne du namespace, jamais ce pod ; le jeton désigné, jamais sa
valeur.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mcp_gateway.atelier.apps.bureaux import (
    DeclarationInvalide,
    Jeton,
    _amont_valide,
    _chemin_valide,
    _jeton,
)
from mcp_gateway.atelier.apps.passage import nom_connecteur_valide

SEUIL_PAR_DEFAUT_MO = 50
MARQUE_SLUG = "{slug}"


@dataclass(frozen=True)
class ServiceParProjet:
    connecteur: str
    amont: str
    echange: str  # chemin chez l'amont, avec {slug}
    lourds_au_dela_octets: int
    jeton: Jeton | None


def lire_service_par_projet(connecteur: str, brut: Any, *, boucle_locale: bool = False) -> ServiceParProjet:
    """Une déclaration `atelier.projets`, validée ; `DeclarationInvalide` sinon."""
    if not nom_connecteur_valide(connecteur):
        raise DeclarationInvalide(f"connecteur invalide : {connecteur!r}")
    if not isinstance(brut, dict):
        raise DeclarationInvalide("atelier.projets : un objet attendu")
    amont = _amont_valide(str(brut.get("amont") or ""), boucle_locale=boucle_locale)
    echange = str(brut.get("echange") or "")
    if echange.count(MARQUE_SLUG) != 1 or "?" in echange:
        raise DeclarationInvalide(f"echange : un chemin avec {MARQUE_SLUG} une fois, pas {echange!r}")
    _chemin_valide(echange.replace(MARQUE_SLUG, "projet"), "echange")
    seuil = brut.get("lourds_au_dela_mo", SEUIL_PAR_DEFAUT_MO)
    if isinstance(seuil, bool) or not isinstance(seuil, int) or seuil < 1:
        raise DeclarationInvalide("lourds_au_dela_mo : un entier positif")
    return ServiceParProjet(connecteur, amont, echange, seuil * 1024 * 1024, _jeton(brut.get("jeton")))


def services_par_projet(
    pool: dict[str, Any], *, boucle_locale: bool = False
) -> tuple[dict[str, ServiceParProjet], list[dict[str, str]]]:
    """Les connecteurs actifs qui déclarent `atelier.projets`, et les déclarations refusées."""
    services: dict[str, ServiceParProjet] = {}
    erreurs: list[dict[str, str]] = []
    for connecteur, entree in sorted((pool or {}).items()):
        if not isinstance(entree, dict) or not entree.get("enabled", True):
            continue
        atelier = entree.get("atelier")
        if not isinstance(atelier, dict) or "projets" not in atelier:
            continue
        try:
            services[connecteur] = lire_service_par_projet(
                connecteur, atelier["projets"], boucle_locale=boucle_locale
            )
        except DeclarationInvalide as exc:
            erreurs.append({"connecteur": connecteur, "raison": str(exc)})
    return services, erreurs


__all__ = ["ServiceParProjet", "lire_service_par_projet", "services_par_projet"]
