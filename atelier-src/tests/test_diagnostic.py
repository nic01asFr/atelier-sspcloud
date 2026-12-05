"""Le diagnostic : lecture seule, sans secret, utile pour contrôler une relève."""

from __future__ import annotations

import json

from mcp_gateway.atelier.diagnostic import _option, mode_d_ecoute


def test_le_mode_d_ecoute_ne_lit_que_des_options_connues() -> None:
    argv = ["python3", "-m", "mcp_gateway.atelier.app", "--releve", "--host", "0.0.0.0", "--port", "8787", "--sonde-port", "9787"]
    assert mode_d_ecoute(argv) == {"releve": True, "port": "8787", "sonde_port": "9787"}
    assert mode_d_ecoute(["x"]) == {"releve": False, "port": None, "sonde_port": None}


def test_une_valeur_non_numerique_n_est_pas_rendue() -> None:
    assert _option(["--port", "secret-abc"], "--port") is None


def test_la_route_exige_la_cle_et_ne_montre_ni_secret_ni_chemin(atelier, cle_du_proprietaire) -> None:  # noqa: ANN001
    assert atelier.get("/v1/diagnostic").status_code in (401, 403)
    r = atelier.get("/v1/diagnostic", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 200
    corps = r.json()
    for cle in ("version", "interface", "pid", "ecoute", "ateliers_sur_le_port", "arret_attente_s", "tours_en_cours"):
        assert cle in corps
    assert cle_du_proprietaire not in json.dumps(corps)
    assert "/tmp" not in json.dumps(corps) and "secrets" not in json.dumps(corps)
