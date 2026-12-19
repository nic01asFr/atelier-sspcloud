"""L'adaptateur entre les pods que le moteur mobilise et les outils `onyxia__*` de la passerelle.

Le format de `gpu_status` est celui relevé sur le pod (18/12). Celui de
`service_status` n'est pas documenté : l'adaptateur lit les champs usuels
(`ready`, `state`, `phase`, `replicas`) et traite tout ce qu'il ne reconnaît
pas comme « en démarrage », le choix qui ne réveille ni ne déploie rien de plus.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from mcp_gateway.atelier.pods_onyxia import PodsOnyxia
from mcp_gateway.compositions.ressources import EtatDuGpu


class Onyxia:
    def __init__(self, reponses: dict[str, Any]) -> None:
        self.reponses = reponses
        self.appels: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append((nom, arguments))
        reponse = self.reponses.get(nom, {})
        if isinstance(reponse, Exception):
            raise reponse
        if isinstance(reponse, str):
            return {"isError": True, "content": [{"type": "text", "text": reponse}]}
        return {"content": [{"type": "text", "text": json.dumps(reponse)}]}


def lance(coro):
    return asyncio.run(coro)


STATUT_REEL = {
    "managed_holder": None,
    "external_holder": "ue-desktop-0",
    "external_holder_phase": "Running",
    "gpu_projects": ["h3video"],
    "quota": {"used": 1, "limit": 1},
    "slot_free": False,
}


def test_un_slot_tenu_hors_de_l_atelier_est_externe():
    pods = PodsOnyxia(Onyxia({"onyxia__gpu_status": STATUT_REEL}))
    assert lance(pods.etat_gpu()) == EtatDuGpu(detenteur="ue-desktop-0", externe=True)


def test_un_slot_tenu_par_un_projet_gere_n_est_pas_externe():
    reponse = {**STATUT_REEL, "managed_holder": "h3video", "external_holder": None, "slot_free": False}
    assert lance(PodsOnyxia(Onyxia({"onyxia__gpu_status": reponse})).etat_gpu()) == EtatDuGpu("h3video", False)


def test_un_slot_libre_n_a_pas_de_detenteur():
    reponse = {**STATUT_REEL, "managed_holder": None, "external_holder": None, "slot_free": True}
    etat = lance(PodsOnyxia(Onyxia({"onyxia__gpu_status": reponse})).etat_gpu())
    assert etat.libre and not etat.externe


def test_la_bascule_ne_preempte_personne():
    onyxia = Onyxia({"onyxia__gpu_switch": {"session_id": "s1"}})
    lance(PodsOnyxia(onyxia).basculer_gpu("h3video"))
    assert onyxia.appels == [("onyxia__gpu_switch", {"project": "h3video", "preempt": False})]


def test_une_bascule_refusee_leve_avec_la_raison():
    onyxia = Onyxia({"onyxia__gpu_switch": "quota GPU atteint"})
    with pytest.raises(RuntimeError, match="quota GPU atteint"):
        lance(PodsOnyxia(onyxia).basculer_gpu("h3video"))


def test_rendre_le_gpu_nomme_le_projet():
    onyxia = Onyxia({"onyxia__gpu_release": {"ok": True}})
    lance(PodsOnyxia(onyxia).rendre_gpu("h3video"))
    assert onyxia.appels == [("onyxia__gpu_release", {"project": "h3video"})]


@pytest.mark.parametrize(
    "reponse, attendu",
    [
        ({"ready": True}, "pret"),
        ({"state": "Running", "ready": True}, "pret"),
        ({"phase": "Running"}, "pret"),
        ({"state": "running", "ready": False}, "demarrage"),
        ({"replicas": 0}, "arrete"),
        ({"state": "stopped"}, "arrete"),
        ({"state": "scaled_down"}, "arrete"),
        ({"state": "not_deployed"}, "absent"),
        ({"state": "Pending"}, "demarrage"),
        ({"quelque": "chose"}, "demarrage"),
    ],
)
def test_l_etat_d_un_service_est_lu_dans_les_champs_usuels(reponse, attendu):
    onyxia = Onyxia({"onyxia__service_status": reponse})
    assert lance(PodsOnyxia(onyxia).etat_service("h3video.service.yml")) == attendu
    assert onyxia.appels == [("onyxia__service_status", {"yaml_path": "h3video.service.yml"})]


def test_un_service_introuvable_est_absent():
    onyxia = Onyxia({"onyxia__service_status": "Service introuvable : h3video.service.yml"})
    assert lance(PodsOnyxia(onyxia).etat_service("h3video.service.yml")) == "absent"


def test_une_autre_erreur_n_est_pas_prise_pour_un_service_absent():
    onyxia = Onyxia({"onyxia__service_status": "Onyxia injoignable"})
    with pytest.raises(RuntimeError, match="injoignable"):
        lance(PodsOnyxia(onyxia).etat_service("h3video.service.yml"))


def test_reveiller_et_arreter_passent_le_chemin_du_service():
    onyxia = Onyxia({"onyxia__service_warm": {"ok": True}, "onyxia__service_stop": {"ok": True}})
    pods = PodsOnyxia(onyxia)
    lance(pods.reveiller_service("h3video.service.yml"))
    lance(pods.arreter_service("h3video.service.yml"))
    assert onyxia.appels == [
        ("onyxia__service_warm", {"yaml_path": "h3video.service.yml"}),
        ("onyxia__service_stop", {"yaml_path": "h3video.service.yml"}),
    ]
