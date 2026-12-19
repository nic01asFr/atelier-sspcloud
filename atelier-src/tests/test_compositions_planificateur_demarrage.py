"""L'Atelier branche le planificateur des compositions au démarrage et l'arrête à l'extinction."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from mcp_gateway.atelier.gateway_runtime import brancher_le_planificateur, gateway_shutdown


class ServiceBidon:
    """Assez de service pour qu'un passage du planificateur ne trouve rien à faire."""

    def __init__(self) -> None:
        self.passages = 0

    def _horloge(self):
        from datetime import datetime, timezone

        return datetime.now(timezone.utc)

    async def reprendre_les_echeances(self, maintenant):
        self.passages += 1
        return []

    async def sonder_les_jobs_dus(self, maintenant):
        return []

    def faire_expirer(self, maintenant):
        return []

    async def balayer_les_ressources(self, maintenant):
        return []

    async def avancer_les_ressources(self, maintenant):
        return []

    async def reprendre_les_sous_compositions_finies(self, maintenant):
        return []


def test_le_planificateur_est_branche_sur_le_service_des_compositions() -> None:
    app = SimpleNamespace(state=SimpleNamespace(compositions=ServiceBidon()))
    brancher_le_planificateur(app)
    assert app.state.planificateur._service is app.state.compositions


def test_l_extinction_arrete_la_tache() -> None:
    async def scenario() -> None:
        app = SimpleNamespace(state=SimpleNamespace(compositions=ServiceBidon()))
        brancher_le_planificateur(app)
        app.state.planificateur._intervalle_s = 0.01
        tache = app.state.planificateur.demarrer()
        await asyncio.sleep(0.05)
        assert not tache.done() and app.state.compositions.passages >= 1
        await gateway_shutdown(app)
        assert tache.done()

    asyncio.run(scenario())


def test_les_pods_sont_branches_sur_les_outils_onyxia_de_la_passerelle() -> None:
    from mcp_gateway.atelier.gateway_runtime import brancher_les_pods
    from mcp_gateway.atelier.pods_onyxia import PodsOnyxia

    appels: list[str] = []

    class Pool:
        async def call(self, nom, arguments):
            appels.append(nom)
            return {"content": [{"type": "text", "text": '{"managed_holder": null, "external_holder": null}'}]}

    branche: dict = {}

    class Service:
        def brancher_les_pods(self, fournisseur, **reglages):
            branche["fournisseur"] = fournisseur

    app = SimpleNamespace(state=SimpleNamespace(compositions=Service(), pool=Pool()))
    brancher_les_pods(app)
    assert isinstance(branche["fournisseur"], PodsOnyxia)
    etat = asyncio.run(branche["fournisseur"].etat_gpu())
    assert etat.libre and appels == ["onyxia__gpu_status"]


def test_l_activation_d_une_composition_fait_monter_la_revision_des_outils() -> None:
    from mcp_gateway.atelier.gateway_runtime import brancher_l_annonce_des_outils
    from mcp_gateway.mcp.tools_registry import ToolsChangeTracker

    app = SimpleNamespace(state=SimpleNamespace(compositions=SimpleNamespace(), tools_change_tracker=ToolsChangeTracker()))
    brancher_l_annonce_des_outils(app)
    avant = app.state.tools_change_tracker.revision
    app.state.compositions.a_la_liste_des_outils_changee()
    assert app.state.tools_change_tracker.revision == avant + 1
