"""La commande `atelier_modele_demander` : une question à un modèle choisi, avec des images du projet.

Le modèle est joué par `app.state.modele_a_la_demande` ; l'appel réel (`llm.appeler`) a son essai à part.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_gateway.atelier import llm
from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE, Catalogue
from mcp_gateway.atelier.commandes.interroger_modele import (
    DEMANDER,
    _modeles,
    inscrire_l_appel_de_modele,
    lire_les_boites,
)
from mcp_gateway.atelier.commandes.journal import Journal
from mcp_gateway.atelier.commandes.modele import LECTURE, ORIGINE_MCP, Contexte

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 40
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
MODELES = ["inkling2-mini", "qwen4-35b-moe"]
BOITES = '```json\n[{"bbox_2d": [100, 160, 165, 295], "label": "fenetre"}]\n```'


class _Monte:
    def __init__(self, tmp_path: Path) -> None:
        self.appels: list[dict[str, Any]] = []
        self.texte = "bonjour"
        settings = SimpleNamespace(projects_dir=tmp_path / "projets", secrets_dir=tmp_path / "secrets")
        self.projet = settings.projects_dir / "bati"
        (self.projet / "photos").mkdir(parents=True)
        settings.secrets_dir.mkdir()
        (self.projet / "photos" / "f.jpg").write_bytes(JPEG)
        self.app = SimpleNamespace(state=SimpleNamespace(
            settings=settings, store=None, modele_a_la_demande=self.jouer, modeles_a_la_demande=lambda: MODELES))
        self.catalogue = Catalogue(journal=Journal(tmp_path / "journal"))
        inscrire_l_appel_de_modele(self.app, self.catalogue)

    def jouer(self, consigne: str, contenu: list[dict[str, Any]], *, modele: str) -> llm.Reponse:
        self.appels.append({"consigne": consigne, "contenu": contenu, "modele": modele})
        if isinstance(self.texte, Exception):
            raise self.texte
        return llm.Reponse(self.texte, 100, 20, "end_turn", modele)

    def appeler(self, **args: Any) -> Any:
        ctx = Contexte(acteur="client-distant", origine=ORIGINE_MCP)
        return asyncio.run(self.catalogue.executer(DEMANDER, args, ctx))


@pytest.fixture
def monte(tmp_path: Path) -> _Monte:
    return _Monte(tmp_path)


def test_une_question_simple(monte: _Monte) -> None:
    reponse = monte.appeler(question="Dis bonjour", modele="qwen4-35b-moe")
    assert reponse.statut == FAIT, reponse.charge
    assert reponse.charge["texte"] == "bonjour"
    assert reponse.charge["modele"] == "qwen4-35b-moe"
    assert monte.appels[0]["contenu"] == [{"type": "text", "text": "Dis bonjour"}]


def test_la_commande_est_une_lecture(monte: _Monte) -> None:
    assert monte.catalogue.commande(DEMANDER).classe == LECTURE


def test_reperer_prend_le_modele_de_vision_et_rend_des_boites(monte: _Monte) -> None:
    monte.texte = BOITES
    reponse = monte.appeler(tache="reperer", question="les fenêtres", projet="bati", images=["photos/f.jpg"])
    assert reponse.statut == FAIT, reponse.charge
    assert reponse.charge["boites"] == [{"bbox_2d": [100, 160, 165, 295], "label": "fenetre"}]
    assert "texte" not in reponse.charge
    appel = monte.appels[0]
    assert appel["modele"] == "inkling2-mini"
    assert "bbox_2d" in appel["consigne"]
    assert appel["contenu"][0]["source"]["media_type"] == "image/jpeg"


def test_reperer_dit_quand_la_reponse_n_est_pas_des_boites(monte: _Monte) -> None:
    monte.texte = "Je vois cinq fenêtres."
    reponse = monte.appeler(tache="reperer", question="les fenêtres", projet="bati", images=["photos/f.jpg"])
    assert reponse.statut == FAIT
    assert reponse.charge["boites"] == []
    assert reponse.charge["texte"] == "Je vois cinq fenêtres."
    assert "avertissement" in reponse.charge


def test_reperer_demande_une_image(monte: _Monte) -> None:
    reponse = monte.appeler(tache="reperer", question="les fenêtres", projet="bati")
    assert reponse.statut == REFUSE
    assert monte.appels == []


@pytest.mark.parametrize("chemin", ["../secrets/a.png", "/etc/passwd", ".claude/a.png", "photos/absente.jpg", "photos"])
def test_une_image_ne_sort_pas_du_projet(monte: _Monte, chemin: str) -> None:
    (monte.projet / ".claude").mkdir(exist_ok=True)
    (monte.projet / ".claude" / "a.png").write_bytes(PNG)
    (monte.projet.parent.parent / "secrets" / "a.png").write_bytes(PNG)
    reponse = monte.appeler(question="décris", projet="bati", images=[chemin])
    assert reponse.statut == REFUSE
    assert monte.appels == []


def test_un_fichier_qui_n_est_pas_une_image_est_refuse(monte: _Monte) -> None:
    (monte.projet / "photos" / "cle.png").write_bytes(b"jeton=abc")
    reponse = monte.appeler(question="décris", projet="bati", images=["photos/cle.png"])
    assert reponse.statut == REFUSE
    assert monte.appels == []


@pytest.mark.parametrize("args", [
    {}, {"question": " "}, {"question": "x" * 20_001}, {"question": "a", "modele": "inconnu"},
    {"question": "a", "tache": "inventer"}, {"question": "a", "images": ["photos/f.jpg"]},
    {"question": "a", "projet": "bati", "images": ["photos/f.jpg"] * 5},
    {"question": "a", "projet": "../bati", "images": ["photos/f.jpg"]},
])
def test_refus(monte: _Monte, args: dict[str, Any]) -> None:
    reponse = monte.appeler(**args)
    assert reponse.statut == REFUSE
    assert monte.appels == []


def test_le_plafond_du_jour(monte: _Monte, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_MODELE_APPELS_PAR_JOUR", "2")
    statuts = [monte.appeler(question="a").statut for _ in range(3)]
    assert statuts == [FAIT, FAIT, REFUSE]


def test_un_modele_absent_est_dit(monte: _Monte) -> None:
    monte.texte = llm.LlmIndisponible("HTTP 503")  # type: ignore[assignment]
    reponse = monte.appeler(question="a")
    assert reponse.statut == REFUSE
    assert "503" in reponse.charge["erreur"]


def test_les_modeles_du_compte_claude_ne_sont_pas_proposes(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_gateway.atelier import abonnement, models_catalog

    monkeypatch.setattr(abonnement, "modeles", lambda settings: [("claude-du-compte", "Opus")])
    monkeypatch.setattr(models_catalog, "list_available_models", lambda settings, **_: {
        "models": [{"id": "inkling2-mini"}, {"id": "claude-du-compte"}]})
    app = SimpleNamespace(state=SimpleNamespace(settings=None))
    assert _modeles(app) == ["inkling2-mini"]


def test_les_modeles_sont_lus_a_la_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """Régression (24/12) : après un redémarrage, la liste gardée est vide et le modèle de vision était « inconnu »."""
    from mcp_gateway.atelier import abonnement, models_catalog

    monkeypatch.setattr(abonnement, "modeles", lambda settings: [])
    monkeypatch.setattr(models_catalog, "list_available_models", lambda settings, *, en_direct=False: {
        "models": [{"id": "inkling2-mini"}] if en_direct else []})
    assert _modeles(SimpleNamespace(state=SimpleNamespace(settings=None))) == ["inkling2-mini"]


def test_les_boites_hors_bornes_sont_ecartees() -> None:
    texte = json.dumps([
        {"bbox_2d": [0, 0, 1000, 10], "label": "corniche"}, {"bbox_2d": [5, 5, 5, 9], "label": "plate"},
        {"bbox_2d": [0, 0, 1200, 10], "label": "dehors"}, {"bbox_2d": [1, 2, 3]}, "autre", {"label": "sans"},
        {"bbox_2d": ["1", None, 3, 4]}, {"bbox_2d": [True, 0, 5, 5]},
    ])
    boites, ecartees = lire_les_boites(texte)
    assert [b["label"] for b in boites] == ["corniche"]
    assert ecartees == 7


def test_l_appel_porte_les_images(monkeypatch: pytest.MonkeyPatch) -> None:
    vus: list[dict[str, Any]] = []

    def poster(url: str, charge: dict[str, Any], entetes: dict[str, str], timeout: float) -> dict[str, Any]:
        vus.append(charge)
        return {"content": [{"type": "text", "text": "ok"}], "usage": {}}

    monkeypatch.setattr(llm, "_poster", poster)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "essai")
    contenu = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "A" * 34_000}},
               {"type": "text", "text": "abc"}]
    reponse = llm.appeler(SimpleNamespace(anthropic_base_url="http://x"), "consigne", contenu, modele="m")
    assert vus[0]["messages"][0]["content"] == contenu
    assert reponse.estime and reponse.jetons_entree < 5_000
