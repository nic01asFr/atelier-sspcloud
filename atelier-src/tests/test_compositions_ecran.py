"""Ce que l'écran des compositions demande au serveur (lot 5).

Le compositeur de l'écran ne savait écrire que quatre types d'étapes, à partir
de champs plats : le serveur refaisait les identifiants d'étape à partir des
libellés et l'entrée de chaque paramètre en texte. Réécrire à l'écran une
composition écrite par un assistant défaisait ses boucles, ses conditions, ses
attentes de job. Ces épreuves tiennent :

1. l'enregistrement d'une définition complète, sans rien perdre ;
2. la vérification en direct, avec les messages exacts du serveur ;
3. la réponse à une pause depuis l'écran ;
4. l'essai d'une étape seule ;
5. la progression d'un run, lisible à l'écran.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    def __init__(self) -> None:
        self.appels: list[tuple[str, dict[str, Any]]] = []
        self.reponse: dict[str, Any] = {"content": [{"type": "text", "text": json.dumps({"url": "https://x/y.png", "score": 0.4})}]}

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append((nom, arguments))
        return self.reponse


@pytest.fixture
def banc(atelier, cle_du_proprietaire, tmp_path):
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    atelier.app.state.compositions = service
    entetes = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    return atelier, service, outils, entetes


def une_definition() -> dict[str, Any]:
    """Une composition écrite par un assistant : de tout, et des entrées typées."""
    return {
        "input_schema": {
            "type": "object",
            "properties": {
                "sujet": {"type": "string", "title": "sujet", "description": "Ce qu'on illustre"},
                "nombre": {"type": "integer", "description": "Combien d'images"},
            },
            "required": ["sujet"],
        },
        "steps": [
            {"step_id": "lister", "label": "Lister", "type": "tool", "tool": "x__lister", "parameters": {"q": "${input.sujet}"}},
            {
                "step_id": "vignettes",
                "type": "foreach",
                "foreach": {"items": "${lister.structured.images}", "do": {"tool": "x__vignette", "parameters": {"image": "${_item}"}}},
            },
            {
                "step_id": "reprise",
                "type": "tool",
                "tool": "x__reprendre",
                "parameters": {},
                "when": {"path": "input.nombre", "gt": 3},
                "timeout_seconds": 90,
                "optional": True,
            },
        ],
    }


# ── 1. Enregistrer sans rien perdre ───────────────────────────────────────


def test_une_definition_complete_s_enregistre_telle_quelle(banc) -> None:
    client, service, _, entetes = banc

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Illustrer", "definition": une_definition()})

    assert r.status_code == 200, r.text
    relue = client.get(f"/v1/compositions/{r.json()['id']}", headers=entetes).json()["definition"]
    assert [e["step_id"] for e in relue["steps"]] == ["lister", "vignettes", "reprise"]
    assert relue["steps"][1]["foreach"]["do"]["tool"] == "x__vignette"
    assert relue["steps"][2]["when"] == {"path": "input.nombre", "gt": 3}
    assert relue["steps"][2]["timeout_seconds"] == 90 and relue["steps"][2]["optional"] is True


def test_le_schema_des_entrees_declare_est_conserve(banc) -> None:
    client, service, _, entetes = banc

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Illustrer", "definition": une_definition()})

    schema = client.get(f"/v1/compositions/{r.json()['id']}", headers=entetes).json()["definition"]["input_schema"]
    assert schema["properties"]["nombre"] == {"type": "integer", "description": "Combien d'images"}
    assert schema["properties"]["sujet"]["description"] == "Ce qu'on illustre"
    assert schema["required"] == ["sujet"]


def test_une_entree_citee_mais_non_declaree_est_ajoutee_en_texte(banc) -> None:
    client, service, _, entetes = banc
    definition = une_definition()
    definition["steps"][0]["parameters"] = {"q": "${input.sujet}", "style": "${input.style}"}

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Illustrer", "definition": definition})

    schema = client.get(f"/v1/compositions/{r.json()['id']}", headers=entetes).json()["definition"]["input_schema"]
    assert schema["properties"]["style"]["type"] == "string"
    assert schema["properties"]["nombre"]["type"] == "integer"


def test_renommer_une_etape_ne_change_pas_son_identifiant(banc) -> None:
    """Les étapes suivantes la désignent par cet identifiant : il ne suit pas le libellé."""
    client, service, _, entetes = banc
    cree = client.post("/v1/compositions", headers=entetes, json={"name": "Illustrer", "definition": une_definition()}).json()
    definition = une_definition()
    definition["steps"][0]["label"] = "Chercher des images"

    r = client.put(f"/v1/compositions/{cree['id']}", headers=entetes, json={"name": "Illustrer", "definition": definition})

    assert r.status_code == 200, r.text
    etapes = client.get(f"/v1/compositions/{cree['id']}", headers=entetes).json()["definition"]["steps"]
    assert etapes[0]["step_id"] == "lister" and etapes[0]["label"] == "Chercher des images"


def test_une_etape_sans_identifiant_en_recoit_un_unique(banc) -> None:
    client, service, _, entetes = banc
    definition = {"steps": [
        {"type": "tool", "label": "Chercher", "tool": "x__a", "parameters": {}},
        {"type": "tool", "label": "Chercher", "tool": "x__b", "parameters": {}},
    ]}

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Deux", "definition": definition})

    ids = [e["step_id"] for e in client.get(f"/v1/compositions/{r.json()['id']}", headers=entetes).json()["definition"]["steps"]]
    assert len(set(ids)) == 2 and all(ids)


def test_deux_etapes_de_meme_identifiant_sont_refusees(banc) -> None:
    client, service, _, entetes = banc
    definition = {"steps": [
        {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
        {"step_id": "a", "type": "tool", "tool": "x__b", "parameters": {}},
    ]}

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Double", "definition": definition})

    assert r.status_code == 400
    assert "Deux étapes portent l'identifiant « a »" in r.text


def test_une_definition_incoherente_est_refusee_avec_le_message_du_moteur(banc) -> None:
    client, service, _, entetes = banc
    definition = {"steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {"q": "${absente.texte}"}}]}

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Faux", "definition": definition})

    assert r.status_code == 400
    assert "absente" in r.text


def test_une_definition_sans_etape_est_refusee(banc) -> None:
    client, service, _, entetes = banc

    r = client.post("/v1/compositions", headers=entetes, json={"name": "Vide", "definition": {"steps": []}})

    assert r.status_code == 400
    assert "Au moins une étape" in r.text


# ── 2. Vérifier en direct ─────────────────────────────────────────────────


def test_la_verification_en_direct_accepte_une_definition_juste(banc) -> None:
    client, service, _, entetes = banc

    r = client.post("/v1/compositions/verifier", headers=entetes, json={"name": "Illustrer", "definition": une_definition()})

    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "errors": []}


def test_la_verification_en_direct_dit_ce_que_dit_le_moteur(banc) -> None:
    client, service, _, entetes = banc
    definition = une_definition()
    definition["steps"][2]["when"] = {"path": "inconnue.x", "equals": 1}

    r = client.post("/v1/compositions/verifier", headers=entetes, json={"name": "Illustrer", "definition": definition})

    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert any("inconnue" in e for e in r.json()["errors"])


def test_la_verification_n_ecrit_rien(banc) -> None:
    client, service, _, entetes = banc

    r = client.post("/v1/compositions/verifier", headers=entetes, json={"name": "Illustrer", "definition": une_definition()})

    assert r.status_code == 200, r.text
    assert client.get("/v1/compositions", headers=entetes).json()["compositions"] == []


def test_la_verification_cite_la_sous_composition_introuvable(banc) -> None:
    client, service, _, entetes = banc
    definition = {"steps": [{"step_id": "fils", "type": "subcomposition", "subcomposition": {"composition": "personne", "inputs": {}}}]}

    r = client.post("/v1/compositions/verifier", headers=entetes, json={"name": "Parent", "definition": definition})

    assert r.json()["ok"] is False
    assert any("personne" in e for e in r.json()["errors"])


# ── 3. Répondre à une pause depuis l'écran ────────────────────────────────


def avec_approbation() -> dict[str, Any]:
    return {
        "name": "avec_accord",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "accord", "type": "approval", "approval": {"message": "On y va ?"}},
            {"step_id": "fin", "type": "tool", "tool": "x__fin", "parameters": {}},
        ],
    }


def avec_question() -> dict[str, Any]:
    return {
        "name": "avec_question",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "q", "type": "elicit", "elicit": {"message": "Quel titre ?", "schema": {"type": "object", "properties": {"titre": {"type": "string"}}}}},
        ],
    }


def test_l_ecran_accorde_une_approbation(banc) -> None:
    client, service, outils, entetes = banc
    cree = service.create_composition(avec_approbation())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(f"/v1/composition-runs/{run['run_id']}/resume", headers=entetes, json={"response": {"approved": True}})

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"
    assert [n for n, _ in outils.appels] == ["x__fin"]


def test_l_ecran_refuse_une_approbation_et_le_run_echoue(banc) -> None:
    client, service, outils, entetes = banc
    cree = service.create_composition(avec_approbation())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(
        f"/v1/composition-runs/{run['run_id']}/resume",
        headers=entetes,
        json={"response": {"approved": False, "reason": "pas ce soir"}},
    )

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "failed"
    assert outils.appels == []


def test_l_ecran_repond_a_une_question(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(avec_question())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(f"/v1/composition-runs/{run['run_id']}/resume", headers=entetes, json={"response": {"titre": "Vue du port"}})

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"


def test_reprendre_un_run_qui_n_attend_pas_est_un_conflit(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(avec_approbation())
    run = asyncio.run(service.execute(cree["id"], {}))
    asyncio.run(service.resume(run["run_id"], {"approved": True}))

    r = client.post(f"/v1/composition-runs/{run['run_id']}/resume", headers=entetes, json={"response": {"approved": True}})

    assert r.status_code == 409
    assert "suspendu" in r.text


def test_reprendre_un_run_inconnu_est_404(banc) -> None:
    client, _, _, entetes = banc
    r = client.post("/v1/composition-runs/inconnu/resume", headers=entetes, json={"response": {}})

    assert r.status_code == 404
    assert "exécution introuvable" in r.text


def test_une_reponse_mal_formee_est_400_et_le_run_reste_en_attente(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(avec_approbation())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(f"/v1/composition-runs/{run['run_id']}/resume", headers=entetes, json={"response": {"oui": True}})

    assert r.status_code == 400
    assert service.get_run(run["run_id"])["status"] == "suspended"



# ── 4. Essayer une étape seule ────────────────────────────────────────────


def etape(**champs: Any) -> dict[str, Any]:
    return {"step_id": "t", "type": "tool", "tool": "x__lister", "parameters": {"q": "${input.sujet}"}, **champs}


def test_une_etape_de_lecture_s_essaie_sans_confirmation(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post(
        "/v1/compositions/essayer-etape", headers=entetes, json={"etape": etape(), "entrees": {"sujet": "port"}}
    )

    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["status"] == "ok"
    assert corps["resultat"]["structured"]["url"] == "https://x/y.png"
    assert outils.appels == [("x__lister", {"q": "port"})]


def test_une_etape_qui_agit_demande_confirmation_et_ne_part_pas(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post(
        "/v1/compositions/essayer-etape",
        headers=entetes,
        json={"etape": etape(tool="x__supprimer_tout", parameters={}), "entrees": {}},
    )

    assert r.status_code == 200
    assert r.json()["status"] == "confirmation_requise"
    assert "x__supprimer_tout" in r.json()["raison"]
    assert outils.appels == []


def test_une_etape_qui_agit_part_une_fois_confirmee(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post(
        "/v1/compositions/essayer-etape",
        headers=entetes,
        json={"etape": etape(tool="x__supprimer_tout", parameters={}), "entrees": {}, "confirmer": True},
    )

    assert r.json()["status"] == "ok"
    assert [n for n, _ in outils.appels] == ["x__supprimer_tout"]


def test_les_etapes_precedentes_connues_nourrissent_les_references(banc) -> None:
    client, service, outils, entetes = banc
    connues = {"lister": {"structured": {"images": ["a.png"]}, "text": "", "isError": False}}

    r = client.post(
        "/v1/compositions/essayer-etape",
        headers=entetes,
        json={"etape": etape(parameters={"image": "${lister.structured.images[0]}"}), "entrees": {}, "etapes": connues},
    )

    assert r.json()["status"] == "ok"
    assert outils.appels == [("x__lister", {"image": "a.png"})]


def test_une_reference_sans_valeur_se_dit_et_n_appelle_rien(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post("/v1/compositions/essayer-etape", headers=entetes, json={"etape": etape(), "entrees": {}})

    assert r.status_code == 400
    assert "input.sujet" in r.text
    assert outils.appels == []


def test_une_etape_qui_prend_le_gpu_ne_s_essaie_pas_seule(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post(
        "/v1/compositions/essayer-etape",
        headers=entetes,
        json={"etape": etape(gpu={"projet": "h3video"}, parameters={}), "entrees": {}},
    )

    assert r.status_code == 400
    assert "GPU" in r.text
    assert outils.appels == []


def test_seules_les_etapes_outil_s_essaient_seules(banc) -> None:
    client, service, outils, entetes = banc

    r = client.post(
        "/v1/compositions/essayer-etape",
        headers=entetes,
        json={"etape": {"step_id": "a", "type": "approval", "approval": {"message": "ok ?"}}, "entrees": {}},
    )

    assert r.status_code == 400
    assert "outil" in r.text


def test_un_outil_en_echec_est_rendu_avec_son_message(banc) -> None:
    client, service, outils, entetes = banc
    outils.reponse = {"isError": True, "content": [{"type": "text", "text": "quota dépassé"}]}

    r = client.post("/v1/compositions/essayer-etape", headers=entetes, json={"etape": etape(), "entrees": {"sujet": "x"}})

    assert r.status_code == 200
    assert r.json()["status"] == "echec"
    assert "quota dépassé" in r.json()["erreur"]


def test_l_essai_laisse_une_ligne_au_journal(banc) -> None:
    client, service, outils, entetes = banc

    client.post("/v1/compositions/essayer-etape", headers=entetes, json={"etape": etape(), "entrees": {"sujet": "x"}})

    lignes = service.db.execute("SELECT detail_json AS detail FROM audit_log WHERE event = 'composition.essai_etape'").fetchall()
    assert len(lignes) == 1
    assert "x__lister" in lignes[0]["detail"]
    assert '"q"' not in lignes[0]["detail"]  # pas les valeurs envoyées : elles peuvent porter des secrets


# ── 5. La progression d'un run ────────────────────────────────────────────


def test_le_detail_d_un_run_porte_sa_progression(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(avec_approbation())
    run = asyncio.run(service.execute(cree["id"], {}))

    corps = client.get(f"/v1/composition-runs/{run['run_id']}", headers=entetes).json()

    assert corps["progression"]["etape_courante"] == "accord"
    assert corps["progression"]["etapes_total"] == 2
    assert "ecoule_s" in corps["progression"]


def test_le_detail_d_un_run_masque_les_champs_secrets(banc) -> None:
    """L'écran n'affiche pas un jeton qu'un outil aurait rendu : le détail le masque comme la chronologie."""
    client, service, outils, entetes = banc
    outils.reponse = {"content": [{"type": "text", "text": json.dumps({"url": "https://x", "api_key": "sk-123456"})}]}
    cree = service.create_composition(
        {"name": "secret", "input_schema": {"type": "object", "properties": {}},
         "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}]}
    )
    run = asyncio.run(service.execute(cree["id"], {}))

    corps = client.get(f"/v1/composition-runs/{run['run_id']}", headers=entetes).json()

    assert "sk-123456" not in json.dumps(corps)
    assert corps["state"]["step_results"]["a"]["structured"]["url"] == "https://x"
