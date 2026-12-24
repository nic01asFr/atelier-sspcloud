"""L'extension Claude Code au démarrage : une copie tronquée ne prive plus l'Atelier de `claude`.

Le 24 décembre, volume plein : la copie du cache était tronquée. L'init l'a retirée et a repris
la version d'avant, mais le registre de VS Code (`extensions.json`) nommait toujours la première.
code-server efface les dossiers que son registre ne nomme pas : il n'est plus resté de `claude`.

Le faux code-server fait ce que le vrai fait, mesuré ce jour-là sur la 4.135.0 : il ne relit les
dossiers que si le registre est absent, et `--install-extension --force` ne répare pas un dossier
déjà inscrit.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.name == "nt" or shutil.which("bash") is None, reason="bloc shell de l'init : pod Linux"
)

INIT = Path(__file__).resolve().parents[2] / "install" / "atelier-init.sh"
DEBUT = '[ -w "$EXTENSIONS" ] && echo "{}"'
FIN = "# --- l'Atelier ----"
SAIN = "#!/bin/sh\necho sain\n"
TRONQUE = "#!/bin/sh\nexit 135\n"

FAUX_CODE_SERVER = r'''#!{python}
import json, os, pathlib, shutil, sys
d = pathlib.Path(sys.argv[sys.argv.index("--extensions-dir") + 1])
registre = d / "extensions.json"
def dossiers(): return sorted(p.name for p in d.glob("anthropic.claude-code-*") if (p / "package.json").is_file())
def lire():
    if not registre.exists(): registre.write_text(json.dumps(dossiers()))
    return json.loads(registre.read_text())
if "--list-extensions" in sys.argv:
    if lire(): print("anthropic.claude-code")
elif "--install-extension" in sys.argv:
    if lire(): print("already installed"); sys.exit(0)
    if os.environ.get("HORS_LIGNE"): sys.exit(1)
    b = d / "anthropic.claude-code-2.0.9-linux-x64" / "resources" / "native-binary" / "claude"
    if not b.exists():
        b.parent.mkdir(parents=True, exist_ok=True)
        b.write_text({sain!r}); b.chmod(0o755)
        (b.parents[2] / "package.json").write_text("{{}}")
    registre.write_text(json.dumps([b.parents[2].name]))
else:
    connus = lire()
    for nom in dossiers():
        if nom not in connus: shutil.rmtree(d / nom)
'''


def _extension(racine: Path, version: str, contenu: str, *, manifeste: bool = True) -> Path:
    dossier = racine / f"anthropic.claude-code-{version}-linux-x64"
    binaire = dossier / "resources" / "native-binary" / "claude"
    binaire.parent.mkdir(parents=True)
    binaire.write_text(contenu, encoding="utf-8")
    binaire.chmod(0o755)
    if manifeste:
        (dossier / "package.json").write_text("{}", encoding="utf-8")
    return dossier


class Banc:
    def __init__(self, tmp_path: Path) -> None:
        self.extensions, self.cache, self.bin = (tmp_path / n for n in ("extensions", "cache", "bin"))
        for d in (self.extensions, self.cache, self.bin):
            d.mkdir()
        self.code_server = tmp_path / "code-server"
        self.code_server.write_text(FAUX_CODE_SERVER.format(python=sys.executable, sain=SAIN), encoding="utf-8")
        self.code_server.chmod(0o755)

    def demarrer(self, **env: str) -> subprocess.CompletedProcess[str]:
        """L'init, puis code-server qui démarre et fait son ménage."""
        texte = INIT.read_text(encoding="utf-8")
        script = (
            "set -euo pipefail\n"
            "dire() { printf '%s\\n' \"$*\"; }\n"
            "avertir() { printf 'ATTENTION %s\\n' \"$*\" >&2; }\n"
            f'CODE_SERVER="{self.code_server}"\nEXTENSIONS="{self.extensions}"\n'
            f'CACHE_EXTENSIONS="{self.cache}"\nBIN="{self.bin}"\n'
            + texte[texte.index(DEBUT) : texte.index(FIN)]
            + '\n"$CODE_SERVER" --extensions-dir "$EXTENSIONS"\n'
        )
        r = subprocess.run(
            ["bash", "-c", script],
            env={"PATH": os.environ["PATH"], **env},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r.returncode == 0, r.stderr
        return r

    def claude(self) -> str:
        lien = self.bin / "claude"
        if not lien.exists():
            return ""
        return subprocess.run([str(lien), "--version"], capture_output=True, text=True).stdout.strip()

    def versions(self, racine: Path) -> list[str]:
        return sorted(p.name.split("-")[2] for p in racine.glob("anthropic.claude-code-*"))


@pytest.fixture
def banc(tmp_path: Path) -> Banc:
    return Banc(tmp_path)


@pytest.mark.parametrize("manifeste", [True, False])
@pytest.mark.parametrize("env", [{}, {"HORS_LIGNE": "1"}])
def test_un_cache_tronque_laisse_un_claude_qui_survit_a_code_server(banc: Banc, env: dict, manifeste: bool) -> None:
    _extension(banc.cache, "2.0.8", SAIN)
    _extension(banc.cache, "2.0.9", TRONQUE, manifeste=manifeste)
    banc.demarrer(**env)
    assert banc.claude() == "sain", "code-server a effacé l'extension que son registre ne nommait pas"
    registre = json.loads((banc.extensions / "extensions.json").read_text(encoding="utf-8"))
    assert [n.split("-")[2] for n in registre] == banc.versions(banc.extensions)


def test_une_copie_tronquee_ne_reste_pas_dans_le_cache(banc: Banc) -> None:
    _extension(banc.cache, "2.0.7", SAIN)
    _extension(banc.cache, "2.0.8", TRONQUE)
    banc.demarrer(HORS_LIGNE="1")
    assert banc.versions(banc.cache) == ["2.0.7"]


def test_une_extension_deja_en_place_mais_tronquee_est_remplacee(banc: Banc) -> None:
    dossier = _extension(banc.extensions, "2.0.9", TRONQUE)
    (banc.extensions / "extensions.json").write_text(json.dumps([dossier.name]), encoding="utf-8")
    banc.demarrer()
    assert banc.claude() == "sain"
    assert banc.versions(banc.cache) == ["2.0.9"]


def test_une_copie_vers_un_volume_plein_ne_reste_pas(banc: Banc, tmp_path: Path) -> None:
    """`cp` échoue à mi-chemin : le cache garde la version d'avant, pas un bout de la nouvelle."""
    _extension(banc.cache, "2.0.8", SAIN)
    _extension(banc.extensions, "2.0.9", SAIN)
    outils = tmp_path / "outils"
    outils.mkdir()
    faux_cp = outils / "cp"
    faux_cp.write_text(
        f'#!/bin/sh\ncase "$3" in "{banc.cache}"*) mkdir -p "$3/$(basename "$2")"; exit 1;; esac\nexec {shutil.which("cp")} "$@"\n',
        encoding="utf-8",
    )
    faux_cp.chmod(0o755)
    banc.demarrer(PATH=f"{outils}:{os.environ['PATH']}")
    assert banc.claude() == "sain"
    assert banc.versions(banc.cache) == ["2.0.8"]


def test_un_registre_qui_nomme_une_extension_disparue_n_empeche_pas_de_l_installer(banc: Banc) -> None:
    (banc.extensions / "extensions.json").write_text('["anthropic.claude-code-2.0.9-linux-x64"]', encoding="utf-8")
    banc.demarrer()
    assert banc.claude() == "sain"


def test_un_cache_sain_suffit_hors_ligne(banc: Banc) -> None:
    _extension(banc.cache, "2.0.9", SAIN)
    r = banc.demarrer(HORS_LIGNE="1")
    assert banc.claude() == "sain"
    assert "ATTENTION" not in r.stderr


def test_sans_reseau_ni_cache_on_le_dit(banc: Banc) -> None:
    r = banc.demarrer(HORS_LIGNE="1")
    assert banc.claude() == ""
    assert "aucun binaire claude" in r.stderr
