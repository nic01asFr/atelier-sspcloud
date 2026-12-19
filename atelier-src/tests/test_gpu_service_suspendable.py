"""Un service interactif (le bureau d'Unreal) tient le GPU : l'Atelier le sait, et le suspend sur décision.

Le courtier déclare ce service à part (`service_holder` de `gpu_status`) : il
n'est ni un projet que l'Atelier mobilise ni un pod externe qui ne se libère
pas d'ici. Une exécution qui attend le GPU le voit tenu par ce service ; la
personne peut le suspendre depuis l'Atelier (`liberer_le_detenteur`), et la
confirmation que le courtier exige est transmise à ce moment-là, jamais pour un
projet ordinaire. Un modèle n'a aucun chemin pour le faire : la libération reste
une route de la personne.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from mcp_gateway.atelier.pods_onyxia import PodsOnyxia  # noqa: E402
from mcp_gateway.compositions.ressources import EtatDuGpu  # noqa: E402
from test_compositions_mobilisation import Banc, Pods, apres, asynchrone, video  # noqa: E402
from test_pods_onyxia import STATUT_REEL, Onyxia, lance  # noqa: E402

SERVICE_ACTIF = {
    **STATUT_REEL,
    "managed_holder": None,
    "external_holder": None,
    "service_holder": {"service": "unreal", "statefulset": "ue-desktop"},
    "gpu_services": ["unreal"],
}


# ── L'adaptateur ────────────────────────────────────────────────────────


def test_un_service_declare_tient_le_slot_sans_etre_externe():
    etat = lance(PodsOnyxia(Onyxia({"onyxia__gpu_status": SERVICE_ACTIF})).etat_gpu())
    assert etat == EtatDuGpu(detenteur="unreal", externe=False, service=True)


def test_un_projet_gere_ou_un_pod_externe_ne_sont_pas_des_services():
    gere = {**SERVICE_ACTIF, "managed_holder": "h3video", "service_holder": None}
    assert lance(PodsOnyxia(Onyxia({"onyxia__gpu_status": gere})).etat_gpu()).service is False
    assert lance(PodsOnyxia(Onyxia({"onyxia__gpu_status": STATUT_REEL})).etat_gpu()).service is False


def test_un_courtier_sans_service_holder_reste_lu_comme_avant():
    ancien = {k: v for k, v in STATUT_REEL.items()}
    assert lance(PodsOnyxia(Onyxia({"onyxia__gpu_status": ancien})).etat_gpu()) == EtatDuGpu("ue-desktop-0", True)


def test_la_liberation_d_un_service_porte_la_confirmation_et_pas_celle_d_un_projet():
    onyxia = Onyxia({"onyxia__gpu_release": {"released": "unreal"}})
    lance(PodsOnyxia(onyxia).rendre_gpu("unreal", confirme=True))
    lance(PodsOnyxia(onyxia).rendre_gpu("h3video"))
    assert onyxia.appels == [
        ("onyxia__gpu_release", {"project": "unreal", "confirm": True}),
        ("onyxia__gpu_release", {"project": "h3video"}),
    ]


# ── Le moteur ───────────────────────────────────────────────────────────


class PodsAvecService(Pods):
    def __init__(self) -> None:
        super().__init__()
        self.service = False
        self.confirmations: list[str] = []

    async def etat_gpu(self) -> EtatDuGpu:
        return EtatDuGpu(detenteur=self.detenteur, externe=self.externe, service=self.service)

    async def rendre_gpu(self, projet: str, confirme: bool = False) -> None:
        if confirme:
            self.confirmations.append(projet)
        await super().rendre_gpu(projet)
        if self.detenteur is None:
            self.service = False


def banc_avec_service(tmp_path: Path) -> Banc:
    banc = Banc(tmp_path)
    banc.pods = PodsAvecService()
    banc.svc.brancher_les_pods(banc.pods)
    banc.pods.detenteur, banc.pods.service = "unreal", True
    return banc


@asynchrone
async def test_un_run_attend_un_service_qui_tient_le_gpu_et_le_dit(tmp_path):
    banc = banc_avec_service(tmp_path)
    run = await banc.lance(banc.composition(video(gpu={"projet": "h3video"}), apres()))
    susp = run["suspension"]
    assert run["status"] == "suspended" and susp["detenteur"] == "unreal"
    assert susp["service"] is True and susp["externe"] is False
    assert banc.pods.compte("switch") == 0, "un service actif n'est jamais préempté"
    assert [f["service"] for f in banc.svc.file_du_gpu()] == [True]


@asynchrone
async def test_la_personne_suspend_le_service_avec_confirmation_et_le_run_reprend(tmp_path):
    banc = banc_avec_service(tmp_path)
    run = await banc.lance(banc.composition(video(gpu={"projet": "h3video"}), apres()))
    await banc.svc.liberer_le_detenteur(run["run_id"])
    assert banc.pods.confirmations == ["unreal"]
    await banc.avance(5)
    assert banc.statut(run["run_id"]) == "completed"
    assert ("switch", "h3video") in banc.pods.appels


@asynchrone
async def test_un_projet_ordinaire_se_libere_sans_confirmation(tmp_path):
    banc = banc_avec_service(tmp_path)
    banc.pods.detenteur, banc.pods.service = "autre-projet", False
    run = await banc.lance(banc.composition(video(gpu={"projet": "h3video"}), apres()))
    await banc.svc.liberer_le_detenteur(run["run_id"])
    assert banc.pods.confirmations == []
    assert ("release", "autre-projet") in banc.pods.appels


@asynchrone
async def test_la_notification_dit_que_le_detenteur_est_un_service(tmp_path):
    banc = banc_avec_service(tmp_path)
    run = await banc.lance(banc.composition(video(gpu={"projet": "h3video"}), apres()))
    ligne = banc.svc.get_run(run["run_id"])
    assert ligne["state"]["suspension"]["service"] is True
