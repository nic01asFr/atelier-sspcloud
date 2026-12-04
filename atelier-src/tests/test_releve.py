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


SCRIPT = RACINE.parent / "docs" / "exploitation" / "relever-atelier.py"


def _relever(tmp_path: Path, public: int, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), "--port", str(public), "--journal", str(tmp_path / "relève.log"),
         "--attente-ancien", "30", *args],
        capture_output=True, text=True, timeout=120,
    )


def test_le_script_releve_l_ancien_et_le_port_reste_servi(tmp_path: Path) -> None:
    public = _port()
    ancien = _lancer(tmp_path, public, "--releve")
    try:
        assert _attendre(lambda: _vivant(public))
        simul = _relever(tmp_path, public, "--simulation")
        assert simul.returncode == 0 and ancien.poll() is None, simul.stderr
        fait = _relever(tmp_path, public)
        assert fait.returncode == 0, fait.stdout + fait.stderr
        assert ancien.poll() is not None, "l'ancien aurait dû s'arrêter"
        assert _attendre(lambda: _vivant(public)), "le nouveau doit servir le port public"
    finally:
        if ancien.poll() is None:
            ancien.kill()
        # le nouveau est détaché : on l'arrête par son port
        import re
        for d in Path("/proc").iterdir():
            if d.name.isdigit():
                try:
                    c = (d / "cmdline").read_bytes().decode().split("\0")
                except OSError:
                    continue
                if "mcp_gateway.atelier.app" in c and str(public) in c:
                    os.kill(int(d.name), signal.SIGKILL)


def test_le_script_ne_touche_pas_a_l_ancien_si_le_nouveau_ne_repond_pas(tmp_path: Path) -> None:
    public = _port()
    ancien = _lancer(tmp_path, public, "--releve")
    try:
        assert _attendre(lambda: _vivant(public))
        occupe = socket.socket()
        occupe.bind(("127.0.0.1", 0))  # une sonde déjà prise : le nouveau ne peut pas démarrer
        occupe.listen()
        port_pris = occupe.getsockname()[1]
        rate = _relever(tmp_path, public, "--sonde-port", str(port_pris), "--delai-sonde", "6")
        occupe.close()
        assert rate.returncode == 1, rate.stdout + rate.stderr
        assert ancien.poll() is None and _vivant(public), "l'ancien doit rester en service"
    finally:
        ancien.kill()


def test_rien_a_relever_sans_ancien_en_releve(tmp_path: Path) -> None:
    r = _relever(tmp_path, _port(), "--simulation")
    assert r.returncode == 2


def _bloc_du_conteneur() -> str:
    """Le bout de `atelier-init.sh` qui tient l'Atelier au premier plan, tel quel."""
    texte = (RACINE.parent / "install" / "atelier-init.sh").read_text(encoding="utf-8")
    debut = texte.index("  ateliers() {")
    fin = texte.index("\nfi", debut)
    # Hors conteneur, l'Atelier refuse l'écoute sur toutes les interfaces sans clé de propriétaire : on reste local.
    return texte[debut:fin].replace("0.0.0.0", "127.0.0.1")


def test_le_conteneur_reste_tant_qu_un_atelier_tourne_et_relaie_l_arret(tmp_path: Path) -> None:
    public = _port()
    script = tmp_path / "conteneur.sh"
    script.write_text(
        "set -u\nPORT_ATELIER=%d\ncd %s\n%s\n" % (public, RACINE, _bloc_du_conteneur()), encoding="utf-8"
    )
    env = {
        **os.environ, "ATELIER_WORK": str(tmp_path), "ATELIER_WORK_DIR": str(tmp_path), "HOME": str(tmp_path),
        "ATELIER_INSTANCE_GIT": "0", "ATELIER_ARRET_ATTENTE_S": "0", "PYTHONPATH": str(RACINE),
        "ATELIER_FAKE_HARNESS": "1",
    }
    conteneur = subprocess.Popen(  # noqa: S603
        ["bash", str(script)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
    )
    try:
        assert _attendre(lambda: _vivant(public), 30)
        fait = _relever(tmp_path, public)
        assert fait.returncode == 0, fait.stdout + fait.stderr
        # Le premier Atelier est parti ; le conteneur, lui, tient toujours, et le port est servi.
        assert conteneur.poll() is None, "le conteneur ne doit pas s'arrêter quand l'ancien Atelier finit"
        assert _vivant(public)
        # L'arrêt du conteneur est relayé à l'Atelier en cours, qui s'arrête proprement.
        conteneur.send_signal(signal.SIGTERM)
        assert _attendre(lambda: conteneur.poll() is not None, 30), "le conteneur doit s'arrêter après SIGTERM"
        assert conteneur.returncode == 0
        assert not _vivant(public)
    finally:
        if conteneur.poll() is None:
            os.killpg(conteneur.pid, signal.SIGKILL)
