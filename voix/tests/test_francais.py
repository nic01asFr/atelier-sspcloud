"""Les deux questions posées à un texte transcrit : est-ce du français, la phrase est-elle en suspens ?"""

from __future__ import annotations

import pytest

from atelier_voix import francais


@pytest.mark.parametrize(
    "texte",
    [
        "oui",
        "OK",
        "stop",
        "Non, arrête.",
        "Ouvre le projet Green Field.",
        "Peux-tu relancer les essais du dépôt ?",
        "La valeur de π est connue.",
        "Big data for everyone",
        "the end",
        # Un mot partagé avec le français suffit, même dans une phrase étrangère : le doute profite à la phrase.
        "Non so che cosa sono",
        "Merci beaucoup",
        "",
    ],
)
def test_texte_plausible(texte):
    # « Big data for everyone » : un seul mot-outil étranger, donc un doute, donc accepté.
    assert francais.est_plausible(texte)


@pytest.mark.parametrize(
    "texte",
    [
        "Стоп",
        "Ну",
        "こんにちは",
        "Nie wiem co to jest",
        "What is the weather like",
        "Ich weiß das nicht mehr",
        "Pero esto es para los niños",
        "Che cosa è questo",
        "Eu não sei onde você está",
    ],
)
def test_texte_etranger(texte):
    assert not francais.est_plausible(texte)


@pytest.mark.parametrize("texte", ["What?", "what", " What… "])
def test_what_seul_est_incompris(texte: str) -> None:
    """« Quoi ? » mal lu : un « Oui. » à sa place répondrait à la question de l'agent."""
    assert not francais.est_plausible(texte)


@pytest.mark.parametrize("texte", ["we", "Way.", "What time", "Oui, what?"])
def test_les_autres_mots_restent_entendus(texte: str) -> None:
    assert francais.est_plausible(texte)


@pytest.mark.parametrize(
    "texte",
    [
        "je pars parce que",
        "Ouvre le fichier et",
        "Je voudrais de",
        "Il est parti à...",
        "Regarde dans le,",
        "Attends, euh…",
        "Je cherche la documentation de l'",
    ],
)
def test_phrase_en_suspens(texte):
    assert francais.reste_en_suspens(texte)


@pytest.mark.parametrize(
    "texte",
    [
        "Ouvre le fichier.",
        "oui",
        "La salade",
        "Elle est grande",
        "Et voilà",
        "Tu viens ?",
        "",
        "Ouvre-le",
        "Ferme-la.",
        "Montre-les !",
    ],
)
def test_phrase_complete(texte):
    assert not francais.reste_en_suspens(texte)


@pytest.mark.parametrize("texte", ["Mm.", "Euh.", "euh... hum", "Hmm", "Heu, mmh.", "Euuuh", "Hm."])
def test_une_hesitation(texte: str) -> None:
    assert francais.est_une_hesitation(texte)


@pytest.mark.parametrize("texte", ["Oui.", "Euh oui.", "Hume.", "Ah.", "eu", "M.", "Mm, non", "eux", ""])
def test_ce_qui_n_est_pas_une_hesitation(texte: str) -> None:
    assert not francais.est_une_hesitation(texte)


@pytest.mark.parametrize(
    "lu, dit",
    [("we", "Oui."), ("Way.", "Oui."), ("No", "Non."), (" no… ", "Non."), ("Top !", "Stop.")],
)
def test_mot_seul(lu: str, dit: str) -> None:
    assert francais.mot_seul(lu) == dit


@pytest.mark.parametrize("texte", ["Oui.", "stop", "No, attends.", "What?", "What time", "Au top", "Topo.", "", "..."])
def test_mot_seul_ne_touche_a_rien_d_autre(texte: str) -> None:
    assert francais.mot_seul(texte) == texte


@pytest.mark.parametrize("texte", ["Allô ?", "allo allo", "Allô, oui.", "ALLÔ !", "Allo\u0302", "Oui, allô ?", "allô-allô…"])
def test_un_allo(texte: str) -> None:
    assert francais.est_un_allo(texte)


@pytest.mark.parametrize("texte", ["Oui.", "Allô, où en est le toit ?", "Allons", "", "?", "Allô non"])
def test_ce_qui_n_est_pas_un_allo(texte: str) -> None:
    assert not francais.est_un_allo(texte)
