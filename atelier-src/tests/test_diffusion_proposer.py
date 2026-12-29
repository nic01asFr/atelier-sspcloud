"""Un agent tient une application partagée ; la personne accepte ce qui engage.

Un vrai dépôt git et une vraie version figée d'un côté, le vrai service de
diffusion de l'autre. Ce qui est vérifié : ce qui passe sans elle, ce qui
attend son « Oui », et qu'un agent ne peut pas le donner à sa place.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import test_diffusion_service as service_de_diffusion
import test_versions_creation as versions_figees

from mcp_gateway.atelier.commandes import profils
from mcp_gateway.atelier.commandes.catalogue import APERCU, FAIT, REFUSE, Catalogue
from mcp_gateway.atelier.commandes.diffusion import (
    COMMANDES,
    COUPER,
    ETAT,
    JOURNAL,
    MISES_A_JOUR,
    PARTAGER,
    PROPOSER,
    RETIRER,
    ROUVRIR,
    SERVIR,
    inscrire_la_diffusion,
)
from mcp_gateway.atelier.commandes.journal import Journal
from mcp_gateway.atelier.commandes.modele import (
    ORIGINE_INTERFACE,
    ORIGINE_MCP,
    Contexte,
)

pytestmark = versions_figees.pytestmark

OU = {"projet": versions_figees.SLUG, "nom": versions_figees.NOM}
AGENT = Contexte(acteur="conversation:a", origine=ORIGINE_MCP)
PERSONNE = Contexte(acteur="personne", origine=ORIGINE_INTERFACE, confirme=True)
CLIC = Contexte(acteur="personne", origine=ORIGINE_INTERFACE)


class Banc:
    def __init__(self, tmp: Path, *, url: str = "http://diffusion:8090", jeton: str = service_de_diffusion.JETON) -> None:
        self.atelier = versions_figees.Banc(tmp / "atelier")
        self.diffusion = service_de_diffusion.Banc(tmp / "service")
        self.transport: httpx.AsyncBaseTransport = httpx.ASGITransport(self.diffusion.diffusion.interne)
        reglages = self.atelier.settings
        reglages.diffusion_url, reglages.diffusion_jeton = url, jeton
        self.journal = tmp / "journal"
        self.catalogue = Catalogue(journal=Journal(self.journal))
        # La conversation « a » est ouverte dans l'Atelier : il voit ce que la personne y écrit.
        self.catalogue.outils = SimpleNamespace(store=SimpleNamespace(get=lambda c: c if c == "a" else None))
        self.catalogue.messages_humains = SimpleNamespace()  # type: ignore[attr-defined]
        app = SimpleNamespace(state=SimpleNamespace(apps=self.atelier.service, settings=reglages))
        inscrire_la_diffusion(app, self.catalogue, transport=self.transport, pas_s=0.001)

    async def appeler(self, commande: str, ctx: Contexte = AGENT, **arguments: Any) -> Any:
        return await self.catalogue.executer(commande, {**OU, **arguments}, ctx)

    async def en_service(self, **arguments: Any) -> None:
        await self.atelier.figer()
        assert (await self.appeler(PROPOSER, version=1)).statut == FAIT
        r = await self.appeler(SERVIR, PERSONNE, version=1, **arguments)
        assert r.statut == FAIT and r.charge["etat"] == "en_service", r.charge

    @property
    def partage(self) -> dict[str, Any]:
        return self.diffusion.diffusion.services[service_de_diffusion.SERVICE]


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
        assert r.charge["etat"] == "proposee" and SERVIR in r.charge["suite"]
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
        await banc.en_service(mises_a_jour="personne")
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


def test_la_premiere_mise_en_service_attend_le_oui_de_la_personne(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.atelier.figer(resume="la première")
        await banc.appeler(PROPOSER, version=1)
        r = await banc.appeler(SERVIR, version=1)
        assert r.statut == APERCU and banc.partage["en_service"] is None
        apercu = r.charge["apercu"]
        assert apercu["contenu"] == "la première" and "ni Internet" in apercu["demande"] and "sans vous redemander" in apercu["ensuite"]
        # L'agent ne se répond pas à lui-même, même en se présentant autrement.
        jeton = r.charge["confirmation"]
        assert (await banc.appeler(SERVIR, version=1, confirmation=jeton)).statut == REFUSE
        for acteur in ("cle-proprietaire", "modele", "conversation:inconnue"):
            autre = Contexte(acteur=acteur, origine=ORIGINE_MCP)
            vu = await banc.appeler(SERVIR, autre, version=1)
            essai = await banc.appeler(SERVIR, autre, version=1, confirmation=vu.charge["confirmation"])
            assert essai.statut == REFUSE and "Partage" in essai.charge["erreur"], acteur
        assert banc.partage["en_service"] is None
        # Le clic sur la carte.
        r = await banc.catalogue.confirmer(jeton, CLIC)
        assert r.statut == FAIT and r.charge["etat"] == "en_service", r.charge
        assert r.charge["carte"]["voir"]["lien"] == "https://user-essai-compteur.exemple.org/"
        assert banc.partage["mises_a_jour"] == "agents"

    versions_figees.tourner(banc.atelier, scenario)


def test_un_oui_ecrit_dans_la_conversation_suffit(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.atelier.figer()
        await banc.appeler(PROPOSER, version=1)
        r = await banc.appeler(SERVIR, version=1)
        banc.catalogue.entendre_la_personne("a", "oui")
        r = await banc.appeler(SERVIR, version=1, confirmation=r.charge["confirmation"])
        assert r.statut == FAIT and banc.partage["en_service"] == 1

    versions_figees.tourner(banc.atelier, scenario)


def test_ensuite_l_agent_met_a_jour_et_revient_seul(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.en_service()
        banc.atelier.app("deux")
        banc.atelier.commit("deux")
        await banc.atelier.figer()
        r = await banc.appeler(PROPOSER, version=2)
        assert r.statut == FAIT and (r.charge["etat"], r.charge["en_service"]) == ("en_service", 2), r.charge
        r = await banc.appeler(PROPOSER, version=1)
        assert r.statut == FAIT and r.charge["en_service"] == 1
        # Reprendre la main se fait sans attendre ; la redonner demande l'accord.
        assert (await banc.appeler(MISES_A_JOUR, par="personne")).statut == FAIT
        assert (await banc.appeler(MISES_A_JOUR, par="agents")).statut == APERCU
        assert banc.partage["mises_a_jour"] == "personne"

    versions_figees.tourner(banc.atelier, scenario)


def test_ouvrir_attend_le_oui_et_retirer_non(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.en_service()
        for args in ({"avec": "personne", "pour": "Marie"}, {"avec": "programme", "pour": "n8n"}, {"avec": "tous", "par_jour": 50}):
            r = await banc.appeler(PARTAGER, **args)
            assert r.statut == APERCU, args
        assert banc.partage["acces"] == [] and banc.partage["partage"]["public"] is False

        r = await banc.appeler(PARTAGER, PERSONNE, avec="personne", pour="Marie", jours=7)
        assert r.statut == FAIT and "#ati_" in r.charge["lien"] and r.charge["carte"]["copier"]["valeur"] == r.charge["lien"]
        r = await banc.appeler(PARTAGER, PERSONNE, avec="tous", par_jour=50)
        assert r.statut == FAIT and banc.partage["partage"] == {"ouvert": True, "public": True, "par_jour": 50}

        marie = (await banc.appeler(ETAT)).charge["acces"][0]
        assert (await banc.appeler(RETIRER, acces=marie["id"])).statut == FAIT
        assert (await banc.appeler(RETIRER, acces="tous")).statut == FAIT
        assert (await banc.appeler(RETIRER, acces="inconnu")).statut == REFUSE
        vu = (await banc.appeler(ETAT)).charge
        assert vu["acces"] == [] and vu["partage"]["public"] is False

    versions_figees.tourner(banc.atelier, scenario)


def test_la_cle_d_un_programme_n_est_montree_qu_a_la_personne(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.en_service()
        distant = Contexte(acteur="client-distant", origine=ORIGINE_MCP, confirme=True)
        r = await banc.appeler(PARTAGER, distant, avec="programme", pour="n8n")
        assert r.statut == FAIT and "atp_" not in json.dumps(r.charge) and "copier" not in r.charge["carte"]
        assert "atp_" not in json.dumps((await banc.appeler(ETAT)).charge)
        vu = (await banc.catalogue.executer(ETAT, {"projet": OU["projet"]}, CLIC)).charge["applications"]
        assert vu[0]["a_copier"][0]["valeur"].startswith("atp_")
        # Ni au journal, ni après son retrait.
        assert all("atp_" not in f.read_text(encoding="utf-8") for f in banc.journal.rglob("*") if f.is_file())
        await banc.appeler(RETIRER, acces=r.charge["acces"])
        assert (await banc.appeler(ETAT, CLIC)).charge["a_copier"] == []

    versions_figees.tourner(banc.atelier, scenario)


def test_couper_puis_rouvrir(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.en_service()
        assert (await banc.appeler(COUPER)).statut == APERCU and banc.partage["partage"]["ouvert"] is True
        assert (await banc.appeler(COUPER, PERSONNE)).statut == FAIT and banc.partage["partage"]["ouvert"] is False
        assert (await banc.appeler(ROUVRIR)).statut == APERCU and banc.partage["partage"]["ouvert"] is False
        assert (await banc.appeler(ROUVRIR, PERSONNE)).statut == FAIT and banc.partage["partage"]["ouvert"] is True
        assert (await banc.appeler(JOURNAL)).statut == FAIT

    versions_figees.tourner(banc.atelier, scenario)


def test_un_secret_vient_de_l_atelier(banc: Banc) -> None:
    async def scenario() -> None:
        banc.atelier.manifeste(secrets={"CLE_API": "cle-api"})
        banc.atelier.commit("un secret")
        await banc.atelier.figer()
        await banc.appeler(PROPOSER, version=1)
        r = await banc.appeler(SERVIR, version=1)
        assert r.statut == REFUSE and "Réglages" in r.charge["erreur"]
        dossier = Path(banc.atelier.settings.secrets_dir) / "apps"
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / "cle-api").write_text("valeur-secrete", encoding="utf-8")
        (dossier / "cle-api").chmod(0o600)
        r = await banc.appeler(SERVIR, version=1)
        assert r.statut == APERCU and "CLE_API" in r.charge["apercu"]["demande"] and "valeur-secrete" not in json.dumps(r.charge)
        r = await banc.catalogue.confirmer(r.charge["confirmation"], CLIC)
        assert r.statut == FAIT and "valeur-secrete" not in json.dumps(r.charge)
        assert base64.b64encode(b"valeur-secrete").decode() in repr(banc.diffusion.cluster.poses)

    versions_figees.tourner(banc.atelier, scenario)


def test_l_agent_du_projet_a_ces_outils() -> None:
    for profil in (profils.PROFIL_CODE, profils.PROFIL_ASSISTANT_PROJET):
        assert all(profils.outil_permis(c, profil) for c in COMMANDES)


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
        assert all(banc.catalogue.commande(c) is None for c in COMMANDES)
