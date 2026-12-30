"""Le contrat voix/1 : ce que le client dit, ce que le service répond."""

from __future__ import annotations

import json

import pytest

from atelier_voix import contrat


def _ouvrir(**champs: object) -> str:
    message = {"type": "ouvrir", "mode": "conversation", "canal": "page", "cadence_sortie": 24000}
    message.update(champs)
    return json.dumps(message)


def test_ouvrir_se_lit() -> None:
    assert contrat.lire(_ouvrir()) == contrat.Ouvrir("conversation", "page", 24000)
    telephone = _ouvrir(mode="dictee", canal="telephone", cadence_sortie=16000)
    assert contrat.lire(telephone) == contrat.Ouvrir("dictee", "telephone", 16000)


def test_les_autres_messages_se_lisent() -> None:
    assert contrat.lire('{"type":"couper"}') == contrat.Couper()
    assert contrat.lire('{"type":"fin_de_parole"}') == contrat.FinDeParole()
    assert contrat.lire('{"type":"fermer"}') == contrat.Fermer()
    joue = contrat.lire('{"type":"joue","actif":true,"generation":3}')
    assert joue == contrat.Joue(actif=True, generation=3)


def test_un_type_inconnu_a_son_propre_code() -> None:
    with pytest.raises(contrat.Refus) as refus:
        contrat.lire('{"type":"image"}')
    assert refus.value.code == "type_inconnu"


@pytest.mark.parametrize(
    "brut",
    [
        "pas du json",
        "[1, 2]",
        "[" * 5000,
        "{}",
        '{"type": 3}',
        '{"type":"joue","actif":1,"generation":0}',
        '{"type":"joue","actif":true,"generation":-1}',
        '{"type":"joue","actif":true,"generation":4294967296}',
        '{"type":"joue","actif":true}',
        _ouvrir(mode="musique"),
        _ouvrir(canal="fax"),
        _ouvrir(cadence_sortie=8000),
        _ouvrir(cadence_sortie=24000.0),
        '{"type":"ouvrir"}',
    ],
)
def test_un_message_mal_forme_est_refuse(brut: str) -> None:
    with pytest.raises(contrat.Refus) as refus:
        contrat.lire(brut)
    assert refus.value.code == "message_invalide"
    assert refus.value.phrase


def test_huit_kilo_octets_au_plus() -> None:
    """La limite se compte en octets, pas en caractères."""
    assert contrat.TAILLE_TEXTE_MAX == 8 * 1024
    juste = '{"type":"couper","x":""}'
    juste = juste.replace('""', '"' + "a" * (8192 - len(juste)) + '"')
    assert contrat.lire(juste) == contrat.Couper()
    for trop in (juste + " ", '{"type":"couper","x":"' + "é" * 4100 + '"}'):
        with pytest.raises(contrat.Refus) as refus:
            contrat.lire(trop)
        assert refus.value.code == "trop_grand"


def test_ce_que_le_service_ecrit() -> None:
    ecrit = contrat.ecrire("erreur", code="occupe", phrase="La voix est déjà utilisée ailleurs")
    assert json.loads(ecrit) == {"type": "erreur", "code": "occupe", "phrase": "La voix est déjà utilisée ailleurs"}
    assert "déjà" in ecrit
    for type_ in ("etat", "texte", "etape", "baisser", "accord_attendu", "vider", "erreur", "ouvert"):
        assert json.loads(contrat.ecrire(type_))["type"] == type_


def test_qui_parle_et_ce_que_porte_une_etape() -> None:
    assert contrat.QUI == ("vous", "assistant")
    etape = contrat.ecrire("etape", texte="Je cherche sur le web.")
    assert json.loads(etape) == {"type": "etape", "texte": "Je cherche sur le web."}


def test_le_service_n_ecrit_que_les_types_du_contrat() -> None:
    with pytest.raises(ValueError):
        contrat.ecrire("etats")


def test_la_trame_de_son_porte_sa_generation() -> None:
    assert contrat.trame(0x01020304, b"\x05\x06") == b"\x04\x03\x02\x01\x05\x06"


def test_l_ouverture_d_un_appel_se_lit_sans_montrer_ses_secrets() -> None:
    message = {"mode": "conversation", "canal": "telephone", "cadence_sortie": 16000, "appel": "a-1"}
    appel = contrat.lire_appel(_ouvrir(**message, billet="b-1", preuve="p-1"))
    assert (appel.appel, appel.billet, appel.preuve, appel.reprise) == ("a-1", "b-1", "p-1", None)
    assert "b-1" not in repr(appel) and "p-1" not in repr(appel)
    reprise = contrat.lire_appel(_ouvrir(**message, reprise="r-1"))
    assert (reprise.billet, reprise.preuve, reprise.reprise) == (None, None, "r-1")
