"""Le contrat des applications de bureau par projet : sa lecture dans le pool.

Voir docs/vision/apps-bureau-contrat.md. Un connecteur qui ne déclare rien
garde le comportement d'avant ; une déclaration fautive est refusée avec sa
raison, sans jamais casser la lecture des autres.
"""

from __future__ import annotations

import pytest

from mcp_gateway.atelier.apps.bureaux import DeclarationInvalide, Jeton, lire_vue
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


# ── Le bureau du projet (contrat, section 5) ─────────────────────────────


def _vue(par_projet: bool = True):
    brut = {"nom": "bureau", "genre": "bureau", "amont": "http://blender-remote-mcp:6080"}
    if par_projet:
        brut["par_projet"] = True
    return lire_vue("blender", brut)


def test_accueil_du_bureau_du_projet() -> None:
    adresse = _vue().accueil_du_projet("bati-3d")
    assert adresse.startswith("/_services/blender/bureau/p/bati-3d/vnc.html?")
    assert "path=_services%2Fblender%2Fbureau%2Fp%2Fbati-3d%2Fwebsockify" in adresse


def test_chemin_amont_du_projet() -> None:
    vue = _vue()
    assert vue.chemin_amont("/_services/blender/bureau/p/bati-3d/websockify") == "/projets/bati-3d/websockify"
    assert vue.chemin_amont("/_services/blender/bureau/p/bati-3d") == "/projets/bati-3d/"
    # Hors du sous-chemin d'un projet : comme aujourd'hui.
    assert vue.chemin_amont("/_services/blender/bureau/websockify") == "/websockify"


def test_vue_sans_par_projet_ignore_le_projet() -> None:
    vue = _vue(par_projet=False)
    assert vue.accueil_du_projet("bati-3d") == vue.adresse_accueil
    assert vue.accueil_du_projet("") == vue.adresse_accueil
    assert vue.chemin_amont("/_services/blender/bureau/p/bati-3d/websockify") == "/p/bati-3d/websockify"


@pytest.mark.parametrize("slug", ["../x", "A B", "x/y", "-x", "a" * 101])
def test_slug_invalide_refuse(slug: str) -> None:
    with pytest.raises(DeclarationInvalide):
        _vue().accueil_du_projet(slug)


def test_chemin_amont_slug_invalide_garde_le_sous_chemin_hors_projet() -> None:
    # Un slug hostile dans le chemin ne devient jamais /projets/<…> chez l'amont.
    assert not (_vue().chemin_amont("/_services/blender/bureau/p/..%2Fx/websockify") or "").startswith("/projets/")


def test_fiche_annonce_par_projet_seulement_s_il_est_vrai() -> None:
    assert _vue().fiche()["par_projet"] is True
    assert "par_projet" not in _vue(par_projet=False).fiche()


@pytest.mark.parametrize(
    "chemin",
    [
        "/_services/blender/bureau/p/bati-3d/../../x",
        "/_services/blender/bureau/p/bati-3d/a/./b",
        "/_services/blender/bureau/p/BAD/x",
        "/_services/blender/bureau/p/../x",
    ],
)
def test_le_relais_du_projet_refuse_ce_qui_sortirait(chemin: str) -> None:
    assert _vue().chemin_amont(chemin) is None
