"""Les zones du dépôt (zones.json) : ce qu'un agent peut proposer, et ce qu'il ne touche pas.

La règle : « protegee » l'emporte sur « libre », qui l'emporte sur « cadree ». Une branche
d'agent qui touche la zone protégée est refusée ; une autre passe en le disant.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("verifier_zones", RACINE / "scripts" / "verifier-zones.py")
vz = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vz)


@pytest.fixture(scope="module")
def zones():
    return vz.charger()


@pytest.mark.parametrize(
    ("chemin", "attendu"),
    [
        ("atelier-src/mcp_gateway/atelier/decisions.py", "protegee"),
        ("atelier-src/mcp_gateway/gardiens/executeur.py", "protegee"),
        ("atelier-src/tests/test_secrets_reglages.py", "protegee"),
        (".github/workflows/image.yml", "protegee"),
        ("zones.json", "protegee"),
        ("docs/vision/projet-atelier.md", "protegee"),
        ("docs/fonctionnalites.md", "libre"),
        ("CHANGELOG.md", "libre"),
        ("atelier-src/mcp_gateway/atelier/events.py", "cadree"),
        ("atelier-src/tests/test_lancements.py", "cadree"),
        ("./atelier-src/mcp_gateway/atelier/events.py", "cadree"),
    ],
)
def test_chaque_chemin_tombe_dans_sa_zone(zones, chemin, attendu) -> None:
    assert vz.classer(chemin, zones) == attendu


def test_une_etoile_ne_traverse_pas_les_dossiers_mais_deux_etoiles_oui(zones) -> None:
    assert vz.classer("atelier-src/tests/test_garde_cookies.py", zones) == "protegee"
    assert vz.classer("atelier-src/tests/sous/test_garde_cookies.py", zones) == "cadree"
    assert vz.classer("atelier-src/mcp_gateway/gardiens/controles/securite.py", zones) == "protegee"


def test_une_branche_d_agent_ne_touche_pas_la_zone_protegee(zones) -> None:
    code, rapport = vz.verifier(["atelier-src/mcp_gateway/atelier/decisions.py", "CHANGELOG.md"], "agent/essai", zones)
    assert code == 1 and "REFUSÉ" in rapport


def test_une_branche_d_agent_peut_proposer_du_cadre_et_du_libre(zones) -> None:
    code, _ = vz.verifier(["atelier-src/mcp_gateway/atelier/events.py", "docs/fonctionnalites.md"], "agent/essai", zones)
    assert code == 0


def test_une_autre_branche_touche_la_zone_protegee_mais_le_dit(zones) -> None:
    code, rapport = vz.verifier(["atelier-src/mcp_gateway/atelier/decisions.py"], "claude/lot", zones)
    assert code == 0 and "ATTENTION" in rapport and "ZONE PROTÉGÉE" in rapport


def test_aucune_regle_de_zones_json_ne_vise_un_fichier_qui_n_existe_plus() -> None:
    """Une règle sur un chemin disparu protège du vide : on le dit plutôt que de le laisser pourrir."""
    brut = json.loads((RACINE / "zones.json").read_text(encoding="utf-8"))
    orphelines = []
    for motif in brut["protegee"] + brut["libre"]:
        if "*" in motif:
            base = motif.split("*")[0].rstrip("/")
            existe = any((RACINE / base).parent.glob(Path(base).name + "*")) if base else True
            if not existe and not (RACINE / base).exists():
                orphelines.append(motif)
        elif not (RACINE / motif).exists():
            orphelines.append(motif)
    # docs/vision/projet-atelier.md et zones.json sont créés dans le même lot.
    assert orphelines == []
