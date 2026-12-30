"""L'accès à la conversation : envoyer, interrompre, suivre sans trou ni doublon."""

from __future__ import annotations

import asyncio
import logging
from contextlib import aclosing

import httpx
import pytest
from faux_atelier import ACCES, FauxAtelier

from atelier_voix.agent import LIGNE_S, AccesRetire, Agent, EnvoiRate, Evenement, LigneCoupee


class Suivi:
    """Un agent qu'on suit. Les attentes entre deux essais sont notées, et ne durent pas ; celle de la ligne, si."""

    def __init__(self, atelier: FauxAtelier) -> None:
        self.attentes: list[float] = []
        self.trop_long = asyncio.Event()  # la ligne s'est assez fait attendre
        self.agent = Agent("http://atelier.essai", ACCES, transport=atelier, dormir=self.dormir)
        self.recus: list[Evenement] = []
        self.tache = asyncio.create_task(self.suivre())

    async def dormir(self, duree: float) -> None:
        if duree == LIGNE_S:
            await self.trop_long.wait()
            return
        self.attentes.append(duree)
        await asyncio.sleep(0)

    async def suivre(self) -> None:
        async with aclosing(self.agent.suivre()) as flux:
            async for evenement in flux:
                self.recus.append(evenement)

    @property
    def causes(self) -> list[str]:
        return [ev.cause for ev in self.recus if ev.kind == "systeme"]

    @property
    def textes(self) -> list[str]:
        return [ev.text for ev in self.recus if ev.kind == "texte"]

    async def fermer(self) -> None:
        self.tache.cancel()
        await asyncio.wait([self.tache])
        await self.agent.fermer()


async def laisser_faire() -> None:
    for _ in range(100):
        await asyncio.sleep(0)


def essai(scenario, statuts: dict[str, int] | None = None) -> None:
    async def jouer() -> None:
        atelier = FauxAtelier()
        atelier.statuts.update(statuts or {})
        suivi = Suivi(atelier)
        try:
            await asyncio.wait_for(scenario(atelier, suivi), 5)
        finally:
            await suivi.fermer()
        assert asyncio.all_tasks() == {asyncio.current_task()}
        assert all(ligne.fermee for ligne in atelier.lignes)

    asyncio.run(jouer())


# --- Envoyer ---------------------------------------------------------------------------------------------------------


def test_envoyer_dit_si_le_message_est_parti_ou_en_file() -> None:
    async def scenario(atelier, suivi) -> None:
        assert await suivi.agent.envoyer("Bonjour", "note 1") == "parti"
        assert await suivi.agent.envoyer("Et le toit ?", "note 2") == "en_file"
        assert atelier.requetes[1:] == [
            ("message", {"texte": "Bonjour", "note": "note 1"}),
            ("message", {"texte": "Et le toit ?", "note": "note 2"}),
        ]
        await suivi.agent.interrompre()
        assert atelier.actions[-1] == "(interrompre)"

    essai(scenario)


def test_on_suit_avant_d_envoyer() -> None:
    async def scenario(atelier, suivi) -> None:
        envoi = asyncio.create_task(suivi.agent.envoyer("Bonjour", ""))
        await laisser_faire()
        assert atelier.messages == [], "rien ne part tant que l'abonnement n'est pas ouvert"
        del atelier.statuts["live"]
        assert await envoi == "parti"
        await laisser_faire()
        assert suivi.causes == ["abonne", "message_parti"], "le début du tour est reçu"

    essai(scenario, statuts={"live": 503})


@pytest.mark.parametrize("action", ["envoyer", "interrompre"])
def test_rien_ne_part_pendant_une_coupure(action: str) -> None:
    async def scenario(atelier, suivi) -> None:
        def agir():
            return suivi.agent.envoyer("Bonjour", "") if action == "envoyer" else suivi.agent.interrompre()

        await laisser_faire()
        atelier.statuts["live"] = 503
        atelier.couper_la_ligne()
        await laisser_faire()
        demande = asyncio.create_task(agir())
        await laisser_faire()
        assert atelier.actions == [] and not demande.done()
        del atelier.statuts["live"]
        await demande
        assert len(atelier.actions) == 1

        atelier.statuts["live"] = 503
        atelier.couper_la_ligne()
        await laisser_faire()
        demande = asyncio.create_task(agir())
        await laisser_faire()
        suivi.trop_long.set()
        with pytest.raises(LigneCoupee):
            await demande
        assert len(atelier.actions) == 1, "on sait que rien n'est parti"

    essai(scenario)


def test_une_ligne_revenue_puis_aussitot_retombee_suffit_a_envoyer() -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.statuts["live"] = 503
        atelier.couper_la_ligne()
        await laisser_faire()
        demande = asyncio.create_task(suivi.agent.envoyer("Bonjour", ""))
        await laisser_faire()
        ouvrir = suivi.agent._abonne.set
        suivi.agent._abonne.set = lambda: (ouvrir(), suivi.agent._abonne.clear())
        del atelier.statuts["live"]
        assert await demande == "parti"

    essai(scenario)


