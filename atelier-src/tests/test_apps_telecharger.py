"""Télécharger une création : `GET /v1/apps/{slug}/{nom}/telecharger`.

Ce qui compte : les octets d'origine, rien de caché ni d'extérieur au dossier,
et jamais un HTML d'agent que le navigateur ouvrirait dans l'origine de
l'Atelier.
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_apps_api import INTERFACE, atelier_apps, connecter  # noqa: F401 — fixture

from mcp_gateway.atelier.apps.telechargement import fichiers_a_donner


def dossier(client: TestClient, nom: str) -> Path:
    chemin = client.app.state.settings.projects_dir / "demo" / "artifacts" / nom
    chemin.mkdir(exist_ok=True)
    return chemin


def telecharger(client: TestClient, nom: str, slug: str = "demo"):
    return client.get(f"/v1/apps/{slug}/{nom}/telecharger", headers=INTERFACE)


def test_un_seul_fichier_est_donne_tel_quel_au_nom_de_la_creation(atelier_apps: TestClient) -> None:  # noqa: F811
    connecter(atelier_apps)
    (dossier(atelier_apps, "site") / ".auteur").write_text("conv", encoding="utf-8")
    r = telecharger(atelier_apps, "site")
    assert r.status_code == 200
    assert r.content == b"<h1>site</h1>"
    assert r.headers["content-disposition"] == 'attachment; filename="site.html"'
    # Jamais une page : enregistrée, pas ouverte dans l'origine de l'Atelier.
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_plusieurs_fichiers_font_une_archive_sous_un_dossier(atelier_apps: TestClient) -> None:  # noqa: F811
    connecter(atelier_apps)
    site = dossier(atelier_apps, "site")
    (site / "img").mkdir()
    (site / "img" / "façade 1.png").write_bytes(b"\x89PNG")
    (site / "notes.md").write_bytes(b"# brut\r\n")
    r = telecharger(atelier_apps, "site")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="site.zip"'
    assert r.headers["content-type"] == "application/zip"
    assert int(r.headers["content-length"]) == len(r.content)
    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == ["site/img/façade 1.png", "site/index.html", "site/notes.md"]
        assert archive.read("site/notes.md") == b"# brut\r\n"


def test_ce_qui_est_cache_ou_recalculable_est_ecarte(tmp_path: Path) -> None:
    for rel in (
        "index.html", "server.js", ".auteur", ".git/config", "node_modules/x/i.js",
        "sous/__pycache__/a.pyc", "sous/ok.css", "artefact.json", "page.html.en-cours",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x", encoding="utf-8")
    assert [p.as_posix() for p in fichiers_a_donner(tmp_path)] == ["index.html", "server.js", "sous/ok.css"]


def test_un_lien_symbolique_ne_fait_rien_sortir(tmp_path: Path) -> None:
    secret = tmp_path / "secret"
    secret.mkdir()
    (secret / "cle").write_text("cle", encoding="utf-8")
    creation = tmp_path / "creation"
    creation.mkdir()
    (creation / "index.html").write_text("x", encoding="utf-8")
    try:
        os.symlink(secret / "cle", creation / "cle.txt")
        os.symlink(secret, creation / "dossier", target_is_directory=True)
    except OSError:
        pytest.skip("liens symboliques indisponibles sur ce poste")
    assert [p.as_posix() for p in fichiers_a_donner(creation)] == ["index.html"]


def test_une_date_d_avant_1980_ne_fait_pas_echouer_l_archive(atelier_apps: TestClient) -> None:  # noqa: F811
    connecter(atelier_apps)
    site = dossier(atelier_apps, "site")
    (site / "a.css").write_text("a", encoding="utf-8")
    os.utime(site / "a.css", (86400, 86400))
    assert telecharger(atelier_apps, "site").status_code == 200


def test_un_refus_dit_pourquoi(atelier_apps: TestClient) -> None:  # noqa: F811
    connecter(atelier_apps)
    dossier(atelier_apps, "vide")
    r = telecharger(atelier_apps, "vide")
    assert r.status_code == 409 and "aucun fichier" in r.json()["detail"]
    r = telecharger(atelier_apps, "serveur")
    assert r.status_code == 409 and "serveur" in r.json()["detail"]
    assert telecharger(atelier_apps, "casse").status_code == 422
    assert telecharger(atelier_apps, "absent").status_code == 404
    assert telecharger(atelier_apps, "site", slug="inconnu").status_code == 404


def test_sans_session_rien_ne_sort(atelier_apps: TestClient) -> None:  # noqa: F811
    assert telecharger(atelier_apps, "site").status_code in (401, 403)
