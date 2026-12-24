"""Les commandes des signalements : un appel suffit, rien de secret ne reste, et tout se défait."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from mcp_gateway.atelier.commandes.catalogue import ERREUR, FAIT, REFUSE, contexte_interface
from mcp_gateway.atelier.commandes.modele import LECTURE, ORIGINE_MCP, Commande, Contexte, Refus

BUG = {
    "genre": "bug",
    "resume": "Montrer une création échoue après un redémarrage",
    "attendu": "La création s'ouvre dans le panneau",
    "obtenu": "Erreur 502 du relais des applications",
    "outil": "atelier_montrer",
}


def _agent(conversation: str = "c1") -> Contexte:
    return Contexte(acteur=f"conversation:{conversation}", origine=ORIGINE_MCP)


def _executer(atelier: Any, nom: str, args: dict[str, Any], ctx: Contexte | None = None) -> Any:
    return asyncio.run(atelier.app.state.commandes.executer(nom, args, ctx or _agent()))


def _fichiers(atelier: Any) -> list[Any]:
    dossier = atelier.app.state.settings.work_dir / ".atelier-etat" / "signalements"
    return sorted(dossier.glob("*.json"))


def test_un_agent_signale_et_reprend(atelier: Any) -> None:
    r = _executer(atelier, "atelier_signaler", {**BUG, "projet": "demo"})
    assert r.statut == FAIT, r.charge
    assert r.charge["deja_connu"] is False and r.charge["occurrences"] == 1 and r.charge["message"]
    assert r.charge["carte"]["annuler"]["inverse"] == "atelier_signalement_ecarter"
    (fichier,) = _fichiers(atelier)
    fiche = json.loads(fichier.read_text(encoding="utf-8"))
    assert fiche["id"] == r.charge["signalement"]
    assert (fiche["occurrences"][0]["conversation"], fiche["occurrences"][0]["projet"]) == ("c1", "demo")


def test_le_projet_vient_de_la_conversation_quand_il_n_est_pas_dit(atelier: Any) -> None:
    fiche = atelier.app.state.store.create(slug="demo", kind="code")
    r = _executer(atelier, "atelier_signaler", BUG, _agent(fiche.session_id))
    assert r.statut == FAIT, r.charge
    assert atelier.app.state.signalements.lire(r.charge["signalement"]).occurrences[0]["projet"] == "demo"


def test_la_deuxieme_fois_est_deja_connue(atelier: Any) -> None:
    premier = _executer(atelier, "atelier_signaler", BUG)
    second = _executer(atelier, "atelier_signaler", BUG, _agent("c2"))
    assert second.charge["signalement"] == premier.charge["signalement"]
    assert second.charge["deja_connu"] is True and second.charge["occurrences"] == 2
    # Annuler une occurrence écarterait le signalement d'un autre.
    assert second.charge["carte"]["annuler"] is None


def test_un_signalement_ecarte_rend_son_motif(atelier: Any) -> None:
    ident = _executer(atelier, "atelier_signaler", BUG).charge["signalement"]
    _executer(atelier, "atelier_signalement_ecarter", {"id": ident, "motif": "voulu"}, contexte_interface())
    r = _executer(atelier, "atelier_signaler", BUG)
    assert (r.charge["etat"], r.charge["motif"]) == ("ecartee", "voulu")


def test_le_onzieme_signalement_du_jour_est_refuse(atelier: Any) -> None:
    for _ in range(10):
        assert _executer(atelier, "atelier_signaler", BUG).statut == FAIT
    refuse = _executer(atelier, "atelier_signaler", BUG)
    assert refuse.statut == REFUSE and "10" in refuse.charge["erreur"]
    assert _executer(atelier, "atelier_signaler", BUG, _agent("c2")).statut == FAIT
    for _ in range(12):
        assert _executer(atelier, "atelier_signaler", BUG, contexte_interface()).statut == FAIT


@pytest.mark.parametrize("champs", [{"genre": "panne"}, {"resume": ""}, {"attendu": "  "}, {"obtenu": 3}])
def test_un_signalement_incomplet_est_refuse_et_dit_quoi(atelier: Any, champs: dict[str, Any]) -> None:
    r = _executer(atelier, "atelier_signaler", {**BUG, **champs})
    assert r.statut == REFUSE and next(iter(champs)) in r.charge["erreur"]
    assert _fichiers(atelier) == []


def test_un_secret_ne_reste_nulle_part(atelier: Any, cle_du_proprietaire: str) -> None:
    r = _executer(
        atelier,
        "atelier_signaler",
        {**BUG, "resume": f"Refus avec {cle_du_proprietaire}", "obtenu": f"401 pour {cle_du_proprietaire}",
         "contexte": cle_du_proprietaire, "outil": f"x {cle_du_proprietaire}", "projet": cle_du_proprietaire},
    )
    assert r.statut == FAIT, r.charge
    assert cle_du_proprietaire not in json.dumps(r.charge)
    assert cle_du_proprietaire not in _fichiers(atelier)[0].read_text(encoding="utf-8")
    journal = atelier.app.state.commandes.journal.dossier
    assert not [f for f in journal.glob("*.jsonl") if cle_du_proprietaire in f.read_text(encoding="utf-8")]


def test_un_jeton_colle_en_ecartant_ne_reste_pas_au_journal(atelier: Any) -> None:
    """Le journal ne connaît que les secrets de la personne ; un jeton venu d'ailleurs se reconnaît à sa forme."""
    jeton = "ghp_" + "a1" * 20
    ident = _executer(atelier, "atelier_signaler", BUG).charge["signalement"]
    reponses = [
        _executer(atelier, "atelier_signalement_ecarter", {"id": ident, "motif": f"voir {jeton}"}, contexte_interface()),
        _executer(atelier, "atelier_signalement_ecarter", {"id": jeton, "motif": "m"}),
        _executer(atelier, "atelier_signalement_rouvrir", {"id": jeton}),
        _executer(atelier, "atelier_signalements", {"id": jeton}),
    ]
    assert [r.statut for r in reponses] == [FAIT, REFUSE, REFUSE, REFUSE]
    assert jeton not in json.dumps([r.charge for r in reponses])
    journal = atelier.app.state.commandes.journal.dossier
    assert not [f for f in journal.glob("*.jsonl") if jeton in f.read_text(encoding="utf-8")]


