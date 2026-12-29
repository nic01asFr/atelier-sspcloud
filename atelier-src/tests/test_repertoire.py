"""Le répertoire des Assistants : retrouver un projet par son nom, même mal transcrit, ou par ce qu'il fait."""

from __future__ import annotations

import json
from typing import Any, Iterator

import pytest

from mcp_gateway.atelier import assistant_projet
from mcp_gateway.atelier.commandes.repertoire import NOM, SANS_RESUME, chercher
from mcp_gateway.atelier.identite_wikichat import adresse_de_l_assistant
from test_carte import (  # noqa: F401
    atelier,
    atelier_sans_wikichat,
    cartographie_du_contrat,
    commande,
    peupler,
    porteur,
    voisins,
)


def _projet(slug: str, titre: str, *, jour: int = 1, **champs: Any) -> dict[str, Any]:
    propre = champs.pop("propre", None)
    range_ = champs.pop("range_", False)
    return {
        "id": slug, "type": "projet", "nom": slug, "titre": None, "description": None, "but": None, "axes": [],
        "etat": None,
        **champs,
        "atelier": {"type": "code", "titre": titre, "range": range_, "description": propre, "a_valider": 0,
                    "derniere_activite": f"2026-12-{jour:02d}T10:00:00Z"},
    }


PROJETS = [
    _projet("projet-sans-nom-2", "BigMoteur", jour=9),
    _projet("restauration", "Restauration", description="Rebâtir une façade en trois dimensions.", but="Une maquette juste."),
    _projet("graphorezo-atlas-dessine", "Graphorezo Atlas dessiné", axes=["graphes", "cartes"]),
    _projet("vues-du-ciel", "Vues du ciel", propre="Comparer des panoramas de rue.", description="ancien texte"),
    _projet("atelier-local", "Atelier local"),
    _projet("atelier-local-2", "Atelier local 2"),
    _projet("jardin", "Jardin partagé", etat={"tete": ["# État", "", "Plan des semis fini."], "a_decider": 3}),
    _projet("comptes", "Comptes de la maison"),
    _projet("meteo", "Station météo"),
    _projet("vieux", "Vieux moteur", range_=True),
]


def _carte(projets: list[dict[str, Any]] = PROJETS, wikichat: str = "ok") -> dict[str, Any]:
    hors = {"id": "hors", "type": "projet", "nom": "hors", "atelier": None}
    general = _projet("wikichat-memory", "Assistant")
    general["atelier"]["type"] = "assistant"
    return {"noeuds": [*projets, hors, general], "sources": {"wikichat": {"etat": wikichat}}}


def _slugs(recherche: str, **k: Any) -> list[str]:
    return [f["projet"] for f in chercher(_carte(**k), recherche)["fiches"]]


@pytest.mark.parametrize(
    "dit, attendu",
    [
        ("BigMoteur", "projet-sans-nom-2"),
        ("big moteur", "projet-sans-nom-2"),
        ("l'assistant de big moteur", "projet-sans-nom-2"),
        ("bigue moteur", "projet-sans-nom-2"),
        ("réstauration", "restauration"),
        ("Assistant Restauration", "restauration"),
        ("passe-moi restoration", "restauration"),
        ("grafo rézo", "graphorezo-atlas-dessine"),
        ("projet-sans-nom-2", "projet-sans-nom-2"),
        ("celui sur les panoramas", "vues-du-ciel"),
        ("la façade en trois dimensions", "restauration"),
        ("les semis", "jardin"),
        ("station meteo", "meteo"),
    ],
)
def test_trouve_ce_que_la_personne_a_dit(dit: str, attendu: str) -> None:
    reponse = chercher(_carte(), dit)
    assert reponse["fiches"][0]["projet"] == attendu
    assert reponse["a_preciser"] is False


def test_deux_candidats_se_disent() -> None:
    reponse = chercher(_carte(), "atelier local")
    assert {f["projet"] for f in reponse["fiches"][:2]} == {"atelier-local", "atelier-local-2"}
    assert reponse["a_preciser"] is True
    # Elle répond « Atelier local » : chercher encore rendrait la même question.
    assert "ne relance pas la recherche" in reponse["suite"]
    reponse = chercher(_carte(), "atelier local 2")
    assert (reponse["fiches"][0]["projet"], reponse["a_preciser"]) == ("atelier-local-2", False)


def test_une_reponse_nette_dit_qui_ouvre() -> None:
    """Vu le 28/12 avec Qwen 4 : « je vous le passe », l'adresse technique, et une seconde recherche pour rien."""
    suite = chercher(_carte(), "bigmoteur")["suite"]
    assert "« Ouvrir »" in suite and "c'est elle qui l'ouvre" in suite
    assert "ne lui donne pas l'adresse" in suite
    assert "ne relance pas la recherche" in suite


@pytest.mark.parametrize("dit", ["xylophone", "assistant", "le projet", "?!"])
def test_rien_ne_ressemble_se_dit(dit: str) -> None:
    reponse = chercher(_carte(), dit)
    assert reponse["fiches"] == [] and reponse["total"] == 9 and reponse["a_preciser"] is False
    assert "sans `recherche`" in reponse["suite"]


def test_une_fiche_complete() -> None:
    fiche = chercher(_carte(), "bigmoteur", ouverts={"projet-sans-nom-2"})["fiches"][0]
    assert fiche == {
        "projet": "projet-sans-nom-2",
        "titre": "BigMoteur",
        "nom": "Assistant BigMoteur",
        "resume": SANS_RESUME,
        "source_du_resume": "",
        "themes": [],
        "derniere_activite": "2026-12-09T10:00:00Z",
        "attend": 0,
        "assistant": "ouvert",
        "adresse": adresse_de_l_assistant("projet-sans-nom-2"),
    }


