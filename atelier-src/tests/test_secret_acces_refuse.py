"""Un secret dont l'accès est refusé se dit en clair : jamais une erreur serveur, jamais sa valeur.

Constaté sur le pod : l'ouverture du bureau Unreal dans le panneau répondait
« Internal Server Error », parce que `lstat` sur `.secrets/apps/<nom>` levait
`PermissionError` (le dossier `apps` n'était pas traversable par le service) et
que seul `FileNotFoundError` était attendu.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from mcp_gateway.atelier.apps.secrets import SecretIllisible, lire_secret

VALEUR = "valeur-qui-ne-doit-jamais-sortir"


def _secret(dossier: Path, texte: str = VALEUR) -> Path:
    """Un secret tel que l'Atelier l'exige : fichier ordinaire, fermé aux autres (0600)."""
    chemin = dossier / "unreal-bureau"
    chemin.write_text(texte, encoding="utf-8")
    os.chmod(chemin, 0o600)
    return chemin


def _refuser(*_a: object, **_k: object) -> None:
    raise PermissionError(13, "Permission denied")


def test_un_secret_dont_l_acces_est_refuse_se_dit_en_clair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _secret(tmp_path)
    monkeypatch.setattr(Path, "lstat", _refuser)
    with pytest.raises(SecretIllisible) as exc:
        lire_secret(tmp_path, "unreal-bureau")
    message = str(exc.value)
    assert "unreal-bureau" in message, "le message nomme le secret"
    assert "accès refusé" in message, "et dit ce qui manque : le droit de le lire"
    assert VALEUR not in message


def test_un_secret_qui_se_lit_mal_apres_coup_se_dit_aussi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _secret(tmp_path)
    monkeypatch.setattr(Path, "read_text", _refuser)
    with pytest.raises(SecretIllisible) as exc:
        lire_secret(tmp_path, "unreal-bureau")
    assert "accès refusé" in str(exc.value)
    assert VALEUR not in str(exc.value)


def test_un_secret_lisible_se_lit_toujours(tmp_path: Path) -> None:
    _secret(tmp_path, VALEUR + "\n")
    assert lire_secret(tmp_path, "unreal-bureau") == VALEUR


def test_un_secret_manquant_garde_son_message(tmp_path: Path) -> None:
    with pytest.raises(SecretIllisible, match="secret manquant : absent"):
        lire_secret(tmp_path, "absent")
