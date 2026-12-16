"""Jetons de portée `agent:<id>` (docs/vision/agents-parametres.md, §4.5).

La personne émet, depuis l'Atelier, un jeton qui n'ouvre qu'un agent exposé :
lister son outil, l'appeler, lire le statut des exécutions qu'il a lui-même
lancées. Rien d'autre.

Les jetons vivent dans `oauth_tokens`, avec la portée `agent:<id>`.
`auth.validate_credential` ne les admet pas : aucune porte existante ne s'ouvre
à eux. Seule `/mcp` les reconnaît (`porteur`), et pose alors `JETON_D_AGENT`,
que la passerelle lit pour ne répondre que par ces trois gestes.

La valeur d'un jeton n'est rendue qu'une fois, à l'émission. Partout ailleurs
il se désigne par son identifiant, un condensé de sa valeur.
"""

from __future__ import annotations

import sqlite3
import time
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from mcp_gateway.auth import _ajouter_colonne_portee, client_key, issue_token, migrate_auth_schema

PREFIXE_PORTEE = "agent:"
DUREE_PAR_DEFAUT_J = 30
DUREE_MAX_J = 90
LIBELLE_MAX = 60
# Au-delà, un jeton de plus ne sert plus qu'à oublier lesquels sont donnés.
PLAFOND_PAR_AGENT = 10
# Un jeton qui fuit ne lance pas plus de trois agents à la fois.
PLAFOND_EN_COURS = 3
# Au-delà, une exécution encore « en cours » a perdu sa reprise : elle ne
# bloque plus le jeton (un agent ne dure pas une journée).
FENETRE_EN_COURS = "-1 day"


@dataclass(frozen=True)
class JetonDAgent:
    agent: str
    ident: str
    libelle: str


# Posée par `/mcp` pour la durée d'une requête portée par un jeton d'agent.
JETON_D_AGENT: ContextVar[JetonDAgent | None] = ContextVar("jeton_d_agent", default=None)


