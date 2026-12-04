"""Le contexte d'un agent qui travaille sur l'Atelier lui-même : trois couches, rien de vivant, aucun secret."""

from __future__ import annotations

import json
from pathlib import Path

from mcp_gateway.atelier.project_context import bloc_contexte


def _depot(tmp_path: Path) -> Path:
    (tmp_path / "zones.json").write_text(json.dumps({"protegee": ["CLAUDE.md", "zones.json", ".github/"]}))
    return tmp_path


def test_un_projet_ordinaire_n_a_pas_la_section(tmp_path):
    assert "Ce projet est l'Atelier lui-même" not in bloc_contexte("demo", tmp_path)


def test_un_projet_systeme_recoit_les_trois_couches(tmp_path):
    bloc = bloc_contexte("atelier-sspcloud", _depot(tmp_path), systeme=True, connecteurs=["grist", "onyxia"])
    assert "Ce projet est l'Atelier lui-même" in bloc
    assert "Le noyau (standard)" in bloc and "Cette instance (personnalisée)" in bloc and "Le suivi (état)" in bloc
    assert "`CLAUDE.md`, `zones.json`, `.github/`" in bloc
    assert "`grist`, `onyxia`" in bloc
    assert "Tu ne fusionnes pas" in bloc


def test_sans_zones_json_la_section_reste_utile(tmp_path):
    bloc = bloc_contexte("atelier-sspcloud", tmp_path, systeme=True)
    assert "Zone protégée" not in bloc and "Le noyau (standard)" in bloc


def test_le_bloc_est_stable_d_un_appel_a_l_autre(tmp_path):
    depot = _depot(tmp_path)
    assert bloc_contexte("a", depot, systeme=True, connecteurs=["x"]) == bloc_contexte("a", depot, systeme=True, connecteurs=["x"])


def test_le_contexte_attendu_suit_la_designation(tmp_path):
    from mcp_gateway.atelier.config import AtelierSettings
    from mcp_gateway.atelier.project_context import contexte_attendu
    from mcp_gateway.atelier.projects import ProjectStore

    reglages = AtelierSettings(work_dir=tmp_path)
    dossier = reglages.projects_dir / "mon-atelier"
    dossier.mkdir(parents=True)
    avant = contexte_attendu(reglages, dossier, "mon-atelier")
    assert "Ce projet est l'Atelier lui-même" not in avant[1]
    ProjectStore(reglages).patch("mon-atelier", systeme=True)
    apres = contexte_attendu(reglages, dossier, "mon-atelier")
    assert "Ce projet est l'Atelier lui-même" in apres[1]
