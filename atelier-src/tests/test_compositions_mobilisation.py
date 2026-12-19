"""Mobiliser un pod : prendre, attendre, rendre.

Une étape d'outil peut déclarer ce dont elle dépend : un service qui dort
(`reveil`) et le slot GPU unique (`gpu`). Le moteur réveille, attend en file,
bascule, et rend ce qu'il a pris dans tous les cas de fin. Ce qu'il n'a pas
pris, il n'y touche pas.
"""

from __future__ import annotations

import asyncio
import functools
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.planificateur import Planificateur
from mcp_gateway.compositions.ressources import EtatDuGpu
from mcp_gateway.compositions.service import CompositionService, EngagementsAConfirmer
from mcp_gateway.compositions.validate import DefinitionRefusee
from mcp_gateway.db import connect

T0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)


def asynchrone(fonction):
    @functools.wraps(fonction)
    def enveloppe(*args, **kwargs):
        return asyncio.run(fonction(*args, **kwargs))

    return enveloppe


class Pods:
    """Les pods de l'Onyxia, pilotés à la main par l'épreuve."""

    def __init__(self) -> None:
        self.services: dict[str, str] = {}
        self.detenteur: str | None = None
        self.externe = False
        self.appels: list[tuple[str, str]] = []
        self.panne_de_bascule: Exception | None = None

    async def etat_service(self, service: str) -> str:
        return self.services.get(service, "absent")

    async def reveiller_service(self, service: str) -> None:
        self.appels.append(("warm", service))
        self.services[service] = "demarrage"

    async def arreter_service(self, service: str) -> None:
        self.appels.append(("stop", service))
        self.services[service] = "arrete"

    async def etat_gpu(self) -> EtatDuGpu:
        return EtatDuGpu(detenteur=self.detenteur, externe=self.externe)

    async def basculer_gpu(self, projet: str) -> None:
        self.appels.append(("switch", projet))
        if self.panne_de_bascule:
            raise self.panne_de_bascule
        self.detenteur, self.externe = projet, False

    async def rendre_gpu(self, projet: str) -> None:
        self.appels.append(("release", projet))
        if self.detenteur == projet:
            self.detenteur = None

    def compte(self, genre: str) -> int:
        return sum(1 for g, _ in self.appels if g == genre)


class Outils:
    def __init__(self) -> None:
        self.appels: list[str] = []
        self.echecs: set[str] = set()

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        if nom in self.echecs:
            return {"isError": True, "content": [{"type": "text", "text": "panne"}]}
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


class Banc:
    def __init__(self, tmp_path: Path, **reglages: Any) -> None:
        self.t = T0
        self.pods = Pods()
        self.outils = Outils()
        self.svc = CompositionService(connect(tmp_path / "g.db"), self.outils)
        self.svc._horloge = lambda: self.t
        self.svc.brancher_les_pods(self.pods, **reglages)
        self.planificateur = Planificateur(self.svc)

    async def avance(self, secondes: float, pas: float = 5.0) -> None:
        """Fait passer le planificateur toutes les `pas` secondes pendant `secondes`."""
        fin = self.t + timedelta(seconds=secondes)
        while self.t < fin:
            self.t += timedelta(seconds=pas)
            await self.planificateur.passer()

    async def passe(self) -> None:
        await self.planificateur.passer()

    def composition(self, *etapes: dict[str, Any], nom: str = "studio") -> str:
        brut = {"name": nom, "input_schema": {"type": "object", "properties": {}}, "steps": list(etapes)}
        return self.svc.create_composition(brut)["id"]

    async def lance(self, comp_id: str) -> dict[str, Any]:
        """Lance en acceptant l'aperçu des engagements, comme le ferait la personne."""
        try:
            return await self.svc.execute(comp_id, {})
        except EngagementsAConfirmer as exc:
            return await self.svc.execute(comp_id, {}, confirmation=exc.apercu["jeton"])

    def run(self, run_id: str) -> dict[str, Any]:
        return self.svc.get_run(run_id) or {}

    def statut(self, run_id: str) -> str:
        return self.run(run_id)["status"]

    def ressources(self, run_id: str | None = None) -> list[dict[str, Any]]:
        return self.svc.ressources(run_id)


