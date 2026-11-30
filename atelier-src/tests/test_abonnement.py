"""Le compte Claude comme source de modèles : le CLI parle lui-même à Anthropic.

Aucun réglage de SSPCloud ne doit l'atteindre : ni adresse du relais, ni clé,
ni `apiKeyHelper` du fichier global (dossier de configuration à part).
"""

from __future__ import annotations

import json

from mcp_gateway.atelier import abonnement, relais_llm
from mcp_gateway.atelier.harness import ClaudeHarness
from mcp_gateway.atelier.models_catalog import list_available_models
from mcp_gateway.atelier.sessions import modele_valide

MODELE = "claude-abonnement-opus"


def test_on_reconnait_un_modele_de_l_abonnement_et_son_alias() -> None:
    assert abonnement.est_abonnement(MODELE) and abonnement.alias_du_modele(MODELE) == "opus"
    assert not abonnement.est_abonnement("claude-ssp-qwen3-6-35b-moe")
    assert not abonnement.est_abonnement("claude-abonnement-") and not abonnement.est_abonnement(None)
    assert abonnement.alias_du_modele("qwen3-8-27b") == "qwen3-8-27b"
    assert modele_valide(MODELE) == MODELE


def test_le_tour_n_a_ni_relais_ni_cle_ni_adresse_de_sspcloud(reglages, monkeypatch) -> None:
    monkeypatch.setattr(relais_llm, "relais_en_service", lambda s, **k: True)
    reglages.llm_key_path.parent.mkdir(parents=True, exist_ok=True)
    reglages.llm_key_path.write_text("cle-sspcloud")
    for nom in ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_MODEL"):
        monkeypatch.setenv(nom, "herite")
    env = ClaudeHarness(reglages)._env(model=MODELE)
    for nom in abonnement.VARIABLES_A_RETIRER:
        assert nom not in env
    assert env["CLAUDE_CONFIG_DIR"] == str(abonnement.dossier_de_configuration(reglages))


def test_un_autre_modele_garde_le_relais_et_la_cle(reglages, monkeypatch) -> None:
    monkeypatch.setattr(relais_llm, "relais_en_service", lambda s, **k: True)
    reglages.llm_key_path.parent.mkdir(parents=True, exist_ok=True)
    reglages.llm_key_path.write_text("cle-sspcloud")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    env = ClaudeHarness(reglages)._env(model="claude-albert-gpt-oss-120b")
    assert env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    assert env["ANTHROPIC_API_KEY"] == "cle-sspcloud"
    assert "CLAUDE_CONFIG_DIR" not in env


def test_les_reglages_du_tour_n_imposent_aucune_adresse(reglages) -> None:
    _, valeur = ClaudeHarness(reglages)._arguments_de_reglages("s1", MODELE)
    env = json.loads(valeur)["env"]
    assert "ANTHROPIC_BASE_URL" not in env and "CLAUDE_CODE_MAX_CONTEXT_TOKENS" not in env


def test_les_modeles_ne_sont_proposes_qu_une_fois_connecte(reglages) -> None:
    assert abonnement.modeles(reglages) == []
    ids = lambda: [m["id"] for m in list_available_models(reglages)["models"]]  # noqa: E731
    assert MODELE not in ids()
    dossier = abonnement.dossier_de_configuration(reglages)
    dossier.mkdir(parents=True)
    (dossier / ".credentials.json").write_text("{}")
    assert abonnement.est_connecte(reglages)
    assert {abonnement.identifiant_public(a) for a, _ in abonnement.ALIAS} <= set(ids())
