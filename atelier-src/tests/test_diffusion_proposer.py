"""L'Atelier propose une version à diffuser, lit où elle en est, et coupe.

Un vrai dépôt git et une vraie version figée d'un côté, le vrai service de
diffusion de l'autre : ce que la personne confirmera est l'archive du commit,
et rien de ce que l'Atelier peut appeler ne met en service ni n'ouvre.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

import test_diffusion_service as service_de_diffusion
import test_versions_creation as versions_figees
from mcp_gateway.atelier.commandes.catalogue import APERCU, FAIT, REFUSE, Catalogue
from mcp_gateway.atelier.commandes.diffusion import COUPER, ETAT, PROPOSER, inscrire_la_diffusion
from mcp_gateway.atelier.commandes.journal import Journal
from mcp_gateway.atelier.commandes.modele import ORIGINE_INTERFACE, ORIGINE_MCP, Contexte

pytestmark = versions_figees.pytestmark

OU = {"projet": versions_figees.SLUG, "nom": versions_figees.NOM}
AGENT = Contexte(acteur="conversation:a", origine=ORIGINE_MCP)
PERSONNE = Contexte(acteur="personne", origine=ORIGINE_INTERFACE, confirme=True)


class Banc:
    def __init__(self, tmp: Path, *, url: str = "http://diffusion:8090", jeton: str = service_de_diffusion.JETON) -> None:
        self.atelier = versions_figees.Banc(tmp / "atelier")
        self.diffusion = service_de_diffusion.Banc(tmp / "service")
        self.transport: httpx.AsyncBaseTransport = httpx.ASGITransport(self.diffusion.diffusion.interne)
        reglages = self.atelier.settings
        reglages.diffusion_url, reglages.diffusion_jeton = url, jeton
        self.journal = tmp / "journal"
        self.catalogue = Catalogue(journal=Journal(self.journal))
        app = SimpleNamespace(state=SimpleNamespace(apps=self.atelier.service, settings=reglages))
        inscrire_la_diffusion(app, self.catalogue, transport=self.transport)

    async def appeler(self, commande: str, ctx: Contexte = AGENT, **arguments: Any) -> Any:
        return await self.catalogue.executer(commande, {**OU, **arguments}, ctx)


@pytest.fixture()
def banc(tmp_path: Path) -> Banc:
    return Banc(tmp_path)


def test_proposer_envoie_le_commit_fige_et_rien_d_autre(banc: Banc) -> None:
    async def scenario() -> None:
        commit = banc.atelier.commit("prête")
        await banc.atelier.figer(resume="la première", par="conversation:a")
        banc.atelier.app("pas encore commité")
        r = await banc.appeler(PROPOSER, version=1)
        assert r.statut == FAIT, r.charge
        page = f"https://diffusion.exemple.org/s/{service_de_diffusion.SERVICE}"
        assert r.charge["page"] == page and "la personne" in r.charge["suite"]
        s = banc.diffusion.diffusion.services[service_de_diffusion.SERVICE]
        v = s["versions"]["1"]
        assert (v["etat"], v["commit"], v["resume"]) == ("proposee", commit, "la première")
        assert "aucun test" in v["tests"] and v["par"] == "conversation:a"
        archive = banc.diffusion.dossier / "diffusion" / "archives" / f"{v['empreinte']}.tar"
        contenu = archive.read_bytes()
        assert b"encore commit" not in contenu and b'TEXTE = "un"' in contenu
        assert banc.diffusion.cluster.objets == {} and s["en_service"] is None
        # L'archive envoyée ne traîne pas dans l'Atelier, et le jeton n'est écrit nulle part.
        assert not list(banc.atelier.settings.work_dir.rglob("*.tar"))
        assert service_de_diffusion.JETON not in json.dumps(r.charge)
        assert all(service_de_diffusion.JETON not in f.read_text(encoding="utf-8") for f in banc.journal.rglob("*") if f.is_file())
        # Reproposer la même ne crée pas de doublon.
        assert (await banc.appeler(PROPOSER, version=1)).statut == FAIT
        assert list(s["versions"]) == ["1"]

    versions_figees.tourner(banc.atelier, scenario)


def test_les_changements_partent_de_ce_qui_est_diffuse(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.atelier.figer()
        assert (await banc.appeler(PROPOSER, version=1)).statut == FAIT
        await banc.diffusion.entrer()
        await banc.diffusion.servir()
        assert banc.diffusion.etat(1) == "en_service"
        banc.atelier.app("deux")
        banc.atelier.commit("Recevoir des photos")
        await banc.atelier.figer()
        assert (await banc.appeler(PROPOSER, version=2)).statut == FAIT
        v = banc.diffusion.diffusion.services[service_de_diffusion.SERVICE]["versions"]["2"]
        assert len(v["changements"]) == 1 and v["changements"][0].endswith("Recevoir des photos")

        vu = (await banc.appeler(ETAT)).charge
        assert (vu["en_service"], vu["versions"]["2"]["etat"]) == (1, "proposee")
        assert vu["adresse"] == "https://user-essai-compteur.exemple.org/"

    versions_figees.tourner(banc.atelier, scenario)


def test_couper_demande_l_accord_et_l_atelier_ne_rouvre_pas(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.atelier.figer()
        await banc.appeler(PROPOSER, version=1)
        await banc.diffusion.entrer()
        await banc.diffusion.servir()
        partage = banc.diffusion.diffusion.services[service_de_diffusion.SERVICE]["partage"]
        r = await banc.appeler(COUPER)
        assert r.statut == APERCU and partage["ouvert"] is True
        r = await banc.appeler(COUPER, PERSONNE)
        assert r.statut == FAIT and partage["ouvert"] is False
        assert "page" in r.charge and r.charge["carte"].get("annuler") in (None, False, {})

    versions_figees.tourner(banc.atelier, scenario)


def test_ce_qui_ne_se_propose_pas(banc: Banc) -> None:
    async def scenario() -> None:
        for version in (7, "zero", True, None, "brouillon"):
            r = await banc.appeler(PROPOSER, version=version)
            assert r.statut == REFUSE, version
        banc.atelier.commandes(tests="false")
        banc.atelier.commit("tests rouges")
        await banc.atelier.figer()
        r = await banc.appeler(PROPOSER, version=1)
        assert r.statut == REFUSE and "pas prête" in r.charge["erreur"]
        r = await banc.appeler(ETAT)
        assert r.statut == REFUSE and "rien de proposé" in r.charge["erreur"]
        assert banc.diffusion.diffusion.services == {}

    versions_figees.tourner(banc.atelier, scenario)


@pytest.mark.parametrize("panne", ["jeton", "coupe", "illisible"])
def test_une_panne_se_dit_sans_montrer_le_jeton(tmp_path: Path, panne: str) -> None:
    faux = "x" * 40
    banc = Banc(tmp_path, jeton=faux)
    if panne != "jeton":
        def repondre(requete: httpx.Request) -> httpx.Response:
            if panne == "coupe":
                raise httpx.ConnectError("refusé", request=requete)
            return httpx.Response(502, text="<html>")

        banc.catalogue = Catalogue(journal=Journal(tmp_path / "autre"))
        app = SimpleNamespace(state=SimpleNamespace(apps=banc.atelier.service, settings=banc.atelier.settings))
        inscrire_la_diffusion(app, banc.catalogue, transport=httpx.MockTransport(repondre))

    async def scenario() -> None:
        r = await banc.appeler(ETAT)
        assert r.statut == REFUSE and "diffusion" in r.charge["erreur"] and faux not in json.dumps(r.charge)

    asyncio.run(scenario())


def test_sans_service_de_diffusion_les_commandes_n_existent_pas(tmp_path: Path) -> None:
    for url, jeton in (("", ""), ("http://diffusion:8090", ""), ("", "j" * 40)):
        banc = Banc(tmp_path / (url[:4] + jeton[:1] or "rien"), url=url, jeton=jeton)
        assert all(banc.catalogue.commande(c) is None for c in (PROPOSER, ETAT, COUPER))
