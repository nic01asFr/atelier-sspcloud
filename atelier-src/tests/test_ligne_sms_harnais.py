"""La ligne SMS sur le vrai harnais (`claude` de carton) : ce que le harnais factice ne sait pas montrer."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Iterator

import pytest

from faux_relais_ligne import JETON, FauxRelais
from mcp_gateway.atelier import harness as module
from mcp_gateway.atelier.harness import ClaudeHarness
from mcp_gateway.atelier.ligne_sms import TITRE, LigneSMS, ecrire_le_jeton, ecrire_les_reglages
from mcp_gateway.atelier.sessions import SessionStore
from test_ligne_sms import attendre

COMMANDES: list[list[str]] = []
RESERVES = {"ask": ["mcp__atelier__atelier_envoyer"], "deny": ["Write"]}
FAUX = Path(__file__).with_name("faux_claude.py")


@pytest.fixture()
def ligne(reglages: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[FauxRelais, SessionStore, LigneSMS]]:
    vrai = subprocess.Popen

    def popen(cmd: Any, **kw: Any) -> Any:
        if isinstance(cmd, list) and str(cmd[0]) == str(FAUX):
            COMMANDES.append(cmd)
            cmd = [sys.executable, str(FAUX), *cmd[1:]]
        return vrai(cmd, **kw)

    monkeypatch.setattr(module.subprocess, "Popen", popen)
    monkeypatch.setattr(ClaudeHarness, "_resolve_claude_bin", lambda self: FAUX)
    # Le `claude` de carton obéit au début du message : on le lui donne nu.
    monkeypatch.setattr(LigneSMS, "_message", lambda self, lot: lot[0][1]["texte"])
    reglages.compaction_seuil_jetons = 0
    reglages.ensure_dirs()
    harnais = ClaudeHarness(reglages)
    store = SessionStore(reglages, harnais)
    store.reserves_du_telephone = lambda _rec: RESERVES
    relais = FauxRelais()
    ecrire_les_reglages(reglages, {"sms": True, "adresse": relais.adresse})
    ecrire_le_jeton(reglages, JETON)
    sms = LigneSMS(reglages, store, pas_s=0.02, reculs_s=(0.02,), redemander_s=5)
    sms.demarrer()
    yield relais, store, sms
    sms.arreter()
    for rec in store.list_sessions():
        store.interrompre(rec.session_id)
    sms.arreter(5)
    relais.fermer()
    harnais.attendre_le_menage()


def _conversation(store: SessionStore) -> Any:
    return next(r for r in store.list_sessions() if r.title == TITRE)


def test_les_reserves_arrivent_jusqu_a_claude_code(ligne) -> None:
    relais, _, _ = ligne
    COMMANDES.clear()
    relais.recevoir("a1", "bonjour")
    attendre(lambda: relais.envois, 15)
    (commande,) = COMMANDES
    droits = json.loads(commande[commande.index("--settings") + 1])["permissions"]
    assert set(RESERVES["ask"]) <= set(droits["ask"]) and set(RESERVES["deny"]) <= set(droits["deny"])


def test_un_accord_demande_se_dit_tout_de_suite(ligne) -> None:
    relais, store, _ = ligne
    debut = time.monotonic()
    relais.recevoir("a1", "demande Bash rm -r dossier")
    attendre(lambda: relais.envois, 15)
    assert "accord" in relais.envois[0]["texte"] and time.monotonic() - debut < 15
    question = _conversation(store).en_attente_de
    assert question
    relais.recevoir("a2", "alors ?")
    attendre(lambda: len(relais.envois) == 2, 15)
    assert "accord" in relais.envois[1]["texte"] and _conversation(store).en_attente_de == question


def _ecrire_a_l_ecran(ligne: Any, sms: str) -> list[str]:
    """Un SMS, puis un message tapé à l'écran pendant que l'Assistant y répond."""
    relais, store, _ = ligne
    relais.recevoir("a1", sms)
    attendre(lambda: any(store.harness.tour_en_cours(r.session_id) for r in store.list_sessions()), 15)
    time.sleep(0.4)
    sid = _conversation(store).session_id
    threading.Thread(target=store.envoyer, args=(sid, "SOLDE-DU-COMPTE"), daemon=True).start()
    attendre(lambda: relais.envois, 20)
    assert store.attendre_la_fin_du_tour(sid, 15)
    assert "SOLDE-DU-COMPTE" in Path(store.get(sid).transcript_path).read_text(encoding="utf-8")
    return [e["texte"] for e in relais.envois]


def test_un_message_tape_apres_la_reponse_ne_part_pas_par_sms(ligne) -> None:
    (envoye,) = _ecrire_a_l_ecran(ligne, "dors 1.5")
    assert "echo:dors 1.5" in envoye and "SOLDE" not in envoye


def test_un_message_tape_en_plein_travail_laisse_la_reponse_a_l_ecran(ligne) -> None:
    (envoye,) = _ecrire_a_l_ecran(ligne, "outil 1.5")
    assert "SOLDE" not in envoye and "Atelier" in envoye