def _preparer(conn: sqlite3.Connection) -> None:
    migrate_auth_schema(conn)
    _ajouter_colonne_portee(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS jetons_agents_executions (
               execution TEXT PRIMARY KEY,
               jeton TEXT NOT NULL,
               cree_le TEXT NOT NULL DEFAULT (datetime('now'))
           )"""
    )
    conn.commit()


def _date(horodatage: float) -> str:
    return datetime.fromtimestamp(horodatage, tz=timezone.utc).isoformat(timespec="seconds")


def _libelle(libelle: Any) -> str:
    texte = str(libelle or "").strip() if isinstance(libelle, str) else ""
    if not texte:
        raise ValueError("un libellé est requis : il dit à qui le jeton est confié")
    if len(texte) > LIBELLE_MAX:
        raise ValueError(f"libellé trop long : {LIBELLE_MAX} caractères au plus")
    if any(not c.isprintable() for c in texte):
        raise ValueError("le libellé tient sur une ligne, sans caractère de contrôle")
    return texte


def _duree(duree_jours: Any) -> int:
    if isinstance(duree_jours, bool) or not isinstance(duree_jours, int):
        raise ValueError("durée en jours entiers")
    if not 1 <= duree_jours <= DUREE_MAX_J:
        raise ValueError(f"durée de 1 à {DUREE_MAX_J} jours")
    return duree_jours


def _vivants(conn: sqlite3.Connection, agent: str) -> list[sqlite3.Row]:
    _preparer(conn)
    maintenant = time.time()
    conn.execute(
        "DELETE FROM oauth_tokens WHERE scope = ? AND expires_at < ?", (PREFIXE_PORTEE + agent, maintenant)
    )
    conn.commit()
    return conn.execute(
        "SELECT token, label, expires_at, created_at FROM oauth_tokens WHERE scope = ? ORDER BY created_at, rowid",
        (PREFIXE_PORTEE + agent,),
    ).fetchall()


def _fiche(ligne: sqlite3.Row) -> dict[str, Any]:
    return {
        "ident": client_key(ligne["token"]),
        "libelle": ligne["label"],
        "expire_le": _date(ligne["expires_at"]),
        "cree_le": ligne["created_at"],
    }


def emettre(
    conn: sqlite3.Connection, agent: str, libelle: Any, duree_jours: Any = DUREE_PAR_DEFAUT_J
) -> tuple[str, dict[str, Any]]:
    """Un jeton neuf pour cet agent : sa valeur, à rendre une fois, et sa fiche sans valeur."""
    if not agent:
        raise ValueError("agent requis")
    texte = _libelle(libelle)
    jours = _duree(duree_jours)
    if len(_vivants(conn, agent)) >= PLAFOND_PAR_AGENT:
        raise ValueError(f"{PLAFOND_PAR_AGENT} jetons vivants pour cet agent : révoquez-en un d'abord")
    valeur = issue_token(conn, label=texte, ttl=jours * 86400, scope=PREFIXE_PORTEE + agent)
    ligne = conn.execute(
        "SELECT token, label, expires_at, created_at FROM oauth_tokens WHERE token = ?", (valeur,)
    ).fetchone()
    return valeur, _fiche(ligne)


def lister(conn: sqlite3.Connection, agent: str) -> list[dict[str, Any]]:
    """Les jetons vivants de cet agent, sans leur valeur."""
    return [_fiche(ligne) for ligne in _vivants(conn, agent)]


def jetons_par_agent(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    """Tous les jetons d'agent vivants, rangés par agent, sans leur valeur (la vue Agents)."""
    _preparer(conn)
    conn.execute(
        "DELETE FROM oauth_tokens WHERE scope LIKE ? AND expires_at < ?", (PREFIXE_PORTEE + "%", time.time())
    )
    conn.commit()
    sortie: dict[str, list[dict[str, Any]]] = {}
    for ligne in conn.execute(
        "SELECT token, label, expires_at, created_at, scope FROM oauth_tokens"
        " WHERE scope LIKE ? ORDER BY created_at, rowid",
        (PREFIXE_PORTEE + "%",),
    ).fetchall():
        agent = str(ligne["scope"])[len(PREFIXE_PORTEE):]
        if agent:
            sortie.setdefault(agent, []).append(_fiche(ligne))
    return sortie


def revoquer(conn: sqlite3.Connection, agent: str, ident: str) -> bool:
    """Retire le jeton de cet agent que désigne `ident`. Faux s'il n'y en a pas."""
    for ligne in _vivants(conn, agent):
        if client_key(ligne["token"]) == ident:
            conn.execute("DELETE FROM oauth_tokens WHERE token = ?", (ligne["token"],))
            conn.commit()
            return True
    return False


def revoquer_tout(conn: sqlite3.Connection, agent: str) -> int:
    """Retire tous les jetons de cet agent (sa suppression). Rend combien sont tombés."""
    _preparer(conn)
    curseur = conn.execute("DELETE FROM oauth_tokens WHERE scope = ?", (PREFIXE_PORTEE + agent,))
    conn.commit()
    return curseur.rowcount


def porteur(conn: sqlite3.Connection, valeur: str) -> JetonDAgent | None:
    """Le jeton d'agent que présente ce porteur, ou None (inconnu, expiré, autre portée)."""
    valeur = (valeur or "").strip()
    if not valeur:
        return None
    _preparer(conn)
    ligne = conn.execute(
        "SELECT label, expires_at, scope FROM oauth_tokens WHERE token = ?", (valeur,)
    ).fetchone()
    if not ligne or not str(ligne["scope"] or "").startswith(PREFIXE_PORTEE):
        return None
    if ligne["expires_at"] < time.time():
        conn.execute("DELETE FROM oauth_tokens WHERE token = ?", (valeur,))
        conn.commit()
        return None
    agent = str(ligne["scope"])[len(PREFIXE_PORTEE):]
    if not agent:
        return None
    return JetonDAgent(agent=agent, ident=client_key(valeur), libelle=str(ligne["label"] or ""))


def noter_l_execution(conn: sqlite3.Connection, execution: str, ident: str) -> None:
    """Cette exécution a été lancée par ce jeton : lui seul en lira le statut."""
    _preparer(conn)
    conn.execute(
        "INSERT OR REPLACE INTO jetons_agents_executions (execution, jeton) VALUES (?, ?)", (execution, ident)
    )
    conn.commit()


def a_lance(conn: sqlite3.Connection, ident: str, execution: str) -> bool:
    _preparer(conn)
    ligne = conn.execute(
        "SELECT 1 FROM jetons_agents_executions WHERE execution = ? AND jeton = ?", (execution, ident)
    ).fetchone()
    return bool(ligne)


def en_cours(conn: sqlite3.Connection, ident: str) -> int:
    """Combien d'exécutions lancées par ce jeton ne sont pas finies."""
    _preparer(conn)
    ligne = conn.execute(
        """SELECT COUNT(*) AS n FROM jetons_agents_executions j
             JOIN composition_runs r ON r.id = j.execution
            WHERE j.jeton = ? AND r.status IN ('running', 'suspended')
              AND r.created_at > datetime('now', ?)""",
        (ident, FENETRE_EN_COURS),
    ).fetchone()
    return int(ligne["n"] if ligne else 0)


__all__ = [
    "DUREE_MAX_J",
    "DUREE_PAR_DEFAUT_J",
    "JETON_D_AGENT",
    "JetonDAgent",
    "LIBELLE_MAX",
    "PLAFOND_EN_COURS",
    "PLAFOND_PAR_AGENT",
    "PREFIXE_PORTEE",
    "a_lance",
    "emettre",
    "en_cours",
    "jetons_par_agent",
    "lister",
    "noter_l_execution",
    "porteur",
    "revoquer",
    "revoquer_tout",
]
