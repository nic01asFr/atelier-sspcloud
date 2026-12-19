"""Composer plus : `when`, `foreach` et `subcomposition` (lot 4 du plan).

- `when` : une étape ne s'exécute que si sa condition tient ; sinon elle est
  ignorée, et le run continue ;
- `foreach` : un outil appelé pour chaque élément d'une liste, avec un plafond
  dur de 50 éléments (refus explicite, jamais de troncature silencieuse) ;
- `subcomposition` : une composition en lance une autre ; le fils est un run à
  part, le parent attend sa fin, et l'échec du fils fait échouer l'étape.

Voir `docs/vision/compositions-cible.md`, § 4.2.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from mcp_gateway.compositions.executor import CompositionDefinition, RunState
from mcp_gateway.compositions.planificateur import Planificateur
from mcp_gateway.compositions.ressources import EtatDuGpu
from mcp_gateway.compositions.service import (
    CompositionService,
    EngagementsAConfirmer,
    phrase_d_attente,
)
from mcp_gateway.compositions.validate import DefinitionRefusee
from mcp_gateway.db import connect
from mcp_gateway.mcp.gateway import _Appel, _gerer_save_composition


def texte(objet: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(objet)}]}


class Outils:
    """Les outils du banc : une liste d'images, un score, une vignette, un habillage."""

    def __init__(self) -> None:
        self.appels: list[tuple[str, dict[str, Any]]] = []
        self.images: Any = ["a", "b", "c"]
        self.score = 0.9
        self.echec_sur: set[str] = set()
        self.habillage_en_echec = False
        self.lenteur: dict[str, float] = {}
        self.en_vol = 0
        self.pic = 0
        self.apres: Callable[[str, dict[str, Any]], None] | None = None

    def noms(self, outil: str) -> list[dict[str, Any]]:
        return [arguments for nom, arguments in self.appels if nom == outil]

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append((nom, dict(arguments)))
        if nom == "x__liste":
            return texte({"images": self.images})
        if nom == "x__controle":
            return texte({"score": self.score})
        if nom == "x__rendu":
            return texte({"url": "img-1"})
        if nom == "x__vignette":
            image = str(arguments.get("image"))
            self.en_vol += 1
            self.pic = max(self.pic, self.en_vol)
            try:
                if image in self.lenteur:
                    await asyncio.sleep(self.lenteur[image])
                if self.apres is not None:
                    self.apres(nom, arguments)
                if image in self.echec_sur:
                    return {"content": [{"type": "text", "text": "boum"}], "isError": True}
                return texte({"vignette": f"v-{image}"})
            finally:
                self.en_vol -= 1
        if nom == "x__habiller":
            if self.habillage_en_echec:
                return {"content": [{"type": "text", "text": "boum"}], "isError": True}
            return texte({"page": f"page-{arguments.get('image')}"})
        return texte({"ok": nom})


@pytest.fixture
def banc(tmp_path: Path) -> tuple[CompositionService, Outils]:
    outils = Outils()
    return CompositionService(connect(tmp_path / "g.db"), outils), outils


