"""L'empreinte de l'interface : stable tant que rien ne change, différente dès qu'un fichier change."""

from __future__ import annotations

import os
from pathlib import Path

from mcp_gateway.atelier.version_interface import empreinte


def _web(racine: Path) -> Path:
    (racine / "js").mkdir(parents=True)
    (racine / "css").mkdir()
    (racine / "index.html").write_text("<html></html>", encoding="utf-8")
    (racine / "js" / "app.js").write_text("a", encoding="utf-8")
    (racine / "css" / "app.css").write_text("b", encoding="utf-8")
    return racine


def test_stable_puis_change_avec_un_fichier(tmp_path: Path) -> None:
    web = _web(tmp_path / "web")
    avant = empreinte(web)
    assert len(avant) == 12
    assert empreinte(web) == avant
    cible = web / "js" / "app.js"
    cible.write_text("aa", encoding="utf-8")
    os.utime(cible, ns=(1, 1))
    assert empreinte(web) != avant


def test_un_fichier_ajoute_change_l_empreinte(tmp_path: Path) -> None:
    web = _web(tmp_path / "web")
    avant = empreinte(web)
    (web / "js" / "nouveau.js").write_text("x", encoding="utf-8")
    assert empreinte(web) != avant


def test_dossier_absent_rend_vide(tmp_path: Path) -> None:
    assert empreinte(tmp_path / "rien") == ""


def test_la_route_exige_la_cle_et_rend_l_empreinte(atelier, cle_du_proprietaire) -> None:  # noqa: ANN001
    assert atelier.get("/v1/ui/version").status_code in (401, 403)
    r = atelier.get("/v1/ui/version", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 200
    assert len(r.json()["empreinte"]) == 12
