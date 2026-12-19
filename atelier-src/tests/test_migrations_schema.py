"""Le schéma de la base évolue par migrations numérotées, rejouables sans perte.

Jusqu'ici `db.SCHEMA` ne faisait que `CREATE TABLE IF NOT EXISTS` : une colonne
ajoutée à une table déjà là n'arrivait jamais sur un pod existant. Ces épreuves
fixent le contrat : une base neuve et une base ancienne aboutissent au même
schéma, aucune ligne n'est perdue, et rejouer la migration ne change rien.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from mcp_gateway import db as passerelle_db
from mcp_gateway.schema_migrations import MIGRATIONS, version_courante


def _colonnes(conn: sqlite3.Connection, table: str) -> set[str]:
    return {ligne["name"] for ligne in conn.execute(f"PRAGMA table_info({table})")}


def _base_ancienne(chemin: Path) -> None:
    """Une base telle qu'un pod déjà en service la porte : schéma d'avant les migrations."""
    conn = sqlite3.connect(chemin)
    conn.executescript(passerelle_db.SCHEMA)
    conn.execute(
        "INSERT INTO compositions (id, name, status, definition_json) VALUES (?, ?, ?, ?)",
        ("c1", "ancienne", "production", '{"name": "ancienne", "steps": []}'),
    )
    conn.execute(
        "INSERT INTO composition_runs (id, composition_id, status, state_json) VALUES (?, ?, ?, ?)",
        ("r1", "c1", "suspended", '{"inputs": {"x": 1}}'),
    )
    conn.commit()
    conn.close()


def test_une_base_neuve_est_a_la_derniere_version(tmp_path: Path) -> None:
    conn = passerelle_db.connect(tmp_path / "neuve.db")
    assert version_courante(conn) == max(numero for numero, _ in MIGRATIONS)


def test_une_base_neuve_a_la_colonne_de_l_instantane(tmp_path: Path) -> None:
    conn = passerelle_db.connect(tmp_path / "neuve.db")
    assert "definition_json" in _colonnes(conn, "composition_runs")


def test_une_base_ancienne_gagne_la_colonne_sans_perdre_ses_lignes(tmp_path: Path) -> None:
    chemin = tmp_path / "ancienne.db"
    _base_ancienne(chemin)

    conn = passerelle_db.connect(chemin)

    assert "definition_json" in _colonnes(conn, "composition_runs")
    ligne = conn.execute("SELECT * FROM composition_runs WHERE id = 'r1'").fetchone()
    assert ligne["status"] == "suspended"
    assert ligne["state_json"] == '{"inputs": {"x": 1}}'
    assert ligne["definition_json"] is None  # rien d'inventé : l'instantané se fige plus tard


def test_rejouer_la_migration_ne_change_rien(tmp_path: Path) -> None:
    chemin = tmp_path / "deux_fois.db"
    _base_ancienne(chemin)

    premiere = passerelle_db.connect(chemin)
    version = version_courante(premiere)
    premiere.close()
    seconde = passerelle_db.connect(chemin)

    assert version_courante(seconde) == version
    assert seconde.execute("SELECT COUNT(*) FROM composition_runs").fetchone()[0] == 1


def test_une_migration_qui_echoue_laisse_la_version_inchangee(tmp_path: Path, monkeypatch) -> None:
    from mcp_gateway import schema_migrations

    chemin = tmp_path / "echec.db"
    _base_ancienne(chemin)

    def casse(conn: sqlite3.Connection) -> None:
        conn.execute("ALTER TABLE composition_runs ADD COLUMN a_demi INTEGER")
        raise RuntimeError("panne en cours de migration")

    suivante = max(numero for numero, _ in schema_migrations.MIGRATIONS) + 1
    monkeypatch.setattr(
        schema_migrations, "MIGRATIONS", [*schema_migrations.MIGRATIONS, (suivante, casse)]
    )

    try:
        passerelle_db.connect(chemin)
    except RuntimeError:
        pass
    else:  # pragma: no cover - le test doit voir l'échec remonter
        raise AssertionError("l'échec de migration a été avalé")

    conn = sqlite3.connect(chemin)
    conn.row_factory = sqlite3.Row
    assert schema_migrations.version_courante(conn) < suivante
    assert "a_demi" not in _colonnes(conn, "composition_runs")