def lancer(service: CompositionService, comp_id: str, entrees: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
    return asyncio.run(service.execute(comp_id, entrees or {}, **kw))


def definition(nom: str, etapes: list[dict[str, Any]], entrees: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"name": nom, "input_schema": entrees or {"type": "object", "properties": {}}, "steps": etapes}


def outil(step_id: str, nom: str, **extra: Any) -> dict[str, Any]:
    return {"step_id": step_id, "type": "tool", "tool": nom, "parameters": extra.pop("parameters", {}), **extra}


def resultat_d_etape(service: CompositionService, run: dict[str, Any], etape: str) -> Any:
    return service.get_run(run["run_id"])["state"]["step_results"][etape]


# ── when : une étape sous condition ─────────────────────────────────────────


def avec_condition(condition: dict[str, Any], **etape: Any) -> dict[str, Any]:
    return definition(
        "conditionnelle",
        [
            outil("controle", "x__controle"),
            outil("reprise", "x__reprise", when=condition, **etape),
        ],
    )


SCORE_FAIBLE = {"path": "controle.structured.score", "lt": 0.7}


def test_une_etape_dont_la_condition_est_fausse_est_ignoree(banc) -> None:
    service, outils = banc
    run = lancer(service, service.create_composition(avec_condition(SCORE_FAIBLE))["id"])

    assert run["status"] == "completed"
    assert run["steps"]["reprise"] == "skipped"
    assert [nom for nom, _ in outils.appels] == ["x__controle"]
    assert "step_skipped" in [e["kind"] for e in service.evenements(run["run_id"])]


def test_une_etape_dont_la_condition_est_vraie_s_execute(banc) -> None:
    service, outils = banc
    outils.score = 0.5
    run = lancer(service, service.create_composition(avec_condition(SCORE_FAIBLE))["id"])

    assert run["steps"]["reprise"] == "succeeded"
    assert [nom for nom, _ in outils.appels] == ["x__controle", "x__reprise"]


def test_la_condition_lit_les_entrees(banc) -> None:
    service, outils = banc
    comp = service.create_composition(
        definition(
            "selon_le_mode",
            [outil("complet", "x__complet", when={"path": "input.mode", "equals": "complet"})],
            {"type": "object", "properties": {"mode": {"type": "string"}}},
        )
    )
    assert lancer(service, comp["id"], {"mode": "rapide"})["steps"]["complet"] == "skipped"
    assert lancer(service, comp["id"], {"mode": "complet"})["steps"]["complet"] == "succeeded"
    assert outils.noms("x__complet") == [{}]


def test_une_reference_vers_une_etape_ignoree_prend_son_repli(banc) -> None:
    service, outils = banc
    comp = service.create_composition(
        definition(
            "repli",
            [
                outil("controle", "x__controle"),
                outil("reprise", "x__reprise", when=SCORE_FAIBLE),
                outil("suite", "x__suite", parameters={"score": "${reprise.structured.score ?? 0}"}),
            ],
        )
    )
    run = lancer(service, comp["id"])

    assert run["status"] == "completed"
    assert outils.noms("x__suite") == [{"score": 0}]


def test_une_reference_sans_repli_vers_une_etape_ignoree_dit_qu_elle_l_est(banc) -> None:
    service, _ = banc
    comp = service.create_composition(
        definition(
            "sans_repli",
            [
                outil("controle", "x__controle"),
                outil("reprise", "x__reprise", when=SCORE_FAIBLE),
                outil("suite", "x__suite", parameters={"score": "${reprise.structured.score}"}),
            ],
        )
    )
    run = lancer(service, comp["id"])

    assert run["status"] == "failed"
    assert "reprise" in run["error"] and "ignorée" in run["error"]


def test_la_condition_d_une_pause_est_evaluee_avant_de_la_poser(banc) -> None:
    service, _ = banc
    comp = service.create_composition(
        definition(
            "pause_conditionnelle",
            [
                outil("controle", "x__controle"),
                {
                    "step_id": "feu_vert",
                    "type": "approval",
                    "approval": {"message": "On reprend ?"},
                    "when": SCORE_FAIBLE,
                },
                outil("fin", "x__fin"),
            ],
        )
    )
    run = lancer(service, comp["id"])

    assert run["status"] == "completed", "la pause conditionnelle n'a pas lieu quand la condition est fausse"
    assert run["steps"]["feu_vert"] == "skipped"


def test_une_etape_ignoree_le_reste_apres_une_pause(banc) -> None:
    service, outils = banc
    comp = service.create_composition(
        definition(
            "ignoree_puis_pause",
            [
                outil("controle", "x__controle"),
                outil("reprise", "x__reprise", when=SCORE_FAIBLE),
                {"step_id": "feu_vert", "type": "approval", "approval": {"message": "On y va ?"}},
                outil("fin", "x__fin"),
            ],
        )
    )
    run = lancer(service, comp["id"])
    assert run["status"] == "suspended"
    suite = asyncio.run(service.resume(run["run_id"], {"approved": True}))

    assert suite["status"] == "completed"
    assert suite["steps"]["reprise"] == "skipped"
    assert outils.noms("x__reprise") == []


@pytest.mark.parametrize(
    ("condition", "extrait"),
    [
        ({"path": "controle.structured.score", "ltt": 1}, "opérateur inconnu"),
        ({"path": "inconnue.structured.x", "exists": True}, "inconnue"),
        ({"path": "suite.structured.x", "exists": True}, "suite"),
        ({"path": "input.mode", "equals": "x"}, "mode"),
        ({"equals": 1}, "chemin"),
    ],
)
def test_une_condition_qui_ne_pourra_jamais_s_evaluer_est_refusee_a_l_ecriture(banc, condition, extrait) -> None:
    service, _ = banc
    etapes = [
        outil("controle", "x__controle"),
        outil("reprise", "x__reprise", when=condition),
        outil("suite", "x__suite"),
    ]
    with pytest.raises(DefinitionRefusee, match=extrait):
        service.create_composition(definition("refusee", etapes))


def test_une_etape_sous_condition_n_est_pas_une_variante_d_outil() -> None:
    sans = CompositionDefinition.from_dict(definition("v", [outil("a", "x__a")]))
    avec = CompositionDefinition.from_dict(
        definition("v", [outil("a", "x__a", when={"path": "input.x", "exists": True})])
    )
    assert sans.is_tool_variant() is True
    assert avec.is_tool_variant() is False


# ── foreach : un outil pour chaque élément ──────────────────────────────────


def liste_puis_vignettes(avant: list[dict[str, Any]] | None = None, **reglages: Any) -> dict[str, Any]:
    return definition(
        "vignettes",
        [
            outil("liste", "x__liste"),
            *(avant or []),
            {
                "step_id": "vignettes",
                "type": "foreach",
                "foreach": {
                    "items": "${liste.structured.images}",
                    "do": {"tool": "x__vignette", "parameters": {"image": "${_item}"}},
                    **reglages,
                },
            },
        ],
    )


def test_pour_chaque_appelle_l_outil_pour_chaque_element_dans_l_ordre(banc) -> None:
    service, outils = banc
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert run["status"] == "completed", run["error"]
    assert outils.noms("x__vignette") == [{"image": "a"}, {"image": "b"}, {"image": "c"}]
    resultat = resultat_d_etape(service, run, "vignettes")
    assert [r["structured"]["vignette"] for r in resultat["results"]] == ["v-a", "v-b", "v-c"]
    assert resultat["errors"] == []
    assert (resultat["count"], resultat["total"]) == (3, 3)


def test_l_etape_suivante_lit_les_resultats_de_la_boucle(banc) -> None:
    service, outils = banc
    suite = outil(
        "publier", "x__publier", parameters={"vignettes": "${vignettes.results[*].structured.vignette}", "n": "${vignettes.count}"}
    )
    definition_ = liste_puis_vignettes()
    definition_["steps"].append(suite)
    lancer(service, service.create_composition(definition_)["id"])

    assert outils.noms("x__publier") == [{"vignettes": ["v-a", "v-b", "v-c"], "n": 3}]


def test_les_variables_de_la_boucle_sont_item_index_et_root(banc) -> None:
    service, outils = banc
    comp = definition(
        "variables",
        [
            outil("liste", "x__liste"),
            {
                "step_id": "boucle",
                "type": "foreach",
                "foreach": {
                    "items": "${liste.structured.images}",
                    "do": {
                        "tool": "x__vignette",
                        "parameters": {"image": "${_item}", "rang": "${_index}", "toutes": "${_root}"},
                    },
                },
            },
        ],
    )
    lancer(service, service.create_composition(comp)["id"])

    assert outils.noms("x__vignette")[1] == {"image": "b", "rang": 1, "toutes": ["a", "b", "c"]}


def test_au_dela_du_plafond_l_etape_echoue_sans_rien_appeler(banc) -> None:
    service, outils = banc
    outils.images = [str(i) for i in range(51)]
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert run["status"] == "failed"
    assert "51" in run["error"] and "50" in run["error"]
    assert outils.noms("x__vignette") == [], "pas de troncature silencieuse : rien n'est appelé"


def test_max_items_abaisse_le_plafond(banc) -> None:
    service, outils = banc
    run = lancer(service, service.create_composition(liste_puis_vignettes(max_items=2))["id"])

    assert run["status"] == "failed"
    assert "3" in run["error"] and "2" in run["error"]
    assert outils.noms("x__vignette") == []


def test_on_error_stop_arrete_au_premier_echec(banc) -> None:
    service, outils = banc
    outils.echec_sur = {"b"}
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert run["status"] == "failed"
    assert "élément 1" in run["error"] and "boum" in run["error"]
    assert outils.noms("x__vignette") == [{"image": "a"}, {"image": "b"}], "« c » n'est pas appelé"
    partiel = resultat_d_etape(service, run, "vignettes")
    assert partiel["errors"][0]["index"] == 1, "ce qui a été fait reste lisible pour comprendre"


def test_on_error_continue_garde_les_places_et_liste_les_erreurs(banc) -> None:
    service, outils = banc
    outils.echec_sur = {"b"}
    run = lancer(service, service.create_composition(liste_puis_vignettes(on_error="continue"))["id"])

    assert run["status"] == "completed"
    resultat = resultat_d_etape(service, run, "vignettes")
    assert resultat["results"][1] is None, "l'élément en échec garde sa place : l'alignement par rang est conservé"
    assert resultat["results"][2]["structured"]["vignette"] == "v-c"
    assert [e["index"] for e in resultat["errors"]] == [1]
    assert "boum" in resultat["errors"][0]["erreur"]
    assert (resultat["count"], resultat["total"]) == (2, 3)


def test_si_tous_les_elements_echouent_l_etape_echoue_meme_en_continuant(banc) -> None:
    service, outils = banc
    outils.echec_sur = {"a", "b", "c"}
    run = lancer(service, service.create_composition(liste_puis_vignettes(on_error="continue"))["id"])

    assert run["status"] == "failed"
    assert "toutes" in run["error"].lower() and "3" in run["error"]


def test_une_liste_vide_ne_fait_rien_et_reussit(banc) -> None:
    service, outils = banc
    outils.images = []
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert run["status"] == "completed"
    assert resultat_d_etape(service, run, "vignettes") == {"results": [], "errors": [], "count": 0, "total": 0}
    assert outils.noms("x__vignette") == []


def test_items_doit_etre_une_liste(banc) -> None:
    service, outils = banc
    outils.images = "abc"
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert run["status"] == "failed"
    assert "liste" in run["error"] and "vignettes" in run["error"]
    assert outils.noms("x__vignette") == []


def test_la_concurrence_garde_l_ordre_des_resultats(banc) -> None:
    service, outils = banc
    outils.lenteur = {"a": 0.06, "b": 0.03, "c": 0.0}
    run = lancer(service, service.create_composition(liste_puis_vignettes(concurrency=3))["id"])

    resultat = resultat_d_etape(service, run, "vignettes")
    assert [r["structured"]["vignette"] for r in resultat["results"]] == ["v-a", "v-b", "v-c"]
    assert outils.pic == 3


def test_sans_concurrence_un_seul_appel_a_la_fois(banc) -> None:
    service, outils = banc
    outils.lenteur = {"a": 0.01, "b": 0.01, "c": 0.01}
    lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert outils.pic == 1, "un seul GPU : séquentiel par défaut"


def test_chaque_element_entre_dans_la_chronologie_et_le_journal(banc) -> None:
    service, _ = banc
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"], acteur="Nicolas")

    elements = [e for e in service.evenements(run["run_id"]) if e["kind"] == "item_succeeded"]
    assert [e["detail"]["index"] for e in elements] == [0, 1, 2]
    journal = [
        json.loads(r["detail_json"])
        for r in service.db.execute("SELECT detail_json FROM audit_log WHERE event = 'composition.step' ORDER BY id")
    ]
    assert [(j["step_id"], j["tool"]) for j in journal] == [("liste", "x__liste")] + [("vignettes", "x__vignette")] * 3


def test_un_run_annule_pendant_la_boucle_ne_part_pas_sur_l_element_suivant(banc) -> None:
    service, outils = banc

    def annuler(_nom: str, arguments: dict[str, Any]) -> None:
        if arguments.get("image") == "a":
            service.cancel_run(service.list_runs(status="running")[0]["id"])

    outils.apres = annuler
    run = lancer(service, service.create_composition(liste_puis_vignettes())["id"])

    assert run["status"] == "abandoned"
    assert outils.noms("x__vignette") == [{"image": "a"}]


def test_timeout_seconds_borne_chaque_appel_de_la_boucle(banc) -> None:
    service, outils = banc
    outils.lenteur = {"a": 1.0}
    definition_ = liste_puis_vignettes()
    definition_["steps"][-1]["timeout_seconds"] = 0.05
    run = lancer(service, service.create_composition(definition_)["id"])

    assert run["status"] == "failed"
    assert "délai" in run["error"]


@pytest.mark.parametrize(
    ("bloc", "extrait"),
    [
        ({"do": {"tool": "x__v"}}, r"foreach\.items"),
        ({"items": "${liste.structured.images}"}, r"foreach\.do requis"),
        ({"items": "${liste.structured.images}", "do": {"parameters": {}}}, r"foreach\.do\.tool"),
        ({"items": "${liste.structured.images}", "do": {"type": "agent", "tool": "x__v"}}, "qu'un outil"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v"}, "max_items": 51}, r"foreach\.max_items"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v"}, "max_items": 0}, r"foreach\.max_items"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v"}, "concurrency": 0}, r"foreach\.concurrency"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v"}, "concurrency": 11}, r"foreach\.concurrency"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v"}, "on_error": "ignorer"}, r"foreach\.on_error"),
        ({"items": "${_item}", "do": {"tool": "x__v"}}, "_item"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v", "parameters": {"p": "${_parent}"}}}, r"_parent.*n'existe pas"),
        ({"items": "${liste.structured.images}", "do": {"tool": "x__v", "parameters": {"p": "${suite.x}"}}}, "suite"),
    ],
)
def test_un_pour_chaque_mal_ecrit_est_refuse_avec_la_cause(banc, bloc, extrait) -> None:
    service, _ = banc
    etapes = [outil("liste", "x__liste"), {"step_id": "boucle", "type": "foreach", "foreach": bloc}, outil("suite", "x__suite")]
    with pytest.raises(DefinitionRefusee, match=extrait):
        service.create_composition(definition("refusee", etapes))