def video(**extra: Any) -> dict[str, Any]:
    return {"step_id": "video", "type": "tool", "tool": "h3video__animate", "parameters": {}, **extra}


def apres(nom: str = "apres") -> dict[str, Any]:
    return {"step_id": nom, "type": "tool", "tool": "x__" + nom, "parameters": {}}


# ── validation ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "extra, extrait",
    [
        ({"gpu": {}}, "projet"),
        ({"gpu": "h3video"}, "gpu"),
        ({"gpu": {"projet": "h3video", "liberer": "quand_je_veux"}}, "liberer"),
        ({"gpu": {"projet": "h3video", "alerte_apres_s": -1}}, "alerte_apres_s"),
        ({"reveil": {}}, "service"),
        ({"reveil": {"service": "h3video", "apres": "detruire"}}, "apres"),
        ({"reveil": {"service": "h3video", "attente_max_s": 0}}, "attente_max_s"),
    ],
)
def test_une_declaration_mal_ecrite_est_refusee_en_clair(tmp_path, extra, extrait):
    banc = Banc(tmp_path)
    with pytest.raises(DefinitionRefusee) as exc:
        banc.composition(video(**extra))
    assert extrait in str(exc.value)


def test_gpu_et_reveil_ne_s_appliquent_qu_a_une_etape_d_outil(tmp_path):
    banc = Banc(tmp_path)
    attente = {"step_id": "a", "type": "wait_until", "wait_until": {"wait_seconds": 1}, "gpu": {"projet": "h3video"}}
    with pytest.raises(DefinitionRefusee) as exc:
        banc.composition(attente)
    assert "gpu" in str(exc.value)


# ── réveiller un service ─────────────────────────────────────────────────────


