"""Les secrets d'une vue de bureau ou d'application : l'interface les écrit là où les vues les lisent.

Les vues (`atelier.vues` d'un connecteur) lisent `secret:<réf>` dans `~/work/.secrets/apps/`, alors que
Réglages > Secrets écrivait à la racine de `~/work/.secrets/` : le secret d'un bureau créé depuis l'interface
restait introuvable (« Le jeton de ce service est introuvable »). Ce qu'on éprouve ici : le rangement `apps`
choisi à l'écriture, les secrets attendus par les vues déclarées, et les murs inchangés (valeur jamais rendue,
fichier fermé, noms de l'Atelier refusés).

Les valeurs sont fictives.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier.apps.secrets import lire_secret
from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
from mcp_gateway.db import connect

INTERFACE = {"X-Atelier-Interface": "1", "Sec-Fetch-Site": "same-origin"}
VALEUR = "utilisateur-fictif:motdepasse-fictif-NE-DOIT-JAMAIS-SORTIR"


def _cle(atelier: TestClient) -> dict[str, str]:
    cle = atelier.app.state.settings.owner_key_path.read_text(encoding="utf-8").strip()
    return {"Authorization": f"Bearer {cle}"}


def _session(atelier: TestClient) -> None:
    assert atelier.post("/v1/auth/cookie", headers=_cle(atelier)).status_code == 200


def _racine(atelier: TestClient) -> Path:
    return Path(atelier.app.state.settings.secrets_dir)


def _declarer_une_vue(atelier: TestClient, connecteur: str = "unreal", secret: str = "unreal-bureau") -> None:
    """Un connecteur du pool dont la vue lit `secret:<secret>` (comme le propose le descripteur d'un service)."""
    conn = connect(atelier.app.state.settings.gateway_db_path)
    try:
        IntegratedMcpStore(conn).upsert(
            connecteur,
            {
                "url": "http://ue-desktop:8100/mcp",
                "enabled": True,
                "atelier": {
                    "vues": [
                        {
                            "nom": "bureau",
                            "genre": "bureau",
                            "titre": "Bureau Unreal",
                            "amont": "http://ue-desktop:8080",
                            "vnc": "/websockify",
                            "jeton": {"depuis": f"secret:{secret}", "pose": "entete:Authorization", "schema": "basic"},
                        }
                    ]
                },
            },
        )
    finally:
        conn.close()


def test_le_secret_de_vue_est_ecrit_dans_apps_ferme_et_ne_ressort_jamais(atelier: TestClient) -> None:
    corps = {"valeur": VALEUR}
    assert atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json=corps).status_code == 401
    r = atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json=corps, headers=_cle(atelier))
    assert r.status_code == 403 and VALEUR not in r.text  # la clé du propriétaire n'écrit aucun secret

    _session(atelier)
    r = atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json={"valeur": f" {VALEUR}\n"}, headers=INTERFACE)
    assert r.status_code == 200 and r.json()["nouveau"] is True and r.json()["rangement"] == "apps" and VALEUR not in r.text

    fichier = _racine(atelier) / "apps" / "unreal-bureau"
    assert fichier.read_text(encoding="utf-8") == VALEUR
    assert not (_racine(atelier) / "unreal-bureau").exists()  # pas à la racine
    if os.name == "posix":
        assert stat.S_IMODE(fichier.stat().st_mode) == 0o600
        assert stat.S_IMODE(fichier.parent.stat().st_mode) == 0o700
    # Ce que la vue lira, avec les mêmes murs que le relais.
    assert lire_secret(_racine(atelier) / "apps", "unreal-bureau") == VALEUR
    journal = json.dumps(atelier.app.state.journal_unique.lire())
    assert VALEUR not in journal and "secret_ecrire" in journal


def test_sans_rangement_le_secret_reste_a_la_racine(atelier: TestClient) -> None:
    _session(atelier)
    r = atelier.put("/v1/secrets/grist_cle", json={"valeur": VALEUR}, headers=INTERFACE)
    assert r.status_code == 200 and r.json()["rangement"] == "general"
    assert (_racine(atelier) / "grist_cle").is_file() and not (_racine(atelier) / "apps").exists()


def test_un_rangement_inconnu_est_refuse(atelier: TestClient) -> None:
    _session(atelier)
    r = atelier.put("/v1/secrets/unreal-bureau?rangement=ailleurs", json={"valeur": VALEUR}, headers=INTERFACE)
    assert r.status_code == 422 and VALEUR not in r.text
    assert not (_racine(atelier) / "apps").exists() and not (_racine(atelier) / "ailleurs").exists()