def test_un_pour_chaque_n_est_pas_une_attente() -> None:
    comp = CompositionDefinition.from_dict(liste_puis_vignettes())
    assert comp.has_suspending_steps() is False


def test_le_perimetre_de_l_appelant_couvre_l_outil_de_la_boucle(banc) -> None:
    service, _ = banc
    verdict = service.verifier(definition=liste_puis_vignettes(), outils_autorises={"x__liste"})

    assert verdict["ok"] is False
    assert any("vignettes" in e and "x__vignette" in e for e in verdict["errors"])


# ── subcomposition : une composition en lance une autre ─────────────────────

ENTREES_FILS = {"type": "object", "properties": {"image": {"type": "string"}}, "required": ["image"]}


def fils(nom: str = "habiller", avec_approbation: bool = False, etapes_en_plus: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    etapes: list[dict[str, Any]] = []
    if avec_approbation:
        etapes.append({"step_id": "feu_vert", "type": "approval", "approval": {"message": "Habiller l'image ?"}})
    etapes.append(outil("habillage", "x__habiller", parameters={"image": "${input.image}"}))
    return definition(nom, [*etapes, *(etapes_en_plus or [])], ENTREES_FILS)


def parent(cible: str = "habiller", optional: bool = False, **bloc: Any) -> dict[str, Any]:
    return definition(
        "studio",
        [
            outil("rendu", "x__rendu"),
            {
                "step_id": "habillage",
                "type": "subcomposition",
                "optional": optional,
                "subcomposition": {"composition": cible, "inputs": {"image": "${rendu.structured.url}"}, **bloc},
            },
            outil("publier", "x__publier", parameters={"page": "${habillage.structured.page}", "fils": "${habillage.run_id}"}),
        ],
    )


def test_une_sous_composition_sans_attente_rend_son_resultat_au_parent(banc) -> None:
    service, outils = banc
    enfant = service.create_composition(fils())
    run = lancer(service, service.create_composition(parent())["id"])

    assert run["status"] == "completed", run["error"]
    runs_du_fils = service.list_runs(composition_id=enfant["id"])
    assert len(runs_du_fils) == 1
    assert runs_du_fils[0]["parent_run_id"] == run["run_id"]
    assert runs_du_fils[0]["launched_by"] == f"sous-composition:{run['run_id']}"
    assert outils.noms("x__publier") == [{"page": "page-img-1", "fils": runs_du_fils[0]["id"]}]


def test_la_sous_composition_peut_etre_nommee_par_son_identifiant(banc) -> None:
    service, _ = banc
    enfant = service.create_composition(fils())
    run = lancer(service, service.create_composition(parent(cible=enfant["id"]))["id"])

    assert run["status"] == "completed", run["error"]


def test_l_echec_du_fils_fait_echouer_l_etape_du_parent(banc) -> None:
    service, outils = banc
    outils.habillage_en_echec = True
    service.create_composition(fils())
    run = lancer(service, service.create_composition(parent())["id"])

    assert run["status"] == "failed"
    assert run["steps"]["habillage"] == "failed"
    assert "habiller" in run["error"] and "boum" in run["error"]
    assert outils.noms("x__publier") == []


def test_l_echec_d_un_fils_facultatif_ne_fait_pas_echouer_le_parent(banc) -> None:
    service, outils = banc
    outils.habillage_en_echec = True
    service.create_composition(fils())
    comp = parent(optional=True)
    comp["steps"][-1]["parameters"] = {"page": "${habillage.structured.page ?? aucune}"}
    run = lancer(service, service.create_composition(comp)["id"])

    assert run["status"] == "completed"
    assert outils.noms("x__publier") == [{"page": "aucune"}]


def test_des_entrees_fausses_font_echouer_l_etape_en_le_disant(banc) -> None:
    service, outils = banc
    service.create_composition(fils())
    comp = parent()
    comp["steps"][1]["subcomposition"]["inputs"] = {}
    run = lancer(service, service.create_composition(comp)["id"])

    assert run["status"] == "failed"
    assert "image" in run["error"]
    assert outils.noms("x__habiller") == []


def attendre_le_fils(service: CompositionService, outils: Outils) -> tuple[dict[str, Any], str, str]:
    enfant = service.create_composition(fils(avec_approbation=True))
    run = lancer(service, service.create_composition(parent())["id"])
    return run, run["suspension"]["run_id"], enfant["id"]


def test_le_parent_attend_un_fils_suspendu_puis_reprend_seul_a_sa_fin(banc) -> None:
    service, outils = banc
    run, fils_id, _ = attendre_le_fils(service, outils)

    assert run["status"] == "suspended"
    assert run["suspension"]["reason"] == "subcomposition"
    assert service.get_run(fils_id)["status"] == "suspended"
    assert "sous-composition" in phrase_d_attente(run["suspension"])
    assert "habiller" in phrase_d_attente(run["suspension"])

    asyncio.run(service.resume(fils_id, {"approved": True}))

    apres = service.get_run(run["run_id"])
    assert apres["status"] == "completed"
    assert outils.noms("x__publier") == [{"page": "page-img-1", "fils": fils_id}]


def test_un_fils_refuse_fait_echouer_le_parent(banc) -> None:
    service, outils = banc
    run, fils_id, _ = attendre_le_fils(service, outils)

    asyncio.run(service.resume(fils_id, {"approved": False, "reason": "pas ce soir"}))

    apres = service.get_run(run["run_id"])
    assert apres["status"] == "failed"
    assert "habiller" in apres["state"]["error"]
    assert outils.noms("x__publier") == []


def test_annuler_le_parent_annule_le_fils(banc) -> None:
    service, outils = banc
    run, fils_id, _ = attendre_le_fils(service, outils)

    service.cancel_run(run["run_id"])

    assert service.get_run(fils_id)["status"] == "abandoned"
    assert service.get_run(run["run_id"])["status"] == "abandoned"


def test_annuler_le_fils_fait_echouer_le_parent_au_prochain_passage(banc) -> None:
    service, outils = banc
    run, fils_id, _ = attendre_le_fils(service, outils)

    service.cancel_run(fils_id)
    bilan = asyncio.run(Planificateur(service).passer())

    assert bilan["sous_compositions"] == [run["run_id"]]
    apres = service.get_run(run["run_id"])
    assert apres["status"] == "failed"
    assert "annulée" in apres["state"]["error"]


def test_un_fils_fini_pendant_l_arret_reprend_son_parent(banc) -> None:
    service, outils = banc
    run, fils_id, _ = attendre_le_fils(service, outils)

    # L'Atelier était arrêté quand le fils a fini : personne n'a prévenu le parent.
    etat = RunState.from_dict(service.get_run(fils_id)["state"])
    etat.suspension = None
    etat.step_results = {"habillage": {"text": "", "structured": {"page": "page-x"}}}
    etat.step_status = {"feu_vert": "succeeded", "habillage": "succeeded"}
    assert service._update_run(fils_id, "completed", etat, attendu="suspended")

    assert service.get_run(run["run_id"])["status"] == "suspended"
    asyncio.run(Planificateur(service).passer())

    assert service.get_run(run["run_id"])["status"] == "completed"
    assert outils.noms("x__publier") == [{"page": "page-x", "fils": fils_id}]


def test_un_ancien_fils_ne_reprend_pas_un_parent_relance_sur_un_autre(banc) -> None:
    service, outils = banc
    run, ancien, _ = attendre_le_fils(service, outils)
    service.cancel_run(ancien)
    asyncio.run(Planificateur(service).passer())
    assert service.get_run(run["run_id"])["status"] == "failed"

    # La personne relance le parent : il lance un nouveau fils et l'attend.
    relance = asyncio.run(service.retry_run(run["run_id"]))
    assert relance["status"] == "suspended"
    nouveau = relance["suspension"]["run_id"]
    assert nouveau != ancien

    bilan = asyncio.run(Planificateur(service).passer())
    assert bilan["sous_compositions"] == []
    # La fin tardive de l'ancien fils (par son propre chemin) n'est pas celle que le parent attend.
    assert asyncio.run(service._reprendre_le_parent(ancien)) is None

    assert service.get_run(run["run_id"])["status"] == "suspended", "l'ancien fils ne le concerne plus"
    asyncio.run(service.resume(nouveau, {"approved": True}))
    assert service.get_run(run["run_id"])["status"] == "completed"


def test_le_parent_garde_la_trace_du_fils_dans_sa_chronologie(banc) -> None:
    service, outils = banc
    run, fils_id, _ = attendre_le_fils(service, outils)

    lancement = [e for e in service.evenements(run["run_id"]) if e["kind"] == "sous_composition"]
    assert lancement and lancement[0]["detail"]["run_id"] == fils_id


def test_une_sous_composition_inconnue_est_refusee_a_l_ecriture(banc) -> None:
    service, _ = banc
    with pytest.raises(DefinitionRefusee, match="fantome"):
        service.create_composition(parent(cible="fantome"))


def test_une_composition_ne_se_lance_pas_elle_meme(banc) -> None:
    service, _ = banc
    cree = service.create_composition(fils(etapes_en_plus=[]))
    boucle = fils()
    boucle["steps"].append(
        {"step_id": "encore", "type": "subcomposition", "subcomposition": {"composition": "habiller", "inputs": {"image": "x"}}}
    )
    with pytest.raises(DefinitionRefusee, match="cycle"):
        service.update_composition(cree["id"], boucle)


def test_un_cycle_entre_deux_compositions_est_refuse_a_l_enregistrement(banc) -> None:
    service, _ = banc
    feuille = service.create_composition(fils())
    service.create_composition(parent())
    remonte = fils()
    remonte["steps"].append(
        {"step_id": "retour", "type": "subcomposition", "subcomposition": {"composition": "studio", "inputs": {}}}
    )
    with pytest.raises(DefinitionRefusee, match="cycle"):
        service.update_composition(feuille["id"], remonte)


def chaine(service: CompositionService, longueur: int) -> list[dict[str, Any]]:
    """n0 est une feuille ; chaque n<i> lance n<i-1>."""
    creees = [service.create_composition(definition("n0", [outil("fin", "x__fin")]))]
    for i in range(1, longueur + 1):
        creees.append(
            service.create_composition(
                definition(
                    f"n{i}",
                    [{"step_id": "sous", "type": "subcomposition", "subcomposition": {"composition": f"n{i - 1}", "inputs": {}}}],
                )
            )
        )
    return creees


def test_cinq_niveaux_de_sous_compositions_sont_permis(banc) -> None:
    service, _ = banc
    creees = chaine(service, 5)
    run = lancer(service, creees[-1]["id"])

    assert run["status"] == "completed", run["error"]


def test_un_sixieme_niveau_est_refuse_a_l_enregistrement(banc) -> None:
    service, _ = banc
    chaine(service, 5)
    with pytest.raises(DefinitionRefusee, match="profondeur"):
        service.create_composition(
            definition(
                "n6",
                [{"step_id": "sous", "type": "subcomposition", "subcomposition": {"composition": "n5", "inputs": {}}}],
            )
        )


def test_la_profondeur_est_aussi_gardee_a_l_execution(banc) -> None:
    service, _ = banc
    chaine(service, 5)
    # Une définition qui contourne l'écriture (ancienne base, édition directe) ne dépasse pas la limite.
    service.db.execute(
        "INSERT INTO compositions (id, name, status, definition_json) VALUES (?, ?, ?, ?)",
        (
            "profonde",
            "n6",
            "temporary",
            json.dumps(
                definition(
                    "n6",
                    [{"step_id": "sous", "type": "subcomposition", "subcomposition": {"composition": "n5", "inputs": {}}}],
                )
            ),
        ),
    )
    service.db.commit()
    run = lancer(service, "profonde")

    assert run["status"] == "failed"
    assert "profondeur" in run["error"]


@pytest.mark.parametrize(
    ("bloc", "extrait"),
    [
        ({"inputs": {}}, r"subcomposition\.composition"),
        ({"composition": "", "inputs": {}}, r"subcomposition\.composition"),
        ({"composition": "habiller", "inputs": "x"}, r"subcomposition\.inputs"),
        ({"composition": "habiller", "inputs": {"image": "${inconnue.x}"}}, "inconnue"),
        ({"composition": "habiller", "inputs": {"image": "${_item}"}}, "_item"),
    ],
)
def test_une_sous_composition_mal_ecrite_est_refusee_avec_la_cause(banc, bloc, extrait) -> None:
    service, _ = banc
    service.create_composition(fils())
    etapes = [outil("rendu", "x__rendu"), {"step_id": "sous", "type": "subcomposition", "subcomposition": bloc}]
    with pytest.raises(DefinitionRefusee, match=extrait):
        service.create_composition(definition("refusee", etapes))


# ── engagements : ceux du fils comptent pour le parent ──────────────────────


class Pods:
    def __init__(self) -> None:
        self.appels: list[str] = []
        self.detenteur: str | None = None

    async def etat_service(self, service: str) -> str:
        return "pret"

    async def reveiller_service(self, service: str) -> None: ...

    async def arreter_service(self, service: str) -> None: ...

    async def etat_gpu(self) -> EtatDuGpu:
        return EtatDuGpu(self.detenteur)

    async def basculer_gpu(self, projet: str) -> None:
        self.appels.append(f"switch:{projet}")
        self.detenteur = projet

    async def rendre_gpu(self, projet: str) -> None:
        self.appels.append(f"release:{projet}")
        self.detenteur = None


def fils_gpu() -> dict[str, Any]:
    return definition(
        "habiller",
        [outil("video", "x__habiller", parameters={"image": "${input.image}"}, gpu={"projet": "h3video"})],
        ENTREES_FILS,
    )


def test_les_engagements_du_fils_figurent_dans_l_apercu_du_parent(banc) -> None:
    service, outils = banc
    pods = Pods()
    service.brancher_les_pods(pods)
    service.create_composition(fils_gpu())
    comp = service.create_composition(parent())

    with pytest.raises(EngagementsAConfirmer) as exc:
        lancer(service, comp["id"])

    engagements = exc.value.apercu["engagements"]
    assert [(e["etape"], e["reference"]) for e in engagements] == [("habillage/video", "h3video")]
    assert outils.appels == [] and pods.appels == [], "rien n'est lancé avant l'accord"

    run = lancer(service, comp["id"], confirmation=exc.value.apercu["jeton"])
    assert run["status"] == "completed", run["error"]
    assert "switch:h3video" in pods.appels


def test_le_fils_n_est_pas_soumis_a_la_limite_de_runs_du_parent(banc) -> None:
    service, _ = banc
    service.create_composition(fils())
    comp = service.create_composition(parent())
    service.limite_de_runs = 1
    run = lancer(service, comp["id"])

    assert run["status"] == "completed", "le parent est déjà admis : son fils ne repasse pas la porte"


# ── la surface des agents ───────────────────────────────────────────────────


class Passerelle:
    def __init__(self, service: CompositionService) -> None:
        self.compositions = service


def test_un_assistant_declare_une_boucle_et_une_sous_composition(banc) -> None:
    service, _ = banc
    service.create_composition(fils())
    appel = _Appel(
        "gateway_save_composition",
        {
            "name": "Studio d'assistant",
            "steps": [
                {"label": "Liste", "tool": "x__liste", "parameters": {}},
                {
                    "label": "Vignettes",
                    "type": "foreach",
                    "foreach": {"items": "${liste.structured.images}", "do": {"tool": "x__vignette", "parameters": {"image": "${_item}"}}},
                },
                {
                    "label": "Habillage",
                    "type": "subcomposition",
                    "when": {"path": "liste.structured.images", "exists": True},
                    "subcomposition": {"composition": "habiller", "inputs": {"image": "x"}},
                },
            ],
        },
        None,
        False,
        None,
        None,
    )
    reponse = asyncio.run(_gerer_save_composition(Passerelle(service), appel))
    corps = json.loads(reponse["content"][0]["text"])

    assert not reponse.get("isError"), corps
    types = [s["type"] for s in service.get_composition(corps["id"])["definition"]["steps"]]
    assert types == ["tool", "foreach", "subcomposition"]
    assert "when" in service.get_composition(corps["id"])["definition"]["steps"][2]