@asynchrone
async def test_un_service_deja_actif_est_appele_sans_reveil(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.services["h3video"] = "pret"
    comp = banc.composition(video(reveil={"service": "h3video"}))
    run = await banc.lance(comp)
    assert run["status"] == "completed"
    assert banc.pods.compte("warm") == 0
    ligne = banc.ressources(run["run_id"])[0]
    assert (ligne["genre"], ligne["etat"], ligne["prise_par_le_run"]) == ("service", "rendue", False)


@asynchrone
async def test_un_service_arrete_est_reveille_puis_appele(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.services["h3video"] = "arrete"
    comp = banc.composition(video(reveil={"service": "h3video"}), apres())
    run = await banc.lance(comp)
    assert run["status"] == "suspended"
    assert run["suspension"]["reason"] == "ressource"
    assert run["suspension"]["genre"] == "service"
    assert banc.pods.compte("warm") == 1

    await banc.avance(30)  # il démarre encore : le run attend, ne rappelle pas le réveil
    assert banc.statut(run["run_id"]) == "suspended"
    assert banc.pods.compte("warm") == 1
    assert "h3video__animate" not in banc.outils.appels

    banc.pods.services["h3video"] = "pret"
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"
    assert banc.outils.appels.count("h3video__animate") == 1
    assert banc.ressources(run["run_id"])[0]["prise_par_le_run"] is True


@asynchrone
async def test_un_service_reveille_est_laisse_actif_par_defaut(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.services["h3video"] = "arrete"
    comp = banc.composition(video(reveil={"service": "h3video"}))
    run = await banc.lance(comp)
    banc.pods.services["h3video"] = "pret"
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"
    assert banc.pods.compte("stop") == 0


@asynchrone
async def test_apres_arreter_n_arrete_que_ce_que_le_run_a_reveille(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(video(reveil={"service": "h3video", "apres": "arreter"}))
    # réveillé par le run : arrêté à la fin
    banc.pods.services["h3video"] = "arrete"
    reveille = await banc.lance(comp)
    banc.pods.services["h3video"] = "pret"
    await banc.avance(5)
    assert banc.statut(reveille["run_id"]) == "completed"
    assert ("stop", "h3video") in banc.pods.appels
    # trouvé actif : n'y touche pas
    banc.pods.appels.clear()
    banc.pods.services["h3video"] = "pret"
    trouve = await banc.lance(comp)
    await banc.avance(5)
    assert banc.statut(trouve["run_id"]) == "completed"
    assert banc.pods.compte("stop") == 0


@asynchrone
async def test_un_service_non_deploye_n_est_jamais_deploye_seul(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(video(reveil={"service": "h3video"}))
    run = await banc.lance(comp)
    assert run["status"] == "suspended"
    assert run["suspension"]["etat"] == "non_deploye"
    assert run["suspension"]["demande_personne"] is True
    assert banc.pods.appels == []
    await banc.avance(60)
    assert banc.statut(run["run_id"]) == "suspended"


@asynchrone
async def test_un_service_non_deploye_reprend_seul_quand_la_personne_le_deploie(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(video(reveil={"service": "h3video"}))
    run = await banc.lance(comp)
    banc.pods.services["h3video"] = "pret"  # la personne l'a déployé
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"


@asynchrone
async def test_un_service_qui_ne_repond_pas_a_temps_fait_echouer_l_etape(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.services["h3video"] = "arrete"
    comp = banc.composition(video(reveil={"service": "h3video", "attente_max_s": 60}))
    run = await banc.lance(comp)
    await banc.avance(70)
    assert banc.statut(run["run_id"]) == "failed"
    assert "h3video" in banc.run(run["run_id"])["state"]["error"]
    assert "60" in banc.run(run["run_id"])["state"]["error"]


# ── prendre le GPU ───────────────────────────────────────────────────────────


@asynchrone
async def test_un_slot_libre_est_pris_puis_rendu_a_la_fin(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(video(gpu={"projet": "h3video"}), apres())
    run = await banc.lance(comp)
    assert run["status"] == "completed"
    assert ("switch", "h3video") in banc.pods.appels
    assert ("release", "h3video") in banc.pods.appels
    assert banc.pods.detenteur is None
    ligne = banc.ressources(run["run_id"])[0]
    assert (ligne["genre"], ligne["etat"], ligne["prise_par_le_run"]) == ("gpu", "rendue", True)


@asynchrone
async def test_un_slot_deja_tenu_par_ce_projet_n_est_ni_bascule_ni_rendu(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "h3video"
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    assert run["status"] == "completed"
    assert banc.pods.compte("switch") == 0
    assert banc.pods.compte("release") == 0
    assert banc.pods.detenteur == "h3video"
    assert banc.ressources(run["run_id"])[0]["prise_par_le_run"] is False


@pytest.mark.parametrize("externe", [False, True])
@asynchrone
async def test_un_slot_tenu_par_un_autre_met_le_run_en_file_sans_echec(tmp_path, externe):
    banc = Banc(tmp_path)
    banc.pods.detenteur, banc.pods.externe = "autre-projet" if not externe else "ue-desktop-0", externe
    comp = banc.composition(video(gpu={"projet": "h3video"}), apres())
    run = await banc.lance(comp)
    assert run["status"] == "suspended"
    susp = run["suspension"]
    assert susp["reason"] == "ressource" and susp["genre"] == "gpu"
    assert susp["detenteur"] == banc.pods.detenteur
    assert susp["externe"] is externe
    assert susp["position"] == 1
    assert banc.pods.compte("switch") == 0

    await banc.avance(120)
    assert banc.statut(run["run_id"]) == "suspended", "attendre n'est pas échouer"

    banc.pods.detenteur = None  # le détenteur a fini
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"
    assert ("switch", "h3video") in banc.pods.appels
    assert banc.pods.detenteur is None  # et il a rendu


@asynchrone
async def test_deux_runs_en_file_passent_dans_l_ordre_d_arrivee(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    premier_comp = banc.composition(video(gpu={"projet": "h3video"}), nom="premier")
    second_comp = banc.composition(video(gpu={"projet": "depth-models"}), nom="second")
    premier = await banc.lance(premier_comp)
    banc.t += timedelta(seconds=1)
    second = await banc.lance(second_comp)
    assert premier["suspension"]["position"] == 1
    assert second["suspension"]["position"] == 2

    banc.pods.detenteur = None
    await banc.passe()
    assert banc.statut(premier["run_id"]) == "completed"
    # le premier a fini et rendu dans le même passage : le second passe au suivant
    await banc.passe()
    assert banc.statut(second["run_id"]) == "completed"
    bascules = [p for g, p in banc.pods.appels if g == "switch"]
    assert bascules == ["h3video", "depth-models"]


@asynchrone
async def test_un_arrivant_ne_double_pas_ceux_qui_attendent_deja(tmp_path):
    """Le slot se libère, mais le planificateur n'est pas encore passé : le nouveau venu fait la queue."""
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    comp = banc.composition(video(gpu={"projet": "h3video"}), nom="premier")
    autre = banc.composition(video(gpu={"projet": "depth-models"}), nom="arrivant")
    premier = await banc.lance(comp)
    banc.pods.detenteur = None  # libéré, sans passage du planificateur
    banc.t += timedelta(seconds=1)
    arrivant = await banc.lance(autre)
    assert arrivant["status"] == "suspended"
    assert arrivant["suspension"]["position"] == 2
    await banc.passe()
    assert banc.statut(premier["run_id"]) == "completed"
    assert [p for g, p in banc.pods.appels if g == "switch"][0] == "h3video"


@asynchrone
async def test_le_second_ne_double_pas_le_premier_quand_le_slot_se_libere(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    long = banc.composition(video(gpu={"projet": "h3video", "liberer": "jamais"}), nom="long")
    court = banc.composition(video(gpu={"projet": "depth-models"}), nom="court")
    premier = await banc.lance(long)
    banc.t += timedelta(seconds=1)
    second = await banc.lance(court)
    banc.pods.detenteur = None
    await banc.passe()
    assert banc.statut(premier["run_id"]) == "completed"
    assert banc.statut(second["run_id"]) == "suspended"
    assert banc.pods.detenteur == "h3video"  # jamais rendu : le second attend toujours


@asynchrone
async def test_la_file_est_lisible(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    file = banc.svc.file_du_gpu()
    assert len(file) == 1
    assert file[0]["run_id"] == run["run_id"]
    assert file[0]["projet"] == "h3video"
    assert file[0]["position"] == 1
    assert file[0]["depuis"]
    assert file[0]["detenteur"] == "autre-projet"


@asynchrone
async def test_une_bascule_qui_echoue_fait_echouer_l_etape_sans_rien_garder(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.panne_de_bascule = RuntimeError("quota dépassé")
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    assert run["status"] == "failed"
    assert "quota dépassé" in run["error"]
    assert [r for r in banc.ressources(run["run_id"]) if r["etat"] == "tenue"] == []


@asynchrone
async def test_sans_fournisseur_de_pods_l_etape_echoue_clairement(tmp_path):
    outils = Outils()
    svc = CompositionService(connect(tmp_path / "g.db"), outils)
    comp = svc.create_composition(
        {
            "name": "x",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [video(gpu={"projet": "h3video"})],
        }
    )
    run = await svc.execute(comp["id"], {})
    assert run["status"] == "failed"
    assert "pod" in run["error"].lower()
    assert outils.appels == []


# ── rendre dans tous les cas de fin ──────────────────────────────────────────


@asynchrone
async def test_un_run_en_echec_rend_le_gpu(tmp_path):
    banc = Banc(tmp_path)
    banc.outils.echecs.add("h3video__animate")
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    assert run["status"] == "failed"
    assert banc.pods.detenteur is None
    assert ("release", "h3video") in banc.pods.appels


@asynchrone
async def test_un_run_annule_pendant_qu_il_tient_le_gpu_le_rend(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(
        video(gpu={"projet": "h3video", "liberer": "fin_du_run"}),
        {"step_id": "pause", "type": "wait_until", "wait_until": {"wait_seconds": 3600}},
    )
    run = await banc.lance(comp)
    assert run["status"] == "suspended" and banc.pods.detenteur == "h3video"
    banc.svc.cancel_run(run["run_id"], "inutile")
    await banc.passe()
    assert banc.pods.detenteur is None
    assert banc.ressources(run["run_id"])[0]["etat"] == "rendue"


@asynchrone
async def test_un_run_annule_en_file_quitte_la_file(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    banc.svc.cancel_run(run["run_id"], "inutile")
    await banc.passe()
    assert banc.svc.file_du_gpu() == []
    assert banc.pods.compte("release") == 0, "il n'avait rien pris"


@asynchrone
async def test_apres_etape_libere_des_la_fin_de_l_etape(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(
        video(gpu={"projet": "h3video", "liberer": "apres_etape"}),
        {"step_id": "pause", "type": "wait_until", "wait_until": {"wait_seconds": 3600}},
    )
    run = await banc.lance(comp)
    assert run["status"] == "suspended"
    assert banc.pods.detenteur is None, "le slot est libre pendant la pause"


@asynchrone
async def test_jamais_ne_rend_pas(tmp_path):
    banc = Banc(tmp_path)
    comp = banc.composition(video(gpu={"projet": "h3video", "liberer": "jamais"}))
    run = await banc.lance(comp)
    await banc.passe()
    assert run["status"] == "completed"
    assert banc.pods.compte("release") == 0
    assert banc.pods.detenteur == "h3video"


@asynchrone
async def test_deux_runs_du_meme_projet_ne_se_coupent_pas_le_slot(tmp_path):
    """Le premier a pris, le second a trouvé : le premier fini ne rend pas ce que le second utilise."""
    banc = Banc(tmp_path)
    long = banc.composition(
        video(gpu={"projet": "h3video"}),
        {"step_id": "pause", "type": "wait_until", "wait_until": {"wait_seconds": 3600}},
        nom="long",
    )
    court = banc.composition(video(gpu={"projet": "h3video"}), nom="court")
    premier = await banc.lance(long)
    assert banc.pods.compte("switch") == 1
    second = await banc.lance(court)  # trouve le slot déjà à son projet
    assert second["status"] == "completed"
    assert banc.pods.compte("release") == 0, "le premier le tient encore"
    banc.svc.cancel_run(premier["run_id"], "fini")
    await banc.passe()
    assert banc.pods.compte("release") == 1


# ── l'alerte et la patience ──────────────────────────────────────────────────


@asynchrone
async def test_apres_le_delai_d_alerte_la_personne_est_prevenue_sans_que_l_attente_cesse(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    comp = banc.composition(video(gpu={"projet": "h3video", "alerte_apres_s": 120}))
    run = await banc.lance(comp)
    await banc.avance(60)
    assert [e for e in banc.svc.evenements(run["run_id"]) if e["kind"] == "ressource_alerte"] == []
    await banc.avance(120)
    alertes = [e for e in banc.svc.evenements(run["run_id"]) if e["kind"] == "ressource_alerte"]
    assert len(alertes) == 1
    assert alertes[0]["detail"]["detenteur"] == "autre-projet"
    await banc.avance(300)
    assert len([e for e in banc.svc.evenements(run["run_id"]) if e["kind"] == "ressource_alerte"]) == 1
    assert banc.statut(run["run_id"]) == "suspended"


@asynchrone
async def test_l_attente_du_gpu_a_une_limite_longue_reglable(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    comp = banc.composition(video(gpu={"projet": "h3video", "attente_max_s": 600}))
    run = await banc.lance(comp)
    await banc.avance(590)
    assert banc.statut(run["run_id"]) == "suspended"
    await banc.avance(20)
    assert banc.statut(run["run_id"]) == "failed"
    assert "h3video" in banc.run(run["run_id"])["state"]["error"]


@asynchrone
async def test_la_personne_peut_liberer_le_detenteur_gere_par_l_atelier(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur = "autre-projet"
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    await banc.svc.liberer_le_detenteur(run["run_id"])
    assert ("release", "autre-projet") in banc.pods.appels
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"


@asynchrone
async def test_un_detenteur_externe_ne_se_libere_pas_d_ici(tmp_path):
    banc = Banc(tmp_path)
    banc.pods.detenteur, banc.pods.externe = "ue-desktop-0", True
    comp = banc.composition(video(gpu={"projet": "h3video"}))
    run = await banc.lance(comp)
    with pytest.raises(ValueError) as exc:
        await banc.svc.liberer_le_detenteur(run["run_id"])
    assert "ue-desktop-0" in str(exc.value)
    assert banc.pods.compte("release") == 0


# ── les runs morts ───────────────────────────────────────────────────────────


@asynchrone
async def test_un_run_vivant_garde_son_slot_aussi_longtemps_qu_il_attend(tmp_path):
    banc = Banc(tmp_path, bail_s=900)
    comp = banc.composition(
        video(gpu={"projet": "h3video"}),
        {"step_id": "pause", "type": "wait_until", "wait_until": {"wait_seconds": 999999}},
    )
    run = await banc.lance(comp)
    await banc.avance(3600)
    assert banc.statut(run["run_id"]) == "suspended"
    assert banc.pods.detenteur == "h3video"


@asynchrone
async def test_un_run_interrompu_rend_le_slot_apres_le_bail(tmp_path):
    banc = Banc(tmp_path, bail_s=900)
    comp = banc.composition(video(gpu={"projet": "h3video", "liberer": "fin_du_run"}), apres())
    run = await banc.lance(comp)
    run_id = run["run_id"]
    # Atelier redémarré pendant le run : il est « interrompu », avec un slot pris.
    banc.svc.db.execute("UPDATE composition_runs SET status = 'interrupted', finished_at = NULL WHERE id = ?", (run_id,))
    banc.svc.db.execute("UPDATE composition_run_resources SET etat = 'tenue', rendue_le = NULL WHERE run_id = ?", (run_id,))
    banc.svc.db.commit()
    banc.pods.detenteur = "h3video"
    banc.pods.appels.clear()

    await banc.avance(600)
    assert banc.pods.detenteur == "h3video", "avant le bail, on attend sa reprise"
    await banc.avance(400)
    assert banc.pods.detenteur is None
    assert ("release", "h3video") in banc.pods.appels


@asynchrone
async def test_un_run_relance_repasse_par_la_file_au_lieu_de_croire_tenir_le_slot(tmp_path):
    banc = Banc(tmp_path)
    banc.outils.echecs.add("h3video__animate")
    comp = banc.composition(video(gpu={"projet": "h3video"}), apres())
    run = await banc.lance(comp)
    assert run["status"] == "failed" and banc.pods.detenteur is None  # pris puis rendu
    # on le relance alors qu'un autre projet a pris le slot entre-temps
    banc.outils.echecs.clear()
    banc.pods.detenteur = "autre-projet"
    relance = await banc.svc.retry_run(run["run_id"])
    assert relance["status"] == "suspended"
    assert relance["suspension"]["reason"] == "ressource"
    assert [r["etat"] for r in banc.ressources(run["run_id"])] == ["en_attente"]
    banc.pods.detenteur = None
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"
