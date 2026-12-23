"""Demander ou exécuter : ce qu'un agent fait sans demander, outil par outil.

Deux sources, la plus précise d'abord : les profils de l'agent (`autorisations`,
par service ou par outil), puis la table par défaut de l'instance, réglée sur la
fiche du connecteur. Sans réglage, aucune règle : Claude Code demande.

Les clés d'un profil sont un service (`webtools`) ou un outil qualifié
(`webtools__webtools_search`). Les lignes de la table désignent l'outil par son
nom court ; le nom vide vaut pour tout le service.

Un outil ne s'élargit jamais en silence : « libre » posé d'après sa déclaration
de lecture seule retombe à « demander » si la déclaration change, et un outil
apparu ensuite n'a aucune ligne.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Iterable

from mcp_gateway.atelier.mcp_sync import CONNECTEURS_JAMAIS_AUTORISES_D_AVANCE
from mcp_gateway.tool_cache import migrate_tool_cache_schema

LIBRE = "libre"
DEMANDER = "demander"
VALEURS = (LIBRE, DEMANDER)

PERSONNE = "personne"
DECLARATION = "declaration"

_HORS_NOM = re.compile(r"[^A-Za-z0-9_-]")


def _nom(texte: str) -> str:
    """Le nom tel que Claude Code l'écrit dans `mcp__<connecteur>__<outil>`."""
    return _HORS_NOM.sub("_", texte)


def _migrer(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS outil_autorisations (
            service TEXT NOT NULL,
            outil TEXT NOT NULL DEFAULT '',
            valeur TEXT NOT NULL,
            origine TEXT NOT NULL,
            PRIMARY KEY (service, outil)
        )
        """
    )
    conn.commit()


def _lecture_seule(brut: str | None) -> bool:
    try:
        annotations = json.loads(brut) if brut else {}
    except json.JSONDecodeError:
        return False
    return isinstance(annotations, dict) and annotations.get("readOnlyHint") is True


def outils_declares(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    """Les outils connus par service, avec ce que chacun dit de lui-même."""
    migrate_tool_cache_schema(conn)
    lignes = conn.execute(
        """SELECT source_key, tool_name, qualified_name, annotations_json
           FROM upstream_tool_cache
           ORDER BY source_key, qualified_name COLLATE NOCASE"""
    ).fetchall()
    sortie: dict[str, list[dict[str, Any]]] = {}
    for source, court, qualifie, annotations in lignes:
        service = str(source).partition(":")[2] or str(source)
        sortie.setdefault(service, []).append(
            {"name": qualifie, "short": court, "lecture": _lecture_seule(annotations)}
        )
    return sortie


def table(conn: sqlite3.Connection) -> dict[tuple[str, str], tuple[str, str]]:
    """La table par défaut : (service, outil) -> (valeur, origine)."""
    _migrer(conn)
    lignes = conn.execute("SELECT service, outil, valeur, origine FROM outil_autorisations").fetchall()
    return {(s, o): (v, origine) for s, o, v, origine in lignes}


def regler(conn: sqlite3.Connection, service: str, outil: str, valeur: str) -> None:
    """La personne règle un outil (`outil` vide : tout le service). Valeur vide : on efface."""
    if valeur and valeur not in VALEURS:
        raise ValueError(f"valeur inconnue : {valeur} (attendu : {', '.join(VALEURS)})")
    if not service:
        raise ValueError("service requis")
    _migrer(conn)
    if not valeur:
        conn.execute("DELETE FROM outil_autorisations WHERE service = ? AND outil = ?", (service, outil))
    else:
        conn.execute(
            """INSERT INTO outil_autorisations (service, outil, valeur, origine) VALUES (?, ?, ?, ?)
               ON CONFLICT(service, outil) DO UPDATE SET valeur = excluded.valeur, origine = excluded.origine""",
            (service, outil, valeur, PERSONNE),
        )
    conn.commit()


def rendre_libres_les_lectures(conn: sqlite3.Connection, service: str) -> int:
    """Passe à « libre » les outils que le service déclare en lecture seule.

    Ce que la personne a réglé à la main reste. Rend le nombre d'outils réglés.
    """
    _migrer(conn)
    nombre = 0
    for outil in outils_declares(conn).get(service, []):
        if not outil["lecture"]:
            continue
        curseur = conn.execute(
            """INSERT INTO outil_autorisations (service, outil, valeur, origine) VALUES (?, ?, ?, ?)
               ON CONFLICT(service, outil) DO UPDATE SET valeur = excluded.valeur
               WHERE outil_autorisations.origine = excluded.origine""",
            (service, outil["short"], LIBRE, DECLARATION),
        )
        nombre += curseur.rowcount
    conn.commit()
    return nombre


def _des_profils(profils: list[Any], cle: str) -> str:
    """Ce que les profils disent d'une clé ; en désaccord, « demander » l'emporte."""
    dites = {(getattr(p, "autorisations", None) or {}).get(cle) for p in profils}
    if DEMANDER in dites:
        return DEMANDER
    return LIBRE if LIBRE in dites else ""


def _de_la_table(lignes: dict[tuple[str, str], tuple[str, str]], service: str, outil: dict[str, Any]) -> str:
    valeur, origine = lignes.get((service, outil["short"])) or lignes.get((service, "")) or ("", "")
    if valeur == LIBRE and origine == DECLARATION and not outil["lecture"]:
        return DEMANDER
    return valeur


def regles(
    connecteurs: Iterable[str],
    outils: dict[str, list[dict[str, Any]]],
    profils: list[Any],
    lignes: dict[tuple[str, str], tuple[str, str]],
) -> dict[str, list[str]]:
    """Les règles `allow` et `ask` d'un tour, pour les connecteurs de l'agent.

    Une demande l'emporte sur une autorisation chez Claude Code : un service dont
    on connaît les outils se règle « à demander » outil par outil, pour qu'un
    outil réglé « libre » le reste.
    """
    presents = [p for p in profils if p is not None]
    allow: list[str] = []
    ask: list[str] = []
    for connecteur in connecteurs:
        base = f"mcp__{_nom(connecteur)}"
        accordable = connecteur not in CONNECTEURS_JAMAIS_AUTORISES_D_AVANCE
        connus = outils.get(connecteur) or []
        service_profil = _des_profils(presents, connecteur)
        service = service_profil or (lignes.get((connecteur, "")) or ("", ""))[0]
        entier = service == LIBRE and accordable
        if entier:
            allow.append(base)
        elif service == DEMANDER and not connus:
            ask.append(base)
        for outil in connus:
            valeur = (
                _des_profils(presents, outil["name"])
                or service_profil
                or _de_la_table(lignes, connecteur, outil)
            )
            regle = f"{base}__{_nom(outil['short'])}"
            if valeur == DEMANDER:
                ask.append(regle)
            elif valeur == LIBRE and accordable and not entier:
                allow.append(regle)
    return {"allow": allow, "ask": ask}
