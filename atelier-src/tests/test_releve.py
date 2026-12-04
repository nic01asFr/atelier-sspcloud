"""La relève : une version plus récente prend les nouvelles connexions, l'ancienne finit les siennes."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not hasattr(socket, "SO_REUSEPORT"), reason="SO_REUSEPORT absent")
RACINE = Path(__file__).resolve().parents[1]


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _vivant(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def _attendre(condition, delai: float = 20.0) -> bool:  # noqa: ANN001
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.1)
    return False


def _lancer(travail: Path, port: int, *args: str) -> subprocess.Popen[bytes]:
    env = {
        **os.environ,
        "ATELIER_WORK": str(travail),
        "ATELIER_WORK_DIR": str(travail),
        "HOME": str(travail),
        "ATELIER_INSTANCE_GIT": "0",
        "ATELIER_ARRET_ATTENTE_S": "0",
        "PYTHONPATH": str(RACINE),
    }
    return subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "mcp_gateway.atelier.app", "--fake", "--host", "127.0.0.1", "--port", str(port), *args],
        cwd=str(RACINE), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def test_la_nouvelle_version_prend_la_suite_sans_trou(tmp_path: Path) -> None:
    public, sonde = _port(), _port()
    ancien = _lancer(tmp_path, public, "--releve")
    nouveau = None
    try:
        assert _attendre(lambda: _vivant(public)), "le premier Atelier ne répond pas"
        nouveau = _lancer(tmp_path, public, "--releve", "--sonde-port", str(sonde))
        assert _attendre(lambda: _vivant(sonde)), "le suivant ne répond pas sur sa sonde"
        assert _vivant(public), "l'ancien sert toujours pendant que le suivant se prépare"

        nouveau.send_signal(signal.SIGUSR1)  # le suivant écoute sur les vrais ports
        time.sleep(1.0)
        ancien.send_signal(signal.SIGTERM)  # l'ancien cesse d'en recevoir et finit les siens
        assert _attendre(lambda: ancien.poll() is not None), "l'ancien ne s'est pas arrêté"
        assert _attendre(lambda: _vivant(public)), "le port public ne répond plus après l'arrêt de l'ancien"
        assert nouveau.poll() is None
    finally:
        for p in (ancien, nouveau):
            if p is not None and p.poll() is None:
                p.kill()
                p.wait(timeout=10)


def test_sonde_sans_releve_est_refusee(tmp_path: Path) -> None:
    p = _lancer(tmp_path, _port(), "--sonde-port", "9")
    assert p.wait(timeout=30) != 0
