"""L'échange entier : de vrais `Oreille`, `Bouche` et `Phrases`, de faux moteurs, un faux Atelier.

La personne parle par blocs de 32 ms, et c'est ce qui fait avancer le temps : rien n'attend pour de vrai.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from faux_atelier import ACCES, FauxAtelier

from atelier_voix import contrat, serveur
from atelier_voix.echange import Echange, Reglages
from atelier_voix.ecoute import DUREE_BLOC_S
from atelier_voix.moteurs.base import CADENCE_VOIX, OCTETS_BLOC, Moteurs
from atelier_voix.moteurs.faux import FauxDetecteur, FauxFinDeTour, FauxRelecteur, FauxTranscripteur, FauxVoix

ADRESSE = "http://atelier.essai"
SUITE = "La suite est à l'écran. Je continue ?"
NOTE_COUPEE = "Ton travail est fait"
NOTE_EN_COURS = "Ton travail n'a pas été arrêté"


async def laisser_faire() -> None:
    for _ in range(100):
        await asyncio.sleep(0)


class Temps:
    """Une horloge qui n'avance que sur demande, et réveille ceux qui dorment au bon instant."""

    def __init__(self) -> None:
        self.instant = 100.0
        self.dormeurs: list[tuple[float, asyncio.Future]] = []

    def __call__(self) -> float:
        return self.instant

    async def dormir(self, duree: float) -> None:
        reveil = asyncio.get_running_loop().create_future()
        self.dormeurs.append((self.instant + max(0.0, duree), reveil))
        await reveil

    async def avancer(self, duree: float) -> None:
        await laisser_faire()  # que chacun ait posé son réveil
        fin = self.instant + duree
        while True:
            self.dormeurs = [d for d in self.dormeurs if not d[1].done()]
            prochain = min(self.dormeurs, key=lambda d: d[0], default=None)
            if prochain is None or prochain[0] > fin + 1e-9:
                break
            self.instant = max(self.instant, prochain[0])
            prochain[1].set_result(None)
            await laisser_faire()
        self.instant = fin


class VoixDUneSeconde(FauxVoix):
    """Chaque phrase dure une seconde, et son son porte son texte."""

    async def dire(self, texte: str):
        async for _ in super().dire(texte):
            yield texte.encode().ljust(2 * CADENCE_VOIX, b"\0")


class FausseSortie:
    def __init__(self) -> None:
        self.envois: list[tuple[str, dict]] = []
        self.fin = False
        self.empeche: Callable[[], Awaitable[None]] | None = None  # ce qui arrive à qui envoie un message

    async def message(self, type: str, **champs) -> None:
        contrat.ecrire(type, **champs)  # rien hors du contrat
        if self.empeche is not None:
            await self.empeche()
        self.envois.append((type, champs))

    async def son(self, generation: int, pcm: bytes) -> None:
        self.envois.append(("son", {"generation": generation, "texte": pcm.decode().rstrip("\0")}))

    async def terminer(self) -> None:
        self.fin = True


class Banc:
    def __init__(
        self,
        *,
        mode: str = "conversation",
        canal: str = "page",
        flux=(),
        voix: FauxVoix | None = None,
        tour: float = 1.0,
    ) -> None:
        self.temps = Temps()
        self.atelier = FauxAtelier()
        self.sortie = FausseSortie()
        self.detecteur = FauxDetecteur()
        self.relecteur = FauxRelecteur()
        moteurs = Moteurs(
            FauxTranscripteur(*flux),
            self.relecteur,
            self.detecteur,
            FauxFinDeTour(defaut=tour),
            voix or VoixDUneSeconde(),
        )
        self.echange = Echange(
            contrat.Ouvrir(mode, canal, 24000),
            ACCES if mode == "conversation" else "",
            self.sortie,
            moteurs,
            Reglages(ADRESSE),
            transport=self.atelier,
            horloge=self.temps,
            dormir=self.temps.dormir,
        )

    # -- la personne --------------------------------------------------------------------------------------------------

    async def _donner(self, probabilite: float, blocs: int) -> None:
        for _ in range(blocs):
            await self.temps.avancer(DUREE_BLOC_S)
            self.detecteur.probabilites.append(probabilite)
            await self.echange.recevoir_son(bytes(OCTETS_BLOC))
            await self.echange._oreille.attendre()
        await laisser_faire()

    async def parler(self, blocs: int = 20) -> None:
        await self._donner(0.9, blocs)

    async def se_taire(self, blocs: int = 10) -> None:
        await self._donner(0.0, blocs)

    async def dire(self, texte: str, blocs: int = 20) -> None:
        """Une phrase entière, conclue 0,32 s après le dernier mot."""
        self.relecteur.textes.append(texte)
        await self.parler(blocs)
        await self.se_taire()

    async def bruit(self) -> None:
        """0,32 s de son net, sans aucun mot."""
        await self.parler(10)
        await self.se_taire()

    async def jouer(self, actif: bool) -> None:
        generation = max((c["generation"] for t, c in self.sortie.envois if t == "vider"), default=0)
        await self.echange.recevoir(contrat.Joue(actif, generation))
        await laisser_faire()

    # -- ce qu'elle entend et voit ------------------------------------------------------------------------------------

    @property
    def dites(self) -> list[str]:
        return [champs["texte"] for type, champs in self.sortie.envois if type == "son"]

    @property
    def etats(self) -> list[str]:
        return [champs["etat"] for type, champs in self.sortie.envois if type == "etat"]

    def recus(self, type: str) -> list[dict]:
        return [champs for t, champs in self.sortie.envois if t == type]

    def oublier(self) -> None:
        self.sortie.envois.clear()
        self.atelier.requetes.clear()


def essai(scenario, **options) -> None:
    async def jouer() -> None:
        banc = Banc(**options)
        try:
            await laisser_faire()
            await asyncio.wait_for(scenario(banc), 20)
        finally:
            await banc.echange.fermer()
        assert asyncio.all_tasks() == {asyncio.current_task()}, "aucune tâche ne reste"
        assert all(ligne.fermee for ligne in banc.atelier.lignes), "l'abonnement est fermé"

    asyncio.run(jouer())


# --- Un tour ordinaire -----------------------------------------------------------------------------------------------


def test_on_suit_avant_d_envoyer() -> None:
    async def scenario(banc) -> None:
        assert banc.etats == ["prepare", "ecoute"]
        await banc.dire("Où en est le toit ?")
        assert [route for route, _ in banc.atelier.requetes] == ["live", "message"]

    essai(scenario)


def test_de_la_phrase_dite_a_la_reponse_entendue() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        assert banc.atelier.messages == ["Où en est le toit ?"]
        assert "Nous sommes le" in banc.atelier.notes[0] and NOTE_COUPEE not in banc.atelier.notes[0]
        assert banc.recus("texte") == [{"qui": "vous", "texte": "Où en est le toit ?", "definitif": True}]
        assert banc.etats[-1] == "reflechit"

        banc.atelier.ecrire("Il est ", "posé. ", "Reste")
        await laisser_faire()
        assert banc.dites == ["Il est posé."], "la première phrase n'attend pas la suite"
        assert banc.recus("texte")[-1] == {"qui": "assistant", "texte": "Il est posé.", "definitif": True}
        assert banc.etats[-1] == "parle"

        banc.atelier.ecrire(" la cour.")
        banc.atelier.finir_le_bloc("Il est posé. Reste la cour.")
        banc.atelier.finir("Il est posé. Reste la cour.")
        await laisser_faire()
        assert banc.dites == ["Il est posé.", "Reste la cour."]
        await banc.jouer(True)
        await banc.temps.avancer(2.0)
        await banc.jouer(False)
        assert banc.etats == ["prepare", "ecoute", "reflechit", "parle", "ecoute"]

    essai(scenario)


def test_seul_ce_qui_s_ecrit_est_dit() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.penser("Je réfléchis au toit. Oui.")
        banc.atelier.finir_le_bloc("Un bloc jamais écrit sous nos yeux.")
        banc.atelier.repondre("Il est posé.")
        banc.atelier.finir("Il est posé.")
        await laisser_faire()
        assert banc.dites == ["Il est posé."]

    essai(scenario)


