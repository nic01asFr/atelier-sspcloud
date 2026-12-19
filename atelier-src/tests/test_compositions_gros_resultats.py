"""Une image ou un gros texte ne vit pas dans l'état d'un run.

L'état est réécrit en entier après chaque étape : une carte de 200 Ko portée par
l'état était recopiée à chaque étape, et chaque lecture du run la renvoyait.
Le contenu va dans un fichier du dossier de données ; l'état garde une
référence (taille, chemin) que la reprise relit quand une étape en a besoin.
"""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from pathlib import Path
from typing import Any

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import SCHEMA, connect
from mcp_gateway.schema_migrations import migrer

IMAGE = base64.b64encode(b"\x89PNG" + bytes(range(256)) * 400).decode()  # ~137 Ko


class Outils:
    def __init__(self) -> None:
        self.arguments: dict[str, dict[str, Any]] = {}

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.arguments[nom] = arguments
        if nom == "x__carte":
            return {"content": [{"type": "image", "data": IMAGE, "mimeType": "image/png"}]}
        if nom == "x__petit":
            return {"content": [{"type": "text", "text": json.dumps({"ok": True})}]}
        return {"content": [{"type": "text", "text": "{}"}]}


def avec_carte(pause: bool = False) -> dict[str, Any]:
    etapes: list[dict[str, Any]] = [
        {"step_id": "carte", "type": "tool", "tool": "x__carte", "parameters": {}},
    ]
    if pause:
        etapes.append(
            {
                "step_id": "q",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
            }
        )
    etapes.append(
        {
            "step_id": "envoi",
            "type": "tool",
            "tool": "x__envoi",
            "parameters": {"image": "${carte.image}", "type": "${carte.image_type}"},
        }
    )
    return {"name": "carte", "input_schema": {"type": "object", "properties": {}}, "steps": etapes}


def fabrique(tmp_path: Path) -> tuple[CompositionService, Outils]:
    outils = Outils()
    return CompositionService(connect(tmp_path / "g.db"), outils), outils


def etat_brut(svc: CompositionService, run_id: str) -> str:
    return svc.db.execute("SELECT state_json FROM composition_runs WHERE id = ?", (run_id,)).fetchone()[
        "state_json"
    ]


def test_une_image_n_est_pas_dans_l_etat_ecrit(tmp_path) -> None:
    svc, _ = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte())
    run = asyncio.run(svc.execute(cree["id"], {}))

    brut = etat_brut(svc, run["run_id"])
    assert IMAGE not in brut
    assert len(brut) < 5_000


def test_l_image_est_dans_un_fichier_du_dossier_du_run(tmp_path) -> None:
    svc, _ = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte())
    run = asyncio.run(svc.execute(cree["id"], {}))

    fichiers = list((tmp_path / "runs" / run["run_id"]).iterdir())
    assert len(fichiers) == 1
    assert fichiers[0].read_text(encoding="utf-8") == IMAGE


def test_l_image_en_double_dans_le_resultat_ne_fait_qu_un_fichier(tmp_path) -> None:
    """Le résultat porte l'image deux fois (`image` et le bloc de contenu) : un seul fichier."""
    svc, _ = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte())
    run = asyncio.run(svc.execute(cree["id"], {}))
    assert len(list((tmp_path / "runs" / run["run_id"]).iterdir())) == 1


def test_la_lecture_du_run_rend_la_reference_pas_l_image(tmp_path) -> None:
    svc, _ = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte())
    run = asyncio.run(svc.execute(cree["id"], {}))

    lu = svc.get_run(run["run_id"])
    reference = lu["state"]["step_results"]["carte"]["image"]
    assert reference["taille"] == len(IMAGE)
    assert reference["$fichier"].startswith("runs/")
    assert IMAGE not in json.dumps(lu)


def test_l_etape_suivante_recoit_l_image_entiere(tmp_path) -> None:
    svc, outils = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte())
    asyncio.run(svc.execute(cree["id"], {}))

    assert outils.arguments["x__envoi"] == {"image": IMAGE, "type": "image/png"}


def test_apres_une_pause_la_reprise_relit_l_image_dans_son_fichier(tmp_path) -> None:
    svc, outils = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte(pause=True))
    run = asyncio.run(svc.execute(cree["id"], {}))
    assert "x__envoi" not in outils.arguments

    asyncio.run(svc.resume(run["run_id"], {}))

    assert outils.arguments["x__envoi"] == {"image": IMAGE, "type": "image/png"}


def test_apres_un_redemarrage_la_relance_relit_l_image(tmp_path) -> None:
    svc, outils = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte(pause=True))
    run = asyncio.run(svc.execute(cree["id"], {}))
    svc2 = CompositionService(connect(tmp_path / "g.db"), outils)

    asyncio.run(svc2.resume(run["run_id"], {}))

    assert outils.arguments["x__envoi"]["image"] == IMAGE


def test_un_petit_resultat_reste_dans_l_etat(tmp_path) -> None:
    svc, _ = fabrique(tmp_path)
    definition = {
        "name": "petit",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [{"step_id": "a", "type": "tool", "tool": "x__petit", "parameters": {}}],
    }
    cree = svc.create_composition(definition)
    run = asyncio.run(svc.execute(cree["id"], {}))

    assert '"ok": true' in etat_brut(svc, run["run_id"])
    assert not (tmp_path / "runs").exists()


def test_une_base_en_memoire_garde_tout_dans_l_etat() -> None:
    outils = Outils()
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    migrer(conn)
    svc = CompositionService(conn, outils)
    cree = svc.create_composition(avec_carte())

    run = asyncio.run(svc.execute(cree["id"], {}))

    assert run["status"] == "completed"
    assert IMAGE in etat_brut(svc, run["run_id"])


def test_annuler_un_run_garde_les_references(tmp_path) -> None:
    svc, _ = fabrique(tmp_path)
    cree = svc.create_composition(avec_carte(pause=True))
    run = asyncio.run(svc.execute(cree["id"], {}))

    svc.cancel_run(run["run_id"], "stop")

    assert IMAGE not in etat_brut(svc, run["run_id"])
    assert len(list((tmp_path / "runs" / run["run_id"]).iterdir())) == 1
