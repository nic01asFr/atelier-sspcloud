"""Le délai d'attente d'une permission se mesure (D-58, lot 2).

Avant : les fichiers répondus disparaissaient de `decisions/` et le journal ne gardait ni
l'outil, ni le projet, ni le délai. Maintenant une question réglée laisse une ligne au journal
unique, sans jamais garder les arguments de l'outil.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mcp_gateway.atelier.decisions import Demande, RegistreDesDecisions, reponse_autorisee, reponse_refusee


def _demande(rid: str = "r1", il_y_a_s: float = 0.0, **kw) -> Demande:
    posee = (datetime.now(timezone.utc) - timedelta(seconds=il_y_a_s)).isoformat()
    base = dict(request_id=rid, session_id="s1", outil="Bash", arguments={"command": "curl -H 'Authorization: SECRET' x"}, posee_le=posee)
    return Demande(**{**base, **kw})


@pytest.fixture()
def registre(tmp_path: Path):
    r = RegistreDesDecisions(tmp_path / "decisions")
    r.notes: list[tuple[Demande, str, float]] = []
    r.au_reglement = lambda d, issue, delai: r.notes.append((d, issue, delai))
    return r


def test_une_permission_accordee_laisse_son_delai(registre) -> None:
    registre.poser(_demande(il_y_a_s=42))
    registre.repondre("r1", reponse_autorisee())
    registre.clore("r1")
    (demande, issue, delai), = registre.notes
    assert issue == "accordee" and demande.outil == "Bash" and 41 <= delai <= 50


def test_une_permission_refusee_se_lit_dans_la_reponse(registre) -> None:
    registre.poser(_demande())
    registre.repondre("r1", reponse_refusee("non"))
    registre.clore("r1")
    assert registre.notes[0][1] == "refusee"


def test_un_tour_abandonne_sans_reponse_est_note_abandonne(registre) -> None:
    registre.poser(_demande(session_id="s9"))
    assert registre.abandonner("s9") == 1
    assert registre.notes[0][1] == "abandonnee"


def test_une_question_en_veille_repondue_plus_tard_garde_son_vrai_delai(registre) -> None:
    """C'est le cas qui comptait (86 demandes sans réponse, âge médian 14 jours) : la trace seule porte la date."""
    registre.poser(_demande(il_y_a_s=3 * 24 * 3600))
    registre.mettre_en_veille("r1")
    registre.clore("r1", issue="accordee")  # ce que fait la route quand plus rien n'attendait
    (demande, issue, delai), = registre.notes
    assert issue == "accordee" and demande.veille and delai >= 3 * 24 * 3600 - 5


def test_une_question_inconnue_ne_note_rien(registre) -> None:
    registre.clore("fantome", issue="refusee")
    assert registre.notes == []


def test_une_date_illisible_ne_note_rien_plutot_que_noter_faux(registre) -> None:
    registre.poser(_demande(posee_le="pas une date"))
    registre.clore("r1", issue="accordee")
    assert registre.notes == []


def test_une_erreur_de_mesure_n_empeche_jamais_de_decider(tmp_path: Path) -> None:
    r = RegistreDesDecisions(tmp_path / "decisions")

    def casse(*_a) -> None:
        raise RuntimeError("journal plein")

    r.au_reglement = casse
    r.poser(_demande())
    r.clore("r1", issue="accordee")  # ne lève pas
    assert r.demande("r1") is None and r.demande_tracee("r1") is None


def test_sans_crochet_le_registre_se_comporte_comme_avant(tmp_path: Path) -> None:
    r = RegistreDesDecisions(tmp_path / "decisions")
    r.poser(_demande())
    r.repondre("r1", reponse_autorisee())
    r.clore("r1")
    assert r.demande("r1") is None


def test_l_application_ecrit_la_ligne_au_journal_unique_sans_les_arguments(atelier) -> None:
    import json

    from mcp_gateway.atelier.commandes.journal import dossier_du_journal

    app = atelier.app
    registre = app.state.harness.decisions
    assert registre.au_reglement is not None, "le journal doit être branché au registre"
    registre.poser(_demande(rid="app1", il_y_a_s=7))
    registre.clore("app1", issue="refusee")
    lignes = [
        json.loads(l)
        for f in dossier_du_journal(app.state.settings.work_dir).glob("*.jsonl")
        for l in f.read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    mesures = [l for l in lignes if l["action"].get("commande") == "permission.reglee"]
    assert len(mesures) == 1
    m = mesures[0]
    assert m["resultat"] == "refusee" and m["objet"] == {"type": "permission", "id": "app1"}
    assert m["action"]["apres"]["outil"] == "Bash" and m["cout"]["secondes"] >= 6
    brut = json.dumps(m)
    assert "SECRET" not in brut and "curl" not in brut
