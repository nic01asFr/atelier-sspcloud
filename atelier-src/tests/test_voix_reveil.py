"""Le réveil : l'agent démarre pendant que la personne commence à parler, et le tour dit reprend ce processus-là."""

from __future__ import annotations

import contextlib
import subprocess
import threading
from pathlib import Path
from typing import Any, Iterator

import pytest
from banc_acces import Banc, attendre, servir_le_claude_de_carton

from mcp_gateway.atelier import harness as module
from mcp_gateway.atelier import mcp_sync
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.harness import ClaudeHarness


class Departs:
    """Les `claude` lancés, avec leur ligne de commande ; `tenir` retient le premier juste avant qu'il parte."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.commandes: list[list[str]] = []
        self.arrive, self.lacher = threading.Event(), threading.Event()
        self.lacher.set()
        lancer = module.subprocess.Popen

        def noter(cmd: Any, **options: Any) -> subprocess.Popen[Any]:
            if isinstance(cmd, list) and "--permission-mode" in cmd:
                self.commandes.append([str(c) for c in cmd])
                self.arrive.set()
                assert self.lacher.wait(20)
            return lancer(cmd, **options)

        monkeypatch.setattr(module.subprocess, "Popen", noter)


@pytest.fixture()
def banc(reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Banc]:
    for banc in servir_le_claude_de_carton(reglages, monkeypatch):
        banc.departs = Departs(monkeypatch)
        banc.sid = banc.store.create(kind="assistant").session_id
        banc.jeton = banc.acces.ouvrir(banc.sid)
        yield banc


def _pid(banc: Banc, sid: str = "") -> int:
    return banc.harnais._vivants[sid or banc.sid].proc.pid


def _dire(banc: Banc, texte: str) -> str:
    """La réponse au tour dit."""
    avant = banc.store.get(banc.sid).turns
    assert banc.dire(texte, note="").json()["etat"] == "parti"
    attendre(lambda: banc.store.get(banc.sid).turns > avant, 20)
    banc.libre()
    return banc.store.get(banc.sid).last_text


@pytest.mark.parametrize("deja", [False, True], ids=["neuve", "déjà commencée"])
def test_le_premier_message_reprend_le_processus_reveille(banc: Banc, deja: bool) -> None:
    if deja:
        _dire(banc, "avant")
        banc.harnais._eteindre(banc.sid)
    assert banc.store.reveiller(banc.sid) is True
    pid = _pid(banc)
    assert not banc.harnais.tour_en_cours(banc.sid) and not banc.store.occupee(banc.sid)
    assert banc.store.get(banc.sid).state != "running"
    assert f"pid:{pid}" in _dire(banc, "bonjour")
    assert ("--resume" in banc.departs.commandes[-1]) == deja


@pytest.mark.parametrize("choix", ["bypassPermissions", "plan", ""])
def test_l_empreinte_du_reveil_est_celle_du_tour_dit(
    banc: Banc, monkeypatch: pytest.MonkeyPatch, choix: str
) -> None:
    """Un caractère d'écart, et le tour relance un processus à froid."""
    empreintes: list[str] = []
    calculer = ClaudeHarness._empreinte

    def noter(*args: Any) -> str:
        empreintes.append(calculer(*args))
        return empreintes[-1]

    monkeypatch.setattr(ClaudeHarness, "_empreinte", staticmethod(noter))
    if choix:
        banc.store.patch(banc.sid, permission_mode=choix)
    banc.store.patch(banc.sid, effort="low", model="qwen3-8-27b")
    assert banc.store.reveiller(banc.sid)
    dit = _dire(banc, "mode ?")
    assert len(empreintes) == 2 and empreintes[0] == empreintes[1]
    assert "low" in empreintes[0] and "qwen3-8-27b" in empreintes[0]
    assert len(banc.departs.commandes) == 1
    attendu = {"bypassPermissions": "default", "": "acceptEdits"}.get(choix, choix)
    assert f"mode:{attendu}" in dit


def test_le_reveil_remplace_un_processus_libre_au_repos(banc: Banc) -> None:
    banc.store.patch(banc.sid, permission_mode="bypassPermissions")
    banc.store.send(banc.sid, "à l'écran")
    libre = _pid(banc)
    assert banc.store.reveiller(banc.sid)
    assert _pid(banc) != libre
    assert "mode:default" in _dire(banc, "mode ?")


def test_reveiller_deux_fois_un_seul_processus(banc: Banc) -> None:
    assert banc.store.reveiller(banc.sid) and banc.store.reveiller(banc.sid)
    assert len(banc.departs.commandes) == 1 and banc.harnais.processus_vivants() == [banc.sid]


def test_deux_reveils_a_la_fois_un_seul_processus(banc: Banc) -> None:
    banc.departs.lacher.clear()
    rendus: list[bool] = []
    fils = [threading.Thread(target=lambda: rendus.append(banc.store.reveiller(banc.sid))) for _ in range(2)]
    for fil in fils:
        fil.start()
    assert banc.departs.arrive.wait(10)
    banc.departs.lacher.set()
    for fil in fils:
        fil.join(20)
    assert rendus == [True, True] and len(banc.departs.commandes) == 1


