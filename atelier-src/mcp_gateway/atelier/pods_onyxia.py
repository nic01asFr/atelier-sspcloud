"""Les pods de l'Onyxia, vus par le moteur de compositions.

Traduit ce que le moteur demande (réveiller un service, savoir qui tient le GPU,
basculer le slot, le rendre) en appels aux outils `onyxia__*` de la passerelle.

Le format de `gpu_status` est connu : `managed_holder` (un projet géré par
l'Atelier), `service_holder` (un service interactif déclaré au courtier, le
bureau d'Unreal : la personne peut le suspendre) et `external_holder` (un pod
qu'il ne gère pas). Celui de
`service_status` n'est pas documenté : on lit les champs usuels, et ce qu'on ne
reconnaît pas passe pour « en démarrage », qui n'ordonne rien de plus.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable

from mcp_gateway.compositions.executor import _normalize_tool_result
from mcp_gateway.compositions.ressources import EtatDuGpu

Appelant = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]

_INTROUVABLE = re.compile(r"introuvable|not found|n'existe pas|does not exist|no such|404", re.IGNORECASE)
_PRET = {"running", "ready", "pret", "prêt", "up", "healthy", "ok", "available"}
_ARRETE = {"stopped", "scaled_down", "arrete", "arrêté", "sleeping", "idle", "off", "inactive", "down"}
_ABSENT = {"not_deployed", "absent", "missing", "notfound", "not_found", "undeployed"}


class PodsOnyxia:
    def __init__(self, appeler: Appelant) -> None:
        self._appeler = appeler

    async def _outil(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        brut = await self._appeler(f"onyxia__{nom}", arguments)
        resultat = _normalize_tool_result(brut)
        if resultat["isError"]:
            raise RuntimeError((resultat["text"] or "").strip() or f"{nom} a répondu par une erreur sans détail")
        return resultat

    async def etat_service(self, service: str) -> str:
        try:
            resultat = await self._outil("service_status", {"yaml_path": service})
        except RuntimeError as exc:
            if _INTROUVABLE.search(str(exc)):
                return "absent"
            raise
        return _etat_du_service(resultat.get("structured"), resultat.get("text") or "")

    async def reveiller_service(self, service: str) -> None:
        await self._outil("service_warm", {"yaml_path": service})

    async def arreter_service(self, service: str) -> None:
        await self._outil("service_stop", {"yaml_path": service})

    async def etat_gpu(self) -> EtatDuGpu:
        resultat = await self._outil("gpu_status", {})
        statut = resultat.get("structured") or {}
        if not isinstance(statut, dict):
            raise RuntimeError("gpu_status : réponse illisible")
        if statut.get("managed_holder"):
            return EtatDuGpu(detenteur=str(statut["managed_holder"]), externe=False)
        service = statut.get("service_holder")
        if isinstance(service, dict) and service.get("service"):
            return EtatDuGpu(detenteur=str(service["service"]), externe=False, service=True)
        if statut.get("external_holder"):
            return EtatDuGpu(detenteur=str(statut["external_holder"]), externe=True)
        return EtatDuGpu()

    async def basculer_gpu(self, projet: str) -> None:
        # Sans préemption : on attend que le slot soit libre, on ne chasse personne.
        await self._outil("gpu_switch", {"project": projet, "preempt": False})

    async def rendre_gpu(self, projet: str, confirme: bool = False) -> None:
        # La confirmation n'est posée que pour un service que la personne a accepté de suspendre.
        arguments: dict[str, Any] = {"project": projet}
        if confirme:
            arguments["confirm"] = True
        await self._outil("gpu_release", arguments)


def _etat_du_service(structure: Any, texte: str) -> str:
    if isinstance(structure, dict):
        pret = structure.get("ready")
        replicas = structure.get("replicas")
        mots = {
            str(structure[cle]).strip().lower()
            for cle in ("state", "status", "phase", "etat")
            if isinstance(structure.get(cle), (str, int)) and not isinstance(structure.get(cle), bool)
        }
        if mots & _ABSENT:
            return "absent"
        if mots & _ARRETE or (isinstance(replicas, int) and not isinstance(replicas, bool) and replicas == 0):
            return "arrete"
        if pret is True or (mots & _PRET and pret is not False):
            return "pret"
        return "demarrage"
    bas = texte.lower()
    if any(m in bas for m in ("not deployed", "non déployé")):
        return "absent"
    return "demarrage"
