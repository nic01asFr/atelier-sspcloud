"""Les fichiers d'une application de bureau reviennent dans le projet pendant le tour.

Le 23/12, un agent a jugé bons des rendus Blender périmés : la copie du projet
n'était mise à jour qu'en fin de tour. Un hook `PostToolUse` la met à jour
après chaque outil de l'application, et dit à l'agent ce qu'il peut regarder.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mcp_gateway.atelier.apps import apres_outil
from mcp_gateway.atelier.apps.apres_outil import (
    SCRIPT,
    connecteur_de_l_outil,
    poser_le_crochet,
    routeur_apres_outil,
    texte_pour_l_agent,
)
from mcp_gateway.atelier.apps.echange import LEGER_OCTETS, ClientEchange, rapatrier
from mcp_gateway.atelier.apps.services_par_projet import ServiceParProjet
from mcp_gateway.atelier.apps.synchro_fin_de_tour import SynchroFinDeTour
from test_echange_des_apps import JETON, SERVICE, FauxService

CONVERSATION = "7b4a0602-390d-433b-b22d-d2538d8fd7d2"


@pytest.fixture
def projet(tmp_path: Path) -> Path:
    dossier = tmp_path / "projets" / "bati-3d"
    dossier.mkdir(parents=True)
    return dossier


class _Monte:
    def __init__(self) -> None:
        self.service = FauxService()
        self.requetes: list[httpx.Request] = []

        def noter(requete: httpx.Request) -> httpx.Response:
            self.requetes.append(requete)
            return self.service(requete)

        self.synchro = SynchroFinDeTour(
            lambda _c: ClientEchange(SERVICE, JETON, transport=httpx.MockTransport(noter)),
            lambda: {"blender"},
            lancer=lambda travail: travail(),
        )


# ── La recopie pendant le tour ──────────────────────────────────────────────


def test_un_rendu_est_recopie_et_annonce_une_fois(projet: Path) -> None:
    monte = _Monte()
    monte.service.fichiers["rendus/face.png"] = b"vieux"
    assert monte.synchro.pendant_le_tour("bati-3d", projet, "blender").copies == ["rendus/face.png"]
    assert monte.synchro.pendant_le_tour("bati-3d", projet, "blender").copies == []
    monte.service.fichiers["rendus/face.png"] = b"neuf"
    assert monte.synchro.pendant_le_tour("bati-3d", projet, "blender").copies == ["rendus/face.png"]
    assert (projet / "apps" / "blender" / "rendus" / "face.png").read_bytes() == b"neuf"


def test_pendant_le_tour_le_service_n_enregistre_pas_sa_scene(projet: Path) -> None:
    monte = _Monte()
    monte.synchro.pendant_le_tour("bati-3d", projet, "blender")
    assert dict(monte.requetes[0].url.params) == {"enregistrer": "non"}
    monte.requetes.clear()
    monte.synchro.apres_le_tour("bati-3d", projet, None)
    assert dict(monte.requetes[0].url.params) == {}


def test_un_connecteur_sans_declaration_ne_fait_rien(projet: Path) -> None:
    monte = _Monte()
    assert monte.synchro.pendant_le_tour("bati-3d", projet, "github") is None
    assert monte.requetes == []


def test_un_fichier_lourd_attend_la_fin_du_tour_sauf_une_image(projet: Path) -> None:
    service = FauxService()
    lourd = b"x" * (LEGER_OCTETS + 1)
    service.fichiers = {"scene.blend": lourd, "rendus/grand.png": lourd, "notes.txt": b"court"}
    client = ClientEchange(
        ServiceParProjet(**{**SERVICE.__dict__, "lourds_au_dela_octets": 10 * LEGER_OCTETS}),
        JETON, transport=httpx.MockTransport(service),
    )
    bilan = rapatrier(client, "bati-3d", projet, "blender", pendant_le_tour=True)
    assert bilan.copies == ["notes.txt", "rendus/grand.png"]
    assert [x["chemin"] for x in bilan.laisses] == ["scene.blend"]
    assert rapatrier(client, "bati-3d", projet, "blender").copies == ["scene.blend"]


def test_deux_recopies_du_meme_projet_ne_se_croisent_pas(projet: Path) -> None:
    monte = _Monte()
    monte.service.fichiers["a.png"] = b"image"
    actifs, maximum = [0], [0]
    lister = ClientEchange.lister

    def lent(self: ClientEchange, slug: str, **k: Any) -> Any:
        actifs[0] += 1
        maximum[0] = max(maximum[0], actifs[0])
        time.sleep(0.05)
        try:
            return lister(self, slug, **k)
        finally:
            actifs[0] -= 1

    with pytest.MonkeyPatch.context() as m:
        m.setattr(ClientEchange, "lister", lent)
        fils = [
            threading.Thread(target=monte.synchro.pendant_le_tour, args=("bati-3d", projet, "blender"))
            for _ in range(4)
        ]
        [f.start() for f in fils]
        [f.join() for f in fils]
    assert maximum[0] == 1


# ── Ce que l'agent lit ──────────────────────────────────────────────────────


def test_le_texte_donne_le_chemin_et_demande_de_regarder(projet: Path) -> None:
    texte = texte_pour_l_agent("blender", projet, ["rendus/face.png", "scene.blend1"], [])
    assert (projet / "apps" / "blender" / "rendus" / "face.png").as_posix() in texte
    assert "Read" in texte and "scene.blend1" not in texte
    # Qui parle, de quel outil, quand : un agent l'a pris pour une note du début de session.
    assert re.match(r"\[Atelier\] L'outil blender que tu viens d'appeler .*\(\d\d:\d\d:\d\d UTC\) :", texte)


def test_le_texte_dit_quand_une_image_est_trop_lourde(projet: Path) -> None:
    texte = texte_pour_l_agent("blender", projet, [], [{"chemin": "rendus/8k.exr", "taille": 90_000_000}])
    assert "rendus/8k.exr" in texte and "périmée" in texte


def test_rien_de_neuf_rien_a_lire(projet: Path) -> None:
    assert texte_pour_l_agent("blender", projet, [], []) == ""
    assert texte_pour_l_agent("blender", projet, ["scene.blend1"], [{"chemin": "a.blend", "taille": 9}]) == ""


@pytest.mark.parametrize("outil,attendu", [
    ("mcp__blender__execute_python", "blender"),
    ("mcp__mon_app__x__y", "mon.app"),
    ("mcp__github__x", ""), ("Bash", ""), ("", ""),
])
def test_le_connecteur_vient_du_nom_de_l_outil(outil: str, attendu: str) -> None:
    assert connecteur_de_l_outil(outil, {"blender", "mon.app"}) == attendu


# ── La route ────────────────────────────────────────────────────────────────


@pytest.fixture
def route(projet: Path) -> Iterator[Any]:
    monte = _Monte()
    fiche = SimpleNamespace(slug="bati-3d", claude_session_id="cli-1")
    app = FastAPI()
    app.state.settings = SimpleNamespace(
        projects_dir=projet.parent, masque_par_l_assistant=lambda s: s == "assistant"
    )
    app.state.store = SimpleNamespace(
        get=lambda c: fiche if c == CONVERSATION else None,
        list_sessions=lambda include_archived=True: [fiche],
        synchro_des_apps=monte.synchro,
    )
    app.state.auth = SimpleNamespace(check_api=lambda cle, *_: _exiger(cle))
    app.include_router(routeur_apres_outil(app))
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, service=monte.service, monte=monte)


def _exiger(cle: str | None) -> str:
    from fastapi import HTTPException

    if cle != "cle":
        raise HTTPException(401, "clé")
    return "cle"


def _appel(route: Any, **corps: Any) -> httpx.Response:
    charge = {"outil": "mcp__blender__execute_python", "conversation": CONVERSATION, "dossier": "", **corps}
    return route.client.post("/v1/crochets/apres-outil", json=charge, headers={"Authorization": "Bearer cle"})


def test_la_route_recopie_et_rend_le_texte(route: Any, projet: Path) -> None:
    route.service.fichiers["rendus/face.png"] = b"image"
    reponse = _appel(route)
    assert reponse.status_code == 200
    assert "rendus/face.png" in reponse.json()["texte"]
    assert _appel(route).json()["texte"] == ""


def test_la_route_demande_la_cle(route: Any) -> None:
    assert route.client.post("/v1/crochets/apres-outil", json={"outil": "x"}).status_code == 401


def test_une_conversation_du_cli_ou_un_dossier_de_projet_suffisent(route: Any, projet: Path) -> None:
    route.service.fichiers["a.png"] = b"1"
    assert "a.png" in _appel(route, conversation="cli-1").json()["texte"]
    route.service.fichiers["a.png"] = b"2"
    assert "a.png" in _appel(route, conversation="", dossier=str(projet / "docs")).json()["texte"]


@pytest.mark.parametrize("corps", [
    {"outil": "mcp__github__x"},
    {"conversation": "inconnue", "dossier": "/etc"},
    {"conversation": "", "dossier": ""},
])
def test_hors_d_un_projet_ou_d_une_application_rien(route: Any, corps: dict[str, Any]) -> None:
    route.service.fichiers["a.png"] = b"1"
    reponse = _appel(route, **corps)
    assert reponse.status_code == 200 and reponse.json()["texte"] == ""
    assert route.monte.requetes == []


def test_un_service_en_panne_ne_dit_rien_a_l_agent(route: Any) -> None:
    route.service.statut = 503
    reponse = _appel(route)
    assert reponse.status_code == 200 and reponse.json()["texte"] == ""


# ── Le script du hook ───────────────────────────────────────────────────────


@pytest.fixture
def atelier_de_test() -> Iterator[Any]:
    recu: list[dict[str, Any]] = []
    rendu = {"statut": 200, "corps": {"texte": "Regarde face.png"}}

    class Porte(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            recu.append({"chemin": self.path, "cle": self.headers["Authorization"], **corps})
            octets = json.dumps(rendu["corps"]).encode()
            self.send_response(rendu["statut"])
            self.send_header("Content-Length", str(len(octets)))
            self.end_headers()
            self.wfile.write(octets)

        def log_message(self, *_: Any) -> None:
            return

    serveur = HTTPServer(("127.0.0.1", 0), Porte)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{serveur.server_port}", recu=recu, rendu=rendu)
    serveur.shutdown()


def _crochet(url: str, entree: str, **env: str) -> subprocess.CompletedProcess[str]:
    import os

    propre = {k: v for k, v in os.environ.items() if not k.startswith("ATELIER")}
    return subprocess.run(
        [sys.executable, str(SCRIPT), url], input=entree, capture_output=True, text=True,
        encoding="utf-8", timeout=30, env={**propre, **env},
    )


ENTREE = json.dumps({
    "hook_event_name": "PostToolUse", "session_id": "cli-1", "cwd": "/w/projects/bati-3d",
    "tool_name": "mcp__blender__execute_python", "tool_input": {"code": "secret"}, "tool_response": "long",
})


def test_le_hook_ajoute_le_texte_a_cote_du_resultat(atelier_de_test: Any) -> None:
    fini = _crochet(atelier_de_test.url, ENTREE, ATELIER_MCP_KEY="k", ATELIER_SESSION=CONVERSATION)
    assert fini.returncode == 0, fini.stderr
    assert json.loads(fini.stdout) == {
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "Regarde face.png"}
    }
    # Ni le code ni le résultat de l'outil ne partent : seulement qui, où, quel outil.
    assert atelier_de_test.recu == [{
        "chemin": "/v1/crochets/apres-outil", "cle": "Bearer k", "outil": "mcp__blender__execute_python",
        "conversation": CONVERSATION, "dossier": "/w/projects/bati-3d",
    }]


def test_hors_d_un_tour_le_hook_donne_la_conversation_du_cli(atelier_de_test: Any) -> None:
    _crochet(atelier_de_test.url, ENTREE, ATELIER_MCP_KEY="k")
    assert atelier_de_test.recu[0]["conversation"] == "cli-1"


@pytest.mark.parametrize("cas", ["sans_cle", "injoignable", "erreur", "vide", "entree_illisible"])
def test_le_hook_ne_gene_jamais_le_tour(atelier_de_test: Any, cas: str) -> None:
    env = {} if cas == "sans_cle" else {"ATELIER_MCP_KEY": "k"}
    url = "http://127.0.0.1:9" if cas == "injoignable" else atelier_de_test.url
    if cas == "erreur":
        atelier_de_test.rendu["statut"] = 500
    if cas == "vide":
        atelier_de_test.rendu["corps"] = {"texte": ""}
    fini = _crochet(url, "pas du json" if cas == "entree_illisible" else ENTREE, **env)
    assert (fini.returncode, fini.stdout, fini.stderr) == (0, "", "")


# ── La pose dans les réglages ───────────────────────────────────────────────


def _reglages(tmp_path: Path, contenu: dict[str, Any]) -> Path:
    chemin = tmp_path / "settings.json"
    chemin.write_text(json.dumps(contenu), encoding="utf-8")
    return chemin


AUTRES = {
    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "garde"}]}],
    "PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "autre"}]}],
}


def test_la_pose_garde_les_hooks_des_autres_et_ne_se_repete_pas(tmp_path: Path) -> None:
    chemin = _reglages(tmp_path, {"env": {"A": "1"}, "hooks": AUTRES})
    assert poser_le_crochet(chemin, {"qgis", "blender"}, "http://127.0.0.1:8787") is True
    lu = json.loads(chemin.read_text(encoding="utf-8"))
    assert lu["env"] == {"A": "1"} and lu["hooks"]["PreToolUse"] == AUTRES["PreToolUse"]
    assert lu["hooks"]["PostToolUse"][0] == AUTRES["PostToolUse"][0]
    mien = lu["hooks"]["PostToolUse"][1]
    assert mien["matcher"] == "mcp__(?:blender|qgis)__.*"
    assert SCRIPT.name in mien["hooks"][0]["command"] and mien["hooks"][0]["timeout"] == 15
    avant = chemin.stat().st_mtime_ns
    assert poser_le_crochet(chemin, {"blender", "qgis"}, "http://127.0.0.1:8787") is False
    assert chemin.stat().st_mtime_ns == avant


def test_la_pose_suit_les_connecteurs(tmp_path: Path) -> None:
    chemin = _reglages(tmp_path, {"hooks": AUTRES})
    poser_le_crochet(chemin, {"blender"}, "http://127.0.0.1:8787")
    poser_le_crochet(chemin, {"blender", "qgis"}, "http://127.0.0.1:8787")
    post = json.loads(chemin.read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
    assert [g["matcher"] for g in post] == ["Edit", "mcp__(?:blender|qgis)__.*"]
    poser_le_crochet(chemin, set(), "http://127.0.0.1:8787")
    assert json.loads(chemin.read_text(encoding="utf-8"))["hooks"] == AUTRES


def test_un_fichier_absent_ou_illisible_n_est_ni_cree_ni_ecrase(tmp_path: Path) -> None:
    absent = tmp_path / "rien.json"
    assert poser_le_crochet(absent, {"blender"}, "http://x") is False
    assert not absent.exists()
    casse = tmp_path / "casse.json"
    casse.write_text("{pas du json", encoding="utf-8")
    assert poser_le_crochet(casse, {"blender"}, "http://x") is False
    assert casse.read_text(encoding="utf-8") == "{pas du json"


def test_la_fin_d_un_tour_remet_le_hook_a_jour(projet: Path) -> None:
    monte = _Monte()
    vus: list[set[str]] = []
    monte.synchro.au_releve = vus.append
    monte.synchro.apres_le_tour("bati-3d", projet, {"github"})
    assert vus == [{"blender"}]


def test_l_atelier_monte_la_route_et_pose_le_hook(tmp_path: Path) -> None:
    app = FastAPI()
    chemin = tmp_path / ".claude" / "settings.json"
    chemin.parent.mkdir()
    chemin.write_text("{}", encoding="utf-8")
    monte = _Monte()
    app.state.settings = SimpleNamespace(work_dir=tmp_path, port=8787)
    app.state.store = SimpleNamespace(synchro_des_apps=monte.synchro)
    apres_outil.brancher_le_crochet(app)
    # Une vraie requête, pas la liste interne des routes : elle change avec la version de FastAPI.
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/v1/crochets/apres-outil").status_code == 405, "la route existe, en POST"
    assert "mcp__(?:blender)__.*" in chemin.read_text(encoding="utf-8")