def test_un_reveil_et_un_tour_n_ecrivent_pas_leurs_connecteurs_ensemble(
    banc: Banc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le même fichier provisoire pour deux : le tour partirait sans ses connecteurs."""
    ecrire, dedans, ensemble = mcp_sync.materialize_session_mcp, [], []
    croisement = threading.Barrier(2)

    def noter(*args: Any, **options: Any) -> Path:
        dedans.append(1)
        with contextlib.suppress(threading.BrokenBarrierError):
            croisement.wait(1)
        ensemble.append(len(dedans))
        dedans.pop()
        return ecrire(*args, **options)

    monkeypatch.setattr(mcp_sync, "materialize_session_mcp", noter)
    fil = threading.Thread(target=lambda: banc.store.reveiller(banc.sid))
    fil.start()
    banc.dire("bonjour", note="")
    fil.join(20)
    attendre(lambda: banc.store.get(banc.sid).turns == 1, 20)
    assert set(ensemble) == {1}


def test_un_message_dit_pendant_le_reveil_attend_son_processus(banc: Banc) -> None:
    banc.departs.lacher.clear()
    rendus: list[bool] = []
    fil = threading.Thread(target=lambda: rendus.append(banc.store.reveiller(banc.sid)))
    fil.start()
    assert banc.departs.arrive.wait(10)
    assert banc.dire("bonjour", note="").json()["etat"] == "parti"
    attendre(lambda: banc.sid in banc.harnais._en_demarrage)
    banc.departs.lacher.set()
    fil.join(20)
    attendre(lambda: banc.store.get(banc.sid).turns == 1, 20)
    assert rendus == [True] and len(banc.departs.commandes) == 1


def test_un_tour_qui_travaille_n_est_pas_derange(banc: Banc) -> None:
    banc.store.patch(banc.sid, permission_mode="plan")
    banc.store.envoyer(banc.sid, "outil 1.5")
    attendre(lambda: banc.harnais.tour_en_cours(banc.sid))
    pid = _pid(banc)
    assert banc.store.reveiller(banc.sid) is False
    # Même demandé au harnais lui-même, avec une autre configuration.
    options = {"cwd": Path(banc.store.get(banc.sid).cwd), "model": None, "resume": False}
    assert banc.harnais.reveiller(banc.sid, log_path=banc.reglages.logs_dir / "x.log", **options) is False
    assert _pid(banc) == pid and banc.harnais.tour_en_cours(banc.sid)
    banc.libre()
    assert banc.store.get(banc.sid).state == "idle"


def test_un_tour_qui_se_prepare_n_est_pas_derange(banc: Banc) -> None:
    banc.departs.lacher.clear()
    banc.dire("bonjour", note="")
    assert banc.departs.arrive.wait(10)
    assert banc.store.reveiller(banc.sid) is False
    banc.departs.lacher.set()
    banc.libre()
    assert len(banc.departs.commandes) == 1


def test_le_reveil_ne_prend_pas_la_place_d_un_tour_qui_travaille(banc: Banc) -> None:
    banc.reglages.cli_processus_max = 1
    ailleurs = banc.store.create(kind="assistant").session_id
    banc.store.envoyer(ailleurs, "outil 1.5")
    attendre(lambda: banc.harnais.tour_en_cours(ailleurs))
    pid = _pid(banc, ailleurs)
    assert banc.store.reveiller(banc.sid) is False
    assert banc.harnais.processus_vivants() == [ailleurs] and _pid(banc, ailleurs) == pid
    assert banc.store.attendre_la_fin_du_tour(ailleurs, 20)
    # Au repos, il cède la place : jamais deux à la fois.
    assert banc.store.reveiller(banc.sid) is True
    assert banc.harnais.processus_vivants() == [banc.sid]


def test_le_menage_epargne_un_processus_que_son_tour_vient_de_reprendre(banc: Banc) -> None:
    """Compté au repos, puis repris avant d'être éteint : c'est le tour qui l'emporte."""
    assert banc.store.reveiller(banc.sid)
    banc.harnais._en_demarrage.add(banc.sid)
    banc.reglages.cli_inactivite_s = 0
    banc.harnais._nettoyer_les_processus()
    assert banc.harnais.processus_vivants() == [banc.sid]
    banc.harnais._en_demarrage.discard(banc.sid)


def test_un_reveil_sans_suite_s_eteint(banc: Banc) -> None:
    banc.reglages.cli_inactivite_s = 1
    assert banc.store.reveiller(banc.sid)
    attendre(lambda: not banc.harnais.processus_vivants(), 15)


def test_une_demande_endormie_reste_posee(banc: Banc) -> None:
    banc.dire("demande Bash rm -r dossier", note="")
    question = attendre(lambda: banc.store.get(banc.sid).en_attente_de, 20)
    banc.libre()
    assert banc.store.reveiller(banc.sid)
    assert banc.store.get(banc.sid).en_attente_de == question
    assert banc.harnais.decisions.demande_tracee(question) is not None


def test_sans_processus_garde_rien_a_reveiller(banc: Banc) -> None:
    banc.reglages.cli_processus_vivant = False
    assert banc.store.reveiller(banc.sid) is False and banc.departs.commandes == []


def test_un_claude_absent_ne_fait_que_rendre_faux(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    def absent(self: ClaudeHarness) -> Path:
        raise FileNotFoundError("claude")

    monkeypatch.setattr(ClaudeHarness, "_resolve_claude_bin", absent)
    assert banc.store.reveiller(banc.sid) is False


def test_l_agent_ne_recoit_pas_le_jeton_de_la_voix(reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_VOIX_JETON", "jeton-du-service")
    env = ClaudeHarness(reglages)._env()
    assert "ATELIER_VOIX_JETON" not in env and "jeton-du-service" not in env.values()