@pytest.mark.parametrize("nom", ["atelier_owner_key", "atelier_inconnu_de_demain", "llm_api_key", "github_token"])
def test_les_noms_de_l_atelier_restent_refuses_dans_apps(atelier: TestClient, nom: str) -> None:
    _session(atelier)
    r = atelier.put(f"/v1/secrets/{nom}?rangement=apps", json={"valeur": VALEUR}, headers=INTERFACE)
    assert r.status_code in (403, 409) and VALEUR not in r.text
    assert not (_racine(atelier) / "apps" / nom).exists()


def test_un_dossier_apps_qui_est_un_lien_est_refuse(atelier: TestClient, tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("liens symboliques : posix seulement")
    ailleurs = tmp_path / "ailleurs"
    ailleurs.mkdir()
    (_racine(atelier) / "apps").symlink_to(ailleurs)
    _session(atelier)
    r = atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json={"valeur": VALEUR}, headers=INTERFACE)
    assert r.status_code == 409 and VALEUR not in r.text
    assert not (ailleurs / "unreal-bureau").exists()


def test_les_secrets_attendus_par_les_vues_sont_annonces(atelier: TestClient) -> None:
    _session(atelier)
    _declarer_une_vue(atelier)
    liste = atelier.get("/v1/secrets", headers=INTERFACE).json()
    assert liste["attendus"] == [{"nom": "unreal-bureau", "pour": ["unreal : bureau"]}]

    # Un fichier du même nom à la racine ne satisfait pas la vue : elle ne lit pas là.
    atelier.put("/v1/secrets/unreal-bureau", json={"valeur": VALEUR}, headers=INTERFACE)
    liste = atelier.get("/v1/secrets", headers=INTERFACE).json()
    assert [a["nom"] for a in liste["attendus"]] == ["unreal-bureau"]

    atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json={"valeur": VALEUR}, headers=INTERFACE)
    liste = atelier.get("/v1/secrets", headers=INTERFACE)
    assert VALEUR not in liste.text
    corps = liste.json()
    assert corps["attendus"] == []
    ligne = next(x for x in corps["secrets"] if x["nom"] == "unreal-bureau" and x["rangement"] == "apps")
    assert ligne["protege"] is True and ligne["utilise_par"] == ["unreal"] and ligne["modifie"]
    assert any(x["nom"] == "unreal-bureau" and x["rangement"] == "general" for x in corps["secrets"])


def test_un_connecteur_hors_service_n_attend_rien(atelier: TestClient) -> None:
    _session(atelier)
    _declarer_une_vue(atelier)
    conn = connect(atelier.app.state.settings.gateway_db_path)
    try:
        IntegratedMcpStore(conn).set_enabled("unreal", False)
    finally:
        conn.close()
    assert atelier.get("/v1/secrets", headers=INTERFACE).json()["attendus"] == []


def test_retirer_un_secret_utilise_par_une_vue_est_refuse(atelier: TestClient) -> None:
    _session(atelier)
    _declarer_une_vue(atelier)
    atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json={"valeur": VALEUR}, headers=INTERFACE)
    r = atelier.delete("/v1/secrets/unreal-bureau?rangement=apps", headers=INTERFACE)
    assert r.status_code == 409 and "unreal" in r.text
    assert (_racine(atelier) / "apps" / "unreal-bureau").is_file()


def test_retirer_un_secret_de_vue_inutilise(atelier: TestClient) -> None:
    _session(atelier)
    atelier.put("/v1/secrets/orphelin?rangement=apps", json={"valeur": VALEUR}, headers=INTERFACE)
    atelier.put("/v1/secrets/orphelin", json={"valeur": VALEUR}, headers=INTERFACE)  # même nom, à la racine
    r = atelier.delete("/v1/secrets/orphelin?rangement=apps", headers=INTERFACE)
    assert r.status_code == 200 and r.json()["rangement"] == "apps"
    assert not (_racine(atelier) / "apps" / "orphelin").exists()
    assert (_racine(atelier) / "orphelin").is_file()  # l'autre n'est pas touché


def test_changer_la_valeur_d_un_secret_de_vue_ne_dit_pas_nouveau(atelier: TestClient) -> None:
    _session(atelier)
    atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json={"valeur": VALEUR}, headers=INTERFACE)
    r = atelier.put("/v1/secrets/unreal-bureau?rangement=apps", json={"valeur": "autre:valeur-fictive"}, headers=INTERFACE)
    assert r.status_code == 200 and r.json()["nouveau"] is False
    assert lire_secret(_racine(atelier) / "apps", "unreal-bureau") == "autre:valeur-fictive"