def test_un_secret_a_cheval_sur_la_coupe_est_retire_avant(atelier: Any, cle_du_proprietaire: str) -> None:
    """Couper d'abord laisserait le début d'un secret, que le filtre ne reconnaît plus."""
    milieu = len(cle_du_proprietaire) // 2
    _executer(atelier, "atelier_signaler", {**BUG, "obtenu": "x" * (2000 - milieu) + cle_du_proprietaire})
    assert cle_du_proprietaire[:milieu] not in _fichiers(atelier)[0].read_text(encoding="utf-8")


def test_le_journal_ne_garde_pas_les_textes(atelier: Any) -> None:
    _executer(atelier, "atelier_signaler", {**BUG, "contexte": "détail du travail en cours"})
    (ligne,) = atelier.app.state.commandes.journal.lire(commande="atelier_signaler")
    assert ligne["action"]["arguments"] == {"genre": "bug", "outil": "atelier_montrer"}
    brut = json.dumps(ligne, ensure_ascii=False)
    for texte in (BUG["attendu"], BUG["obtenu"], BUG["resume"], "détail du travail"):
        assert texte not in brut


def test_lire_les_signalements(atelier: Any) -> None:
    bug = _executer(atelier, "atelier_signaler", BUG).charge["signalement"]
    idee = _executer(atelier, "atelier_signaler", {**BUG, "genre": "evolution", "bloquant": "true"}).charge["signalement"]
    tout = _executer(atelier, "atelier_signalements", {})
    assert tout.statut == FAIT and [s["id"] for s in tout.charge["signalements"]] == [idee, bug]
    assert "occurrences" not in tout.charge["signalements"][0]
    assert [s["id"] for s in _executer(atelier, "atelier_signalements", {"genre": "bug"}).charge["signalements"]] == [bug]
    detail = _executer(atelier, "atelier_signalements", {"id": bug}).charge["signalement"]
    assert detail["attendu"] == BUG["attendu"] and detail["occurrences"][0]["conversation"] == "c1"
    assert _executer(atelier, "atelier_signalements", {"id": "sg-20200101-00000000"}).statut == REFUSE
    assert atelier.app.state.commandes.commande("atelier_signalements").classe == LECTURE


def test_ecarter_puis_annuler_rouvre(atelier: Any) -> None:
    ident = _executer(atelier, "atelier_signaler", BUG).charge["signalement"]
    ecarte = _executer(atelier, "atelier_signalement_ecarter", {"id": ident, "motif": "doublon"}, contexte_interface())
    assert ecarte.statut == FAIT, ecarte.charge
    assert _executer(atelier, "atelier_signalements", {}).charge["signalements"] == []
    annule = _executer(atelier, "atelier_annuler", {"action": ecarte.charge["carte"]["action"]}, contexte_interface())
    assert annule.statut == FAIT, annule.charge
    assert atelier.app.state.signalements.lire(ident).etat == "nouvelle"
    assert _executer(atelier, "atelier_signalement_ecarter", {"id": "x", "motif": "m"}).statut == REFUSE


def test_une_commande_qui_plante_invite_a_signaler(atelier: Any) -> None:
    def planter(ctx: Any, args: dict[str, Any]) -> Any:
        raise Refus("non") if args.get("refuser") else KeyError("champ")

    atelier.app.state.commandes.ajouter(
        Commande(nom="atelier_essai_casse", description="essai", objet="atelier", classe=LECTURE, executer=planter)
    )
    r = _executer(atelier, "atelier_essai_casse", {})
    assert r.statut == ERREUR and "atelier_signaler" in r.charge["a_signaler"]
    assert "atelier_essai_casse" in r.charge["a_signaler"]
    # Un mauvais argument peut aussi faire planter une commande : l'agent regarde d'abord les siens.
    assert "arguments" in r.charge["a_signaler"]
    assert "a_signaler" not in _executer(atelier, "atelier_essai_casse", {"refuser": True}).charge


def test_un_registre_en_panne_n_invite_pas_a_signaler_encore(atelier: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def panne(**_: Any) -> Any:
        raise OSError("disque plein")

    monkeypatch.setattr(atelier.app.state.signalements, "signaler", panne)
    r = _executer(atelier, "atelier_signaler", BUG)
    assert r.statut == ERREUR and "a_signaler" not in r.charge
