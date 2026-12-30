"""La copie de `~/.claude` au démarrage du service, et non pendant qu'une personne attend.

Mesuré le 30 décembre 2026 : la première phrase dite après un redémarrage a attendu 32 s que 3,5 Go de
conversations soient recopiés du volume.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.atelier import claude_home as module
from mcp_gateway.atelier.config import AtelierSettings


@pytest.fixture(autouse=True)
def rien_de_restaure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_restaures", set())


class Copie:
    """Remplace la copie : elle compte ses passages, et attend `lacher`."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.passages = 0
        self.commencee, self.lacher = threading.Event(), threading.Event()
        monkeypatch.setattr(module, "sync_claude_home", self)

    def __call__(self, _settings: AtelierSettings) -> dict[str, str]:
        self.passages += 1
        self.commencee.set()
        assert self.lacher.wait(10)
        return {}


def test_le_demarrage_n_attend_pas_la_copie(reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    copie = Copie(monkeypatch)
    debut = time.monotonic()
    fil = module.restaurer_au_demarrage(reglages)
    assert time.monotonic() - debut < 1
    assert copie.commencee.wait(5) and fil.is_alive()
    copie.lacher.set()
    fil.join(5)
    module.preparer_claude_home(reglages)
    assert copie.passages == 1, "le premier agent n'a plus rien à copier"


def test_un_agent_lance_pendant_la_copie_l_attend_sans_la_refaire(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    copie = Copie(monkeypatch)
    module.restaurer_au_demarrage(reglages)
    assert copie.commencee.wait(5)
    pret = threading.Event()

    def lancer() -> None:
        module.preparer_claude_home(reglages)
        pret.set()

    threading.Thread(target=lancer, daemon=True).start()
    assert not pret.wait(0.3), "sans ses conversations, l'agent répondrait « No conversation found »"
    copie.lacher.set()
    assert pret.wait(5)
    assert copie.passages == 1


def test_une_copie_de_demarrage_en_echec_se_refait_au_premier_agent(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    passages: list[int] = []

    def echouer_d_abord(_settings: AtelierSettings) -> dict[str, str]:
        passages.append(1)
        if len(passages) == 1:
            raise OSError("volume absent")
        return {}

    monkeypatch.setattr(module, "sync_claude_home", echouer_d_abord)
    module.restaurer_au_demarrage(reglages).join(5)
    assert "OSError" in caplog.text
    module.preparer_claude_home(reglages)
    module.preparer_claude_home(reglages)
    assert len(passages) == 2


def test_un_dossier_qui_disparait_n_arrete_pas_la_copie(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Vu le 30 décembre 2026 : une conversation effacée pendant la copie, et les suivantes n'étaient pas copiées."""
    source = module.durable_claude_dir(reglages) / "projects" / "p"
    for nom in ("a", "b", "c"):
        (source / nom).mkdir(parents=True)
        (source / nom / "fil.jsonl").write_text(nom, encoding="utf-8")
    arrivee = module.home_claude_dir() / "projects" / "p"
    copier = shutil.copy2

    def effacer_b(depuis: Any, vers: Any) -> Any:
        if Path(vers).parent == arrivee / "b":
            shutil.rmtree(arrivee / "b", ignore_errors=True)
        return copier(depuis, vers)

    monkeypatch.setattr(module.shutil, "copy2", effacer_b)
    module.sync_claude_home(reglages)
    assert sorted(p.parent.name for p in arrivee.rglob("fil.jsonl")) == ["a", "c"]


def test_une_copie_interrompue_ne_tronque_pas_la_conversation(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le service s'arrête au milieu d'un fichier : le morceau, plus récent, ne doit pas remplacer l'original."""
    garde = module.durable_claude_dir(reglages) / "projects" / "p" / "fil.jsonl"
    garde.parent.mkdir(parents=True)
    garde.write_text("entier" * 100, encoding="utf-8")

    def s_arreter(_depuis: Any, vers: Any) -> Any:
        Path(vers).write_text("ent", encoding="utf-8")
        raise KeyboardInterrupt

    copier = shutil.copy2
    monkeypatch.setattr(module.shutil, "copy2", s_arreter)
    with pytest.raises(KeyboardInterrupt):
        module.sync_claude_home(reglages)
    monkeypatch.setattr(module.shutil, "copy2", copier)
    module.sync_claude_home(reglages)
    ici = module.home_claude_dir() / "projects" / "p"
    assert garde.read_text(encoding="utf-8") == (ici / "fil.jsonl").read_text(encoding="utf-8") == "entier" * 100
    assert [f.name for f in garde.parent.iterdir()] == ["fil.jsonl"], "le morceau ne gagne pas le volume"


def test_un_morceau_oublie_finit_par_s_effacer(reglages: AtelierSettings) -> None:
    ici = module.home_claude_dir() / "projects" / "p"
    ici.mkdir(parents=True)
    vieux, recent = (ici / f"{nom}.jsonl.1{module.EN_COPIE}" for nom in ("vieux", "recent"))
    for morceau in (vieux, recent):
        morceau.write_text("ent", encoding="utf-8")
    os.utime(vieux, (time.time() - 7200, time.time() - 7200))
    module.sync_claude_home(reglages)
    assert not vieux.exists() and recent.exists(), "l'autre service copie peut-être encore le récent"
