"""Le catalogue d'une instance existante reçoit les méta-outils livrés depuis.

`build_gateway_settings` ne copie le catalogue livré sur le volume que s'il
manque : une instance qui existait déjà gardait donc sa première copie, et les
méta-outils ajoutés ensuite (les quatre du lot 3) n'atteignaient jamais ses
clients, même après le déploiement d'une image à jour. L'essai sur le pod l'a
montré. Au chargement, les méta-outils du catalogue livré sont ajoutés à ceux
de l'instance ; rien n'est retiré, rien n'est écrasé.
"""

from __future__ import annotations

from pathlib import Path

from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.gateway_runtime import charger_le_catalogue
from mcp_gateway.catalog import completer_les_meta_outils, load_catalog_text

LIVRE = Path(__file__).resolve().parents[1] / "mcp" / "catalog.yaml"


def _catalogue(meta_tools: list[str] | None, *, bundle: str = "tout", en_plus: str = "") -> str:
    ligne = "" if meta_tools is None else "    meta_tools: [" + ", ".join(meta_tools) + "]\n"
    return (
        "version: 1\nenforce_envelope: false\ndefault_bundle: tout\nmcp_default_bundle: tout\nbundles:\n"
        f"  {bundle}:\n    label: B\n    description: d\n    audience: catalog\n    servers: []\n"
        f"    tool_exposure: discover\n{ligne}{en_plus}servers: {{}}\n"
    )


def test_un_meta_outil_livre_depuis_est_ajoute_a_l_instance() -> None:
    instance = load_catalog_text(_catalogue(["gateway_find_tools", "gateway_call_tool"]))
    livre = load_catalog_text(_catalogue(["gateway_find_tools", "gateway_call_tool", "gateway_validate_composition"]))

    ajoutes = completer_les_meta_outils(instance, livre)

    assert instance.bundles["tout"].meta_tools == [
        "gateway_find_tools", "gateway_call_tool", "gateway_validate_composition",
    ]
    assert ajoutes == ["tout:gateway_validate_composition"]


def test_ce_que_l_instance_a_en_plus_est_garde_et_rien_n_est_retire() -> None:
    instance = load_catalog_text(_catalogue(["gateway_find_tools", "mon_outil"]))
    livre = load_catalog_text(_catalogue(["gateway_find_tools", "gateway_call_tool"]))

    completer_les_meta_outils(instance, livre)

    assert instance.bundles["tout"].meta_tools == ["gateway_find_tools", "mon_outil", "gateway_call_tool"]


def test_un_bundle_absent_de_l_instance_n_est_pas_recree() -> None:
    instance = load_catalog_text(_catalogue(["gateway_find_tools"], bundle="autre"))
    livre = load_catalog_text(_catalogue(["gateway_find_tools", "gateway_call_tool"]))

    assert completer_les_meta_outils(instance, livre) == []
    assert "tout" not in instance.bundles


def test_un_bundle_sans_liste_donne_deja_tous_les_meta_outils() -> None:
    instance = load_catalog_text(_catalogue(None))
    livre = load_catalog_text(_catalogue(["gateway_find_tools"]))

    assert completer_les_meta_outils(instance, livre) == []
    assert instance.bundles["tout"].meta_tools is None


def test_rien_a_ajouter_ne_change_rien() -> None:
    instance = load_catalog_text(_catalogue(["gateway_find_tools"]))
    livre = load_catalog_text(_catalogue(["gateway_find_tools"]))
    assert completer_les_meta_outils(instance, livre) == []
    assert instance.bundles["tout"].meta_tools == ["gateway_find_tools"]


def test_une_instance_qui_demarre_avec_un_ancien_catalogue_annonce_les_outils_du_lot_3(
    reglages: AtelierSettings,
) -> None:
    ancien = _catalogue(["gateway_find_tools", "gateway_call_tool", "gateway_list_compositions"])
    reglages.mcp_dir.mkdir(parents=True, exist_ok=True)
    reglages.gateway_catalog_path.write_text(ancien, encoding="utf-8")

    catalogue = charger_le_catalogue(reglages.gateway_catalog_path)
    annonces = set(catalogue.bundles["tout"].meta_tools or [])

    livres = set(load_catalog_text(LIVRE.read_text(encoding="utf-8")).bundles["tout"].meta_tools or [])
    assert livres <= annonces, f"manquent : {sorted(livres - annonces)}"
    # Le fichier de l'instance n'est pas réécrit : c'est le chargement qui complète.
    assert reglages.gateway_catalog_path.read_text(encoding="utf-8") == ancien
