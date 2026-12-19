"""Les engagements d'une composition : ce qu'elle engage avant de partir.

Prendre le slot GPU engage le quota ([`cible.md`] § 411). Une composition qui
le fait ne part pas au premier appel : elle rend un aperçu qui énumère ses
engagements, et un jeton ; elle ne part qu'avec la confirmation de la personne.
Une composition promue en production fige cette liste, approuvée une fois à la
promotion. Réveiller un service, lui, n'engage rien.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.executor import CompositionDefinition
from mcp_gateway.compositions.ressources import EtatDuGpu
from mcp_gateway.compositions.service import CompositionService, EngagementsAConfirmer, engagements_de
from mcp_gateway.db import connect

T0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)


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


class Outils:
    def __init__(self) -> None:
        self.appels: list[str] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


def avec_gpu(nom: str = "studio", projet: str = "h3video") -> dict[str, Any]:
    return {
        "name": nom,
        "input_schema": {"type": "object", "properties": {"prompt": {"type": "string"}}},
        "steps": [
            {
                "step_id": "video",
                "type": "tool",
                "tool": "h3video__animate",
                "parameters": {"prompt": "${input.prompt}"},
                "gpu": {"projet": projet},
            }
        ],
    }


def sans_engagement() -> dict[str, Any]:
    return {
        "name": "lecture",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "veille",
                "type": "tool",
                "tool": "x__lire",
                "parameters": {},
                "reveil": {"service": "x.service.yml"},
            }
        ],
    }


class Banc:
    def __init__(self, tmp_path: Path) -> None:
        self.t = T0
        self.pods, self.outils = Pods(), Outils()
        self.svc = CompositionService(connect(tmp_path / "g.db"), self.outils)
        self.svc._horloge = lambda: self.t
        self.svc.brancher_les_pods(self.pods)

    def lance(self, comp_id: str, entrees: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
        return asyncio.run(self.svc.execute(comp_id, entrees or {"prompt": "un chat"}, **kw))

    def apercu(self, comp_id: str, entrees: dict[str, Any] | None = None) -> EngagementsAConfirmer:
        with pytest.raises(EngagementsAConfirmer) as exc:
            self.lance(comp_id, entrees)
        return exc.value


@pytest.fixture
def banc(tmp_path):
    return Banc(tmp_path)


# ── le calcul ────────────────────────────────────────────────────────────────


def test_une_etape_qui_prend_le_gpu_est_un_engagement():
    d = CompositionDefinition.from_dict(avec_gpu())
    assert engagements_de(d) == [
        {"etape": "video", "genre": "gpu", "reference": "h3video", "effet": "Fait passer le GPU au projet « h3video », ou attend son tour."}
    ]


def test_reveiller_un_service_n_engage_rien():
    assert engagements_de(CompositionDefinition.from_dict(sans_engagement())) == []


# ── lancer ───────────────────────────────────────────────────────────────────


def test_le_premier_appel_rend_un_apercu_et_ne_lance_rien(banc):
    comp = banc.svc.create_composition(avec_gpu())
    exc = banc.apercu(comp["id"])
    assert exc.apercu["engagements"][0]["reference"] == "h3video"
    assert exc.apercu["jeton"]
    assert banc.svc.list_runs() == [], "aucun run n'est écrit"
    assert banc.outils.appels == [] and banc.pods.appels == []


def test_avec_le_jeton_la_composition_part(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = banc.apercu(comp["id"]).apercu["jeton"]
    run = banc.lance(comp["id"], confirmation=jeton)
    assert run["status"] == "completed"
    assert "switch:h3video" in banc.pods.appels


def test_un_jeton_ne_sert_qu_une_fois(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = banc.apercu(comp["id"]).apercu["jeton"]
    banc.lance(comp["id"], confirmation=jeton)
    exc = pytest.raises(EngagementsAConfirmer, banc.lance, comp["id"], confirmation=jeton).value
    assert exc.apercu["jeton"] != jeton
    assert "déjà servi" in exc.apercu["raison"] or "inconnu" in exc.apercu["raison"]


def test_le_jeton_vaut_pour_ces_entrees_seulement(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = banc.apercu(comp["id"], {"prompt": "un chat"}).apercu["jeton"]
    with pytest.raises(EngagementsAConfirmer) as exc:
        banc.lance(comp["id"], {"prompt": "un chien"}, confirmation=jeton)
    assert "entrées" in exc.value.apercu["raison"]
    assert banc.pods.appels == []


def test_le_jeton_ne_vaut_plus_si_la_composition_a_change(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = banc.apercu(comp["id"]).apercu["jeton"]
    banc.svc.update_composition(comp["id"], avec_gpu(projet="depth-models"))
    with pytest.raises(EngagementsAConfirmer) as exc:
        banc.lance(comp["id"], confirmation=jeton)
    assert "modifiée" in exc.value.apercu["raison"]
    assert banc.pods.appels == []


def test_le_jeton_expire_apres_dix_minutes(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = banc.apercu(comp["id"]).apercu["jeton"]
    banc.t += timedelta(minutes=11)
    with pytest.raises(EngagementsAConfirmer) as exc:
        banc.lance(comp["id"], confirmation=jeton)
    assert "expiré" in exc.value.apercu["raison"]


def test_une_composition_sans_engagement_part_sans_jeton(banc):
    banc.pods  # le fournisseur est branché : rien n'est demandé pour autant
    comp = banc.svc.create_composition(sans_engagement())
    banc.pods_pret = True
    assert banc.lance(comp["id"], {})["status"] in ("completed", "suspended")


def test_le_jeton_d_un_autre_run_ne_sert_pas(banc):
    a = banc.svc.create_composition(avec_gpu("a"))
    b = banc.svc.create_composition(avec_gpu("b"))
    jeton = banc.apercu(a["id"]).apercu["jeton"]
    with pytest.raises(EngagementsAConfirmer):
        banc.lance(b["id"], confirmation=jeton)


# ── promouvoir ───────────────────────────────────────────────────────────────


def test_promouvoir_une_composition_a_engagements_demande_l_accord(banc):
    comp = banc.svc.create_composition(avec_gpu())
    with pytest.raises(EngagementsAConfirmer) as exc:
        banc.svc.promote(comp["id"])
    assert exc.value.apercu["engagements"][0]["reference"] == "h3video"
    assert banc.svc.get_composition(comp["id"])["status"] != "production"
    promue = banc.svc.promote(comp["id"], confirmation=exc.value.apercu["jeton"])
    assert promue["status"] == "production"


def test_une_composition_promue_part_sans_nouveau_jeton(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = pytest.raises(EngagementsAConfirmer, banc.svc.promote, comp["id"]).value.apercu["jeton"]
    banc.svc.promote(comp["id"], confirmation=jeton)
    run = banc.lance(comp["id"])
    assert run["status"] == "completed"


def test_modifier_une_composition_promue_redemande_l_accord_si_les_engagements_changent(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = pytest.raises(EngagementsAConfirmer, banc.svc.promote, comp["id"]).value.apercu["jeton"]
    banc.svc.promote(comp["id"], confirmation=jeton)
    banc.svc.update_composition(comp["id"], avec_gpu(projet="depth-models"))
    with pytest.raises(EngagementsAConfirmer):
        banc.lance(comp["id"])
    assert banc.pods.appels == []


def test_promouvoir_une_composition_sans_engagement_ne_demande_rien(banc):
    comp = banc.svc.create_composition(sans_engagement())
    assert banc.svc.promote(comp["id"])["status"] == "production"


# ── relancer ─────────────────────────────────────────────────────────────────


def test_relancer_depuis_le_debut_redemande_l_accord(banc):
    comp = banc.svc.create_composition(avec_gpu())
    jeton = banc.apercu(comp["id"]).apercu["jeton"]
    run = banc.lance(comp["id"], confirmation=jeton)
    banc.svc.db.execute("UPDATE composition_runs SET status = 'failed' WHERE id = ?", (run["run_id"],))
    banc.svc.db.commit()
    banc.pods.appels.clear()
    with pytest.raises(EngagementsAConfirmer) as exc:
        asyncio.run(banc.svc.retry_run(run["run_id"], depuis="debut"))
    assert exc.value.apercu["jeton"]
    assert banc.pods.appels == []


# ── la réponse que voient l'écran et les agents ──────────────────────────────


def test_l_apercu_se_dit_comme_une_reponse_et_non_comme_une_erreur(banc):
    comp = banc.svc.create_composition(avec_gpu())
    reponse = banc.apercu(comp["id"]).en_reponse()
    assert reponse["status"] == "confirmation_requise"
    assert reponse["engagements"] and reponse["jeton"]
    assert "confirmation" in reponse["comment"]
