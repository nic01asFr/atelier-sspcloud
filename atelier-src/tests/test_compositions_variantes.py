"""Les variantes d'outil (lot 6) : trois modes par paramètre, défauts, dérive, masquage.

Une variante est un outil existant dont on a réglé les paramètres. Jusqu'ici elle
ne savait que figer des valeurs ; ce qu'elle ne figeait pas était exposé tel quel,
un argument inconnu passait sans rien dire et un outil source qui changeait la
laissait échouer sans explication. Ces épreuves tiennent :

1. les trois modes : exposé (renommé, redécrit, avec défaut), fixé, caché ;
2. le défaut d'un paramètre exposé, appliqué à l'exécution ;
3. le refus explicite d'un paramètre fixé ou caché passé par l'appelant ;
4. la dérive : l'outil source disparaît ou change, la variante est marquée obsolète
   (liste, détail, appel) au lieu d'échouer sans explication, et se reconfirme ;
5. le masquage d'une valeur fixée qui a l'air d'un secret ;
6. la compatibilité avec les variantes déjà enregistrées.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect
from mcp_gateway.tool_cache import save_upstream_tools

SCHEMA_RENDRE: dict[str, Any] = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string", "description": "Le sujet"},
        "taille": {"type": "string", "enum": ["512", "1024"]},
        "seed": {"type": "integer"},
        "api_key": {"type": "string"},
    },
    "required": ["prompt"],
}


class Outils:
    def __init__(self) -> None:
        self.appels: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append((nom, arguments))
        return {"content": [{"type": "text", "text": json.dumps({"ok": True})}]}


def publier_les_outils(service: CompositionService, schema: dict[str, Any] | None = SCHEMA_RENDRE, *, autres: bool = True) -> None:
    outils: list[dict[str, Any]] = []
    if schema is not None:
        outils.append({"name": "rendre", "description": "Rend une image", "inputSchema": schema})
    if autres:
        outils.append({"name": "autre", "description": "Un autre outil", "inputSchema": {"type": "object", "properties": {}}})
    save_upstream_tools(service.db, "registry:x", "x", outils)


@pytest.fixture
def banc(atelier, cle_du_proprietaire, tmp_path):
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    atelier.app.state.compositions = service
    publier_les_outils(service)
    entetes = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    return atelier, service, outils, entetes


MODES: dict[str, Any] = {
    "prompt": {"mode": "expose", "name": "sujet", "description": "Ce qu'on dessine"},
    "taille": {"mode": "fixe", "value": "1024"},
    "seed": {"mode": "cache", "value": 7},
}


def creer(client, entetes, modes: dict[str, Any] | None = None, **plus: Any):
    corps = {"tool": "x__rendre", "name": "Rendre carré", "modes": MODES if modes is None else modes, **plus}
    return client.post("/v1/mcp/tool-variants", headers=entetes, json=corps)


def lancer(service: CompositionService, comp_id: str, entrees: dict[str, Any]) -> dict[str, Any]:
    import asyncio

    return asyncio.run(service.execute(comp_id, entrees, persist=False))


def detail(client, entetes, comp_id: str) -> dict[str, Any]:
    return client.get(f"/v1/compositions/{comp_id}", headers=entetes).json()


# ── 1. Les trois modes ────────────────────────────────────────────────────


def test_expose_fixe_et_cache_donnent_le_schema_et_l_etape_attendus(banc) -> None:
    client, service, _, entetes = banc

    r = creer(client, entetes)

    assert r.status_code == 200, r.text
    d = detail(client, entetes, r.json()["id"])["definition"]
    assert d["steps"][0]["parameters"] == {
        "prompt": "${input.sujet}", "taille": "1024", "seed": 7, "api_key": "${input.api_key}",
    }
    schema = d["input_schema"]
    assert set(schema["properties"]) == {"sujet", "api_key"}
    assert schema["properties"]["sujet"]["description"] == "Ce qu'on dessine"
    assert schema["properties"]["sujet"]["type"] == "string"
    assert schema["required"] == ["sujet"]
    assert schema["additionalProperties"] is False


def test_un_parametre_non_precise_reste_expose_sous_son_nom(banc) -> None:
    client, service, _, entetes = banc

    r = creer(client, entetes, {"taille": {"mode": "fixe", "value": "512"}})

    schema = detail(client, entetes, r.json()["id"])["definition"]["input_schema"]
    assert set(schema["properties"]) == {"prompt", "seed", "api_key"}
    assert schema["required"] == ["prompt"]
    assert schema["properties"]["seed"]["type"] == "integer"


def test_la_variante_reste_un_outil_promu_dont_le_schema_n_a_que_l_expose(banc) -> None:
    client, service, _, entetes = banc

    r = creer(client, entetes)

    assert r.json()["tool"] == "composition_rendre_carre"
    outil = next(t for t in service.promoted_tools() if t["name"] == "composition_rendre_carre")
    assert set(outil["inputSchema"]["properties"]) == {"sujet", "api_key"}
    assert "taille" not in outil["inputSchema"]["properties"] and "seed" not in outil["inputSchema"]["properties"]


def test_un_mode_inconnu_est_refuse(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"taille": {"mode": "secret", "value": "1"}})

    assert r.status_code == 400
    assert "mode" in r.text and "taille" in r.text


def test_un_parametre_fixe_ou_cache_sans_valeur_est_refuse(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"taille": {"mode": "fixe"}})
    assert r.status_code == 400 and "valeur" in r.text

    r = creer(client, entetes, {"seed": {"mode": "cache"}})
    assert r.status_code == 400 and "valeur" in r.text


def test_un_parametre_que_l_outil_ne_connait_pas_est_refuse(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"couleur": {"mode": "fixe", "value": "rouge"}})

    assert r.status_code == 400
    assert "couleur" in r.text


def test_deux_parametres_ne_peuvent_pas_prendre_le_meme_nom_expose(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"prompt": {"mode": "expose", "name": "x"}, "seed": {"mode": "expose", "name": "x"}})

    assert r.status_code == 400
    assert "x" in r.text


def test_un_nom_expose_doit_etre_un_identifiant(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"prompt": {"mode": "expose", "name": "le sujet !"}})

    assert r.status_code == 400
    assert "nom" in r.text.lower()


def test_une_valeur_du_mauvais_type_est_refusee_a_l_enregistrement(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"seed": {"mode": "cache", "value": "sept"}})

    assert r.status_code == 400
    assert "seed" in r.text


# ── 2. Le défaut s'applique à l'exécution ─────────────────────────────────


def test_le_defaut_d_un_parametre_expose_est_applique_s_il_n_est_pas_donne(banc) -> None:
    client, service, outils, entetes = banc
    modes = {"taille": {"mode": "expose", "default": "512"}}
    comp_id = creer(client, entetes, modes).json()["id"]

    lancer(service, comp_id, {"prompt": "un phare"})

    assert outils.appels[-1][1]["taille"] == "512"


def test_un_parametre_expose_avec_defaut_n_est_plus_obligatoire(banc) -> None:
    client, _, _, entetes = banc
    modes = {"prompt": {"mode": "expose", "default": "un paysage"}}
    comp_id = creer(client, entetes, modes).json()["id"]

    schema = detail(client, entetes, comp_id)["definition"]["input_schema"]
    assert schema["properties"]["prompt"]["default"] == "un paysage"
    assert "prompt" not in schema.get("required", [])


def test_la_valeur_donnee_l_emporte_sur_le_defaut(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes, {"taille": {"mode": "expose", "default": "512"}}).json()["id"]

    lancer(service, comp_id, {"prompt": "un phare", "taille": "1024"})

    assert outils.appels[-1][1]["taille"] == "1024"


def test_un_defaut_hors_de_la_liste_de_l_outil_est_refuse(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"taille": {"mode": "expose", "default": "2048"}})

    assert r.status_code == 400
    assert "taille" in r.text


def test_les_valeurs_imposees_partent_avec_l_appel(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    lancer(service, comp_id, {"sujet": "un phare"})

    assert outils.appels == [("x__rendre", {"prompt": "un phare", "taille": "1024", "seed": 7})]


def test_un_parametre_expose_facultatif_non_donne_n_est_pas_envoye(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    lancer(service, comp_id, {"sujet": "un phare"})
    assert "api_key" not in outils.appels[-1][1]

    lancer(service, comp_id, {"sujet": "un phare", "api_key": "k1"})
    assert outils.appels[-1][1]["api_key"] == "k1"


# ── 3. Refus explicite d'un paramètre imposé ──────────────────────────────


def test_passer_un_parametre_fixe_est_refuse_en_le_disant(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    with pytest.raises(ValueError) as erreur:
        lancer(service, comp_id, {"sujet": "un phare", "taille": "512"})

    assert "taille" in str(erreur.value) and "fixé" in str(erreur.value)
    assert outils.appels == []


def test_passer_un_parametre_cache_est_refuse_sans_en_reveler_la_valeur(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    with pytest.raises(ValueError) as erreur:
        lancer(service, comp_id, {"sujet": "un phare", "seed": 99})

    assert "seed" in str(erreur.value)
    assert "7" not in str(erreur.value)
    assert outils.appels == []


def test_un_argument_inconnu_n_est_plus_ignore_en_silence(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    with pytest.raises(ValueError) as erreur:
        lancer(service, comp_id, {"sujet": "un phare", "couleur": "rouge"})

    assert "couleur" in str(erreur.value)
    assert outils.appels == []


def test_la_route_d_execution_repond_400_avec_le_message(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    r = client.post(f"/v1/compositions/{comp_id}/execute", headers=entetes, json={"inputs": {"sujet": "x", "taille": "512"}})

    assert r.status_code == 400
    assert "taille" in r.text and "fixé" in r.text


# ── 4. Dérive ─────────────────────────────────────────────────────────────


def test_une_variante_a_jour_n_est_pas_obsolete(banc) -> None:
    client, service, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    assert detail(client, entetes, comp_id)["obsolete"] is None
    assert next(c for c in client.get("/v1/compositions", headers=entetes).json()["compositions"] if c["id"] == comp_id)["obsolete"] is None


def test_l_outil_source_disparu_rend_la_variante_obsolete_partout(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    publier_les_outils(service, None)  # « rendre » n'existe plus, « autre » reste

    d = detail(client, entetes, comp_id)
    assert d["obsolete"]["raison"] == "disparu"
    assert "x__rendre" in d["obsolete"]["message"]
    liste = client.get("/v1/compositions", headers=entetes).json()["compositions"]
    assert next(c for c in liste if c["id"] == comp_id)["obsolete"]["raison"] == "disparu"

    with pytest.raises(ValueError) as erreur:
        lancer(service, comp_id, {"sujet": "un phare"})
    assert "obsolète" in str(erreur.value) and "x__rendre" in str(erreur.value)
    assert outils.appels == []


def test_la_route_d_execution_repond_409_pour_une_variante_obsolete(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    publier_les_outils(service, None)

    r = client.post(f"/v1/compositions/{comp_id}/execute", headers=entetes, json={"inputs": {"sujet": "x"}})

    assert r.status_code == 409
    assert "obsolète" in r.text and "x__rendre" in r.text
    assert outils.appels == []


def test_un_schema_source_modifie_rend_la_variante_obsolete_et_dit_ce_qui_a_change(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    del nouveau["properties"]["seed"]
    nouveau["properties"]["ratio"] = {"type": "number"}
    publier_les_outils(service, nouveau)

    obsolete = detail(client, entetes, comp_id)["obsolete"]

    assert obsolete["raison"] == "modifie"
    assert "seed" in obsolete["message"] and "ratio" in obsolete["message"]
    with pytest.raises(ValueError) as erreur:
        lancer(service, comp_id, {"sujet": "un phare"})
    assert "obsolète" in str(erreur.value)
    assert outils.appels == []


def test_un_type_modifie_est_une_derive(banc) -> None:
    client, service, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    nouveau["properties"]["seed"] = {"type": "string"}
    publier_les_outils(service, nouveau)

    obsolete = detail(client, entetes, comp_id)["obsolete"]

    assert obsolete["raison"] == "modifie" and "seed" in obsolete["message"]


def test_changer_seulement_une_description_n_est_pas_une_derive(banc) -> None:
    client, service, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    nouveau["properties"]["prompt"]["description"] = "Autre libellé"
    publier_les_outils(service, nouveau)

    assert detail(client, entetes, comp_id)["obsolete"] is None


def test_un_cache_d_outils_vide_ne_prouve_rien(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    service.db.execute("DELETE FROM upstream_tool_cache")
    service.db.commit()

    assert detail(client, entetes, comp_id)["obsolete"] is None
    lancer(service, comp_id, {"sujet": "un phare"})
    assert len(outils.appels) == 1


def test_reconfirmer_apres_un_changement_compatible_remet_la_variante_a_jour(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    nouveau["properties"]["ratio"] = {"type": "number"}
    publier_les_outils(service, nouveau)
    assert detail(client, entetes, comp_id)["obsolete"]["raison"] == "modifie"

    r = client.post(f"/v1/compositions/{comp_id}/reconfirmer-la-source", headers=entetes)

    assert r.status_code == 200, r.text
    assert detail(client, entetes, comp_id)["obsolete"] is None
    lancer(service, comp_id, {"sujet": "un phare"})
    assert len(outils.appels) == 1


def test_reconfirmer_est_refuse_si_un_parametre_utilise_a_disparu(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    del nouveau["properties"]["seed"]
    publier_les_outils(service, nouveau)

    r = client.post(f"/v1/compositions/{comp_id}/reconfirmer-la-source", headers=entetes)

    assert r.status_code == 409
    assert "seed" in r.text
    assert detail(client, entetes, comp_id)["obsolete"]["raison"] == "modifie"


def test_reconfirmer_est_refuse_si_un_nouveau_parametre_obligatoire_n_est_pas_couvert(banc) -> None:
    client, service, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    nouveau["properties"]["modele"] = {"type": "string"}
    nouveau["required"] = ["prompt", "modele"]
    publier_les_outils(service, nouveau)

    r = client.post(f"/v1/compositions/{comp_id}/reconfirmer-la-source", headers=entetes)

    assert r.status_code == 409
    assert "modele" in r.text
    # Le message dit le refus ; les problèmes sont listés à part, sans être répétés dans le message.
    corps = r.json()["detail"]
    assert corps["problemes"] and all("modele" in p for p in corps["problemes"])
    assert "modele" not in corps["message"]
    assert "reconfirm" in corps["message"].lower()


def test_reconfirmer_une_variante_dont_l_outil_a_disparu_est_refuse(banc) -> None:
    client, service, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    publier_les_outils(service, None)

    r = client.post(f"/v1/compositions/{comp_id}/reconfirmer-la-source", headers=entetes)

    assert r.status_code == 409


def test_reconfirmer_une_composition_qui_n_est_pas_une_variante_est_refuse(banc) -> None:
    client, service, _, entetes = banc
    r = client.post(
        "/v1/compositions",
        headers=entetes,
        json={"name": "Deux", "definition": {"steps": [
            {"step_id": "a", "type": "tool", "tool": "x__rendre", "parameters": {"prompt": "a"}},
            {"step_id": "b", "type": "tool", "tool": "x__rendre", "parameters": {"prompt": "b"}},
        ]}},
    )

    r = client.post(f"/v1/compositions/{r.json()['id']}/reconfirmer-la-source", headers=entetes)

    assert r.status_code == 400


# ── 5. Masquage des valeurs qui ressemblent à un secret ───────────────────


def test_une_valeur_fixee_sous_un_nom_de_secret_est_signalee_a_l_enregistrement(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {"api_key": {"mode": "fixe", "value": "sk-abc123"}})

    assert r.status_code == 200, r.text
    avertissements = r.json()["avertissements"]
    assert len(avertissements) == 1 and "api_key" in avertissements[0]
    assert "sk-abc123" not in json.dumps(avertissements)


def test_la_description_de_la_variante_masque_la_valeur_d_un_secret_et_garde_les_autres(banc) -> None:
    client, _, _, entetes = banc
    modes = {**MODES, "api_key": {"mode": "fixe", "value": "sk-abc123"}}
    comp_id = creer(client, entetes, modes).json()["id"]

    d = detail(client, entetes, comp_id)

    parametres = {p["source"]: p for p in d["variante"]["parametres"]}
    assert parametres["api_key"]["secret"] is True
    assert parametres["api_key"]["valeur"] != "sk-abc123"
    assert parametres["taille"]["secret"] is False and parametres["taille"]["valeur"] == "1024"
    assert "sk-abc123" not in json.dumps(d["variante"])
    # La définition reste fidèle : c'est ce que relit l'éditeur, qui la renverrait masquée sinon.
    assert d["definition"]["steps"][0]["parameters"]["api_key"] == "sk-abc123"


def test_un_parametre_cache_n_affiche_pas_sa_valeur(banc) -> None:
    client, _, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    parametres = {p["source"]: p for p in detail(client, entetes, comp_id)["variante"]["parametres"]}

    assert parametres["seed"]["mode"] == "cache"
    assert "valeur" not in parametres["seed"]


def test_un_parametre_expose_sous_un_nom_de_secret_n_est_pas_un_avertissement(banc) -> None:
    client, _, _, entetes = banc

    r = creer(client, entetes, {})

    assert r.json()["avertissements"] == []


# ── 6. La description d'une variante, y compris l'ancienne forme ──────────


def test_la_description_donne_les_trois_modes_et_la_source(banc) -> None:
    client, _, _, entetes = banc
    comp_id = creer(client, entetes).json()["id"]

    v = detail(client, entetes, comp_id)["variante"]

    assert v["source"] == "x__rendre"
    modes = {p["source"]: p["mode"] for p in v["parametres"]}
    assert modes == {"prompt": "expose", "taille": "fixe", "seed": "cache", "api_key": "expose"}
    sujet = next(p for p in v["parametres"] if p["source"] == "prompt")
    assert sujet["nom"] == "sujet" and sujet["description"] == "Ce qu'on dessine" and sujet["obligatoire"] is True


def test_une_composition_qui_n_est_pas_une_variante_n_a_pas_de_description_de_variante(banc) -> None:
    client, service, _, entetes = banc
    r = client.post(
        "/v1/compositions",
        headers=entetes,
        json={"name": "Deux", "definition": {"steps": [
            {"step_id": "a", "type": "tool", "tool": "x__rendre", "parameters": {"prompt": "a"}},
            {"step_id": "b", "type": "tool", "tool": "x__rendre", "parameters": {"prompt": "b"}},
        ]}},
    )

    d = detail(client, entetes, r.json()["id"])

    assert d["variante"] is None and d["obsolete"] is None


def test_l_ancienne_forme_par_parametres_figes_marche_toujours(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post(
        "/v1/mcp/tool-variants",
        headers=entetes,
        json={"tool": "x__rendre", "name": "Ancienne", "parameters": {"taille": "512"}},
    )

    assert r.status_code == 200, r.text
    d = detail(client, entetes, r.json()["id"])
    assert d["definition"]["steps"][0]["parameters"]["taille"] == "512"
    assert d["definition"]["steps"][0]["parameters"]["prompt"] == "${input.prompt}"
    modes = {p["source"]: p["mode"] for p in d["variante"]["parametres"]}
    assert modes["taille"] == "fixe" and modes["prompt"] == "expose"
    lancer(service, r.json()["id"], {"prompt": "un phare"})
    assert outils.appels[-1][1] == {"prompt": "un phare", "taille": "512"}


def test_une_variante_sans_empreinte_n_est_jamais_obsolete_par_un_changement_de_schema(banc) -> None:
    client, service, _, entetes = banc
    r = client.post("/v1/mcp/tool-variants", headers=entetes, json={"tool": "x__rendre", "name": "Ancienne", "parameters": {"taille": "512"}})
    comp_id = r.json()["id"]
    # Une variante écrite avant ce lot n'a pas d'empreinte : seule la disparition se constate.
    ligne = service.db.execute("SELECT definition_json FROM compositions WHERE id = ?", (comp_id,)).fetchone()
    definition = json.loads(ligne["definition_json"])
    definition.pop("variant", None)
    service.db.execute("UPDATE compositions SET definition_json = ? WHERE id = ?", (json.dumps(definition), comp_id))
    service.db.commit()
    nouveau = json.loads(json.dumps(SCHEMA_RENDRE))
    nouveau["properties"]["ratio"] = {"type": "number"}
    publier_les_outils(service, nouveau)

    assert detail(client, entetes, comp_id)["obsolete"] is None
    publier_les_outils(service, None)
    assert detail(client, entetes, comp_id)["obsolete"]["raison"] == "disparu"


def test_une_composition_a_une_etape_sans_bloc_n_est_pas_bloquee_a_l_appel(banc) -> None:
    client, service, outils, entetes = banc
    r = client.post(
        "/v1/compositions",
        headers=entetes,
        json={"name": "Seule", "definition": {"steps": [
            {"step_id": "a", "type": "tool", "tool": "x__disparu", "parameters": {"taille": "1", "q": "${input.q}"}},
        ]}},
    )
    comp_id = r.json()["id"]

    # Elle ressemble à une variante (une étape, un outil) mais n'a pas été réglée comme telle :
    # ni refus d'un argument qui porte le nom d'un paramètre littéral, ni blocage parce que l'outil manque.
    lancer(service, comp_id, {"q": "x", "taille": "2"})

    assert len(outils.appels) == 1


def test_modifier_une_variante_a_l_ecran_garde_ses_parametres_caches(banc) -> None:
    client, service, outils, entetes = banc
    comp_id = creer(client, entetes).json()["id"]
    d = detail(client, entetes, comp_id)

    r = client.put(
        f"/v1/compositions/{comp_id}",
        headers=entetes,
        json={"name": "Rendre carre", "description": "Nouvelle description", "definition": {"steps": d["definition"]["steps"], "input_schema": d["definition"]["input_schema"]}},
    )

    assert r.status_code == 200, r.text
    v = detail(client, entetes, comp_id)["variante"]
    assert {p["source"]: p["mode"] for p in v["parametres"]}["seed"] == "cache"
    assert detail(client, entetes, comp_id)["obsolete"] is None


def test_la_creation_ecrit_l_audit_sans_les_valeurs(banc) -> None:
    client, service, _, entetes = banc

    creer(client, entetes, {"api_key": {"mode": "fixe", "value": "sk-abc123"}})

    lignes = service.db.execute("SELECT * FROM audit_log").fetchall()
    assert lignes
    assert "sk-abc123" not in json.dumps([dict(x) for x in lignes], default=str)
