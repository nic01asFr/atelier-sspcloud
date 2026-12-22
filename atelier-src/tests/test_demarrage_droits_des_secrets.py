"""Le démarrage ne doit pas fermer les sous-dossiers de `.secrets`.

On joue la ligne même du script de démarrage sur un dossier d'essai, dans l'état
qu'on a trouvé sur le pod : `apps` sans traversée, des fichiers lisibles par le
groupe.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "install" / "atelier-init.sh"


def _ligne_des_droits() -> str:
    lignes = [l for l in SCRIPT.read_text(encoding="utf-8").splitlines() if l.startswith("chmod ") and '"$SECRETS"' in l]
    assert len(lignes) == 1, lignes
    return lignes[0]


@pytest.mark.skipif(sys.platform != "linux", reason="droits POSIX")
def test_les_sous_dossiers_restent_traversables_et_tout_reste_prive(tmp_path: Path) -> None:
    secrets = tmp_path / ".secrets"
    apps = secrets / "apps"
    apps.mkdir(parents=True)
    (secrets / "cle").write_text("x", encoding="utf-8")
    (apps / "bureau").write_text("y", encoding="utf-8")
    os.chmod(secrets / "cle", 0o644)
    os.chmod(apps / "bureau", 0o660)
    os.chmod(apps, 0o600)

    subprocess.run(["sh", "-c", _ligne_des_droits()], env={**os.environ, "SECRETS": str(secrets)}, check=True)

    assert (apps.stat().st_mode & 0o777) == 0o700
    assert (secrets.stat().st_mode & 0o777) == 0o700
    assert ((apps / "bureau").stat().st_mode & 0o777) == 0o600
    assert ((secrets / "cle").stat().st_mode & 0o777) == 0o600
