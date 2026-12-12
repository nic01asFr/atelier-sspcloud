"""L'Atelier de la personne, versionné : un état par changement, jamais un secret, un retour possible."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.atelier import instance_git
from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE, contexte_interface
from mcp_gateway.atelier.ui_settings import load_ui_settings, save_ui_settings

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git absent")


@pytest.fixture(autouse=True)
def _actif(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_INSTANCE_GIT", "1")


def test_un_etat_par_changement_et_rien_sans_changement(reglages) -> None:  # noqa: ANN001
    reglages.ensure_dirs()
    save_ui_settings(reglages, {"theme": "sombre"})
    premier = instance_git.noter(reglages, "Réglage de l'affichage", acteur="personne")
    assert premier
    assert instance_git.noter(reglages, "Rien n'a changé") == ""
    save_ui_settings(reglages, {"theme": "clair"})
    assert instance_git.noter(reglages, "Autre affichage")
    liste = instance_git.historique(reglages)
    assert [c["motif"] for c in liste] == ["Autre affichage", "Réglage de l'affichage"]
    assert liste[1]["acteur"] == "personne" and instance_git.UI in liste[1]["fichiers"]


def test_aucune_cle_ne_peut_entrer(reglages) -> None:  # noqa: ANN001
    reglages.ensure_dirs()
    reglages.secrets_dir.mkdir(parents=True, exist_ok=True)
    (reglages.secrets_dir / "fournisseurs.json").write_text(json.dumps(
        {"albert2": {"nom": "Albert 2", "base_url": "https://x/v1", "outils_natifs": ["m"],
                     "cle": "sk-" "ABCDEFGHIJKLMNOPQRSTUVWX", "authorization": "Bearer abcdefghijklmnopqrstuvwxyz"}}))
    assert instance_git.noter(reglages, "Fournisseur")
    exporte = (instance_git.dossier(reglages) / instance_git.FOURNISSEURS).read_text()
    assert "sk-" not in exporte and "Bearer" not in exporte and "Albert 2" in exporte


def test_un_motif_de_jeton_malgre_tout_bloque_le_commit(reglages) -> None:  # noqa: ANN001
    reglages.ensure_dirs()
    assert instance_git.noter(reglages, "Départ", acteur="") is not None
    # Un champ libre de l'affichage qui contiendrait un jeton : la liste blanche ne l'attrape pas, le contrôle si.
    save_ui_settings(reglages, {"note": "ghp_" + "a" * 30})
    assert instance_git.noter(reglages, "Jeton collé par erreur") == ""
    assert all("ghp_" not in (instance_git.contenu_a(reglages, c["commit"], instance_git.UI) or "")
               for c in instance_git.historique(reglages))


def test_le_garde_fou_coupe_tout(reglages, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setenv("ATELIER_INSTANCE_GIT", "0")
    reglages.ensure_dirs()
    save_ui_settings(reglages, {"theme": "sombre"})
    assert instance_git.noter(reglages, "x") == ""
    assert not instance_git.dossier(reglages).exists()


def _executer(atelier: Any, nom: str, args: dict[str, Any]) -> Any:
    # La personne, par l'interface : c'est elle qui voit l'aperçu et dit « Oui ».
    ctx = contexte_interface()
    return asyncio.run(atelier.app.state.commandes.executer(nom, args, ctx))


def test_revenir_en_arriere_montre_puis_remet_et_s_annule(atelier) -> None:  # noqa: ANN001
    s = atelier.app.state.settings
    save_ui_settings(s, {"theme": "sombre"})
    ancien = instance_git.noter(s, "Affichage sombre")
    save_ui_settings(s, {"theme": "clair"})
    instance_git.noter(s, "Affichage clair")

    apercu = _executer(atelier, "atelier_instance_restaurer", {"commit": ancien})
    assert apercu.statut == "apercu", apercu.charge
    montre = apercu.charge["apercu"]["difference"]
    assert "Fichier : reglages/ui.json" in montre and '+  "theme": "sombre"' in montre and "diff --git" not in montre
    assert load_ui_settings(s)["theme"] == "clair", "l'aperçu n'a rien changé"

    jeton = apercu.charge["confirmation"]
    fait = asyncio.run(atelier.app.state.commandes.confirmer(jeton, contexte_interface()))
    assert fait.statut == FAIT, fait.charge
    assert load_ui_settings(s)["theme"] == "sombre"
    assert fait.charge["etat_avant"], "l'état d'avant est gardé"

    retour = _executer(atelier, "atelier_instance_restaurer", {"commit": fait.charge["etat_avant"]})
    assert retour.statut == "apercu"


def test_un_commit_inconnu_est_refuse(atelier) -> None:  # noqa: ANN001
    assert _executer(atelier, "atelier_instance_restaurer", {"commit": "deadbeef"}).statut == REFUSE
    assert _executer(atelier, "atelier_instance_restaurer", {"commit": "../../x"}).statut == REFUSE


def test_une_commande_qui_change_la_configuration_laisse_un_etat(atelier) -> None:  # noqa: ANN001
    s = atelier.app.state.settings
    racine = s.projects_dir / "demo"
    racine.mkdir(parents=True)
    r = _executer(atelier, "atelier_projet_ranger", {"projet": "demo"})
    assert r.statut == FAIT, r.charge
    motifs = [c["motif"] for c in instance_git.historique(s)]
    assert "atelier_projet_ranger" in motifs
    index = json.loads((instance_git.dossier(s) / instance_git.PROJETS).read_text())
    assert {"slug": "demo", "range": True} .items() <= next(p for p in index["projets"] if p["slug"] == "demo").items()
