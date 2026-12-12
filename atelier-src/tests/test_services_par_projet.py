"""Le contrat des applications de bureau par projet : sa lecture dans le pool.

Voir docs/vision/apps-bureau-contrat.md. Un connecteur qui ne déclare rien
garde le comportement d'avant ; une déclaration fautive est refusée avec sa
raison, sans jamais casser la lecture des autres.
"""

from __future__ import annotations

from mcp_gateway.atelier.apps.bureaux import Jeton, lire_vue
from mcp_gateway.atelier.apps.services_par_projet import ServiceParProjet, services_par_projet

DECLARATION = {
    "amont": "http://blender-remote-mcp:8100",
    "echange": "/v1/projets/{slug}/fichiers",
    "lourds_au_dela_mo": 50,
    "jeton": {"depuis": "entete:Authorization", "pose": "entete:Authorization"},
}


def _pool(projets=DECLARATION, **entree):
    return {"blender": {"url": "https://blender.example/mcp", "atelier": {"projets": projets}, **entree}}


def test_declaration_complete_lue():
    services, erreurs = services_par_projet(_pool())
    assert erreurs == []
    assert services == {
        "blender": ServiceParProjet(
            connecteur="blender",
            amont="http://blender-remote-mcp:8100",
            echange="/v1/projets/{slug}/fichiers",
            lourds_au_dela_octets=50 * 1024 * 1024,
            jeton=Jeton("entete", "Authorization", "entete", "Authorization"),
        )
    }


def test_seuil_par_defaut_50_mo():
    sans_seuil = {k: v for k, v in DECLARATION.items() if k != "lourds_au_dela_mo"}
    services, _ = services_par_projet(_pool(sans_seuil))
    assert services["blender"].lourds_au_dela_octets == 50 * 1024 * 1024


def test_sans_declaration_rien():
    assert services_par_projet({"blender": {"url": "https://blender.example/mcp"}}) == ({}, [])
    assert services_par_projet({"blender": {"atelier": {"vues": []}}}) == ({}, [])


def test_echange_sans_slug_refuse():
    services, erreurs = services_par_projet(_pool({**DECLARATION, "echange": "/v1/fichiers"}))
    assert services == {}
    assert erreurs and erreurs[0]["connecteur"] == "blender" and "{slug}" in erreurs[0]["raison"]


def test_amont_boucle_locale_refuse():
    services, erreurs = services_par_projet(_pool({**DECLARATION, "amont": "http://localhost:8100"}))
    assert services == {}
    assert len(erreurs) == 1


def test_connecteur_desactive_ignore():
    assert services_par_projet(_pool(enabled=False)) == ({}, [])


def test_declaration_qui_n_est_pas_un_objet_refusee():
    services, erreurs = services_par_projet(_pool("oui"))
    assert services == {} and len(erreurs) == 1


VUE = {"nom": "bureau", "genre": "bureau", "amont": "http://blender-remote-mcp:6080"}


def test_vue_par_projet_lue():
    assert lire_vue("blender", {**VUE, "par_projet": True}).par_projet is True


def test_vue_sans_par_projet_faux():
    assert lire_vue("blender", VUE).par_projet is False
