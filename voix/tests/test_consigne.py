"""La note jointe à chaque phrase dite."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from atelier_voix import consigne


def test_la_note_donne_l_heure_de_paris_et_la_consigne_orale() -> None:
    note = consigne.note(datetime(2026, 1, 5, 23, 4, tzinfo=UTC), None)
    assert note.startswith("Nous sommes le mardi 6 janvier 2026, il est 0 h 04 à Paris.")
    assert "Reçu à la voix : réponds en une à trois phrases, sans liste ni code, en vouvoyant." in note
    assert "WebFetch" in note and "Grep" in note
    assert "Un mot seul peut avoir été mal entendu : avant une action qui ne se défait pas, fais-le confirmer." in note
    assert "la personne" not in note.lower()


def test_la_note_dit_comment_repondre_quand_on_demande_une_liste() -> None:
    """« Sans liste » et « liste les projets » se contredisaient : l'agent a pesé 9 s, puis lu dix-huit noms."""
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), None)
    assert (
        "Si on te demande une liste, dis combien il y en a, cites-en trois et propose la suite : c'est la réponse "
        "attendue, même si on demande tout." in note
    )


def test_la_note_demande_de_chercher_ce_qui_a_ete_fait() -> None:
    """« Je n'ai pas d'historique », a-t-il répondu à la voix, sans rien consulter."""
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), None)
    assert "atelier_conversations" in note
    assert "atelier_journal" not in note, "l'Assistant d'un projet ne l'a pas"


def test_la_note_dit_quoi_faire_d_une_phrase_sans_rapport() -> None:
    """Une voix captée dans la pièce : l'agent y répondait en redisant tout ce qu'il venait de dire."""
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), None)
    assert "dis seulement que tu n'as pas compris, sans rien répéter" in note
    assert "n'a pas de sens" in note, "changer de sujet n'est pas un bruit"


def test_la_note_dit_que_seul_le_debut_a_ete_entendu() -> None:
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), None, debut="Trois points.")
    assert note.endswith(
        "La personne n'a entendu que le début, jusqu'à : « Trois points. ». La voix lui a demandé si elle veut la suite : "
        "un oui répond à cela, pas à une question qu'elle n'a pas entendue."
    )


def test_la_note_dit_la_question_qui_n_a_pas_ete_entendue() -> None:
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), "", non_dite="Je lance les essais ?")
    assert note.endswith(
        "Elle parlait déjà quand tu as écrit « Je lance les essais ? » : elle ne l'a pas entendu, et son message "
        "n'y répond pas."
    )


def test_la_note_suit_l_heure_d_ete() -> None:
    assert "il est 14 h 00 à Paris" in consigne.note(datetime(2026, 7, 1, 12, 0, tzinfo=UTC), None)


@pytest.mark.parametrize(
    ("entendu", "attendu"),
    [
        ("Le toit est posé.", "Ton travail est fait ; la personne a entendu jusqu'à : « Le toit est posé. »"),
        ("", "Ton travail est fait ; la personne n'a peut-être pas entendu ta réponse."),
    ],
)
def test_la_note_dit_jusqu_ou_la_personne_a_entendu(entendu: str, attendu: str) -> None:
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), entendu)
    assert attendu in note
    assert len(note) < 2000


@pytest.mark.parametrize(
    ("entendu", "attendu"),
    [
        ("Je regarde.", "Ton travail n'a pas été arrêté ; la personne a entendu jusqu'à : « Je regarde. »"),
        ("", "Ton travail n'a pas été arrêté ; la personne n'a peut-être pas entendu ta réponse."),
    ],
)
def test_la_note_ne_dit_pas_fait_un_travail_en_cours(entendu: str, attendu: str) -> None:
    note = consigne.note(datetime(2026, 1, 5, tzinfo=UTC), entendu, en_cours=True)
    assert attendu in note
    assert "est fait" not in note


def test_la_note_du_telephone_ne_change_que_le_debut_de_l_oral() -> None:
    quand = datetime(2026, 1, 5, tzinfo=UTC)
    page = consigne.note(quand, "Le toit est posé.")
    telephone = consigne.note(quand, "Le toit est posé.", au_telephone=True)
    assert telephone == page.replace(
        "Reçu à la voix : réponds en une à trois phrases, sans liste ni code, en vouvoyant.",
        "Reçu au téléphone : la personne t'entend et n'a pas l'écran sous les yeux. Réponds en une à trois phrases, "
        "sans liste ni code, en vouvoyant.",
    )
    assert telephone != page