@pytest.mark.parametrize(
    "dit, resume, source",
    [
        ("vues du ciel", "Comparer des panoramas de rue.", "atelier"),
        ("restauration", "Une maquette juste. Rebâtir une façade en trois dimensions.", "wikichat"),
        ("jardin", "Plan des semis fini.", "etat"),
        ("comptes", SANS_RESUME, ""),
    ],
)
def test_ordre_des_sources(dit: str, resume: str, source: str) -> None:
    fiche = chercher(_carte(), dit)["fiches"][0]
    assert (fiche["resume"], fiche["source_du_resume"], fiche["assistant"]) == (resume, source, "a_ouvrir")


def test_ce_qui_attend_la_personne_se_compte() -> None:
    projet = _projet("jardin", "Jardin", etat={"tete": [], "a_decider": 3})
    projet["atelier"]["a_valider"] = 2
    assert chercher(_carte([projet]), "jardin")["fiches"][0]["attend"] == 5


def test_un_resume_long_est_coupe() -> None:
    fiche = chercher(_carte([_projet("long", "Long", propre="mot " * 400)]), "long")["fiches"][0]
    assert len(fiche["resume"]) <= 300


def test_cinq_au_plus_et_jamais_un_projet_range() -> None:
    assert "vieux" not in _slugs("vieux moteur") and "vieux" not in _slugs("")
    beaucoup = [_projet(f"carte-{i}", f"Carte {i}") for i in range(9)]
    reponse = chercher(_carte(beaucoup), "carte")
    assert len(reponse["fiches"]) == 5 and reponse["a_preciser"] is True


def test_sans_recherche_tous_en_forme_courte() -> None:
    projets = [_projet(f"un-projet-au-nom-assez-long-{i}", f"Un projet au nom assez long {i}", jour=i % 28 + 1,
                       description="x" * 500) for i in range(40)]
    reponse = chercher(_carte(projets), "")
    assert len(reponse["fiches"]) == reponse["total"] == 40
    assert len(json.dumps(reponse, ensure_ascii=False)) <= 6000
    assert "resume" not in reponse["fiches"][0]
    assert reponse["fiches"][0]["projet"].endswith("-27")  # le plus récent d'abord


def test_ni_l_assistant_general_ni_un_dossier_hors_de_l_atelier() -> None:
    assert not {"hors", "wikichat-memory"} & set(_slugs(""))


def test_sans_wikichat_il_reste_servi_et_le_dit() -> None:
    reponse = chercher(_carte(wikichat="absent"), "big moteur")
    assert reponse["fiches"][0]["projet"] == "projet-sans-nom-2"
    assert "wikichat" in reponse["avertissement"]
    assert "avertissement" not in chercher(_carte(), "big moteur")


# ── Par la vraie porte ──────────────────────────────────────────────────


def test_la_commande_lit_la_vraie_carte(atelier: Any, voisins: Any) -> None:  # noqa: F811
    voisins[0].reponses["/api/cartographie"] = (200, cartographie_du_contrat())
    peupler(atelier)
    charge = commande(atelier, NOM, recherche="lecteur grist")["resultat"]
    fiche = charge["fiches"][0]
    assert (fiche["projet"], fiche["assistant"], fiche["attend"]) == ("lecteur-grist", "a_ouvrir", 3)
    assert fiche["source_du_resume"]
    assistant_projet.ouvrir(atelier.app.state.store, "lecteur-grist")
    assert commande(atelier, NOM, recherche="lecteur")["resultat"]["fiches"][0]["assistant"] == "ouvert"


def test_la_description_de_la_personne_passe_avant_celle_de_wikichat(atelier: Any, voisins: Any) -> None:  # noqa: F811
    voisins[0].reponses["/api/cartographie"] = (200, cartographie_du_contrat())
    peupler(atelier)
    commande(atelier, "atelier_projet_modifier", projet="lecteur-grist", description="Lire des tableaux au téléphone.")
    fiche = commande(atelier, NOM, recherche="tableaux au téléphone")["resultat"]["fiches"][0]
    assert (fiche["resume"], fiche["source_du_resume"]) == ("Lire des tableaux au téléphone.", "atelier")


def test_la_vraie_porte_sans_wikichat(atelier_sans_wikichat: Any) -> None:  # noqa: F811
    commande(atelier_sans_wikichat, "atelier_projet_creer", titre="Lecteur", slug="lecteur")
    charge = commande(atelier_sans_wikichat, NOM)["resultat"]
    assert "lecteur" in [f["projet"] for f in charge["fiches"]] and "avertissement" in charge


def test_les_assistants_l_ont_un_agent_code_non(atelier: Any) -> None:  # noqa: F811
    peupler(atelier)
    store = atelier.app.state.store
    projet = assistant_projet.ouvrir(store, "lecteur-grist").session_id
    general, code = store.create(kind="assistant").session_id, store.create(slug="lecteur-grist", kind="code").session_id

    def appel(conversation: str) -> dict[str, Any]:
        return atelier.post(
            f"/v1/commandes/{NOM}", json={"arguments": {"recherche": "lecteur"}},
            headers={**porteur(atelier), "X-Atelier-Conversation": conversation},
        ).json()

    assert appel(projet)["statut"] == appel(general)["statut"] == "fait"
    assert appel(code)["statut"] == "refus"