@pytest.mark.parametrize("statut", [401, 403, 404, 410])
def test_l_acces_retire_se_dit_et_ne_se_retente_pas(statut: int) -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.statuts = dict.fromkeys(("message", "interrompre", "live"), statut)
        with pytest.raises(AccesRetire):
            await suivi.agent.envoyer("Bonjour", "")
        with pytest.raises(AccesRetire):
            await suivi.agent.interrompre()
        atelier.couper_la_ligne()
        await laisser_faire()
        assert isinstance(suivi.tache.exception(), AccesRetire)
        assert [route for route, _ in atelier.requetes].count("live") == 2, "aucun nouvel essai"

    essai(scenario)


@pytest.mark.parametrize("statut", [302, 429, 500])
def test_un_envoi_refuse_n_est_pas_retente(statut: int) -> None:
    async def scenario(atelier, suivi) -> None:
        atelier.statuts["message"] = statut
        with pytest.raises(EnvoiRate):
            await suivi.agent.envoyer("Bonjour", "")
        assert atelier.messages == ["Bonjour"]

    essai(scenario)


def test_une_panne_du_reseau_est_un_envoi_rate() -> None:
    async def scenario(atelier, suivi) -> None:
        atelier.panne["message"] = httpx.ConnectError("injoignable")
        with pytest.raises(EnvoiRate):
            await suivi.agent.envoyer("Bonjour", "")

    essai(scenario)


# --- Suivre ----------------------------------------------------------------------------------------------------------


def test_les_evenements_arrivent_tels_que_l_atelier_les_rend() -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.battement()
        atelier.publier("heartbeat")
        atelier.outil("Read", "outil-7")
        atelier.finir()
        await laisser_faire()
        assert suivi.recus[0] == Evenement("systeme", cause="abonne")
        assert suivi.recus[2] == Evenement(
            "outil_debut", text="{}", tool="Read", tool_id="outil-7", raw_type="content_block_start"
        )
        assert suivi.recus[-1] == Evenement("fin", cause="success", raw_type="result")
        assert suivi.attentes == []

    essai(scenario)


def test_un_separateur_de_ligne_rare_ne_coupe_pas_un_evenement() -> None:
    """L'Atelier écrit son JSON sans échapper U+2028 ni U+0085, que certains lecteurs prennent pour des fins de ligne."""

    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.ecrire("un\u2028deux\u0085trois\nquatre é")
        await laisser_faire()
        assert suivi.textes == ["un\u2028deux\u0085trois\nquatre é"]

    essai(scenario)


@pytest.mark.parametrize("fin", ["couper_la_ligne", "clore_la_ligne"])
def test_apres_une_coupure_on_reprend_sans_trou_ni_doublon(fin: str) -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.ecrire("un ", "deux ")
        await laisser_faire()
        rang = atelier.rang
        getattr(atelier, fin)()
        atelier.lignes[0].fermee = True  # ce qui suit n'est plus reçu
        atelier.ecrire("trois ")
        await laisser_faire()
        assert atelier.requetes == [("live", None), ("live", str(rang))]
        assert suivi.textes == ["un ", "deux ", "trois "]
        assert suivi.causes == ["abonne", "reprise"]

    essai(scenario)


def test_un_evenement_deja_recu_est_ignore() -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.ecrire("un ")
        atelier.lignes[0].file.put_nowait(atelier._trame(atelier.journal[-1]))
        atelier.ecrire("deux ")
        await laisser_faire()
        assert suivi.textes == ["un ", "deux "]

    essai(scenario)


def test_apres_une_coupure_sans_numero_connu_il_faut_relire() -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.couper_la_ligne()
        await laisser_faire()
        assert suivi.causes == ["abonne", "relire"]

    essai(scenario)


def test_les_nouveaux_essais_s_espacent_puis_repartent_du_plus_court() -> None:
    async def scenario(atelier, suivi) -> None:
        await laisser_faire()
        atelier.ecrire("un ")
        await laisser_faire()
        atelier.statuts["live"] = 502
        atelier.couper_la_ligne()
        while len(suivi.attentes) < 6:
            await asyncio.sleep(0)
        del atelier.statuts["live"]
        assert suivi.attentes[:6] == [0.25, 1.0, 2.0, 5.0, 5.0, 5.0]
        await laisser_faire()
        atelier.battement()
        await laisser_faire()
        suivi.attentes.clear()
        atelier.couper_la_ligne()
        await laisser_faire()
        assert suivi.attentes == [0.25]

    essai(scenario)


def test_ni_l_acces_ni_le_texte_dans_les_journaux(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(atelier, suivi) -> None:
        await suivi.agent.envoyer("phrase secrète", "note secrète")
        atelier.repondre("réponse secrète")
        atelier.statuts["message"] = 401
        with pytest.raises(AccesRetire) as refus:
            await suivi.agent.envoyer("phrase secrète", "note secrète")
        assert ACCES not in str(refus.value) and ACCES not in repr(suivi.agent)
        atelier.couper_la_ligne()
        await laisser_faire()

    with caplog.at_level(logging.DEBUG):
        essai(scenario)
    assert caplog.text, "httpx écrit ses requêtes"
    assert ACCES not in caplog.text and "secrète" not in caplog.text
