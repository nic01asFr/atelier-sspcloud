"""Migrations numérotées du schéma de la base de la passerelle.

`db.SCHEMA` crée les tables qui manquent (`CREATE TABLE IF NOT EXISTS`) mais ne
sait pas en faire évoluer une qui existe déjà : une colonne ajoutée ne parvenait
jamais à un pod en service. Chaque évolution est donc une migration numérotée,
appliquée une fois, dans l'ordre, et chacune est rejouable sans effet.

Une migration s'exécute dans une transaction avec l'inscription de son numéro :
si elle échoue, rien n'est gardé, ni la moitié de ses changements ni son numéro,
et l'erreur remonte au lieu d'être avalée.
"""

from __future__ import annotations

import sqlite3
from typing import Callable


def _colonnes(conn: sqlite3.Connection, table: str) -> set[str]:
    return {ligne[1] for ligne in conn.execute(f"PRAGMA table_info({table})")}


def _m1_instantane_de_la_definition(conn: sqlite3.Connection) -> None:
    """Un run garde la définition qu'il a reçue au lancement.

    Sans cette colonne, une reprise relisait la composition telle qu'elle est
    devenue : la modifier pendant qu'un run attendait changeait ses étapes
    restantes.
    """
    if "definition_json" not in _colonnes(conn, "composition_runs"):
        conn.execute("ALTER TABLE composition_runs ADD COLUMN definition_json TEXT")


def _m2_chronologie_des_runs(conn: sqlite3.Connection) -> None:
    """La chronologie d'un run, et de quoi suivre qui l'a lancé et quand il a fini."""
    colonnes = _colonnes(conn, "composition_runs")
    for nom in ("parent_run_id", "launched_by", "finished_at"):
        if nom not in colonnes:
            conn.execute(f"ALTER TABLE composition_runs ADD COLUMN {nom} TEXT")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS composition_run_events (
               run_id TEXT NOT NULL,
               seq INTEGER NOT NULL,
               step_id TEXT,
               kind TEXT NOT NULL,
               at TEXT NOT NULL DEFAULT (datetime('now')),
               duration_ms INTEGER,
               detail_json TEXT,
               PRIMARY KEY (run_id, seq)
           )"""
    )


def _m3_ressources_des_runs(conn: sqlite3.Connection) -> None:
    """Ce qu'un run a pris, ou attend, d'un pod : le slot GPU et les services réveillés.

    Cette table est à la fois la file d'attente du GPU et le registre de ce qu'il
    faut rendre : sa lecture dit qui attend, qui tient, et depuis quand.
    """
    conn.execute(
        """CREATE TABLE IF NOT EXISTS composition_run_resources (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               run_id TEXT NOT NULL,
               step_id TEXT NOT NULL,
               genre TEXT NOT NULL,
               reference TEXT NOT NULL,
               etat TEXT NOT NULL,
               prise_par_le_run INTEGER NOT NULL DEFAULT 0,
               liberer TEXT NOT NULL DEFAULT 'fin_du_run',
               apres TEXT,
               en_file_depuis TEXT,
               prise_le TEXT,
               rendue_le TEXT,
               vue_vivante_le TEXT,
               essais_de_rendu INTEGER NOT NULL DEFAULT 0,
               UNIQUE (run_id, genre, reference)
           )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_run_resources_etat ON composition_run_resources (genre, etat)"
    )


def _m4_engagements_approuves(conn: sqlite3.Connection) -> None:
    """Ce qu'une composition promue engage, approuvé une fois à la promotion."""
    if "engagements_approuves" not in _colonnes(conn, "compositions"):
        conn.execute("ALTER TABLE compositions ADD COLUMN engagements_approuves TEXT")


MIGRATIONS: list[tuple[int, Callable[[sqlite3.Connection], None]]] = [
    (1, _m1_instantane_de_la_definition),
    (2, _m2_chronologie_des_runs),
    (3, _m3_ressources_des_runs),
    (4, _m4_engagements_approuves),
]


def version_courante(conn: sqlite3.Connection) -> int:
    existe = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"
    ).fetchone()
    if not existe:
        return 0
    ligne = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    return int(ligne[0] or 0)


def migrer(conn: sqlite3.Connection) -> None:
    """Applique, dans l'ordre, les migrations que la base n'a pas encore reçues."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    conn.commit()
    deja = version_courante(conn)
    for numero, appliquer in sorted(MIGRATIONS, key=lambda m: m[0]):
        if numero <= deja:
            continue
        conn.execute("BEGIN")
        try:
            appliquer(conn)
            conn.execute("INSERT INTO schema_version (version) VALUES (?)", (numero,))
        except BaseException:
            conn.rollback()
            raise
        conn.commit()