def test_trois_phrases_par_reponse_et_ce_qui_suit_un_outil_en_est_une_autre() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.repondre("Un. Deux. Trois. Quatre.")
        banc.atelier.outil("Read")
        banc.atelier.resultat()
        banc.atelier.repondre("Le toit est posé.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == ["Un.", "Deux.", "Trois.", SUITE, "Le toit est posé."]

    essai(scenario)


def test_le_message_d_un_autre(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        await laisser_faire()
        assert banc.etats[-1] == "reflechit"
        banc.atelier.repondre("Bien reçu.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == ["Bien reçu."]

    with caplog.at_level(logging.INFO, "atelier_voix"):
        essai(scenario)
    assert "prises de parole : 0" in caplog.text and "aucun délai" in caplog.text


def test_la_reponse_a_un_autre_ne_compte_pas_dans_les_delais(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        banc.atelier.porte.clear()
        await banc.dire("Où en est le toit ?")
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.repondre("Bien reçu.")
        banc.atelier.finir()
        await laisser_faire()
        banc.atelier.porte.set()
        await laisser_faire()
        await banc.temps.avancer(3.68)
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites == ["Bien reçu.", "Il est posé."]

    with caplog.at_level(logging.INFO, "atelier_voix"):
        essai(scenario)
    assert "délai médian 4.0 s, le plus long 4.0 s" in caplog.text


def test_un_message_mis_en_file_ne_compte_pas_dans_les_delais(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)  # sa réponse commence 0,32 s après la fin de la phrase
        banc.atelier.porte.clear()
        await banc.dire("Et le mur ?")
        await banc.temps.avancer(3.0)
        banc.atelier.repondre("Le toit est posé.")  # avant que l'envoi ait abouti
        await laisser_faire()
        banc.atelier.porte.set()
        await laisser_faire()
        await banc.temps.avancer(10.0)
        banc.atelier.finir()
        banc.atelier.repondre("Le mur est droit.")
        await laisser_faire()
        assert banc.dites[-1] == "Le mur est droit."

    with caplog.at_level(logging.INFO, "atelier_voix"):
        essai(scenario)
    assert "délai médian 0.3 s, le plus long 0.3 s" in caplog.text


def test_une_phrase_prise_au_milieu_a_l_ouverture_ne_se_dit_pas() -> None:
    async def scenario(banc) -> None:
        banc.atelier.tour = True
        banc.atelier.ecrire("sé depuis hier. Reste ", "la cour. ")
        await laisser_faire()
        assert banc.dites == [] and banc.etats[-1] == "reflechit"
        banc.atelier.outil("Read")
        banc.atelier.repondre("Et le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["Je lis un fichier.", "Et le mur est droit."]

    essai(scenario)


# --- La ligne coupée -------------------------------------------------------------------------------------------------


def test_coupure_du_flux_les_fragments_reprennent() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est posé. Reste ")
        await laisser_faire()
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        banc.atelier.ecrire("la cour. ")
        await banc.temps.avancer(0.3)
        await laisser_faire()
        banc.atelier.ecrire("Et le mur.")
        banc.atelier.finir_le_bloc("Il est posé. Reste la cour. Et le mur.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == ["Il est posé.", "Reste la cour.", "Et le mur."]

    essai(scenario)


def test_coupure_du_flux_le_tour_suivant_ne_rattrape_plus_rien() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.couper_la_ligne()
        await banc.temps.avancer(0.3)
        banc.atelier.repondre("Il est posé.")
        banc.atelier.finir()
        await laisser_faire()
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.finir_le_bloc("Un bloc jamais écrit sous nos yeux.")
        await laisser_faire()
        assert banc.dites == ["Il est posé."]

    essai(scenario)


@pytest.mark.parametrize("deja", ["", "Il est posé. Res", "Il est posé. Reste la cour. Et le mur."])
def test_coupure_du_flux_le_bloc_entier_rattrape_les_fragments_perdus(deja: str) -> None:
    async def scenario(banc) -> None:
        entier = "Il est posé. Reste la cour. Et le mur."
        await banc.dire("Où en est le toit ?")
        if deja:
            banc.atelier.ecrire(deja)
        await laisser_faire()
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        banc.atelier.ecrire(entier[len(deja) :])
        banc.atelier.finir_le_bloc(entier)
        banc.atelier.outil("Read")
        banc.atelier.resultat()
        banc.atelier.ecrire("Voilà.")
        banc.atelier.finir_le_bloc("Voilà.")
        banc.atelier.finir(entier)
        await banc.temps.avancer(0.3)
        await laisser_faire()
        assert banc.dites == ["Il est posé.", "Reste la cour.", "Et le mur.", "Voilà."]

    essai(scenario)


def test_coupure_du_flux_trop_longue_silence_jusqu_au_tour_suivant() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est posé. Res")
        await laisser_faire()
        banc.atelier.redemarrer()
        await banc.temps.avancer(0.3)
        await laisser_faire()
        assert banc.etats[-1] == "parle"
        await banc.temps.avancer(20.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute", "ni « je réfléchis » sans fin"
        banc.atelier.ecrire("te la cour. ")
        banc.atelier.finir_le_bloc("Il est posé. Reste la cour. ")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == ["Il est posé."]
        await banc.dire("Et le mur ?")
        banc.atelier.repondre("Il est droit.")
        await laisser_faire()
        assert banc.dites[-1] == "Il est droit."

    essai(scenario)


@pytest.mark.parametrize("deja", [True, False])
def test_un_message_dit_pendant_une_coupure_attend_que_la_ligne_revienne(deja: bool) -> None:
    async def scenario(banc) -> None:
        if deja:  # une réponse en cours, qui se finit pendant la coupure
            await banc.dire("Où en est le toit ?")
            banc.atelier.ecrire("Il est posé. Reste ")
            await laisser_faire()
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        if deja:
            banc.atelier.ecrire("la cour.")
            banc.atelier.finir_le_bloc("Il est posé. Reste la cour.")
            banc.atelier.finir()
        banc.oublier()
        await banc.dire("Et le mur ?")
        assert banc.atelier.actions == []
        assert banc.etats[-1] == "reflechit"
        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        assert banc.atelier.messages == ["Et le mur ?"]
        banc.atelier.repondre("Le mur est droit.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites[-1] == "Le mur est droit."
        assert "Reste la cour." not in banc.dites

    essai(scenario)


@pytest.mark.parametrize("deja", [True, False])
def test_une_ligne_qui_ne_revient_pas_se_dit(deja: bool) -> None:
    async def scenario(banc) -> None:
        if deja:
            await banc.dire("Où en est le toit ?")
            banc.atelier.ecrire("Il est posé. Reste ")
            await laisser_faire()
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        banc.oublier()
        await banc.dire("Et le mur ?")
        coupee = "La ligne est coupée, votre message n'est pas parti. Redites-le dans un instant."
        await banc.temps.avancer(9.9)
        assert coupee not in banc.dites
        await banc.temps.avancer(0.2)
        await laisser_faire()
        assert banc.dites[-1] == coupee
        assert banc.atelier.actions == [], "ni l'arrêt, ni le message"
        await banc.temps.avancer(20.0)
        await banc.se_taire(1)
        assert banc.dites.count(coupee) == 1 and banc.dites[-1] == coupee
        assert banc.etats[-1] == "ecoute"

        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        await banc.dire("Et le mur ?")
        assert banc.atelier.messages == ["Et le mur ?"], "redit, il part"

    essai(scenario)


@pytest.mark.parametrize("morceaux", [2, 3])
def test_un_morceau_perdu_ligne_coupee_part_avec_sa_suite(morceaux: int) -> None:
    async def scenario(banc) -> None:
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        await banc.dire("Je voudrais savoir")
        await banc.dire("où en est")
        if morceaux == 3:
            await banc.dire("le toit.")
        await banc.temps.avancer(10.0 * (morceaux - 1))
        assert banc.atelier.actions == []
        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        entier = "Je voudrais savoir où en est" + (" le toit." if morceaux == 3 else "")
        assert banc.atelier.actions == [entier]
        assert [t["texte"] for t in banc.recus("texte") if t["qui"] == "vous"][-1] == entier

    essai(scenario)


def test_un_morceau_perdu_ne_part_pas_avec_une_autre_phrase() -> None:
    async def scenario(banc) -> None:
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        await banc.dire("Où en est le toit ?")
        await banc.temps.avancer(12.0)
        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        await banc.se_taire(40)
        await banc.dire("Et le mur ?")
        await banc.dire("Et la cour ?")
        assert "Où en est le toit" not in " ".join(banc.atelier.messages)

    essai(scenario)


def test_seul_le_morceau_perdu_repart() -> None:
    """Le début est parti : seul ce qui s'est perdu ensuite accompagne la suite."""

    async def scenario(banc) -> None:
        await banc.dire("Je voudrais")
        banc.atelier.outil("Read")
        await laisser_faire()
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        await banc.dire("savoir,")
        await banc.dire("où en est le toit.")
        await banc.temps.avancer(10.0)
        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        assert banc.atelier.actions == ["Je voudrais", "savoir où en est le toit."]

    essai(scenario)


def test_un_morceau_perdu_ne_repart_qu_une_fois() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        await banc.dire("Je voudrais savoir")
        await banc.dire("où en est le toit")
        await banc.dire("et la cour.")
        await banc.temps.avancer(10.0)
        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        assert banc.atelier.actions == ["Je voudrais savoir où en est le toit", "et la cour."]

    essai(scenario)


def test_un_morceau_perdu_trop_long_pour_sa_suite() -> None:
    async def scenario(banc) -> None:
        banc.atelier.statuts["live"] = 503
        banc.atelier.couper_la_ligne()
        await laisser_faire()
        await banc.dire("mot " * 995)
        await banc.dire("où en est le toit et la cour ?")
        await banc.temps.avancer(10.0)
        banc.atelier.statuts.clear()
        await banc.temps.avancer(6.0)
        assert banc.atelier.actions == ["où en est le toit et la cour ?"]

    essai(scenario)


# --- Couper la parole ------------------------------------------------------------------------------------------------


async def ecrit_sa_reponse(banc) -> None:
    banc.atelier.ecrire("Il est posé. Reste la cour. Et ")


async def utilise_un_outil(banc) -> None:
    banc.atelier.repondre("Je regarde le plan.")
    banc.atelier.outil("Read")


async def attend_un_accord(banc) -> None:
    banc.atelier.repondre("Je cherche.")
    banc.atelier.outil("WebSearch")
    banc.atelier.demander_l_accord("WebSearch", query="tuiles")


DEMANDE = "J'ai besoin de votre accord, il est à l'écran : chercher sur le web."
SITUATIONS = [ecrit_sa_reponse, utilise_un_outil, attend_un_accord]


async def en_situation(banc, situation) -> None:
    await banc.dire("Où en est le toit ?")
    await situation(banc)
    await laisser_faire()
    assert banc.etats[-1] == "parle"
    banc.oublier()


@pytest.mark.parametrize("situation", SITUATIONS)
def test_couper_la_parole_un_bruit_fait_taire_et_n_interrompt_rien(situation) -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, situation)
        await banc.bruit()
        assert [champs for type, champs in banc.sortie.envois if type == "vider"] == [{"generation": 1}]
        assert banc.dites == ([DEMANDE] if situation is attend_un_accord else []), "seule une demande d'accord se redit"
        assert banc.atelier.actions == []
        banc.oublier()

        if situation is ecrit_sa_reponse:
            banc.atelier.ecrire("le mur. Et la porte.")
            await laisser_faire()
            assert banc.dites == [], "la réponse coupée reste muette, elle est à l'écran"
        else:
            banc.atelier.resultat()
            banc.atelier.repondre("Le toit est posé.")
            await laisser_faire()
            assert banc.dites == ["Le toit est posé."], "la réponse à venir n'est pas perdue"

    essai(scenario)


def test_couper_la_parole_quand_il_ecrit_sa_reponse() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.dire("Et le mur ?")
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.atelier.actions == ["(interrompre)", "Et le mur ?"]
        assert NOTE_COUPEE in banc.atelier.notes[0]
        banc.atelier.repondre("Le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["Le mur est droit."]

    essai(scenario)


def test_couper_la_parole_ce_que_l_arret_laisse_passer_n_est_pas_dit() -> None:
    """L'arrêt est demandé, l'agent écrit encore un peu, et le nouveau message attend la fin de ce tour."""

    async def scenario(banc) -> None:
        banc.atelier.arret_lent = True
        await en_situation(banc, ecrit_sa_reponse)
        await banc.dire("Et le mur ?")
        assert banc.atelier.actions == ["(interrompre)", "Et le mur ?"]
        banc.atelier.ecrire("le garage. Et le portail. ")
        banc.atelier.finir_le_bloc("Il est posé. Reste la cour. Et le garage. Et le portail. ")
        banc.atelier.finir()
        banc.atelier.repondre("Le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["Le mur est droit."], "ni l'ancienne réponse, ni « C'est noté. »"
        assert banc.etats[-1] == "parle"

    essai(scenario)


def test_couper_la_parole_pendant_un_outil() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.dire("Et le mur ?")
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.atelier.actions == ["Et le mur ?"], "le travail continue"
        assert NOTE_EN_COURS in banc.atelier.notes[0] and NOTE_COUPEE not in banc.atelier.notes[0]
        assert banc.atelier.file == [("message-2", "Et le mur ?")]
        assert banc.dites == ["C'est noté."]
        banc.atelier.resultat()
        banc.atelier.repondre("Le toit est posé.")
        banc.atelier.finir()
        banc.atelier.repondre("Le mur est droit.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == ["C'est noté.", "Le toit est posé.", "Le mur est droit."]

    essai(scenario)


def test_le_message_mis_en_file_est_lu_en_plein_tour() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.dire("Et le mur ?")
        banc.atelier.resultat()
        banc.atelier.prendre_en_plein_tour()
        banc.atelier.outil("Grep", "outil-2")
        banc.atelier.resultat("outil-2")
        banc.atelier.repondre("Le toit est posé, et le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["C'est noté.", "Le toit est posé, et le mur est droit."]
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(5.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute"
        await banc.dire("Merci.")
        assert banc.atelier.actions == ["Et le mur ?", "Merci."] and banc.atelier.file == []

    essai(scenario)


def repondre_tard_a_l_envoi(banc) -> asyncio.Event:
    """L'Atelier prend le message, et le flux le dit, bien avant que l'envoi n'aboutisse."""
    abouti, prendre = asyncio.Event(), banc.atelier.handle_async_request

    async def lentement(request):
        rendu = await prendre(request)
        if request.url.path.endswith("/message"):
            await abouti.wait()
        return rendu

    banc.atelier.handle_async_request = lentement
    return abouti


@pytest.mark.parametrize("en_plein_tour", [True, False])
def test_c_est_note_ne_suit_pas_la_reponse(en_plein_tour: bool) -> None:
    """L'agent a lu le message avant que l'Atelier n'ait répondu à l'envoi."""

    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        abouti = repondre_tard_a_l_envoi(banc)
        await banc.dire("Et le mur ?")
        banc.atelier.resultat()
        banc.atelier.prendre_en_plein_tour() if en_plein_tour else banc.atelier.finir()
        banc.atelier.repondre("Le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["Le mur est droit."]
        abouti.set()
        await laisser_faire()
        assert banc.dites == ["Le mur est droit."]

    essai(scenario)


def test_un_message_mis_en_file_derriere_un_tour_qu_on_ignorait() -> None:
    async def scenario(banc) -> None:
        banc.atelier.tour = True  # son début n'est pas encore arrivé
        await banc.dire("Et le mur ?")
        await banc.temps.avancer(6.0)
        assert banc.dites == ["C'est noté."]

    essai(scenario)


async def un_message_attend_et_l_agent_ecrit(banc) -> None:
    await en_situation(banc, utilise_un_outil)
    await banc.dire("Et le mur ?")
    assert banc.dites == ["C'est noté."]
    banc.atelier.resultat()
    banc.atelier.ecrire("Le toit est posé. Reste ")
    await laisser_faire()
    await banc.temps.avancer(1.5)
    banc.oublier()


@pytest.mark.parametrize("enchaine", ["pendant", "à cheval", "après"])
def test_arreter_l_agent_quand_un_message_attend_deja(enchaine: str, caplog: pytest.LogCaptureFixture) -> None:
    """L'arrêt réussit, et l'Atelier enchaîne sur le message d'avant.

    On l'apprend pendant la demande, après sa réponse, ou l'arrêt d'abord et le message ensuite.
    """

    async def scenario(banc) -> None:
        await un_message_attend_et_l_agent_ecrit(banc)
        banc.atelier.arret_lent = True
        prendre = banc.atelier.handle_async_request

        async def arreter(request):
            rendu = await prendre(request)
            if request.url.path.endswith("/interrompre"):
                if enchaine == "pendant":
                    banc.atelier.finir()
                elif enchaine == "à cheval":
                    banc.atelier.interrompu = False
                    banc.atelier.publier("systeme", cause="interrompu")
                await laisser_faire()
            return rendu

        banc.atelier.handle_async_request = arreter
        await banc.dire("Et la cour ?")
        await laisser_faire()
        assert banc.atelier.actions == ["(interrompre)", "Et la cour ?"]
        assert NOTE_EN_COURS in banc.atelier.notes[0] and NOTE_COUPEE not in banc.atelier.notes[0]
        assert banc.dites == ["C'est noté."], "la cour attend derrière le mur"
        if enchaine != "pendant":
            banc.atelier.finir()
            await laisser_faire()
        await banc.temps.avancer(6.0)
        await banc.se_taire(1)
        assert banc.dites == ["C'est noté."], "ni liaison, ni retard annoncé"
        assert banc.etats[-1] == "reflechit"

        banc.atelier.repondre("Le mur est droit.")
        banc.atelier.finir()
        banc.atelier.repondre("La cour est vide.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == ["C'est noté.", "Le mur est droit.", "La cour est vide."]

    with caplog.at_level(logging.INFO, "atelier_voix"):
        essai(scenario)
    assert "délai médian 0.3 s, le plus long 0.3 s" in caplog.text, "des messages mis en file ne comptent pas"


def test_arreter_l_agent_puis_reprendre_n_arrete_pas_le_travail_suivant() -> None:
    async def scenario(banc) -> None:
        await un_message_attend_et_l_agent_ecrit(banc)
        await banc.dire("Je voudrais savoir")
        await banc.dire("où en est la cour.")
        assert banc.atelier.actions == ["(interrompre)", "Je voudrais savoir", "où en est la cour."]

    essai(scenario)


@pytest.mark.parametrize(
    "reste",
    [
        "attend",
        "attend depuis une erreur",
        "retiré",
        "abandonné à un arrêt",
        "lu en plein tour",
        "parti après une erreur",
        "lu pendant une coupure, tour fini",
        "lu pendant une coupure, tour arrêté",
    ],
)
def test_la_note_suit_ce_qui_attend_vraiment(reste: str) -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        banc.atelier.ecrire_a_l_ecran("Écrit à l'écran")
        await laisser_faire()
        if reste == "retiré":
            banc.atelier.retirer_de_la_file()
        elif reste == "abandonné à un arrêt":
            banc.atelier.file.clear()
            banc.atelier.publier("systeme", cause="messages_abandonnes", text="1")
        elif reste == "attend depuis une erreur":
            banc.atelier.echouer("plafond")
            banc.atelier.ouvrir_un_tour("Autre")
        elif reste == "lu en plein tour":
            banc.atelier.prendre_en_plein_tour()
        elif reste == "parti après une erreur":
            banc.atelier.echouer("plafond")
            identifiant, texte = banc.atelier.file.pop(0)
            banc.atelier.ouvrir_un_tour(texte, identifiant)
        elif reste.startswith("lu pendant une coupure"):
            banc.atelier.file.clear()
            banc.atelier.redemarrer()
            await banc.temps.avancer(0.3)
            banc.atelier.interrompu = reste.endswith("arrêté")
            banc.atelier.finir()
            banc.atelier.ouvrir_un_tour("Autre")
        banc.atelier.resultat()
        banc.atelier.ecrire("Le toit est posé. Reste ")
        await laisser_faire()
        banc.atelier.arret_lent = True
        await banc.dire("Et la cour ?")
        assert banc.atelier.actions[-2:] == ["(interrompre)", "Et la cour ?"]
        attend = reste.startswith("attend")
        assert (NOTE_EN_COURS in banc.atelier.notes[-1]) is attend
        assert (NOTE_COUPEE in banc.atelier.notes[-1]) is not attend

    essai(scenario)


def test_couper_la_parole_quand_un_accord_est_attendu() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, attend_un_accord)
        await banc.dire("Oui, vas-y.")
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.atelier.actions == ["Oui, vas-y."], "un « oui » dit est un message, jamais un accord"
        assert NOTE_EN_COURS in banc.atelier.notes[0] and NOTE_COUPEE not in banc.atelier.notes[0]
        assert banc.atelier.file
        assert banc.dites == [DEMANDE], "la demande, coupée avant d'être entendue, dit déjà où répondre"
        assert banc.etats[-1] == "parle"
        await banc.temps.avancer(4.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute", "l'accord reste posé : c'est à la personne"

    essai(scenario)


def test_un_mot_trop_court_pour_couper_coupe_quand_il_est_compris() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.dire("Stop.", blocs=5)
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.atelier.actions == ["(interrompre)", "Stop."]

    essai(scenario)


def test_le_bouton_fait_taire_sans_arreter_le_travail() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.echange.recevoir(contrat.Couper())
        banc.atelier.ecrire("le mur. Et la porte.")
        await laisser_faire()
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.dites == []
        assert banc.atelier.actions == []

    essai(scenario)


def test_le_bouton_garde_la_demande_d_accord_qui_suivait_la_reponse() -> None:
    """Au téléphone, il n'y a que la voix pour la dire."""

    async def scenario(banc) -> None:
        await en_situation(banc, attend_un_accord)
        await banc.echange.recevoir(contrat.Couper())
        await laisser_faire()
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.dites == [DEMANDE]

        banc.oublier()
        await banc.echange.recevoir(contrat.Couper())
        await laisser_faire()
        assert banc.dites == [], "la demande elle-même se tait"

    essai(scenario)


def test_une_demande_d_accord_deja_entendue_ne_se_redit_pas() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, attend_un_accord)
        await banc.temps.avancer(4.0)
        await banc.se_taire(1)
        banc.oublier()
        await banc.bruit()
        assert banc.dites == []
        await banc.dire("Oui, vas-y.")
        assert banc.dites == ["Votre accord se donne à l'écran."]

    essai(scenario)


def test_une_demande_d_accord_reglee_entre_temps_ne_se_redit_pas() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, attend_un_accord)
        await banc.parler(10)
        banc.atelier.rendre_la_decision("WebSearch")
        await laisser_faire()
        await banc.se_taire()
        assert banc.dites == []

    essai(scenario)


def test_couper_une_liaison_ne_tait_pas_la_reponse_a_venir() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        await banc.temps.avancer(0.6)
        await laisser_faire()
        assert banc.dites == ["D'accord."]
        await banc.bruit()
        assert banc.recus("vider") == [{"generation": 1}]
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites == ["D'accord.", "Il est posé."]

    essai(scenario)


async def dit_que_c_est_note(banc) -> None:
    await en_situation(banc, utilise_un_outil)
    await banc.temps.avancer(5.0)
    await banc.dire("Et le mur ?")
    banc.atelier.resultat()


async def dit_ne_pas_comprendre(banc) -> None:
    await banc.dire("Où en est le toit ?")
    await banc.temps.avancer(1.2)
    await banc.dire("Я не понимаю", blocs=8)


async def demande_un_accord(banc) -> None:
    await banc.dire("Où en est le toit ?")
    banc.atelier.demander_l_accord("Bash")
    await laisser_faire()
    banc.atelier.rendre_la_decision("Bash")


@pytest.mark.parametrize("annonce", [dit_que_c_est_note, dit_ne_pas_comprendre, demande_un_accord])
@pytest.mark.parametrize("bouton", [False, True])
def test_couper_une_annonce_ne_tait_pas_la_reponse_a_venir(annonce, bouton: bool) -> None:
    async def scenario(banc) -> None:
        await annonce(banc)
        banc.atelier.ecrire("Le toit ")
        await laisser_faire()
        assert banc.etats[-1] == "parle"
        banc.oublier()
        if bouton:
            await banc.echange.recevoir(contrat.Couper())
            await laisser_faire()
        else:
            await banc.bruit()
        assert len(banc.recus("vider")) == 1, "l'annonce se tait"
        banc.atelier.ecrire("est posé. Il manque la porte. ")
        banc.atelier.finir_le_bloc("Le toit est posé. Il manque la porte. ")
        await laisser_faire()
        assert banc.dites == ["Le toit est posé.", "Il manque la porte."]
        assert banc.atelier.actions == []

    essai(scenario)


def test_une_etape_attend_la_fin_d_une_annonce() -> None:
    async def scenario(banc) -> None:
        await dit_que_c_est_note(banc)
        dites = list(banc.dites)
        banc.atelier.outil("Read", "outil-9")
        await laisser_faire()
        assert banc.dites == dites
        assert banc.recus("etape") == [{"texte": "Je lis un fichier."}]

    essai(scenario)


def test_la_note_dit_jusqu_ou_la_personne_a_entendu() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.jouer(True)
        await banc.temps.avancer(0.8)  # et 0,32 s jusqu'à la voix nette
        await banc.dire("Et le mur ?")
        assert "a entendu jusqu'à : « Il est posé. »" in banc.atelier.notes[0]
        banc.atelier.repondre("Il est droit.")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(5.0)
        await banc.dire("Merci.")
        assert NOTE_COUPEE not in banc.atelier.notes[1], "cette réponse-là n'a pas été coupée"

    essai(scenario)


def test_la_note_quand_la_reponse_est_interrompue_entre_deux_phrases() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est posé. Reste ")
        await laisser_faire()
        await banc.jouer(True)
        await banc.temps.avancer(1.0)
        await banc.jouer(False)
        await banc.dire("Et le mur ?")
        assert banc.recus("vider") == [], "il ne parlait plus"
        assert banc.atelier.actions[1:] == ["(interrompre)", "Et le mur ?"]
        assert "a entendu jusqu'à : « Il est posé. »" in banc.atelier.notes[1]

        banc.atelier.ecrire("Il est droit. Et ")
        await laisser_faire()
        await banc.dire("Et la cour ?")
        assert "n'a peut-être pas entendu ta réponse" in banc.atelier.notes[2], "la réponse d'avant ne compte plus"

    essai(scenario)


def test_la_note_oublie_une_coupure_quand_l_agent_a_reparle_depuis() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.bruit()
        banc.atelier.resultat()
        banc.atelier.repondre("Le toit est posé.")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(5.0)
        await banc.dire("Merci.")
        assert NOTE_COUPEE not in banc.atelier.notes[0]

    essai(scenario)


def test_la_note_dit_fait_le_travail_fini_dont_on_a_coupe_la_reponse() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.bruit()
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(5.0)
        await banc.dire("Et le mur ?")
        assert NOTE_COUPEE in banc.atelier.notes[0]

    essai(scenario)


def test_la_note_ne_dit_rien_quand_c_est_une_annonce_qu_on_a_coupee() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.dire("Et le mur ?")
        assert banc.dites == ["C'est noté."]
        await banc.dire("Et la cour ?")
        assert banc.recus("vider")[-1] == {"generation": 2}
        assert "la personne" not in banc.atelier.notes[1].lower()

    essai(scenario)


@pytest.mark.parametrize("fin", ["veille", "erreur", "arret", "perdu"])
def test_la_note_ne_dit_pas_fait_un_travail_qui_ne_l_est_pas(fin: str) -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.bruit()  # « Je regarde le plan. » est coupé
        if fin == "veille":
            banc.atelier.endormir("Read")
        elif fin == "erreur":
            banc.atelier.echouer("plafond")
        elif fin == "arret":
            banc.atelier._interrompre()
        else:
            banc.atelier.redemarrer()
            banc.atelier.tour = False
        await laisser_faire()
        await banc.temps.avancer(5.0)
        await banc.dire("Et le mur ?")
        assert banc.atelier.messages == ["Et le mur ?"]
        assert NOTE_COUPEE not in banc.atelier.notes[0]

    essai(scenario)


def test_un_tour_fini_sans_qu_on_le_sache_encore_n_empeche_pas_de_meubler() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        banc.atelier.tour = False  # sa fin n'est pas encore arrivée
        await banc.dire("Et le mur ?")
        await banc.temps.avancer(1.0)
        await laisser_faire()
        assert banc.dites == ["D'accord."]

    essai(scenario)


@pytest.mark.parametrize("repondu", [True, False])
def test_on_ne_meuble_que_si_la_reponse_se_fait_encore_attendre(repondu: bool) -> None:
    """Le tour s'est fini sans qu'on le sache, et l'envoi aboutit après que l'agent a lu le message."""

    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        banc.atelier.tour = False
        abouti = repondre_tard_a_l_envoi(banc)
        await banc.dire("Et le mur ?")
        if repondu:
            banc.atelier.repondre("Il est droit.")
        await laisser_faire()
        abouti.set()
        await banc.temps.avancer(1.0)
        assert banc.dites == (["Il est droit."] if repondu else ["D'accord."])

    essai(scenario)


def test_l_agent_ne_commence_pas_a_parler_sur_la_personne() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        await banc.temps.avancer(0.4)
        await banc.parler(12)
        banc.oublier()
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites == [], "elle parle : la réponse attend"
        await banc.se_taire()
        assert banc.dites == ["Il est posé."], "ce n'était qu'un bruit"

        await banc.temps.avancer(5.0)
        banc.oublier()
        await banc.parler(12)
        banc.atelier.ecrire("Reste la cour. Et")
        await laisser_faire()
        banc.relecteur.textes.append("Et le mur ?")
        await banc.se_taire()
        assert banc.dites == [], "elle a parlé : la réponse est dépassée"
        assert banc.atelier.actions == ["(interrompre)", "Et le mur ?"]

    essai(scenario)


def test_deux_bruits_rapproches_ne_rendent_pas_la_voix_muette() -> None:
    async def scenario(banc) -> None:
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        await laisser_faire()
        await banc.parler(5)
        await banc.se_taire(30)
        await banc.parler(6)
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites == [], "elle parle peut-être"
        await banc.se_taire(38)
        assert banc.dites == ["Il est posé."]
        assert banc.recus("baisser") == []

    essai(scenario, tour=0.0)


# --- La reprise ------------------------------------------------------------------------------------------------------


def test_reprise_avant_le_premier_mot() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Je voudrais savoir")
        await banc.dire("où en est le toit.")
        assert banc.atelier.actions == [
            "Je voudrais savoir",
            "(interrompre)",
            "Je voudrais savoir où en est le toit.",
        ]
        assert banc.recus("texte")[-1]["texte"] == "Je voudrais savoir où en est le toit."
        assert NOTE_COUPEE not in banc.atelier.notes[1]
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites == ["Il est posé."]

    essai(scenario)


def test_reprise_trop_longue_pour_un_seul_message() -> None:
    async def scenario(banc) -> None:
        await banc.dire("mot " * 990)
        await banc.dire("où en est le toit et le reste de la maison ?")
        assert banc.atelier.actions[1:] == ["où en est le toit et le reste de la maison ?"]

    essai(scenario)


def test_reprise_apres_le_premier_mot() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Je voudrais savoir")
        banc.atelier.ecrire("Que ")
        await laisser_faire()
        await banc.dire("où en est le toit.")
        assert banc.atelier.actions == ["Je voudrais savoir", "(interrompre)", "où en est le toit."]
        assert banc.recus("texte")[-1]["texte"] == "où en est le toit."

    essai(scenario)


def test_reprise_pendant_un_outil() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Je voudrais savoir")
        banc.atelier.outil("Read")
        await laisser_faire()
        await banc.dire("où en est le toit.")
        assert banc.atelier.actions == ["Je voudrais savoir", "où en est le toit."]

    essai(scenario)


def test_reprise_d_une_phrase_mise_en_file() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.dire("Je voudrais savoir")
        await banc.dire("où en est le toit.")
        assert banc.atelier.actions == ["Je voudrais savoir", "où en est le toit."]

    essai(scenario)


def test_reprise_d_une_phrase_deja_lue_en_plein_tour() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, utilise_un_outil)
        await banc.dire("Je voudrais savoir")
        banc.atelier.resultat()
        banc.atelier.prendre_en_plein_tour()
        await banc.dire("où en est le toit.")
        assert banc.atelier.actions == ["Je voudrais savoir", "où en est le toit."], "son travail continue"

    essai(scenario)


def test_reprise_quand_le_tour_est_celui_d_un_autre() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Je voudrais savoir")
        banc.atelier.repondre("Oui ?")
        banc.atelier.finir()
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        await laisser_faire()
        await banc.dire("où en est le toit.")
        assert banc.atelier.actions == ["Je voudrais savoir", "où en est le toit."]

    essai(scenario)


def test_reprise_apres_une_hesitation() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Euh.")
        assert banc.atelier.actions == [] and banc.dites == []
        await banc.dire("Où en est le toit ?")
        assert banc.atelier.actions == ["Où en est le toit ?"]

    essai(scenario)


# --- Baisser ---------------------------------------------------------------------------------------------------------


def test_baisser() -> None:
    async def scenario(banc) -> None:
        await banc.parler(4)
        await banc.se_taire(40)
        assert banc.recus("baisser") == [], "il ne parlait pas"

        await en_situation(banc, ecrit_sa_reponse)
        await banc.parler(4)
        assert banc.recus("baisser") == [{"actif": True}]
        await banc.se_taire(10)
        assert banc.recus("baisser") == [{"actif": True}, {"actif": False}]
        assert banc.recus("vider") == []
        await banc.parler(9)
        assert banc.recus("vider") == []
        await banc.parler(1)
        assert banc.recus("vider") == [{"generation": 1}]
        await banc.se_taire(40)
        assert banc.recus("baisser") == [{"actif": True}, {"actif": False}] * 2

    essai(scenario)


def test_il_commence_a_parler_bas_si_la_personne_parle_peut_etre() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        await banc.temps.avancer(0.2)
        await banc.parler(4)
        assert banc.recus("baisser") == []
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites == ["Il est posé."]
        assert banc.recus("baisser") == [{"actif": True}]

    essai(scenario)


# --- Les accords -----------------------------------------------------------------------------------------------------


def test_accord_attendu_est_dit_et_montre() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Cherche des tuiles.")
        banc.atelier.outil("WebSearch")
        banc.atelier.demander_l_accord("WebSearch", query="tuiles plates")
        await laisser_faire()
        demande = "J'ai besoin de votre accord, il est à l'écran : chercher sur le web."
        assert banc.dites[-1] == demande
        assert banc.recus("accord_attendu") == [{"outil": "WebSearch", "objet": "tuiles plates"}]

        banc.atelier.endormir("WebSearch", query="tuiles plates")
        await laisser_faire()
        assert banc.dites.count(demande) == 1, "la même demande, qui s'endort, ne se redit pas"
        await banc.temps.avancer(10.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute"

    essai(scenario)


def test_accord_rendu_a_l_ecran_l_agent_travaille_de_nouveau() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Cherche des tuiles.")
        banc.atelier.demander_l_accord("mcp__inconnu__outil", cible=3)
        await laisser_faire()
        assert banc.dites == ["J'ai besoin de votre accord, il est à l'écran : utiliser un outil."]
        assert banc.recus("accord_attendu") == [{"outil": "mcp__inconnu__outil", "objet": ""}]
        await banc.temps.avancer(5.0)
        banc.atelier.rendre_la_decision("mcp__inconnu__outil")
        await laisser_faire()
        assert banc.etats[-1] == "reflechit"

    essai(scenario)


def test_une_question_de_l_agent_se_repond_a_l_ecran() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Refais le toit.")
        banc.atelier.demander_l_accord("AskUserQuestion", questions=[{"question": "En tuiles ou en ardoises ?"}])
        await laisser_faire()
        assert banc.dites == ["J'ai une question pour vous, elle est à l'écran."]
        assert banc.recus("accord_attendu") == [
            {"outil": "AskUserQuestion", "objet": "En tuiles ou en ardoises ?"}
        ]

    essai(scenario)


# --- « La suite est à l'écran. Je continue ? » ------------------------------------------------------------------------

DEBUT_SEUL = (
    "La personne n'a entendu que le début, jusqu'à : « {} ». La voix lui a demandé si elle veut la suite : un oui répond"
    " à cela, pas à une question qu'elle n'a pas entendue."
)
QUE_LE_DEBUT = "n'a entendu que le début"
LONGUE = "Un point. Deux points. Trois points. Il reste vingt dossiers anciens. Voulez-vous que je les supprime ?"


async def une_suite_annoncee(banc) -> None:
    """La réponse est trop longue : on en entend trois phrases, puis « Je continue ? »."""
    await banc.dire("Où en est le ménage ?")
    banc.atelier.repondre(LONGUE)
    banc.atelier.finir()
    await laisser_faire()
    assert banc.dites == ["Un point.", "Deux points.", "Trois points.", SUITE]
    await banc.temps.avancer(8.0)
    await banc.se_taire(40)  # assez pour que la phrase suivante ne prolonge pas celle-là


def test_la_note_dit_que_la_suite_n_a_pas_ete_entendue() -> None:
    async def scenario(banc) -> None:
        await une_suite_annoncee(banc)
        await banc.dire("Oui.")
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[1]
        assert NOTE_COUPEE not in banc.atelier.notes[1]
        banc.atelier.finir()  # sans un mot
        await laisser_faire()
        await banc.temps.avancer(8.0)
        await banc.dire("Merci.")
        assert QUE_LE_DEBUT not in banc.atelier.notes[2], "vaut une fois"

    essai(scenario)


@pytest.mark.parametrize(("joue_s", "entendu"), [(1.2, "Un point."), (3.3, "Trois points.")])
def test_couper_avant_ou_pendant_l_annonce_garde_la_note_de_coupure(joue_s: float, entendu: str) -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le ménage ?")
        banc.atelier.repondre(LONGUE)
        banc.atelier.finir()
        await laisser_faire()
        await banc.jouer(True)
        await banc.temps.avancer(joue_s)
        await banc.dire("Oui.")
        assert f"a entendu jusqu'à : « {entendu} »" in banc.atelier.notes[1]
        assert QUE_LE_DEBUT not in banc.atelier.notes[1]

    essai(scenario)


def test_couper_apres_l_annonce_garde_qu_on_n_a_eu_que_le_debut() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le ménage ?")
        banc.atelier.repondre(LONGUE)
        banc.atelier.outil("Read")
        banc.atelier.resultat()
        banc.atelier.repondre("J'ai aussi vu les récents.")
        await laisser_faire()
        await banc.jouer(True)
        await banc.temps.avancer(4.2)  # l'annonce est passée, la phrase d'après se joue
        await banc.dire("Oui.")
        assert banc.recus("vider") == [{"generation": 1}]
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[1]
        assert NOTE_COUPEE not in banc.atelier.notes[1]

    essai(scenario)


def test_parler_avant_que_la_suite_s_annonce() -> None:
    """La réponse arrive pendant qu'on parle : rien n'en est dit avant le message, puis tout, et l'annonce avec."""

    async def scenario(banc) -> None:
        await banc.dire("Où en est le ménage ?")
        banc.relecteur.textes.append("Oui.")
        await banc.parler()
        banc.atelier.repondre(LONGUE)
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == []
        await banc.se_taire()
        assert "n'a peut-être pas entendu ta réponse" in banc.atelier.notes[1]
        assert QUE_LE_DEBUT not in banc.atelier.notes[1]
        assert banc.dites == ["Un point.", "Deux points.", "Trois points.", SUITE]
        await banc.temps.avancer(8.0)
        await banc.dire("Vas-y.")
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[2]

    essai(scenario)


def test_oui_pendant_que_l_agent_ecrit_encore_ce_qu_on_n_entend_pas() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le ménage ?")
        banc.atelier.ecrire("Un point. Deux points. Trois points. Il reste ")
        await laisser_faire()
        await banc.jouer(True)
        await banc.temps.avancer(8.0)
        await banc.jouer(False)
        await banc.dire("Oui.")
        assert banc.atelier.actions[1:] == ["(interrompre)", "Oui."]
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[1]

    essai(scenario)


def test_la_suite_d_un_tour_qui_n_est_pas_le_notre() -> None:
    async def scenario(banc) -> None:
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.repondre(LONGUE)
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(8.0)
        await banc.dire("Oui.")
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[0]

    essai(scenario)


def test_une_nouvelle_reponse_entendue_fait_oublier_la_suite() -> None:
    async def scenario(banc) -> None:
        await une_suite_annoncee(banc)
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.repondre("Je range ?")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(8.0)
        await banc.dire("Oui.")
        assert QUE_LE_DEBUT not in banc.atelier.notes[1]

    essai(scenario)


def test_ce_qui_suit_un_outil_ne_fait_pas_oublier_la_suite() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le ménage ?")
        banc.atelier.repondre(LONGUE)
        banc.atelier.outil("Read")
        banc.atelier.resultat()
        banc.atelier.repondre("J'ai aussi vu les récents.")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(12.0)
        await banc.dire("Oui.")
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[1]

    essai(scenario)


def test_la_reprise_d_une_phrase_garde_la_suite_dans_la_note() -> None:
    async def scenario(banc) -> None:
        await une_suite_annoncee(banc)
        await banc.dire("Oui.")
        await banc.dire("Vas-y.")
        assert banc.atelier.messages[1:] == ["Oui.", "Oui Vas-y."]
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[2]

    essai(scenario)


def test_un_message_rate_ne_fait_pas_oublier_la_suite() -> None:
    async def scenario(banc) -> None:
        await une_suite_annoncee(banc)
        banc.atelier.statuts["message"] = 500
        await banc.dire("Oui.")
        banc.atelier.statuts.clear()
        await banc.temps.avancer(8.0)
        await banc.dire("Oui.")
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[-1]

    essai(scenario)


# --- Une question que la personne n'a pas entendue ---------------------------------------------------------------------

NON_DITE = "Elle parlait déjà quand tu as écrit « Je lance les essais ? »"


async def une_question_pendant_qu_on_parle(banc, issue: str) -> None:
    """« Oui. », dit pendant que l'agent demande autre chose : ce n'est pas la réponse à sa question."""
    await banc.dire("Où en est le toit ?")
    await banc.se_taire(40)  # assez pour que la phrase suivante ne prolonge pas celle-là
    banc.relecteur.textes.append("Oui.")
    await banc.parler()
    if issue == "jetee":  # il écrit encore : ce message l'interrompt
        banc.atelier.ecrire("Je lance les essais ? Ou ")
    else:
        banc.atelier.repondre("Je lance les essais ?")
        if issue == "outil":
            banc.atelier.outil("Read")
        else:
            banc.atelier.finir()
    await laisser_faire()
    assert "Je lance les essais ?" not in banc.dites, "la question attend que la personne ait fini"
    await banc.se_taire()
    assert banc.atelier.messages[-1] == "Oui."


@pytest.mark.parametrize("issue", ["rendue", "jetee", "outil"])
def test_la_note_dit_que_la_question_n_a_pas_ete_entendue(issue: str) -> None:
    async def scenario(banc) -> None:
        await une_question_pendant_qu_on_parle(banc, issue)
        assert NON_DITE in banc.atelier.notes[1]
        assert (NOTE_EN_COURS in banc.atelier.notes[1]) is (issue == "outil")
        assert ("Je lance les essais ?" in banc.dites) is (issue != "jetee")

        await banc.temps.avancer(8.0)
        await banc.se_taire(40)
        await banc.dire("Vas-y.")
        assert NON_DITE not in banc.atelier.notes[2], "vaut une fois"

    essai(scenario)


def test_oui_a_la_suite_pendant_qu_une_question_arrive_garde_le_debut() -> None:
    async def scenario(banc) -> None:
        await une_suite_annoncee(banc)
        banc.relecteur.textes.append("Oui.")
        await banc.parler()
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.repondre("Je lance les essais ?")
        banc.atelier.finir()
        await laisser_faire()
        await banc.se_taire()
        assert DEBUT_SEUL.format("Trois points.") in banc.atelier.notes[1]
        assert NON_DITE in banc.atelier.notes[1]

    essai(scenario)


def test_la_question_entendue_ne_laisse_pas_de_note() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.repondre("Je lance les essais ?")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(8.0)
        await banc.dire("Oui.")
        assert "Elle parlait déjà" not in banc.atelier.notes[1]

    essai(scenario)


def test_la_reprise_d_une_phrase_garde_la_question_non_entendue_dans_la_note() -> None:
    async def scenario(banc) -> None:
        await une_question_pendant_qu_on_parle(banc, "jetee")
        await banc.dire("Vas-y.")
        assert banc.atelier.messages[1:] == ["Oui.", "Oui Vas-y."]
        assert NON_DITE in banc.atelier.notes[2]

    essai(scenario)


def test_un_message_rate_garde_la_question_non_entendue_dans_la_note() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.statuts["message"] = 500
        banc.relecteur.textes.append("Oui.")
        await banc.parler()
        banc.atelier.ecrire("Je lance les essais ? Ou ")
        await laisser_faire()
        await banc.se_taire()
        banc.atelier.statuts.clear()
        await banc.temps.avancer(8.0)
        await banc.dire("Oui.")
        assert NON_DITE in banc.atelier.notes[-1]

    essai(scenario)


# --- L'accord endormi ------------------------------------------------------------------------------------------------

ACCORD = "Votre accord se donne à l'écran."
A_L_ECRAN = "La réponse est à l'écran."


async def un_accord_endormi(banc) -> None:
    """Personne n'a répondu à l'écran : le tour s'arrête, la demande reste posée."""
    await banc.dire("Cherche les actualités.")
    banc.atelier.endormir("WebSearch", query="actus")
    await laisser_faire()
    await banc.temps.avancer(10.0)
    await banc.se_taire(40)
    assert banc.etats[-1] == "ecoute"
    banc.oublier()


def test_un_oui_apres_un_accord_endormi_renvoie_a_l_ecran() -> None:
    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        await banc.dire("Oui, vas-y.")
        await banc.temps.avancer(1.5)
        await laisser_faire()
        assert banc.atelier.actions == ["Oui, vas-y."]
        assert banc.dites == [ACCORD]
        assert banc.etats[-1] in ("parle", "reflechit")

    essai(scenario)


def annonce(banc) -> dict | None:
    """La demande que la page annonce : elle l'oublie quand l'agent se remet à réfléchir."""
    demande = None
    for type, champs in banc.sortie.envois:
        if type == "accord_attendu":
            demande = champs
        elif type == "etat" and champs["etat"] == "reflechit":
            demande = None
    return demande


def test_l_accord_endormi_reste_annonce_jusqu_a_sa_reponse() -> None:
    async def scenario(banc) -> None:
        attendue = {"outil": "WebSearch", "objet": "actus"}
        await banc.dire("Cherche les actualités.")
        banc.atelier.demander_l_accord("WebSearch", query="actus")
        await laisser_faire()
        await banc.temps.avancer(10.0)
        await banc.se_taire(40)
        avant = len(banc.etats)
        banc.atelier.endormir("WebSearch", query="actus")
        await laisser_faire()
        await banc.temps.avancer(10.0)
        await banc.se_taire(40)
        assert "reflechit" not in banc.etats[avant:], "personne ne travaille"
        assert banc.etats[-1] == "ecoute" and annonce(banc) == attendue

        await un_tour_dit(banc, "Oui.")
        assert banc.etats[-1] == "ecoute" and annonce(banc) == attendue, "un oui dit n'y répond pas"

        banc.atelier.repondre_a_l_endormie("WebSearch")
        await laisser_faire()
        assert banc.etats[-1] == "reflechit" and annonce(banc) is None

    essai(scenario)


async def un_tour_dit(banc, texte: str) -> list[str]:
    """Une phrase, sa réponse, puis le calme. Rend ce qui s'est dit avant la réponse."""
    banc.oublier()
    await banc.dire(texte)
    await banc.temps.avancer(1.0)
    await laisser_faire()
    dites = banc.dites
    await banc.se_taire(90)
    assert banc.etats[-1] == "reflechit", "une demande endormie n'arrête pas ce tour"
    banc.atelier.repondre("Bien.")
    banc.atelier.finir()
    await laisser_faire()
    await banc.temps.avancer(10.0)
    await banc.se_taire(40)
    return dites


def test_l_accord_endormi_reste_connu_tant_que_personne_n_y_repond() -> None:
    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        assert await un_tour_dit(banc, "Oui.") == [ACCORD]
        assert await un_tour_dit(banc, "Oui, vas-y.") == [ACCORD]
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.finir()
        await laisser_faire()
        assert await un_tour_dit(banc, "Oui !") == [ACCORD], "un message écrit n'y répond pas non plus"

    essai(scenario)


def test_oui_en_plein_travail_avec_un_accord_endormi_renvoie_a_l_ecran() -> None:
    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        await banc.dire("Où en est le toit ?")
        banc.atelier.outil("Read")
        await laisser_faire()
        await banc.temps.avancer(10.0)
        await banc.se_taire(40)
        banc.oublier()
        await banc.dire("Oui.")
        assert banc.dites == [ACCORD]

    essai(scenario)


@pytest.mark.parametrize("close", ["repondue", "classee", "retiree"])
def test_l_accord_endormi_est_oublie_une_fois_regle(close: str) -> None:
    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        assert await un_tour_dit(banc, "Oui.") == [ACCORD]
        if close == "repondue":
            banc.atelier.repondre_a_l_endormie("WebSearch")
            banc.atelier.finir()
        else:  # aucun tour ne repart
            banc.atelier.rendre_la_decision("WebSearch", cause=close)
        await laisser_faire()
        assert ACCORD not in await un_tour_dit(banc, "Merci.")

    essai(scenario)


def test_une_reponse_ne_regle_qu_un_accord_endormi_sur_deux() -> None:
    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        banc.atelier.endormir("WebFetch", "demande-2", url="https://exemple.fr")
        await laisser_faire()
        await banc.temps.avancer(10.0)
        for outil, demande, attendu in (("WebFetch", "demande-2", True), ("WebSearch", "demande-1", False)):
            banc.atelier.repondre_a_l_endormie(outil, demande)
            banc.atelier.finir()
            await laisser_faire()
            assert (ACCORD in await un_tour_dit(banc, "Oui.")) is attendu

    essai(scenario)


def test_une_decision_rendue_juste_apres_un_arret_compte() -> None:
    """Interrompu, l'agent n'a plus rien à dire jusqu'au message suivant ; la décision, elle, vient de l'écran."""

    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est ", "posé. ", "Reste")
        await laisser_faire()
        banc.atelier.porte.clear()
        await banc.dire("Et le mur ?")  # interrompt, puis attend que son message soit pris
        banc.atelier.rendre_la_decision("WebSearch", cause="classee")
        await laisser_faire()
        banc.atelier.porte.set()
        await laisser_faire()
        banc.atelier.repondre("Il est droit.")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(10.0)
        await banc.se_taire(40)
        assert ACCORD not in await un_tour_dit(banc, "Merci.")

    essai(scenario)


def test_l_accord_a_l_ecran_est_dit_meme_si_l_agent_repond_aussitot() -> None:
    async def scenario(banc) -> None:
        await un_accord_endormi(banc)
        await banc.dire("Oui, vas-y.")
        banc.atelier.repondre("Je m'en occupe.")
        await laisser_faire()
        assert banc.dites == [ACCORD, "Je m'en occupe."]

    essai(scenario)


# --- Un tour fini sans un mot ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("ecrit", ["bloc", "resultat"])
def test_une_reponse_dont_rien_n_a_ete_dit_est_signalee(ecrit: str) -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        if ecrit == "bloc":
            banc.atelier.finir_le_bloc("Tout est posé.")
            banc.atelier.finir()
        else:
            banc.atelier.finir("Tout est posé.")
        await laisser_faire()
        await banc.temps.avancer(20.0)
        assert banc.dites == [A_L_ECRAN]

    essai(scenario)


def test_apres_une_reponse_coupee_la_suivante_sans_fragments_est_signalee() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.dire("Et le mur ?")  # coupe la première
        banc.atelier.finir_le_bloc("Le mur est droit.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.dites == [A_L_ECRAN]

    essai(scenario)


@pytest.mark.parametrize("cas", ["coupe", "autre", "arret", "erreur", "sans_texte", "dite", "endormi"])
def test_rien_a_signaler(cas: str) -> None:
    async def scenario(banc) -> None:
        if cas == "autre":
            banc.atelier.ouvrir_un_tour("Écrit à l'écran")
        else:
            await banc.dire("Où en est le toit ?")
        if cas == "coupe":
            banc.atelier.ecrire("Il ")
            await laisser_faire()
            await banc.echange.recevoir(contrat.Couper())
        if cas == "dite":
            banc.atelier.repondre("Il est posé.")
        elif cas == "sans_texte":
            banc.atelier.outil("Read")
            banc.atelier.resultat()
        else:
            banc.atelier.finir_le_bloc("Tout est posé.")
        if cas == "arret":
            banc.atelier._interrompre()
        elif cas == "erreur":
            banc.atelier.echouer("plafond")
        elif cas == "endormi":
            banc.atelier.endormir("Read")
        else:
            banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(20.0)
        assert A_L_ECRAN not in banc.dites

    essai(scenario)


# --- Meubler l'attente -----------------------------------------------------------------------------------------------


def test_liaison_a_0_8_s() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")  # la phrase est conclue 0,32 s après son dernier mot
        await banc.temps.avancer(0.47)
        await laisser_faire()
        assert banc.dites == []
        await banc.temps.avancer(0.02)
        await laisser_faire()
        assert banc.dites == ["D'accord."]

    essai(scenario)


def test_liaison_annulee_si_la_reponse_arrive_avant() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        await banc.temps.avancer(20.0)
        await laisser_faire()
        assert banc.dites == ["Il est posé."]

    essai(scenario)


def test_ni_liaison_ni_etape_pendant_que_la_personne_parle() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        await banc.parler(12)
        banc.atelier.outil("Read")
        await banc.parler(12)
        assert banc.dites == []
        assert banc.recus("etape") == [{"texte": "Je lis un fichier."}], "l'étape reste écrite à l'écran"

    essai(scenario)


def test_la_reponse_tarde() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        fin = banc.temps.instant - 0.32
        await banc.temps.avancer(fin + 4.9 - banc.temps.instant)
        await laisser_faire()
        assert banc.dites == ["D'accord."]
        await banc.temps.avancer(0.2)
        await laisser_faire()
        assert banc.dites[1:] == ["La réponse tarde un peu."]
        await banc.temps.avancer(7.7)
        await laisser_faire()
        assert len(banc.dites) == 2
        await banc.temps.avancer(0.2)
        await laisser_faire()
        assert banc.dites[2:] == ["La réponse tarde encore. Elle s'affichera aussi à l'écran."]
        await banc.temps.avancer(60.0)
        await laisser_faire()
        assert len(banc.dites) == 3
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        assert banc.dites[3:] == ["Il est posé."]

    essai(scenario)


def test_une_etape_se_dit_et_dispense_d_annoncer_un_retard() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.outil("Read")
        banc.atelier.outil("Grep", "outil-2")
        await laisser_faire()
        assert banc.dites == ["Je lis un fichier."]
        assert banc.recus("etape") == [{"texte": "Je lis un fichier."}, {"texte": "Je cherche dans les fichiers."}]
        await banc.temps.avancer(20.0)
        await laisser_faire()
        assert len(banc.dites) == 1

    essai(scenario)


# --- Ce qui ne va pas ------------------------------------------------------------------------------------------------


def test_phrase_incomprise() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Я не понимаю")
        assert banc.dites == ["Pardon, je n'ai pas compris."]
        assert banc.atelier.actions == []

    essai(scenario)


def test_des_bruits_repetes_ne_font_pas_repeter_la_voix() -> None:
    async def scenario(banc) -> None:
        for _ in range(4):
            await banc.dire("Я не понимаю")
        assert banc.dites == ["Pardon, je n'ai pas compris."] * 2
        await banc.dire("Où en est le toit ?")
        banc.atelier.repondre("Il est posé.")
        await laisser_faire()
        await banc.dire("Я не понимаю")
        assert banc.dites[-1] == "Pardon, je n'ai pas compris."

    essai(scenario)


def test_un_bruit_ne_dit_rien_quand_une_question_attend_derriere_une_reponse_coupee() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.echange._coupee = True
        banc.echange._en_file.add("message-1")
        await banc.dire("Я не понимаю")
        assert "Pardon, je n'ai pas compris." not in banc.dites

    essai(scenario)


def test_un_bruit_pendant_que_l_agent_travaille_ne_dit_rien() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        await banc.dire("Я не понимаю")
        assert "Pardon, je n'ai pas compris." not in banc.dites
        assert banc.atelier.messages == ["Où en est le toit ?"]

    essai(scenario)


def test_un_tour_en_erreur_ne_laisse_pas_attendre() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.echouer("plafond secret atteint")
        await laisser_faire()
        assert banc.dites == ["La réponse s'est arrêtée sur une erreur, elle est à l'écran."]
        await banc.temps.avancer(20.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute"
        assert len(banc.dites) == 1

    essai(scenario)


def test_un_tour_arrete_a_l_ecran_ne_se_finit_pas_a_voix_haute() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est posé. Reste la cour")
        await laisser_faire()
        banc.atelier._interrompre()
        await laisser_faire()
        assert banc.dites == ["Il est posé."]

    essai(scenario)


class VoixRetenue(VoixDUneSeconde):
    """Fabrique la première phrase et retient les suivantes."""

    def __init__(self) -> None:
        super().__init__()
        self.porte = asyncio.Event()

    async def dire(self, texte: str):
        if self.demandees:
            await self.porte.wait()
        async for son in super().dire(texte):
            yield son


@pytest.mark.parametrize("attend", [False, True], ids=["seul", "un message attend"])
def test_arreter_le_travail_a_l_ecran_fait_taire_la_voix(attend: bool) -> None:
    voix = VoixRetenue()

    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est posé. Reste la cour. Et le gar")
        await laisser_faire()
        await banc.jouer(True)
        assert banc.dites == ["Il est posé."] and banc.etats[-1] == "parle"
        if attend:
            banc.atelier.ecrire_a_l_ecran("Et le mur ?")
        banc.oublier()

        banc.atelier._interrompre()
        await laisser_faire()
        voix.porte.set()
        await banc.se_taire(1)
        assert banc.recus("vider") == [{"generation": 1}]
        assert banc.dites == [], "ni ce qui était en file, ni le début de phrase"
        assert banc.etats[-1] == ("reflechit" if attend else "ecoute")

        if not attend:
            await banc.dire("Et le mur ?")
        banc.atelier.repondre("Le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["Le mur est droit."]

    essai(scenario, voix=voix)


def test_arreter_le_travail_oublie_ce_que_la_voix_retenait() -> None:
    """La personne parlait : la suite attendait qu'elle se taise."""

    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        await banc.parler(10)
        banc.atelier.ecrire("Il est posé. Reste")
        banc.atelier.demander_l_accord("WebSearch", query="tuiles")
        await laisser_faire()
        banc.oublier()
        banc.atelier._interrompre()
        await laisser_faire()
        await banc.se_taire()
        assert banc.dites == []

    essai(scenario)


@pytest.mark.parametrize("panne", ["statut", "reseau"])
def test_un_message_rate_se_dit_et_l_echange_continue(panne: str) -> None:
    async def scenario(banc) -> None:
        if panne == "statut":
            banc.atelier.statuts["message"] = 429
        else:
            banc.atelier.panne["message"] = httpx.ReadTimeout("trop long")
        await banc.dire("Où en est le toit ?")
        assert banc.atelier.messages == ["Où en est le toit ?"], "sans renvoi : il a pu arriver"
        assert banc.dites == ["Votre message n'est peut-être pas parti, vérifiez à l'écran."]
        await banc.temps.avancer(20.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute"
        assert len(banc.dites) == 1
        banc.atelier.statuts.clear()
        banc.atelier.panne.clear()
        await banc.dire("Où en est le toit ?")
        assert banc.etats[-1] == "reflechit"

    essai(scenario)


def test_un_arret_rate_n_empeche_pas_d_envoyer() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        banc.atelier.statuts["interrompre"] = 500
        await banc.dire("Et le mur ?")
        assert banc.atelier.actions == ["(interrompre)", "Et le mur ?"]
        assert banc.dites == ["C'est noté."], "le message attend que la réponse, tue, se finisse"
        banc.atelier.ecrire("le garage. Et le portail. ")
        banc.atelier.finir()
        banc.atelier.repondre("Le mur est droit.")
        await laisser_faire()
        assert banc.dites == ["C'est noté.", "Le mur est droit."]

    essai(scenario)


@pytest.mark.parametrize("pendant_l_arret", [True, False])
def test_un_arret_rate_ne_fait_ignorer_que_la_reponse_tue(pendant_l_arret: bool) -> None:
    async def scenario(banc) -> None:
        def continuer() -> None:
            banc.atelier.ecrire("le garage. ")
            banc.atelier.outil("Bash")
            banc.atelier.demander_l_accord("Bash", command="ls")

        await en_situation(banc, ecrit_sa_reponse)
        banc.atelier.statuts["interrompre"] = 503
        prendre = banc.atelier.handle_async_request

        async def travailler_encore(request):
            if pendant_l_arret and request.url.path.endswith("/interrompre"):
                continuer()
                await laisser_faire()
            return await prendre(request)

        banc.atelier.handle_async_request = travailler_encore
        await banc.dire("Et le mur ?")
        await laisser_faire()
        if not pendant_l_arret:
            continuer()
            await laisser_faire()
        assert banc.recus("accord_attendu") == [{"outil": "Bash", "objet": "ls"}]
        assert "J'ai besoin de votre accord, il est à l'écran : lancer une commande." in banc.dites
        assert "Et le garage." not in banc.dites
        assert banc.atelier.messages == ["Et le mur ?"]
        assert NOTE_EN_COURS in banc.atelier.notes[0], "il travaille encore"
        await banc.temps.avancer(10.0)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute", "l'accord attend la personne"

    essai(scenario)


def test_un_arret_rate_entre_deux_phrases_tait_la_suite() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est posé. Reste ")
        await laisser_faire()
        await banc.jouer(True)
        await banc.temps.avancer(1.0)
        await banc.jouer(False)
        banc.atelier.statuts["interrompre"] = 503
        await banc.dire("Et le mur ?")
        banc.atelier.ecrire("la cour. Et ")
        await laisser_faire()
        assert banc.dites == ["Il est posé.", "C'est noté."]

    essai(scenario)


def test_apres_deux_arrets_rates_une_phrase_coupee_n_est_pas_dite_entendue() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        await banc.jouer(True)
        banc.atelier.statuts["interrompre"] = 503
        await banc.dire("Et le mur ?")
        await banc.jouer(True)
        await banc.temps.avancer(1.5)  # « C'est noté. » joue plus longtemps que la phrase coupée
        await banc.dire("Stop.")
        assert "Reste la cour." not in banc.atelier.notes[1]
        assert "n'a peut-être pas entendu ta réponse" in banc.atelier.notes[1]

    essai(scenario)


def test_apres_un_arret_rate_la_phrase_suivante_en_redemande_un() -> None:
    async def scenario(banc) -> None:
        await en_situation(banc, ecrit_sa_reponse)
        banc.atelier.statuts["interrompre"] = 503
        await banc.dire("Et le mur ?")
        await banc.temps.avancer(5.0)
        banc.atelier.statuts.clear()
        await banc.dire("Stop.")
        assert banc.atelier.actions == ["(interrompre)", "Et le mur ?", "(interrompre)", "Stop."]

    essai(scenario)


@pytest.mark.parametrize("route", ["live", "message"])
@pytest.mark.parametrize("statut", [401, 403])
def test_acces_retire(route: str, statut: int) -> None:
    async def scenario(banc) -> None:
        banc.atelier.statuts[route] = statut
        if route == "live":
            banc.atelier.couper_la_ligne()
            await banc.temps.avancer(0.3)
            await laisser_faire()
        else:
            await banc.dire("Où en est le toit ?")
        assert banc.sortie.envois[-1] == (
            "erreur",
            {"code": "acces_retire", "phrase": "La conversation n'est plus accessible"},
        )
        assert banc.sortie.fin
        demandes = len(banc.atelier.requetes)
        await banc.temps.avancer(60.0)
        await banc.dire("Allô ?")
        assert len(banc.atelier.requetes) == demandes, "aucun nouvel essai"

    essai(scenario)


def test_acces_retire_ce_qui_attendait_d_etre_envoye_ne_part_pas() -> None:
    async def scenario(banc) -> None:
        banc.atelier.porte.clear()
        await banc.dire("Où en est le toit ?")
        await banc.dire("Et le mur ?")
        banc.atelier.statuts["live"] = 401
        banc.atelier.couper_la_ligne()
        await banc.temps.avancer(0.3)
        banc.atelier.porte.set()
        await laisser_faire()
        assert banc.sortie.fin
        assert banc.atelier.messages == ["Où en est le toit ?"]

    essai(scenario)


def test_une_panne_interne_met_fin_a_l_echange(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        async def message(type: str, **champs) -> None:
            if type == "vider":
                raise RuntimeError("phrase secrète")
            banc.sortie.envois.append((type, champs))

        await en_situation(banc, ecrit_sa_reponse)
        banc.sortie.message = message
        await banc.bruit()
        assert banc.sortie.envois[-1] == (
            "erreur",
            {"code": "interne", "phrase": "La voix a rencontré une erreur."},
        )
        assert banc.sortie.fin

    essai(scenario)
    assert "RuntimeError" in caplog.text and "secrète" not in caplog.text


def casser_l_ecoute(banc, moteur: str) -> None:
    def casse(*arguments):
        raise RuntimeError("phrase secrète")

    moteurs = banc.echange._oreille._moteurs
    if moteur == "detecteur":
        moteurs.detecteur.parole = casse
    else:
        moteurs.transcripteur.flux = casse


@pytest.mark.parametrize("mode", ["dictee", "conversation"])
@pytest.mark.parametrize("moteur", ["detecteur", "transcripteur"])
def test_une_ecoute_en_panne_met_fin_a_l_echange(mode: str, moteur: str, caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        casser_l_ecoute(banc, moteur)
        await banc.parler(40)
        assert banc.sortie.envois[-1] == (
            "erreur",
            {"code": "ecoute_en_panne", "phrase": "Je n'entends plus : continuez par écrit."},
        )
        assert len(banc.recus("erreur")) == 1
        assert banc.sortie.fin

    essai(scenario, mode=mode)
    assert "secrète" not in caplog.text


class VoixQuiEchoue(FauxVoix):
    def __init__(self, en_panne: bool) -> None:
        super().__init__()
        self.en_panne = en_panne

    async def dire(self, texte: str):
        raise RuntimeError("phrase secrète")
        yield b""


@pytest.mark.parametrize("en_panne", [True, False])
def test_une_voix_en_panne_se_dit_au_client(en_panne: bool) -> None:
    """Une synthèse ratée seule ne met fin à rien ; un programme qui ne démarre plus, si."""

    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.ecrire("Il est ", "posé. ", "Reste")
        await laisser_faire()
        assert banc.recus("texte")[-1] == {"qui": "assistant", "texte": "Il est posé.", "definitif": True}
        panne = {"code": "voix_en_panne", "phrase": "La voix ne répond plus : la réponse est à l'écran."}
        assert banc.recus("erreur") == ([panne] if en_panne else [])
        assert banc.sortie.fin is en_panne

    essai(scenario, voix=VoixQuiEchoue(en_panne))


@pytest.mark.parametrize("bloque", [True, False])
def test_un_client_qui_ne_lit_plus_ne_retient_pas_la_fin(bloque: bool) -> None:
    async def scenario(banc) -> None:
        async def empeche() -> None:
            if bloque:
                await asyncio.Event().wait()
            raise RuntimeError("envoi impossible")

        await en_situation(banc, ecrit_sa_reponse)
        banc.sortie.empeche = empeche
        banc.atelier.statuts["live"] = 401
        banc.atelier.couper_la_ligne()
        await banc.temps.avancer(0.3)
        await banc.temps.avancer(1.6)
        assert not banc.sortie.fin, "l'erreur a le temps de partir"
        await banc.temps.avancer(0.4)
        assert banc.sortie.fin

    essai(scenario)


# --- La lecture chez le client ---------------------------------------------------------------------------------------


def test_un_client_muet_ne_bloque_pas_l_echange() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        banc.atelier.repondre("Il est posé.")
        banc.atelier.finir()
        await laisser_faire()
        assert banc.etats[-1] == "parle"
        await banc.temps.avancer(3.1)
        await banc.se_taire(1)
        assert banc.etats[-1] == "ecoute"

    essai(scenario)


def test_appuyer_pour_parler() -> None:
    async def scenario(banc) -> None:
        banc.relecteur.textes.append("Où en est le toit ?")
        await banc.parler(20)
        await banc.echange.recevoir(contrat.FinDeParole())
        await banc.echange._oreille.attendre()
        await laisser_faire()
        assert banc.atelier.messages == ["Où en est le toit ?"]

    essai(scenario)


# --- La dictée -------------------------------------------------------------------------------------------------------


def test_la_dictee_ecrit_et_ne_dit_rien() -> None:
    async def scenario(banc) -> None:
        assert banc.etats == ["ecoute"]
        await banc.dire("Je voudrais savoir")
        await banc.dire("où en est le toit.")
        await banc.dire("Euh.")
        await banc.echange.recevoir(contrat.Couper())
        await banc.echange.recevoir(contrat.Joue(False, 0))
        await banc.temps.avancer(30.0)
        await laisser_faire()
        assert banc.recus("texte") == [
            {"qui": "vous", "texte": "Je voud", "definitif": False},
            {"qui": "vous", "texte": "Je voudrais savoir", "definitif": True},
            {"qui": "vous", "texte": "où en est le toit.", "definitif": True},
        ], "une reprise n'ajoute que sa suite : le début est déjà écrit"
        assert {type for type, _ in banc.sortie.envois} == {"etat", "texte"}
        assert banc.etats == ["ecoute"]
        assert banc.atelier.requetes == []

    essai(scenario, mode="dictee", flux=[(["Je voud"], "")])


@pytest.mark.parametrize("mode", ["dictee", "conversation"])
def test_un_provisoire_sans_suite_s_efface(mode: str) -> None:
    async def scenario(banc) -> None:
        await banc.bruit()
        provisoires = [champs["texte"] for champs in banc.recus("texte")]
        assert provisoires == ["Hm", ""]

    essai(scenario, mode=mode, flux=[(["Hm"], "")])


# --- La fin ----------------------------------------------------------------------------------------------------------


def test_journal_sans_texte(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        await banc.dire("Quel est le code secret ?")
        await banc.temps.avancer(0.68)  # une seconde après le dernier mot
        banc.atelier.repondre("Le code secret est bleu.")
        banc.atelier.finir()
        await laisser_faire()
        await banc.temps.avancer(5.0)
        await banc.dire("Et le secret du mur ?")
        await banc.temps.avancer(2.68)
        banc.atelier.demander_l_accord("Bash", command="ouvrir le secret")
        banc.atelier.rendre_la_decision("Bash")
        banc.atelier.repondre("Aucun secret.")
        banc.atelier.echouer("erreur secrète")
        await laisser_faire()
        banc.atelier.statuts["message"] = 500
        await banc.dire("Un secret raté.")

    with caplog.at_level(logging.DEBUG):
        essai(scenario)
    [ligne] = [r.getMessage() for r in caplog.records if "Échange fini" in r.getMessage()]
    assert "prises de parole : 3" in ligne
    assert "délai médian 2.0 s, le plus long 3.0 s" in ligne
    assert "secret" not in caplog.text.lower().replace("test_journal", "")
    assert ACCES not in caplog.text


def test_l_echange_derriere_le_serveur() -> None:
    """De bout en bout : le WebSocket, la séance, l'oreille, l'Atelier, la bouche."""
    atelier = FauxAtelier()
    moteurs = Moteurs(
        FauxTranscripteur(),
        FauxRelecteur("Où en est le toit ?"),
        FauxDetecteur(*[0.9] * 20),
        FauxFinDeTour(),
        VoixDUneSeconde(),
    )

    async def dormir(duree: float) -> None:
        if duree != 0.25:  # seule la reprise de la ligne aboutit : rien ne vient meubler l'attente
            await asyncio.Event().wait()

    def fabrique(ouverture, acces, sortie) -> Echange:
        return Echange(ouverture, acces, sortie, moteurs, Reglages(ADRESSE), transport=atelier, dormir=dormir)

    entetes = {"Authorization": "Bearer jeton", "X-Atelier-Acces": ACCES}
    with TestClient(serveur.creer(fabrique, "jeton")) as client:
        with client.websocket_connect("/echange", headers=entetes) as ws:
            ws.send_text(
                json.dumps({"type": "ouvrir", "mode": "conversation", "canal": "page", "cadence_sortie": 24000})
            )
            assert ws.receive_json() == {"type": "etat", "etat": "prepare"}
            assert ws.receive_json() == {"type": "etat", "etat": "ecoute"}
            ws.send_bytes(bytes(OCTETS_BLOC * 30))
            assert ws.receive_json() == {"type": "texte", "qui": "vous", "texte": "Où en est le toit ?", "definitif": True}
            assert ws.receive_json() == {"type": "etat", "etat": "reflechit"}
            client.portal.call(atelier.repondre, "Il est posé.")
            assert ws.receive_json()["texte"] == "Il est posé."
            assert ws.receive_json() == {"type": "etat", "etat": "parle"}
            son = b"".join(ws.receive_bytes()[4:] for _ in range(25))  # une seconde, en trames de 40 ms
            assert son.rstrip(b"\0").decode() == "Il est posé."
            atelier.statuts["live"] = 401
            client.portal.call(atelier.couper_la_ligne)
            assert ws.receive_json()["code"] == "acces_retire"
            assert ws.receive()["code"] == 1000
        assert not client.app.state.place.occupee


FIN_DE_LA_PHRASE = {"qui": "vous", "texte": "", "definitif": True}


@pytest.mark.parametrize(
    ("dite", "attendus"),
    [
        ("Je voudrais savoir", [{"qui": "vous", "texte": "Je voudrais savoir", "definitif": True}]),
        (None, []),
        ("Euh.", [{"qui": "vous", "texte": "", "definitif": False}]),
    ],
    ids=["phrase en cours", "silence", "hésitation"],
)
def test_la_fin_de_parole_finit_la_phrase_dictee_et_le_dit_toujours(dite: str | None, attendus: list[dict]) -> None:
    async def scenario(banc) -> None:
        provisoires = 0
        if dite is None:
            await banc.se_taire(5)
        else:
            banc.relecteur.textes.append(dite)
            await banc.parler(20)
            provisoires = 1
        assert len(banc.recus("texte")) == provisoires
        await banc.echange.recevoir(contrat.FinDeParole())
        await banc.echange._oreille.attendre()
        await laisser_faire()
        assert banc.recus("texte")[provisoires:] == [*attendus, FIN_DE_LA_PHRASE]

    essai(scenario, mode="dictee", flux=[(["Je voud"], "")])


def test_la_fin_de_parole_ne_dit_rien_de_plus_en_conversation() -> None:
    async def scenario(banc) -> None:
        await banc.echange.recevoir(contrat.FinDeParole())
        await banc.dire("Où en est le toit ?")
        await banc.echange.recevoir(contrat.FinDeParole())
        await banc.echange._oreille.attendre()
        await laisser_faire()
        assert banc.recus("texte") == [{"qui": "vous", "texte": "Où en est le toit ?", "definitif": True}]

    essai(scenario)


# --- Au téléphone ----------------------------------------------------------------------------------------------------

ACCUEIL = "Bonjour, je suis l'assistant de l'Atelier, une intelligence artificielle."


def test_l_accueil_et_la_fin_qui_approche_se_disent() -> None:
    async def scenario(banc) -> None:
        banc.echange.accueillir()
        await laisser_faire()
        assert banc.dites == [ACCUEIL] and banc.etats[-1] == "parle"
        banc.echange.prevenir_de_la_fin()
        await laisser_faire()
        assert banc.dites == [ACCUEIL, "Il nous reste une minute."]
        assert banc.atelier.messages == []

    essai(scenario, canal="telephone")


def test_un_allo_redit_l_accueil_une_fois_puis_part_a_l_agent() -> None:
    async def scenario(banc) -> None:
        banc.echange.accueillir()
        await laisser_faire()
        await banc.dire("Allô ?")  # assez long pour couper l'accueil
        assert banc.dites == [ACCUEIL, ACCUEIL] and banc.atelier.messages == []
        await banc.dire("Allô, oui.")
        assert banc.dites == [ACCUEIL, ACCUEIL] and banc.atelier.messages == ["Allô, oui."]

    essai(scenario, canal="telephone")


def test_un_allo_bref_laisse_finir_l_accueil() -> None:
    async def scenario(banc) -> None:
        banc.echange.accueillir()
        await laisser_faire()
        await banc.jouer(True)
        await banc.dire("Allô ?", 5)
        assert banc.dites == [ACCUEIL] and banc.recus("vider") == []
        await banc.temps.avancer(2.0)
        await banc.jouer(False)
        await banc.dire("Allô ?", 5)
        assert banc.dites == [ACCUEIL, ACCUEIL], "il lui reste une redite"
        assert banc.atelier.messages == []

    essai(scenario, canal="telephone")


def test_un_accueil_retenu_ne_se_dit_qu_une_fois() -> None:
    async def scenario(banc) -> None:
        banc.relecteur.textes.append("Allô ?")
        await banc.parler()
        banc.echange.accueillir()
        await laisser_faire()
        assert banc.dites == []
        await banc.se_taire()
        assert banc.dites == [ACCUEIL] and banc.atelier.messages == []

    essai(scenario, canal="telephone")


def test_l_accueil_redit_prend_la_place_de_ce_qui_se_disait() -> None:
    async def scenario(banc) -> None:
        banc.echange.accueillir()
        await laisser_faire()
        await banc.dire("Я не понимаю")  # incompris, et l'accueil est coupé
        assert banc.dites[-1] == "Pardon, je n'ai pas compris."
        await banc.jouer(True)
        vides = len(banc.recus("vider"))
        await banc.dire("Allô ?", 5)
        assert banc.dites[-1] == ACCUEIL and len(banc.recus("vider")) == vides + 1

    essai(scenario, canal="telephone")


def test_apres_un_premier_message_un_allo_part_a_l_agent() -> None:
    async def scenario(banc) -> None:
        banc.echange.accueillir()
        await laisser_faire()
        await banc.dire("Où en est le toit ?")
        await banc.dire("Allô ?")
        assert "Allô ?" in banc.atelier.messages[-1] and len(banc.atelier.messages) == 2
        assert banc.dites.count(ACCUEIL) == 1

    essai(scenario, canal="telephone")


def test_sans_accueil_un_allo_est_un_message() -> None:
    async def scenario(banc) -> None:
        await banc.dire("Allô ?")
        assert banc.atelier.messages == ["Allô ?"] and banc.dites == []

    essai(scenario)


@pytest.mark.parametrize("canal, debut", [("telephone", "Reçu au téléphone :"), ("page", "Reçu à la voix :")])
def test_la_note_dit_le_telephone(canal: str, debut: str) -> None:
    async def scenario(banc) -> None:
        await banc.dire("Où en est le toit ?")
        assert debut in banc.atelier.notes[0]

    essai(scenario, canal=canal)
