"""`gateway_find_tools` : une énumération n'est pas tronquée sans le dire.

Essai réel du 19/12 : `kind=meta` sans requête rendait 10 outils sur 11, alors
que la description de l'outil annonce « Omis : inventaire complet, sans
troncature ». La limite par défaut ne vaut que pour une recherche (une requête) ;
une énumération par nature ou par service rend tout ce qui correspond, et quand
une limite coupe, la réponse dit combien il en reste.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from mcp_gateway.mcp.gateway import McpGateway


def _outils() -> list[dict[str, Any]]:
    meta = [
        {"name": f"gateway_meta_{i:02d}", "description": f"Pilotage numéro {i}.", "kind": "meta"}
        for i in range(11)
    ]
    amont = [
        {"name": f"unreal__outil_{i:02d}", "description": f"Outil Unreal {i}.", "kind": "upstream", "server": "unreal"}
        for i in range(60)
    ]
    return meta + amont


class _Passerelle(McpGateway):
    def _resolve_exposed(self, session_id: str | None) -> dict[str, Any]:
        return {"tools": [dict(t) for t in _outils()]}

    def _unavailable_servers(self, session_id: str | None) -> list[str]:
        return []


def _chercher(**arguments: Any) -> dict[str, Any]:
    passerelle = _Passerelle(None, None, SimpleNamespace(db=None))  # type: ignore[arg-type]
    reponse = passerelle._find_tools(arguments, None)
    return json.loads(reponse["content"][0]["text"])


def test_une_enumeration_par_nature_rend_tout_ce_qui_correspond() -> None:
    charge = _chercher(kind="meta")
    assert charge["matched"] == 11
    assert len(charge["tools"]) == 11
    assert "restants" not in charge


def test_une_enumeration_par_nature_garde_les_schemas_quand_elle_est_courte() -> None:
    charge = _chercher(kind="meta")
    assert all("inputSchema" in t for t in charge["tools"])


def test_une_longue_enumeration_rend_un_inventaire_sans_schemas_et_le_dit() -> None:
    charge = _chercher(server="unreal")
    assert charge["matched"] == 60
    assert all("inputSchema" not in t for t in charge["tools"])
    assert "query" in charge["hint"] or "limit" in charge["hint"]


def test_une_recherche_garde_sa_limite_par_defaut_et_dit_combien_il_en_reste() -> None:
    charge = _chercher(query="outil")
    assert charge["matched"] == 10
    assert charge["restants"] == 50


def test_une_limite_explicite_dit_aussi_combien_il_en_reste() -> None:
    charge = _chercher(kind="meta", limit=4)
    assert charge["matched"] == 4
    assert charge["restants"] == 7


def test_sans_aucun_critere_c_est_toujours_l_inventaire_complet_sans_schemas() -> None:
    charge = _chercher()
    assert charge["matched"] == 71
    assert all("inputSchema" not in t for t in charge["tools"])
