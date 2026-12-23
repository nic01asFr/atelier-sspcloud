"""Les commandes `atelier_app_rapatrier` et `atelier_app_deposer` (docs/vision/apps-bureau-contrat.md, section 4).

Le projet vient toujours de la conversation qui appelle, jamais d'un argument.
Le faux service de `test_echange_des_apps` joue Blender.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from mcp_gateway.atelier.apps.bureaux import Bureaux
from mcp_gateway.atelier.commandes.apps_projets import (
    DEPOSER,
    RAPATRIER,
    inscrire_l_echange_des_apps,
)
from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE, Catalogue
from mcp_gateway.atelier.commandes.journal import Journal
from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte
from mcp_gateway.atelier.commandes.profils import OUTILS_DU_PROFIL_CODE
from mcp_gateway.atelier.outils_conversation import CONVERSATION_APPELANTE
from test_echange_des_apps import JETON, FauxService

CONVERSATION = str(uuid.uuid4())
SANS_PROJET = str(uuid.uuid4())
PROJETS = {
    "amont": "http://blender-remote-mcp:8100",
    "echange": "/v1/projets/{slug}/fichiers",
    "jeton": {"depuis": "entete:Authorization", "pose": "entete:Authorization"},
}


class _Fiches:
    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.fiches = {
            CONVERSATION: SimpleNamespace(slug="bati-3d", claude_session_id=""),
            SANS_PROJET: SimpleNamespace(slug="", claude_session_id=""),
        }

    def get(self, c: str) -> Any:
        return self.fiches.get(c)


class _Monte:
    def __init__(self, tmp_path: Path, pool: dict[str, Any]) -> None:
        self.service = FauxService()
        self.appels: list[str] = []

        def transport(requete: httpx.Request) -> httpx.Response:
            self.appels.append(f"{requete.method} {requete.url.path}")
            return self.service(requete)

        settings = SimpleNamespace(projects_dir=tmp_path / "projets", secrets_dir=tmp_path / "secrets")
        (settings.projects_dir / "bati-3d").mkdir(parents=True)
        self.projet = settings.projects_dir / "bati-3d"
        self.app = SimpleNamespace(
            state=SimpleNamespace(
                settings=settings,
                store=_Fiches(settings),
                apps=SimpleNamespace(bureaux=Bureaux(lambda: pool, settings.secrets_dir / "apps", boucle_locale=True)),
                transport_des_apps=httpx.MockTransport(transport),
            )
        )
        self.catalogue = Catalogue(journal=Journal(tmp_path / "journal"))
        inscrire_l_echange_des_apps(self.app, self.catalogue)

    def appeler(self, nom: str, args: dict[str, Any], conversation: str = CONVERSATION) -> Any:
        jeton = CONVERSATION_APPELANTE.set(conversation)
        try:
            ctx = Contexte(acteur=f"conversation:{conversation}", origine=ORIGINE_MCP)
            return asyncio.run(self.catalogue.executer(nom, args, ctx))
        finally:
            CONVERSATION_APPELANTE.reset(jeton)


def _pool(declare: bool = True) -> dict[str, Any]:
    entree: dict[str, Any] = {
        "type": "http",
        "url": "http://blender-remote-mcp:8100/mcp",
        "headers": {"Authorization": f"Bearer {JETON}"},
    }
    if declare:
        entree["atelier"] = {"projets": PROJETS}
    return {"blender": entree}


@pytest.fixture
def monte(tmp_path: Path) -> _Monte:
    return _Monte(tmp_path, _pool())


def test_rapatrier_dans_le_projet_de_la_conversation(monte: _Monte) -> None:
    monte.service.fichiers["rendus/a.png"] = b"image"
    reponse = monte.appeler(RAPATRIER, {"connecteur": "blender"})
    assert reponse.statut == FAIT, reponse.charge
    assert reponse.charge["copies"] == ["rendus/a.png"]
    assert reponse.charge["dossier"] == "apps/blender/"
    assert (monte.projet / "apps" / "blender" / "rendus" / "a.png").read_bytes() == b"image"
    assert all("/v1/projets/bati-3d/" in a or a.endswith("/v1/projets/bati-3d/fichiers") for a in monte.appels)


def test_le_projet_ne_vient_pas_d_un_argument(monte: _Monte) -> None:
    autre = monte.projet.parent / "autre"
    autre.mkdir()
    monte.service.fichiers["a.png"] = b"image"
    monte.appeler(RAPATRIER, {"connecteur": "blender", "projet": "autre"})
    assert not (autre / "apps").exists()


def test_refus_sans_projet(monte: _Monte) -> None:
    reponse = monte.appeler(RAPATRIER, {"connecteur": "blender"}, conversation=SANS_PROJET)
    assert reponse.statut == REFUSE
    assert "projet" in reponse.charge["erreur"]
    assert monte.appels == []


def test_refus_conversation_inconnue(monte: _Monte) -> None:
    reponse = monte.appeler(RAPATRIER, {"connecteur": "blender"}, conversation=str(uuid.uuid4()))
    assert reponse.statut == REFUSE
    assert monte.appels == []


def test_refus_connecteur_sans_declaration(tmp_path: Path) -> None:
    monte = _Monte(tmp_path, _pool(declare=False))
    reponse = monte.appeler(RAPATRIER, {"connecteur": "blender"})
    assert reponse.statut == REFUSE
    assert "blender" in reponse.charge["erreur"]
    assert monte.appels == []


def test_deposer_puis_rapatrier_aller_retour(monte: _Monte) -> None:
    (monte.projet / "sources").mkdir()
    (monte.projet / "sources" / "facade.jpg").write_bytes(b"photo")
    reponse = monte.appeler(DEPOSER, {"connecteur": "blender", "fichiers": ["sources/facade.jpg"]})
    assert reponse.statut == FAIT, reponse.charge
    assert reponse.charge["copies"] == ["sources/facade.jpg"]
    reponse = monte.appeler(RAPATRIER, {"connecteur": "blender"})
    assert (monte.projet / "apps" / "blender" / "sources" / "facade.jpg").read_bytes() == b"photo"


def test_le_jeton_n_apparait_pas_dans_la_reponse(monte: _Monte) -> None:
    monte.service.statut = 401
    reponse = monte.appeler(RAPATRIER, {"connecteur": "blender"})
    assert JETON not in str(reponse.charge)


def test_la_synchro_de_fin_de_tour_est_branchee(monte: _Monte) -> None:
    synchro = monte.app.state.store.synchro_des_apps
    taches: list[Any] = []
    synchro._lancer = taches.append
    monte.service.fichiers["rendus/a.png"] = b"image"
    synchro.apres_le_tour("bati-3d", monte.projet, None)
    assert len(taches) == 1
    taches[0]()
    assert (monte.projet / "apps" / "blender" / "rendus" / "a.png").read_bytes() == b"image"


def test_les_deux_outils_sont_ceux_d_un_agent_de_projet() -> None:
    """Un agent donne une photo à Blender et reprend un fichier lourd sans passer par l'Assistant."""
    assert {RAPATRIER, DEPOSER} <= set(OUTILS_DU_PROFIL_CODE)


def test_le_profil_code_n_ouvre_pas_un_autre_projet(monte: _Monte) -> None:
    """Le cadrage du profil refuse un autre projet, et la commande n'en lit aucun."""
    from mcp_gateway.atelier.commandes.profils import PROFIL_CODE, HorsProfil, cadrer_les_arguments

    store = monte.app.state.store
    ici = cadrer_les_arguments(DEPOSER, {"connecteur": "blender", "fichiers": []}, store=store,
                               conversation=CONVERSATION, profil=PROFIL_CODE)
    assert ici["projet"] == "bati-3d"
    with pytest.raises(HorsProfil):
        cadrer_les_arguments(DEPOSER, {"connecteur": "blender", "fichiers": [], "projet": "autre"},
                             store=store, conversation=CONVERSATION, profil=PROFIL_CODE)
