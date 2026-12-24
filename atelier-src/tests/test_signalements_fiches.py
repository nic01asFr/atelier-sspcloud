"""Le registre des signalements : une fiche par problème, jamais de perte, jamais de mélange."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.atelier.signalements import ECARTEE, NOUVELLE, ErreurDeSignalement, RegistreDesSignalements


@pytest.fixture()
def registre(tmp_path: Path) -> RegistreDesSignalements:
    return RegistreDesSignalements(tmp_path / "signalements")


def _bug(registre: RegistreDesSignalements, **champs: Any) -> Any:
    valeurs: dict[str, Any] = {
        "genre": "bug",
        "resume": "Montrer une création échoue après un redémarrage",
        "attendu": "La création s'ouvre dans le panneau",
        "obtenu": "Erreur 502 sur /home/a/x (id 3f9a2b1c)",
        "outil": "atelier_montrer",
    }
    return registre.signaler(**{**valeurs, **champs})


def test_un_signalement_ouvre_une_fiche(registre: RegistreDesSignalements) -> None:
    fiche, neuve = _bug(registre, projet="demo", conversation="c1", acteur="conversation:c1", commit="abc")
    assert neuve and re.fullmatch(r"sg-\d{8}-[0-9a-f]{8}", fiche.id)
    assert (fiche.etat, fiche.total, len(fiche.occurrences)) == (NOUVELLE, 1, 1)
    assert fiche.occurrences[0]["projet"] == "demo" and fiche.occurrences[0]["commit"] == "abc"
    assert registre.lire(fiche.id) == fiche


def test_la_meme_erreur_au_detail_pres_compte_une_occurrence(registre: RegistreDesSignalements) -> None:
    premiere, _ = _bug(registre)
    seconde, neuve = _bug(
        registre, resume="Tout autre phrase sans rapport", obtenu="erreur 504 sur /home/b/y (id 77ab01cd)"
    )
    assert not neuve and seconde.id == premiere.id and seconde.total == 2
    # Les mots du second restent : le tri doit pouvoir séparer ce qui a été rapproché à tort.
    assert seconde.occurrences[-1]["resume"] == "Tout autre phrase sans rapport"
    assert len(registre.lister()) == 1


def test_des_resumes_proches_sur_le_meme_outil_se_regroupent(registre: RegistreDesSignalements) -> None:
    premiere, _ = _bug(registre)
    seconde, neuve = _bug(
        registre, resume="Après un redémarrage, montrer la création échoue", obtenu="rien ne s'affiche"
    )
    assert not neuve and seconde.id == premiere.id


def test_deux_outils_differents_font_deux_fiches(registre: RegistreDesSignalements) -> None:
    _bug(registre, resume="Service : ne répond pas après redémarrage", obtenu="aucune réponse")
    _, neuve = _bug(
        registre, resume="Service : ne répond pas après redémarrage", obtenu="aucune réponse", outil="atelier_rappel"
    )
    assert neuve and len(registre.lister()) == 2


def test_un_bug_et_une_evolution_ne_se_melangent_pas(registre: RegistreDesSignalements) -> None:
    _bug(registre)
    assert _bug(registre, genre="evolution")[1]
    assert [f.genre for f in registre.lister(genre="evolution")] == ["evolution"]


def test_un_texte_trop_long_est_coupe_pas_refuse(registre: RegistreDesSignalements) -> None:
    fiche, _ = _bug(registre, resume="mot " * 500, obtenu="Traceback " * 5000)
    assert len(fiche.resume) <= 201 and fiche.resume.endswith("…")
    assert len(fiche.obtenu) <= 2010 and "[…]" in fiche.obtenu


def test_une_longue_trace_garde_son_erreur_qui_est_a_la_fin(registre: RegistreDesSignalements) -> None:
    trace = 'Traceback (most recent call last):\n' + '  File "a.py", line 12, in f\n    appel()\n' * 200
    fiche, _ = _bug(registre, obtenu=trace + "KeyError: 'projet'")
    assert fiche.obtenu.startswith("Traceback") and fiche.obtenu.endswith("KeyError: 'projet'")
    assert _bug(registre, resume="Autre chose casse ici", obtenu=trace + "ZeroDivisionError: division by zero")[1]


@pytest.mark.parametrize(
    "genre, un, deux",
    [
        ("evolution", "Pouvoir exporter un projet en zip", "Pouvoir exporter un projet en pdf"),
        ("bug", "Le panneau reste vide après redémarrage", "Le panneau reste noir après redémarrage"),
        ("bug", "Le port 8787 ne répond pas", "Le port 8788 ne répond pas"),
    ],
)
def test_un_seul_mot_different_fait_deux_fiches(registre: RegistreDesSignalements, genre: str, un: str, deux: str) -> None:
    """Une fiche de trop se regroupe au tri ; une demande fondue dans une autre est perdue."""
    _bug(registre, genre=genre, resume=un, obtenu=f"premier constat pour {un}", outil="")
    assert _bug(registre, genre=genre, resume=deux, obtenu="second constat sans aucun rapport", outil="")[1]


def test_deux_evolutions_au_meme_constat_restent_deux(registre: RegistreDesSignalements) -> None:
    constat = "aujourd'hui il faut tout faire à la main"
    _bug(registre, genre="evolution", resume="Trier les créations", obtenu=constat, outil="")
    assert _bug(registre, genre="evolution", resume="Dupliquer un projet", obtenu=constat, outil="")[1]


def test_une_occurrence_garde_tous_ses_mots(registre: RegistreDesSignalements) -> None:
    _bug(registre)
    fiche, neuve = _bug(registre, resume="Dit autrement", attendu="autre attente", contexte="autre contexte")
    assert not neuve
    derniere = fiche.occurrences[-1]
    assert (derniere["resume"], derniere["attendu"], derniere["contexte"]) == ("Dit autrement", "autre attente", "autre contexte")


@pytest.mark.parametrize("champs", [{"genre": "panne"}, {"resume": "  "}, {"attendu": ""}, {"obtenu": "\n"}])
def test_un_genre_inconnu_ou_un_texte_vide_est_refuse(registre: RegistreDesSignalements, champs: dict[str, str]) -> None:
    with pytest.raises(ErreurDeSignalement):
        _bug(registre, **champs)
    assert registre.lister() == []


@pytest.mark.parametrize("contenu", ["{", "[]", '{"id": "sg-20261224-00000000"}', '{"occurrences": 3}', None])
def test_un_fichier_abime_n_empeche_rien(registre: RegistreDesSignalements, contenu: str | None) -> None:
    fiche, _ = _bug(registre)
    if contenu is None:  # une fiche entière, dont seule une occurrence n'en est pas une
        contenu = json.dumps({**fiche.to_dict(), "id": "sg-20261224-00000000", "occurrences": ["x"]})
    (registre.dossier / "sg-20261224-00000000.json").write_text(contenu, encoding="utf-8")
    assert [f.id for f in registre.lister()] == [fiche.id]
    assert registre.lire("sg-20261224-00000000") is None
    assert _bug(registre)[0].total == 2


def test_une_fiche_ecartee_ne_reprend_que_la_meme_erreur(registre: RegistreDesSignalements) -> None:
    fiche, _ = _bug(registre)
    assert registre.ecarter(fiche.id, "voulu").etat == ECARTEE
    meme, neuve = _bug(registre)
    assert not neuve and (meme.id, meme.etat, meme.motif, meme.total) == (fiche.id, ECARTEE, "voulu", 2)
    assert _bug(registre, obtenu="une tout autre erreur")[1], "un résumé proche ne suffit pas à taire un problème"
    assert registre.rouvrir(fiche.id).etat == NOUVELLE and registre.lire(fiche.id).motif == ""


def test_bloquant_reste_vrai_une_fois_dit_et_passe_devant(registre: RegistreDesSignalements) -> None:
    fiche, _ = _bug(registre, bloquant=True)
    assert _bug(registre, bloquant=False)[0].bloquant
    autre, _ = _bug(registre, outil="atelier_rappel")
    assert [f.id for f in registre.lister()] == [fiche.id, autre.id]


def test_vingt_occurrences_gardees_toutes_comptees(registre: RegistreDesSignalements) -> None:
    for i in range(25):
        fiche, _ = _bug(registre, conversation=f"c{i}")
    assert (fiche.total, len(fiche.occurrences)) == (25, 20)
    assert fiche.occurrences[-1]["conversation"] == "c24"


def test_deux_depots_simultanes_font_une_fiche(registre: RegistreDesSignalements) -> None:
    with ThreadPoolExecutor(8) as fils:
        list(fils.map(lambda _: _bug(registre), range(8)))
    assert [f.total for f in registre.lister()] == [8]
    assert not list(registre.dossier.glob("*.tmp"))


@pytest.mark.parametrize("identifiant", ["../../x", "", "sg-1", "sg-20261224-abcdef0g"])
def test_un_identifiant_forge_ne_sort_pas_du_dossier(registre: RegistreDesSignalements, identifiant: str) -> None:
    assert registre.lire(identifiant) is None
    with pytest.raises(ErreurDeSignalement):
        registre.ecarter(identifiant, "x")
