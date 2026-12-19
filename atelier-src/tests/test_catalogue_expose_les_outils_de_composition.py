"""Le catalogue livré annonce tous les méta-outils de composition.

Un méta-outil défini dans `meta_tools_defs` mais absent de la liste `meta_tools`
du bundle par défaut n'atteint jamais un client réel : l'appel est refusé comme
« non exposé par le profil actif ». Les tests du lot 3 ne lisaient pas ce
fichier ; l'essai sur le pod l'a révélé.
"""

from __future__ import annotations

from pathlib import Path

from mcp_gateway.catalog import load_catalog
from mcp_gateway.meta_tools_defs import META_TOOLS

CATALOGUE = Path(__file__).resolve().parents[1] / "mcp" / "catalog.yaml"


def _annonces() -> set[str]:
    catalogue = load_catalog(CATALOGUE)
    bundle = catalogue.bundles[catalogue.mcp_default_bundle]
    return set(bundle.meta_tools or [])


def test_tout_methode_de_composition_est_annoncee_par_le_bundle_par_defaut() -> None:
    definis = {t["name"] for t in META_TOOLS if "composition" in t["name"]}
    assert definis, "la liste des méta-outils de composition ne doit pas être vide"
    manquants = sorted(definis - _annonces())
    assert not manquants, f"définis mais jamais annoncés par le catalogue : {manquants}"


def test_les_huit_outils_du_lot_3_sont_annonces() -> None:
    huit = {
        "gateway_save_composition", "gateway_validate_composition", "gateway_run_composition",
        "gateway_composition_run_status", "gateway_composition_runs", "gateway_resume_composition",
        "gateway_cancel_composition", "gateway_retry_composition_run",
    }
    assert huit <= _annonces()


def test_le_bundle_n_annonce_que_des_outils_qui_existent() -> None:
    inconnus = sorted(_annonces() - {t["name"] for t in META_TOOLS})
    assert not inconnus, f"annoncés mais non définis : {inconnus}"
