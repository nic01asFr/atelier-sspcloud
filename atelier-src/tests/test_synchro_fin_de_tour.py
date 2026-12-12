"""Le rapatriement automatique en fin de tour (docs/vision/apps-bureau-contrat.md, section 4).

Il ne doit jamais gêner le tour : hors de son fil, une seule synchro à la
fois par (projet, connecteur), et une panne du service ne laisse qu'une ligne
de journal, sans le jeton.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from mcp_gateway.atelier.apps.echange import ClientEchange
from mcp_gateway.atelier.apps.synchro_fin_de_tour import SynchroFinDeTour
from mcp_gateway.atelier.sessions import SessionStore
from test_echange_des_apps import JETON, SERVICE, FauxService


def _direct(travail: Callable[[], None]) -> None:
    travail()


class _Monte:
    def __init__(self, transport: httpx.BaseTransport | None = None, *, lancer: Any = _direct) -> None:
        self.service = FauxService()
        self.listes: list[str] = []

        def compter(requete: httpx.Request) -> httpx.Response:
            if requete.method == "GET" and requete.url.path.endswith("/fichiers"):
                self.listes.append(requete.url.path)
            return self.service(requete)

        self.transport = transport or httpx.MockTransport(compter)
        self.fabriques: list[str] = []

        def fabrique(connecteur: str) -> ClientEchange:
            self.fabriques.append(connecteur)
            return ClientEchange(SERVICE, JETON, transport=self.transport)

        self.synchro = SynchroFinDeTour(fabrique, lambda: {"blender"}, lancer=lancer)


@pytest.fixture
def projet(tmp_path: Path) -> Path:
    dossier = tmp_path / "bati-3d"
    dossier.mkdir()
    return dossier


def test_rapatrie_les_connecteurs_declarants_du_projet(projet: Path) -> None:
    monte = _Monte()
    monte.service.fichiers["rendus/a.png"] = b"image"
    monte.synchro.apres_le_tour("bati-3d", projet, {"blender", "qgis"})
    assert (projet / "apps" / "blender" / "rendus" / "a.png").read_bytes() == b"image"
    assert monte.fabriques == ["blender"]


def test_ignore_les_autres(projet: Path) -> None:
    monte = _Monte()
    monte.synchro.apres_le_tour("bati-3d", projet, {"qgis", "n8n"})
    assert monte.fabriques == []
    assert not (projet / "apps").exists()


def test_tous_les_declarants_si_le_projet_ne_restreint_pas(projet: Path) -> None:
    monte = _Monte()
    monte.synchro.apres_le_tour("bati-3d", projet, None)
    assert monte.fabriques == ["blender"]


def test_service_en_panne_ne_leve_pas(projet: Path, caplog: pytest.LogCaptureFixture) -> None:
    def tombe(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"injoignable {requete.url} {JETON}")

    monte = _Monte(httpx.MockTransport(tombe))
    with caplog.at_level(logging.INFO, logger="atelier.apps"):
        monte.synchro.apres_le_tour("bati-3d", projet, {"blender"})
    lignes = [r.getMessage() for r in caplog.records if "blender" in r.getMessage()]
    assert len(lignes) == 1
    assert JETON not in lignes[0]


def test_fabrique_qui_refuse_ne_leve_pas(projet: Path, caplog: pytest.LogCaptureFixture) -> None:
    def refuse(connecteur: str) -> ClientEchange:
        raise RuntimeError("pas de déclaration")

    synchro = SynchroFinDeTour(refuse, lambda: {"blender"}, lancer=_direct)
    synchro.apres_le_tour("bati-3d", projet, {"blender"})


def test_pas_deux_a_la_fois(projet: Path) -> None:
    taches: list[Callable[[], None]] = []
    monte = _Monte(lancer=taches.append)
    monte.synchro.apres_le_tour("bati-3d", projet, {"blender"})
    monte.synchro.apres_le_tour("bati-3d", projet, {"blender"})
    assert len(taches) == 1
    taches[0]()
    assert len(monte.listes) == 1
    # Fini : le suivant repart.
    monte.synchro.apres_le_tour("bati-3d", projet, {"blender"})
    assert len(taches) == 2


def test_sans_projet_rien(tmp_path: Path) -> None:
    monte = _Monte()
    monte.synchro.apres_le_tour("", tmp_path / "absent", {"blender"})
    monte.synchro.apres_le_tour("bati-3d", tmp_path / "absent", {"blender"})
    assert monte.fabriques == []


def test_le_fil_par_defaut_n_attend_pas(projet: Path) -> None:
    lache = threading.Event()
    fini = threading.Event()

    def fabrique(connecteur: str) -> ClientEchange:
        lache.wait(5)
        fini.set()
        raise RuntimeError("fin")

    synchro = SynchroFinDeTour(fabrique, lambda: {"blender"})
    synchro.apres_le_tour("bati-3d", projet, {"blender"})
    assert not fini.is_set()
    lache.set()
    assert fini.wait(5)


def test_le_magasin_appelle_la_synchro_en_fin_de_tour(tmp_path: Path) -> None:
    appels: list[str] = []
    assert hasattr(SessionStore, "_synchroniser_les_apps")
    store = SessionStore.__new__(SessionStore)
    store.synchro_des_apps = type("S", (), {"apres_le_tour": lambda self, s, d, c: appels.append(s)})()
    store.settings = type("R", (), {"projects_dir": tmp_path, "masque_par_l_assistant": lambda self, s: False})()
    (tmp_path / "bati-3d").mkdir()
    store._synchroniser_les_apps(type("F", (), {"slug": "bati-3d"})())
    store._synchroniser_les_apps(type("F", (), {"slug": ""})())
    assert appels == ["bati-3d"]
