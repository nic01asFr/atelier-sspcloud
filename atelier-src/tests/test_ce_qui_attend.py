"""Ce qui attend la personne est nommé, projet par projet, et rien n'y manque sans être dit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier.ce_qui_attend import (
    LONGUEUR_TOTALE,
    PAS_LU,
    RIEN,
    points_a_decider,
    relever,
    texte_de_ce_qui_attend,
)
from mcp_gateway.atelier.decisions import Demande

ETAT = """# État — Jardin

Prochaine étape : semer.

## À décider

- **Quelle serre** garder,
  la grande ou la petite ?
- Où mettre l'eau :
  - au nord ;
  - au sud.
- [x] La couleur du portail
- ~~Le nom du jardin~~
- rien

## Demandé à l'Atelier

- un pod
"""


def projet(slug: str, racine: Path, etat: str = "", *, le: str = "2026-12-01", **atelier: Any) -> dict[str, Any]:
    dossier = racine / slug
    dossier.mkdir(parents=True, exist_ok=True)
    if etat:
        (dossier / "ETAT.md").write_text(etat, encoding="utf-8")
    return {"id": slug, "type": "projet", "chemin": str(dossier),
            "atelier": {"titre": slug.capitalize(), "derniere_activite": le, **atelier}}


def carte(*noeuds: dict[str, Any], a_valider: list[dict[str, Any]] | None = None, file: str = "ok") -> dict[str, Any]:
    return {"noeuds": list(noeuds), "a_valider": a_valider or [], "sources": {"a_valider": {"etat": file}}}


def decider(*points: str) -> str:
    return "## À décider\n" + "".join(f"- {p}\n" for p in points)


def travail(slug: str, *commits: str, **apres: Any) -> dict[str, Any]:
    return {"projet": slug, "titre": f"Travail à fusionner : x (agent/{slug})",
            "action": {"commande": "atelier_reparation_fusionner"} if commits else None,
            "detail": {"apres": {"commits": list(commits), "non_commite": False, **apres}}}


def test_un_point_se_lit_en_entier_et_ce_qui_est_tranche_n_y_est_plus() -> None:
    assert points_a_decider(ETAT) == [
        "**Quelle serre** garder, la grande ou la petite ?", "Où mettre l'eau : au nord ; au sud."
    ]


@pytest.mark.parametrize("vide", ["", "# État\n", decider("rien"), decider("Rien à décider pour l'instant."), decider("Aucune décision")])
def test_un_etat_sans_rien_a_decider(vide: str) -> None:
    assert points_a_decider(vide) == []


def test_un_point_qui_commence_par_aucun_reste() -> None:
    assert points_a_decider(decider("Aucune base n'est choisie : laquelle ?")) == ["Aucune base n'est choisie : laquelle ?"]


def test_chaque_projet_est_nomme_avec_son_sujet_le_plus_recent_d_abord(tmp_path: Path) -> None:
    texte = texte_de_ce_qui_attend(carte(
        projet("ancien", tmp_path, decider("Le nom"), le="2026-11-01"),
        projet("jardin", tmp_path, ETAT, le="2026-12-20"),
        projet("calme", tmp_path, decider("rien")),
        a_valider=[travail("ancien", "9185498 Charger les lignes de bus")],
    ))
    lignes = texte.splitlines()[1:]
    assert "2 projets, liste complète" in texte
    assert lignes[0].startswith("- Jardin — à décider : « Quelle serre garder")
    assert lignes[1] == "- Ancien — travail d'un agent à accepter ou à refuser : « Charger les lignes de bus » ; à décider : « Le nom »"
    assert len(lignes) == 2


def test_les_projets_ranges_ou_du_systeme_n_ont_rien_a_faire_decider(tmp_path: Path) -> None:
    assert texte_de_ce_qui_attend(carte(
        projet("vieux", tmp_path, decider("Le nom"), range=True), projet("memoire", tmp_path, decider("Le nom"), systeme=True)
    )) == RIEN


def test_un_agent_arrete_sans_rien_rendre_passe_apres(tmp_path: Path) -> None:
    texte = texte_de_ce_qui_attend(carte(
        projet("jardin", tmp_path, decider("Le nom")), projet("images", tmp_path, range=True),
        a_valider=[travail("images"), travail("jardin")],
    ))
    assert texte.splitlines()[-1] == "- Sans urgence, à ranger : 2 essais d'agents se sont arrêtés sans rien rendre (Images, Jardin)"


def test_une_question_posee_passe_devant(tmp_path: Path) -> None:
    question = Demande("r1", "s1", "AskUserQuestion", {"questions": [{"question": "Bleu ou vert ?"}]})
    accord = Demande("r2", "s2", "Bash", description="Installer le paquet")
    texte = texte_de_ce_qui_attend(
        carte(projet("recent", tmp_path, decider("Le nom"), le="2026-12-20"), projet("jardin", tmp_path)),
        [("jardin", question), ("jardin", accord)],
    )
    assert texte.splitlines()[1] == (
        "- Jardin — un agent pose une question : « Bleu ou vert ? » ; un agent attend un accord : « Installer le paquet »"
    )


def test_ce_qui_n_a_pas_ete_lu_est_dit(tmp_path: Path) -> None:
    assert texte_de_ce_qui_attend(None) == PAS_LU
    assert "n'a pas pu être lue" in texte_de_ce_qui_attend(carte(file="erreur"))


def test_une_longue_liste_reste_bornee_et_nomme_tous_les_projets(tmp_path: Path) -> None:
    noeuds = [projet(f"p{n:02}", tmp_path, decider(*[f"{'mot ' * 60}{k}" for k in range(9)])) for n in range(30)]
    texte = texte_de_ce_qui_attend(carte(*noeuds))
    assert len(texte) < LONGUEUR_TOTALE + 1000
    assert "et 5 de plus" in texte
    assert all(f"P{n:02}" in texte for n in range(30))


def test_le_releve_lit_la_vraie_carte(atelier: TestClient) -> None:
    app = atelier.app
    racine = Path(app.state.projects.create("jardin", title="Jardin").path)
    (racine / "ETAT.md").write_text(ETAT, encoding="utf-8")
    atelier.get("/v1/health")  # la première requête donne sa boucle à l'Atelier
    assert "- Jardin — à décider : « Quelle serre garder" in relever(app)


def test_un_releve_qui_casse_se_dit_et_ne_leve_pas() -> None:
    assert relever(object()) == PAS_LU
