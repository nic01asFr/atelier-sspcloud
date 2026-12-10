"""L'arrêt en douceur voit un tour réel, lancé par le chemin d'`atelier_envoyer`.

Constat du 05/12 : un tour d'agent long a été coupé en moins de 3 s au redémarrage, alors que le drain
devait attendre jusqu'à 300 s. `test_drain.py` n'éprouve le drain qu'avec un harnais factice, et
`conftest.py` met le délai d'arrêt à 0 : aucun test n'a jamais vu le drain face à un vrai processus.

Ici : le vrai `ClaudeHarness`, un faux CLI qui dort, un tour lancé par `SessionStore.send` (ce que fait
`atelier_envoyer`), puis le drain.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import mcp_gateway.atelier.harness as module
from mcp_gateway.atelier.drain import attendre_les_tours, sessions_en_tour
from mcp_gateway.atelier.harness import ClaudeHarness
from mcp_gateway.atelier.sessions import SessionStore

FAUX = Path(__file__).parent / "faux_claude.py"


@pytest.fixture()
def harnais_reel(reglages, monkeypatch: pytest.MonkeyPatch) -> ClaudeHarness:
    """Le vrai harnais ; seul le binaire du CLI est le faux."""
    vrai_popen = subprocess.Popen

    def popen(cmd, **kw):
        if any(str(c).endswith("faux_claude.py") for c in cmd) or "--effort" in cmd:
            return vrai_popen([sys.executable, str(FAUX)], **kw)
        return vrai_popen(cmd, **kw)

    monkeypatch.setattr(module.subprocess, "Popen", popen)
    monkeypatch.setattr(ClaudeHarness, "_resolve_claude_bin", lambda self: FAUX)
    return ClaudeHarness(reglages)


def _attendre(condition, delai_s: float = 10.0) -> bool:
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_le_drain_voit_un_tour_lance_par_le_chemin_d_atelier_envoyer(reglages, harnais_reel) -> None:
    store = SessionStore(reglages, harnais_reel)
    rec = store.create(slug="essai")
    resultat: dict = {}
    fil = threading.Thread(target=lambda: resultat.setdefault("r", store.send(rec.session_id, "dors 3")))
    fil.start()
    try:
        assert _attendre(lambda: harnais_reel.tour_en_cours(rec.session_id)), "le tour n'a jamais démarré"

        # Ce que voit le drain, avec la même fonction que celle de l'arrêt.
        assert sessions_en_tour(harnais_reel, store) == [rec.session_id]

        bilan = asyncio.run(attendre_les_tours(harnais_reel, store, 20, pas_s=0.1))
        assert bilan["au_depart"] == 1
        assert bilan["coupes"] == 0, "le drain a rendu la main avec un tour encore en cours"
        assert bilan["attente_s"] >= 1.0, "le drain n'a pas attendu le tour"
    finally:
        fil.join(20)
    assert resultat["r"].exit_code == 0


def test_le_bilan_de_l_arret_reste_sur_disque(reglages, harnais_reel, tmp_path) -> None:
    import json

    store = SessionStore(reglages, harnais_reel)
    rec = store.create(slug="essai")
    fil = threading.Thread(target=lambda: store.send(rec.session_id, "dors 5"))
    fil.start()
    try:
        assert _attendre(lambda: harnais_reel.tour_en_cours(rec.session_id))
        fichier = tmp_path / "bilans" / "arret.jsonl"
        # Délai trop court pour laisser finir : le tour est coupé, et le bilan dit lequel.
        bilan = asyncio.run(attendre_les_tours(harnais_reel, store, 0.3, pas_s=0.05, bilan_dans=fichier))
        assert bilan["coupes"] == 1
        lignes = [json.loads(x) for x in fichier.read_text(encoding="utf-8").splitlines()]
        assert len(lignes) == 1
        assert lignes[0]["sessions_coupees"] == [rec.session_id]
        assert set(lignes[0]) == {"le", "au_depart", "coupes", "attente_s", "sessions_coupees"}  # ids, pas de contenu
    finally:
        harnais_reel.interrupt(rec.session_id)
        fil.join(20)
