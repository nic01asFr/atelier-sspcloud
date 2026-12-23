"""Le profil d'un agent, traduit en règles de refus pour Claude Code.

Un profil perso de la passerelle (une boîte à outils) nomme des services et,
au besoin, des outils. Les connecteurs d'un agent portent le nom de ces
services : ce que le profil ne donne pas devient une règle `deny`, que le CLI
applique dans tous les modes. Une liste `allow` ne retire rien.

Plusieurs profils s'additionnent. Un profil disparu ne donne rien.

Limite : un agent qui a `Bash` peut encore joindre un service par le réseau avec
les clés qu'il peut lire. Ce module règle les outils proposés, pas le pod.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from mcp_gateway.atelier import autorisations
from mcp_gateway.atelier.gateway_runtime import charger_le_catalogue
from mcp_gateway.atelier.gateway_tools import _outils_du_pool
from mcp_gateway.db import connect

from mcp_gateway.atelier.commandes.modele import Refus
from mcp_gateway.catalog import load_catalog
from mcp_gateway.atelier.mcp_sync import SERVICE_ATELIER, configuration_du_profil, profil_du_type, _pool_enabled
from mcp_gateway.meta_tools_defs import META_TOOLS
from mcp_gateway.profiles import get_custom_profile, migrate_user_profiles_schema

_HORS_NOM = re.compile(r"[^A-Za-z0-9_-]")


def _nom(texte: str) -> str:
    """Le nom tel que Claude Code l'écrit dans `mcp__<connecteur>__<outil>`."""
    return _HORS_NOM.sub("_", texte)


def profils_demandes(settings: Any, demandes: Iterable[str]) -> list[str]:
    """Les identifiants des profils perso nommés (par identifiant ou par nom) ; `Refus` sinon."""
    conn = connect(settings.gateway_db_path)
    try:
        migrate_user_profiles_schema(conn)
        lignes = conn.execute("SELECT id, name FROM user_profiles ORDER BY id").fetchall()
    finally:
        conn.close()
    par_nom = {str(l["name"]).strip().casefold(): str(l["id"]) for l in lignes}
    ids = {str(l["id"]) for l in lignes}
    trouves: list[str] = []
    for demande in demandes:
        texte = str(demande).strip()
        ident = texte if texte in ids else par_nom.get(texte.casefold())
        if ident is None:
            raise Refus(f"profil inconnu : {texte}. Profils perso : {', '.join(sorted(ids)) or 'aucun'}")
        trouves.append(ident)
    return list(dict.fromkeys(trouves))


def _connecteurs_du_dossier(settings: Any, dossier: Any, kind: str) -> list[str]:
    return sorted(
        set(_pool_enabled(settings))
        | set(configuration_du_profil(settings, profil=profil_du_type(kind), cwd=dossier))
    )


def _lire_les_profils(settings: Any, conn: Any, ids: list[str]) -> list[Any]:
    chemin = settings.gateway_catalog_path
    catalogue = charger_le_catalogue(chemin) if chemin.is_file() else load_catalog()
    return [get_custom_profile(conn, catalogue, ident) for ident in ids]


def refus_pour_le_dossier(settings: Any, ids: list[str], dossier: Any, kind: str) -> list[str]:
    """Les règles `deny` d'un tour dans `dossier`, relues à chaque lancement."""
    connecteurs = _connecteurs_du_dossier(settings, dossier, kind)
    conn = connect(settings.gateway_db_path)
    try:
        profils = _lire_les_profils(settings, conn, ids)
    finally:
        conn.close()
    return refus_du_profil(profils, connecteurs, _outils_du_pool(str(settings.gateway_db_path)))


def autorisations_pour_le_dossier(
    settings: Any, ids: list[str], dossier: Any, kind: str
) -> dict[str, list[str]]:
    """Les règles `allow` et `ask` d'un tour : la table par défaut, précisée par les profils."""
    connecteurs = _connecteurs_du_dossier(settings, dossier, kind)
    conn = connect(settings.gateway_db_path)
    try:
        return autorisations.regles(
            connecteurs,
            autorisations.outils_declares(conn),
            _lire_les_profils(settings, conn, ids),
            autorisations.table(conn),
        )
    finally:
        conn.close()


def refus_du_profil(
    profils: Iterable[Any], connecteurs: Iterable[str], outils_connus: dict[str, list[dict[str, str]]]
) -> list[str]:
    """Les règles `deny` d'un agent porteur de `profils` (`None` : profil disparu).

    `outils_connus` : le cache de la passerelle, par `registry:<connecteur>`.
    Un connecteur limité à certains outils dont on ne connaît pas la liste est
    refusé entier : on ne sait pas quoi retirer.
    """
    presents = [p for p in profils if p is not None]
    entiers: set[str] = set()
    choisis: dict[str, set[str]] = {}
    meta: set[str] = set()
    for profil in presents:
        meta.update(profil.meta_tools or [])
        for serveur in profil.registry_server_ids:
            if profil.tool_allowlist is None:
                entiers.add(serveur)
            else:
                choisis.setdefault(serveur, set()).update(profil.tool_allowlist)

    refus: list[str] = []
    for connecteur in connecteurs:
        if connecteur == SERVICE_ATELIER or connecteur in entiers:
            continue
        base = f"mcp__{_nom(connecteur)}"
        outils = outils_connus.get(f"registry:{connecteur}") or []
        permis = choisis.get(connecteur, set())
        if not any(o["name"] in permis for o in outils):
            refus.append(base)
            continue
        refus.extend(f"{base}__{_nom(o['short'])}" for o in outils if o["name"] not in permis)
    # Le connecteur de l'Atelier reste, mais ses outils `gateway_*` appellent
    # n'importe quel service : sans eux dans le profil, la limite se contourne.
    refus.extend(
        f"mcp__{SERVICE_ATELIER}__{outil['name']}" for outil in META_TOOLS if outil["name"] not in meta
    )
    return refus
