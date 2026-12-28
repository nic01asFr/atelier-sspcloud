"""La porte de l'Assistant d'un projet : `GET` et `POST /v1/projects/<projet>/assistant`."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.config import AtelierSettings


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    maison = tmp_path / "maison"
    maison.mkdir()
    monkeypatch.setattr(Path, "home", lambda: maison)
    settings = AtelierSettings(work_dir=tmp_path / "work")
    with TestClient(build_app(settings=settings, use_fake=True)) as c:
        cle = settings.owner_key_path.read_text(encoding="utf-8").strip()
        c.headers["Authorization"] = f"Bearer {cle}"
        c.app.state.projects.create("demo", kind="code", title="Reconstitution")
        yield c


def test_la_porte_ouvre_et_reprend(client: TestClient) -> None:
    assert client.get("/v1/projects/demo/assistant").status_code == 404
    r = client.post("/v1/projects/demo/assistant")
    assert r.status_code == 200, r.text
    fiche = r.json()
    assert (fiche["kind"], fiche["slug"], fiche["title"]) == ("assistant_projet", "demo", "Assistant Reconstitution")
    assert client.post("/v1/projects/demo/assistant", json={"neuve": False}).json()["session_id"] == fiche["session_id"]
    assert client.get("/v1/projects/demo/assistant").json()["session_id"] == fiche["session_id"]
    neuve = client.post("/v1/projects/demo/assistant", json={"neuve": True}).json()
    assert neuve["session_id"] != fiche["session_id"]


@pytest.mark.parametrize("slug", ["inconnu", "wikichat-memory", "..%2Fsessions"])
def test_la_porte_refuse_un_projet_inconnu(client: TestClient, slug: str) -> None:
    assert client.post(f"/v1/projects/{slug}/assistant").status_code == 404
    assert client.get(f"/v1/projects/{slug}/assistant").status_code == 404
    assert not (client.app.state.settings.assistants_dir / slug).exists()


def test_la_porte_refuse_un_projet_range(client: TestClient) -> None:
    client.app.state.projects.patch("demo", archived=True)
    r = client.post("/v1/projects/demo/assistant")
    assert r.status_code == 409 and "rangé" in r.text


def test_une_neuve_pendant_un_tour_donne_409(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fiche = client.post("/v1/projects/demo/assistant").json()
    monkeypatch.setattr(client.app.state.store, "occupee", lambda ident: ident == fiche["session_id"])
    r = client.post("/v1/projects/demo/assistant", json={"neuve": True})
    assert r.status_code == 409 and "répond encore" in r.text
    assert client.post("/v1/projects/demo/assistant").json()["session_id"] == fiche["session_id"]


def test_sans_cle_401(client: TestClient) -> None:
    del client.headers["Authorization"]
    assert client.post("/v1/projects/demo/assistant").status_code == 401
    assert client.get("/v1/projects/demo/assistant").status_code == 401


def test_la_porte_des_conversations_ne_l_ouvre_pas(client: TestClient) -> None:
    fiche: dict[str, Any] = client.post("/v1/sessions", json={"slug": "demo", "kind": "assistant_projet"}).json()
    assert fiche["kind"] == "code"
