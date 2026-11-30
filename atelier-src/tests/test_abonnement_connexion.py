"""Connecter le compte Claude depuis l'interface, avec un faux CLI.

Le faux `claude` imite ce que le vrai fait : `auth login` affiche une adresse
puis lit un code sur son entrée ; `auth status` dit s'il a des identifiants.
"""

from __future__ import annotations

import stat

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier import abonnement, abonnement_connexion as c

FAUX_CLI = """#!/bin/sh
d="$CLAUDE_CONFIG_DIR"
case "$1 $2" in
  "auth login")
    echo "Opening browser to sign in…"
    echo "https://claude.ai/oauth/authorize?abc"
    printf "Paste code here if prompted > "
    read code
    if [ "$code" = "BON-CODE-123456#etat" ]; then echo '{}' > "$d/.credentials.json"; exit 0; fi
    exit 1 ;;
  "auth status")
    if [ -f "$d/.credentials.json" ]; then echo '{"loggedIn": true, "authMethod": "oauth_token", "email": "moi@exemple.fr", "accessToken": "SECRET"}';
    else echo '{"loggedIn": false, "authMethod": "none"}'; fi ;;
  "auth logout") rm -f "$d/.credentials.json" ;;
esac
"""


@pytest.fixture()
def faux_cli(reglages):
    cli = reglages.claude_bin
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text(FAUX_CLI)
    cli.chmod(cli.stat().st_mode | stat.S_IXUSR)
    yield reglages
    c.annuler()


def test_on_se_connecte_en_deux_temps(faux_cli) -> None:
    assert c.etat(faux_cli)["connecte"] is False
    assert c.demarrer(faux_cli) == {"url": "https://claude.ai/oauth/authorize?abc"}
    assert c.etat(faux_cli)["connexion_en_cours"] is True
    rendu = c.terminer(faux_cli, "BON-CODE-123456#etat")
    assert rendu["connecte"] is True and rendu["compte"] == "moi@exemple.fr"
    assert "SECRET" not in str(rendu) and abonnement.est_connecte(faux_cli)
    assert (abonnement.dossier_de_configuration(faux_cli).stat().st_mode & 0o077) == 0


def test_un_mauvais_code_est_refuse_et_la_connexion_s_eteint(faux_cli) -> None:
    c.demarrer(faux_cli)
    with pytest.raises(c.ErreurConnexion, match="refusé"):
        c.terminer(faux_cli, "MAUVAIS-CODE-123456")
    assert c.etat(faux_cli)["connexion_en_cours"] is False


def test_un_code_de_forme_absurde_ne_part_pas_au_cli(faux_cli) -> None:
    c.demarrer(faux_cli)
    for code in ("", "court", "a b c d e f g h", "x" * 700, "ok-ok-ok-ok\nrm -rf"):
        with pytest.raises(c.ErreurConnexion):
            c.terminer(faux_cli, code)


def test_sans_connexion_en_cours_le_code_est_refuse(faux_cli) -> None:
    with pytest.raises(c.ErreurConnexion, match="Aucune connexion"):
        c.terminer(faux_cli, "BON-CODE-123456#etat")


def test_se_deconnecter_efface_les_identifiants(faux_cli) -> None:
    c.demarrer(faux_cli)
    c.terminer(faux_cli, "BON-CODE-123456#etat")
    assert c.deconnecter(faux_cli)["connecte"] is False
    assert not abonnement.est_connecte(faux_cli)


def test_le_cli_ne_voit_aucune_variable_de_l_autre_source(faux_cli, monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "cle-sspcloud")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "autre-compte")
    env = c._env(faux_cli)
    assert "ANTHROPIC_API_KEY" not in env and "CLAUDE_CODE_OAUTH_TOKEN" not in env
    assert env["CLAUDE_CONFIG_DIR"] == str(abonnement.dossier_de_configuration(faux_cli))


def _entete(atelier: TestClient) -> dict[str, str]:
    cle = atelier.app.state.settings.owner_key_path.read_text(encoding="utf-8").strip()
    return {"Authorization": f"Bearer {cle}"}


def test_la_cle_du_proprietaire_ne_connecte_pas_un_compte(atelier: TestClient) -> None:
    """Connecter est réservé à la personne (la session de l'interface), pas aux agents."""
    h = _entete(atelier)
    assert atelier.get("/v1/abonnement", headers=h).status_code == 200
    assert atelier.post("/v1/abonnement/connexion", headers=h).status_code == 403
    assert atelier.post("/v1/abonnement/code", headers=h, json={"code": "BON-CODE-123456"}).status_code == 403
    assert atelier.delete("/v1/abonnement", headers=h).status_code == 403
