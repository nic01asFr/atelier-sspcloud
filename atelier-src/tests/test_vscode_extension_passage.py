"""L'extension de passage doit etre declaree au registre de code-server, pas seulement posee.

Depuis qu'on installe Claude Code par `code-server --install-extension`, le dossier
des extensions porte un registre `extensions.json`. VS Code ne charge alors que les
extensions qui y figurent : le dossier `atelier-ouvre-claude`, recopie a cote, restait
sur le disque sans jamais s'eveiller. Personne ne lisait `.atelier/session.json`, et le
lien « VS Code » ouvrait un code-server sans la conversation.

Le passage de main (`prepare_vscode_handoff`) pose donc l'extension et la declare, a
chaque ouverture : le correctif ne demande ni redemarrage du pod, ni geste de la personne.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_gateway.atelier import vscode_extension_passage as passage
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.vscode_handoff import prepare_vscode_handoff

ENTREE_CLAUDE = {
    "identifier": {"id": "anthropic.claude-code"},
    "version": "2.1.353",
    "location": {
        "$mid": 1,
        "fsPath": "/home/onyxia/.local/share/code-server/extensions/anthropic.claude-code-2.1.353-linux-x64",
        "path": "/home/onyxia/.local/share/code-server/extensions/anthropic.claude-code-2.1.353-linux-x64",
        "scheme": "file",
    },
    "relativeLocation": "anthropic.claude-code-2.1.353-linux-x64",
    "metadata": {"installedTimestamp": 1797883618955, "source": "gallery"},
}


def _source(racine: Path, version: str = "1.1.0") -> Path:
    dossier = racine / "source" / passage.NOM
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "package.json").write_text(
        json.dumps({"name": passage.NOM, "publisher": "atelier", "version": version, "main": "./extension.js"}),
        encoding="utf-8",
    )
    (dossier / "extension.js").write_text("// extension de passage\n", encoding="utf-8")
    return dossier


def _registre(extensions: Path) -> list[dict]:
    return json.loads((extensions / "extensions.json").read_text(encoding="utf-8"))


def _identifiants(extensions: Path) -> list[str]:
    return [e["identifier"]["id"] for e in _registre(extensions)]


@pytest.fixture
def extensions(tmp_path: Path) -> Path:
    dossier = tmp_path / "extensions"
    dossier.mkdir()
    (dossier / "extensions.json").write_text(json.dumps([ENTREE_CLAUDE]), encoding="utf-8")
    return dossier


def test_l_extension_posee_sans_declaration_n_etait_pas_chargee(extensions: Path, tmp_path: Path) -> None:
    # L'etat observe sur le pod : le dossier est la, le registre ne la nomme pas.
    source = _source(tmp_path)
    (extensions / passage.NOM).mkdir()
    (extensions / passage.NOM / "package.json").write_text((source / "package.json").read_text(encoding="utf-8"))
    assert "atelier.atelier-ouvre-claude" not in _identifiants(extensions)


def test_elle_est_posee_et_declaree(extensions: Path, tmp_path: Path) -> None:
    source = _source(tmp_path)
    assert passage.assurer_l_extension(extensions, source) is True
    assert (extensions / passage.NOM / "extension.js").read_text(encoding="utf-8") == "// extension de passage\n"
    assert _identifiants(extensions) == ["anthropic.claude-code", "atelier.atelier-ouvre-claude"]


def test_l_entree_porte_ce_que_le_registre_attend(extensions: Path, tmp_path: Path) -> None:
    passage.assurer_l_extension(extensions, _source(tmp_path))
    entree = _registre(extensions)[1]
    dossier = extensions / passage.NOM
    assert entree["version"] == "1.1.0"
    assert entree["relativeLocation"] == passage.NOM
    assert entree["location"] == {"$mid": 1, "fsPath": str(dossier), "path": dossier.as_posix(), "scheme": "file"}
    assert entree["metadata"]["source"] == "resource"
    assert isinstance(entree["metadata"]["installedTimestamp"], int)


def test_les_autres_extensions_ne_sont_pas_touchees(extensions: Path, tmp_path: Path) -> None:
    passage.assurer_l_extension(extensions, _source(tmp_path))
    assert _registre(extensions)[0] == ENTREE_CLAUDE


def test_une_seconde_ouverture_ne_change_rien(extensions: Path, tmp_path: Path) -> None:
    source = _source(tmp_path)
    passage.assurer_l_extension(extensions, source)
    avant = (extensions / "extensions.json").read_bytes()
    assert passage.assurer_l_extension(extensions, source) is False
    assert (extensions / "extensions.json").read_bytes() == avant


def test_une_nouvelle_version_remplace_l_entree_sans_la_doubler(extensions: Path, tmp_path: Path) -> None:
    passage.assurer_l_extension(extensions, _source(tmp_path, "1.1.0"))
    assert passage.assurer_l_extension(extensions, _source(tmp_path, "1.2.0")) is True
    assert _identifiants(extensions).count("atelier.atelier-ouvre-claude") == 1
    assert _registre(extensions)[1]["version"] == "1.2.0"


def test_un_registre_reecrit_par_une_installation_la_retrouve_declaree(extensions: Path, tmp_path: Path) -> None:
    # Le demarrage reinstalle Claude Code : le registre est reecrit sans nous.
    source = _source(tmp_path)
    passage.assurer_l_extension(extensions, source)
    (extensions / "extensions.json").write_text(json.dumps([ENTREE_CLAUDE]), encoding="utf-8")
    assert passage.assurer_l_extension(extensions, source) is True
    assert "atelier.atelier-ouvre-claude" in _identifiants(extensions)


def test_sans_registre_on_en_cree_un(tmp_path: Path) -> None:
    dossier = tmp_path / "extensions"
    dossier.mkdir()
    passage.assurer_l_extension(dossier, _source(tmp_path))
    assert _identifiants(dossier) == ["atelier.atelier-ouvre-claude"]


def test_un_registre_illisible_n_est_pas_ecrase(extensions: Path, tmp_path: Path) -> None:
    (extensions / "extensions.json").write_text("{pas du json", encoding="utf-8")
    passage.assurer_l_extension(extensions, _source(tmp_path))
    assert (extensions / "extensions.json").read_text(encoding="utf-8") == "{pas du json"


def test_une_source_absente_ne_fait_rien(extensions: Path, tmp_path: Path) -> None:
    avant = (extensions / "extensions.json").read_bytes()
    assert passage.assurer_l_extension(extensions, tmp_path / "absente") is False
    assert (extensions / "extensions.json").read_bytes() == avant


def test_aucun_fichier_temporaire_ne_reste(extensions: Path, tmp_path: Path) -> None:
    passage.assurer_l_extension(extensions, _source(tmp_path))
    assert sorted(p.name for p in extensions.iterdir()) == ["atelier-ouvre-claude", "extensions.json"]


def test_la_source_embarquee_est_celle_du_depot() -> None:
    source = passage.source_de_l_extension()
    assert (source / "package.json").is_file() and (source / "extension.js").is_file()
    manifeste = json.loads((source / "package.json").read_text(encoding="utf-8"))
    assert f"{manifeste['publisher']}.{manifeste['name']}" == "atelier.atelier-ouvre-claude"


def test_le_dossier_des_extensions_suit_la_variable_du_demarrage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ATELIER_EXTENSIONS", str(tmp_path / "ailleurs"))
    assert passage.dossier_des_extensions() == tmp_path / "ailleurs"
    monkeypatch.delenv("ATELIER_EXTENSIONS")
    assert passage.dossier_des_extensions() == Path.home() / ".local" / "share" / "code-server" / "extensions"


def test_le_passage_de_main_declare_l_extension(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    extensions = tmp_path / "ext"
    extensions.mkdir()
    (extensions / "extensions.json").write_text(json.dumps([ENTREE_CLAUDE]), encoding="utf-8")
    monkeypatch.setenv("ATELIER_EXTENSIONS", str(extensions))
    reglages.llm_key_path.parent.mkdir(parents=True, exist_ok=True)
    reglages.llm_key_path.write_text("factice", encoding="utf-8")
    prepare_vscode_handoff(reglages, "p", "conv-1", reglages.projects_dir / "p")
    assert "atelier.atelier-ouvre-claude" in _identifiants(extensions)
    assert (extensions / passage.NOM / "extension.js").is_file()


def test_un_echec_de_declaration_n_empeche_pas_le_passage(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def casse(*_a, **_k):
        raise PermissionError("registre en lecture seule")

    monkeypatch.setattr(passage, "assurer_l_extension", casse)
    reglages.llm_key_path.parent.mkdir(parents=True, exist_ok=True)
    reglages.llm_key_path.write_text("factice", encoding="utf-8")
    prepare_vscode_handoff(reglages, "p", "conv-1", reglages.projects_dir / "p")
    consigne = json.loads((reglages.projects_dir / "p" / ".atelier" / "session.json").read_text(encoding="utf-8"))
    assert consigne["session_id"] == "conv-1"
