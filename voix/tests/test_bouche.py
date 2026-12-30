"""La bouche : dire les phrases en flux, et savoir se taire. Le dosage des liaisons et des étapes.

La voix est fausse et le son porte le texte de sa phrase : on sait ce qui est parti, et sous quelle génération.
Rien n'attend pour de vrai : on rend la main à la boucle, et une porte fermée tient l'envoi en cours.
"""

from __future__ import annotations

import asyncio
import logging
import time

import pytest

from atelier_voix.bouche import Bouche
from atelier_voix.liaisons import Dosage
from atelier_voix.moteurs.base import CADENCE_VOIX
from atelier_voix.moteurs.faux import FauxVoix


class VoixDuTexte(FauxVoix):
    """`morceaux` fois le texte.

    Une phrase de `bloquees` s'arrête après son premier morceau et n'en sort plus. Une phrase de `retenues`
    ne commence qu'à `lacher`. Annulée, la voix met `lenteur_s` à céder. Un morceau dure au moins `duree_s`.
    """

    def __init__(
        self, morceaux: int = 2, *, echecs=(), bloquees=(), retenues=(), lenteur_s: float = 0.0, duree_s=0.0
    ) -> None:
        super().__init__(*[b""] * morceaux, echecs=echecs)
        self.bloquees = set(bloquees)
        self.retenues = set(retenues)
        self.lacher = asyncio.Event()
        self.lenteur_s = lenteur_s
        self.taille = round(duree_s * CADENCE_VOIX) * 2
        self.annulees: list[str] = []

    async def dire(self, texte: str):
        try:
            if texte in self.retenues:
                await self.lacher.wait()
            async for _ in super().dire(texte):
                yield texte.encode().ljust(self.taille, b"\0")
                if texte in self.bloquees:
                    await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.annulees.append(texte)
            if self.lenteur_s:
                await asyncio.sleep(self.lenteur_s)
            raise


class FausseSortie:
    """Garde ce qui part. Porte fermée, `son` ne rend pas la main ; `porte_message` retient les messages."""

    def __init__(self) -> None:
        self.envois: list[tuple] = []
        self.instants: list[float] = []
        self.porte = asyncio.Event()
        self.porte.set()
        self.porte_message = asyncio.Event()
        self.porte_message.set()
        self.message_en_panne = False

    async def message(self, type: str, **champs) -> None:
        if self.message_en_panne:
            raise RuntimeError("envoi impossible")
        await self.porte_message.wait()
        self.envois.append((type, champs["generation"]))
        self.instants.append(time.perf_counter())

    async def son(self, generation: int, pcm: bytes) -> None:
        self.envois.append(("son", generation, pcm.decode().rstrip("\0")))
        self.instants.append(time.perf_counter())
        await self.porte.wait()

    async def terminer(self) -> None:
        raise AssertionError("la bouche ne met pas fin à l'échange")


class Horloge:
    def __init__(self) -> None:
        self.instant = 100.0

    def __call__(self) -> float:
        return self.instant


def dites(bouche: Bouche) -> list[str]:
    return [dite.texte for dite in bouche.dit]


def son(generation: int, texte: str) -> tuple:
    return ("son", generation, texte)


async def laisser_faire() -> None:
    """Rend la main assez longtemps pour que tout ce qui peut avancer avance."""
    for _ in range(100):
        await asyncio.sleep(0)


def essai(scenario, voix: FauxVoix | None = None, horloge: Horloge | None = None) -> None:
    """Joue un scénario, ferme la bouche, et vérifie qu'aucune tâche ne reste."""

    async def jouer() -> None:
        sortie = FausseSortie()
        moteur = voix or VoixDuTexte()
        bouche = Bouche(moteur, sortie, horloge=horloge or Horloge())
        try:
            await asyncio.wait_for(scenario(bouche, moteur, sortie), 5)
        finally:
            await bouche.fermer()
        assert asyncio.all_tasks() == {asyncio.current_task()}

    asyncio.run(jouer())


# --- Dire ------------------------------------------------------------------------------------------------------------


def test_les_phrases_sortent_dans_l_ordre() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Un.", "reponse")
        bouche.dire("Deux.", "annonce")
        await laisser_faire()
        assert sortie.envois == [son(0, "Un."), son(0, "Un."), son(0, "Deux."), son(0, "Deux.")]
        assert dites(bouche) == ["Un.", "Deux."]

    essai(scenario)


def test_dit_ne_porte_que_le_son_parti() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        sortie.porte.clear()
        bouche.dire("Un.", "reponse")
        bouche.dire("Deux.", "reponse")
        await laisser_faire()
        assert dites(bouche) == []
        sortie.porte.set()
        await laisser_faire()
        assert dites(bouche) == ["Un.", "Deux."]

    essai(scenario)


def test_le_meublage_n_est_pas_dans_dit() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        bouche.dire("Je lis un fichier.", "etape")
        bouche.dire("Le toit est plat.", "reponse")
        await laisser_faire()
        assert dites(bouche) == ["Le toit est plat."]

    essai(scenario)


def test_la_suivante_se_prepare_pendant_la_precedente() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        sortie.porte.clear()
        for texte in ("Un.", "Deux.", "Trois."):
            bouche.dire(texte, "reponse")
        await laisser_faire()
        assert sortie.envois == [son(0, "Un.")], "la première est encore en cours d'envoi"
        assert voix.demandees == ["Un.", "Deux."], "la suivante se fabrique, pas celle d'après"
        assert "Deux." in voix.finies

    essai(scenario)


def test_une_synthese_qui_echoue_n_arrete_pas_les_suivantes(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(bouche, voix, sortie) -> None:
        for texte in ("Un.", "Phrase secrète.", "Trois."):
            bouche.dire(texte, "reponse")
        await laisser_faire()
        assert dites(bouche) == ["Un.", "Trois."]
        bouche.joue(False, 0)
        assert not bouche.parle, "la phrase en échec ne reste pas en file"

    with caplog.at_level(logging.DEBUG):
        essai(scenario, VoixDuTexte(echecs={"Phrase secrète."}))
    assert "RuntimeError" in caplog.text
    assert "secrète" not in caplog.text
    assert "synthèse impossible" not in caplog.text


# --- Parle -----------------------------------------------------------------------------------------------------------


def test_parle_tant_qu_une_phrase_attend_ou_se_joue_chez_le_client() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        assert not bouche.parle
        bouche.dire("Un.", "reponse")
        assert bouche.parle, "elle attend"
        bouche.joue(True, 0)
        await laisser_faire()
        assert bouche.parle, "tout est parti, le client joue encore"
        bouche.joue(False, 0)
        assert not bouche.parle

    essai(scenario)


def test_parle_entre_la_derniere_trame_et_le_debut_de_lecture() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Un.", "reponse")
        await laisser_faire()
        assert bouche.parle, "le son est chez le client, qui n'a encore rien dit"
        bouche.joue(True, 0)
        bouche.joue(False, 0)
        assert not bouche.parle
        bouche.dire("Deux.", "reponse")
        await laisser_faire()
        await bouche.fermer()
        assert not bouche.parle

    essai(scenario)


def test_un_joue_en_retard_ne_touche_pas_la_generation_courante() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        await bouche.couper("tout")
        bouche.joue(True, 0)
        assert not bouche.parle
        bouche.joue(True, 1)
        bouche.joue(False, 0)
        assert bouche.parle

    essai(scenario)


def test_un_client_muet_ne_fait_pas_parler_la_bouche_sans_fin() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Un.", "reponse")
        bouche.dire("Deux.", "reponse")
        await laisser_faire()
        horloge.instant += 3.9
        assert bouche.parle, "deux secondes de son, et de quoi absorber le réseau"
        horloge.instant += 0.2
        assert not bouche.parle and not bouche.repond

        bouche.dire("Voyons ça.", "liaison")
        await laisser_faire()
        await bouche.couper("meublage")
        assert sortie.envois[-1] == ("vider", 1), "l'ancienne réponse ne compte plus"

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


def test_une_fin_de_lecture_en_retard_ne_fait_pas_oublier_la_reponse_en_route() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        await laisser_faire()
        horloge.instant += 1.0
        bouche.dire("Le toit est plat.", "reponse")
        await laisser_faire()
        horloge.instant += 0.2
        bouche.joue(False, 0)  # parti du client avant que la réponse ne lui arrive
        assert bouche.parle and bouche.repond
        horloge.instant += 0.8
        bouche.joue(False, 0)
        assert not bouche.parle

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


def test_repond_ne_compte_pas_le_meublage() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        await laisser_faire()
        assert bouche.parle and not bouche.repond
        bouche.dire("Le toit est plat.", "reponse")
        assert bouche.repond

    essai(scenario)


def test_repond_ne_compte_pas_une_annonce() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("C'est noté.", "annonce")
        await laisser_faire()
        assert bouche.annonce and not bouche.repond
        bouche.dire("Le toit est plat.", "reponse")
        assert bouche.annonce and bouche.repond
        await bouche.couper("tout")
        assert not bouche.annonce and not bouche.repond

    essai(scenario)


def test_une_reponse_surement_finie_ne_compte_plus_quand_la_suite_se_joue() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Le toit est plat.", "reponse")
        bouche.dire("Voyons ça.", "liaison")
        await laisser_faire()
        bouche.joue(True, 0)
        horloge.instant += 0.9
        assert bouche.repond
        horloge.instant += 0.2
        assert bouche.parle and not bouche.repond
        await bouche.couper("meublage")
        assert sortie.envois[-1] == ("vider", 1), "il ne restait que la liaison à taire"
        assert bouche.entendu() == "Le toit est plat.", "la coupure ne fait pas oublier ce qui a été entendu"

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


@pytest.mark.parametrize(("genre", "vide"), [("liaison", True), ("reponse", False)])
def test_ce_que_le_client_joue_encore_apres_sa_duree(genre, vide: bool) -> None:
    """Le client a pris du retard : une liaison se vide encore, la fin d'une réponse ne se perd pas pour autant."""
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", genre)
        await laisser_faire()
        bouche.joue(True, 0)
        horloge.instant += 1.5
        assert bouche.parle
        await bouche.couper("meublage")
        assert (("vider", 1) in sortie.envois) is vide

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


def test_une_phrase_videe_n_est_jamais_entendue() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Le toit est plat.", "reponse")
        await laisser_faire()
        bouche.joue(True, 0)
        horloge.instant += 0.5
        await bouche.couper("tout")
        bouche.dire("C'est noté.", "annonce")
        await laisser_faire()
        bouche.joue(True, 1)
        horloge.instant += 1.5
        assert bouche.entendu() == ""
        bouche.joue(False, 1)
        assert bouche.entendu() == ""

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


def test_entendu_ne_promet_que_les_phrases_surement_finies() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        assert bouche.entendu() is None
        bouche.dire("J'ai besoin de votre accord.", "annonce")
        await laisser_faire()
        assert bouche.entendu() is None, "aucune réponse n'est en cause"
        for texte in ("Un.", "Deux.", "Trois."):
            bouche.dire(texte, "reponse")
        assert bouche.entendu() == ""
        await laisser_faire()
        assert dites(bouche)[1:] == ["Un.", "Deux.", "Trois."], "tout est déjà parti"
        horloge.instant += 0.5
        bouche.joue(True, 0)
        horloge.instant += 1.9  # l'annonce est finie, « Un. » ne l'est pas tout à fait
        assert bouche.entendu() == ""
        horloge.instant += 0.2
        assert bouche.entendu() == "Un."
        horloge.instant += 1.0
        assert bouche.entendu() == "Deux."

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


def test_entendu_ne_promet_pas_une_phrase_dont_le_son_se_fabrique_encore() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Un.", "reponse")
        await laisser_faire()
        bouche.joue(True, 0)
        horloge.instant += 1.5
        assert bouche.entendu() == ""
        bouche.joue(False, 0)  # à court de son
        assert bouche.entendu() == ""

    essai(scenario, VoixDuTexte(2, bloquees={"Un."}, duree_s=1.0), horloge)


def test_entendu_ne_promet_rien_d_un_client_qui_ne_dit_pas_jouer() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Un.", "reponse")
        await laisser_faire()
        horloge.instant += 1.5
        assert bouche.entendu() == ""
        bouche.joue(False, 0)
        assert bouche.entendu() == "Un.", "il dit avoir fini"

    essai(scenario, VoixDuTexte(1, duree_s=1.0), horloge)


# --- Se taire --------------------------------------------------------------------------------------------------------


def test_couper_tout() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        au_depart = asyncio.all_tasks()
        sortie.porte.clear()
        for texte in ("Un.", "Deux.", "Trois."):
            bouche.dire(texte, "reponse")
        bouche.joue(True, 0)
        await laisser_faire()

        debut = time.perf_counter()
        await bouche.couper("tout")
        assert sortie.envois == [son(0, "Un."), ("vider", 1)]
        assert sortie.instants[-1] - debut < 0.05
        assert voix.annulees == ["Deux."], "la synthèse en cours est annulée"
        assert asyncio.all_tasks() == au_depart
        assert not bouche.parle

        sortie.porte.set()
        await laisser_faire()
        assert sortie.envois == [son(0, "Un."), ("vider", 1)], "plus rien de l'ancienne génération"
        assert voix.demandees == ["Un.", "Deux."]

        bouche.dire("Quatre.", "reponse")
        await laisser_faire()
        assert sortie.envois[2:] == [son(1, "Quatre."), son(1, "Quatre.")]

    essai(scenario, VoixDuTexte(bloquees={"Deux."}))


def test_vider_part_sans_attendre_qu_une_voix_lente_cede() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        au_depart = asyncio.all_tasks()
        sortie.porte.clear()
        bouche.dire("Un.", "reponse")
        bouche.dire("Deux.", "reponse")
        await laisser_faire()

        debut = time.perf_counter()
        await bouche.couper("tout")
        assert sortie.envois[-1] == ("vider", 1)
        assert sortie.instants[-1] - debut < 0.05
        assert time.perf_counter() - debut >= 0.09, "couper attend pourtant que la voix ait cédé"
        assert asyncio.all_tasks() == au_depart

    essai(scenario, VoixDuTexte(bloquees={"Deux."}, lenteur_s=0.1))


def test_vider_part_avant_tout_son_de_sa_generation() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        bouche.dire("Le toit est plat.", "reponse")
        await laisser_faire()

        sortie.porte_message.clear()
        coupe = asyncio.create_task(bouche.couper("meublage"))
        await laisser_faire()
        voix.lacher.set()
        await laisser_faire()
        assert sortie.envois == [son(0, "Voyons ça.")] * 2, "le son de la réponse attend « vider »"
        sortie.porte_message.set()
        await coupe
        await laisser_faire()
        assert sortie.envois[2:] == [("vider", 1)] + [son(1, "Le toit est plat.")] * 2

    essai(scenario, VoixDuTexte(retenues={"Le toit est plat."}))


def test_couper_annulee_envoie_quand_meme_vider_puis_la_reponse() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        sortie.porte.clear()
        bouche.dire("Voyons ça.", "liaison")
        bouche.dire("Le toit est plat.", "reponse")
        await laisser_faire()

        sortie.porte_message.clear()
        coupe = asyncio.create_task(bouche.couper("meublage"))
        await laisser_faire()
        coupe.cancel()
        await asyncio.wait([coupe])
        assert coupe.cancelled()

        sortie.porte.set()
        sortie.porte_message.set()
        await laisser_faire()
        assert sortie.envois[1:] == [("vider", 1)] + [son(1, "Le toit est plat.")] * 2

    essai(scenario)


def test_un_vider_qui_echoue_n_arrete_pas_la_reponse() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        sortie.porte.clear()
        bouche.dire("Voyons ça.", "liaison")
        bouche.dire("Le toit est plat.", "reponse")
        await laisser_faire()

        sortie.message_en_panne = True
        with pytest.raises(RuntimeError):
            await bouche.couper("meublage")
        sortie.porte.set()
        await laisser_faire()
        assert sortie.envois[1:] == [son(1, "Le toit est plat.")] * 2

    essai(scenario)


def test_fermer_attend_ce_qu_une_coupe_annulee_a_laisse() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        au_depart = asyncio.all_tasks()
        sortie.porte.clear()
        bouche.dire("Un.", "reponse")
        bouche.dire("Deux.", "reponse")
        await laisser_faire()

        sortie.porte_message.clear()
        coupe = asyncio.create_task(bouche.couper("tout"))
        await laisser_faire()
        coupe.cancel()
        await asyncio.wait([coupe])
        await bouche.fermer()
        assert asyncio.all_tasks() == au_depart

    essai(scenario, VoixDuTexte(bloquees={"Deux."}, lenteur_s=0.02))


def test_fermer_attend_tous_les_vider_de_coupes_rapprochees() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        au_depart = asyncio.all_tasks()
        sortie.porte_message.clear()
        coupes = [asyncio.create_task(bouche.couper("tout")) for _ in range(2)]
        await laisser_faire()
        for coupe in coupes:
            coupe.cancel()
        await asyncio.wait(coupes)
        await bouche.fermer()
        assert asyncio.all_tasks() == au_depart

    essai(scenario)


def test_le_son_attend_tous_les_vider_de_coupes_rapprochees() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        portes = [asyncio.Event(), asyncio.Event()]

        async def message(type: str, **champs) -> None:
            await portes[champs["generation"] - 1].wait()
            sortie.envois.append((type, champs["generation"]))

        sortie.message = message
        coupes = [asyncio.create_task(bouche.couper("tout")) for _ in range(2)]
        await laisser_faire()
        bouche.dire("Un.", "reponse")
        portes[1].set()
        await laisser_faire()
        assert sortie.envois == [("vider", 2)]
        portes[0].set()
        await asyncio.wait(coupes)
        await laisser_faire()
        assert sortie.envois == [("vider", 2), ("vider", 1), son(2, "Un."), son(2, "Un.")]

    essai(scenario)


def test_chaque_coupe_de_tout_ouvre_une_generation() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        await bouche.couper("tout")
        await bouche.couper("tout")
        assert sortie.envois == [("vider", 1), ("vider", 2)]

    essai(scenario)


@pytest.mark.parametrize("genre", ["liaison", "etape"])
def test_couper_le_meublage_ne_tait_pas_la_reponse(genre: str) -> None:
    async def scenario(bouche, voix, sortie) -> None:
        sortie.porte.clear()
        bouche.dire("Voyons ça.", genre)
        await laisser_faire()

        await bouche.couper("meublage")
        assert sortie.envois == [son(0, "Voyons ça."), ("vider", 1)]
        assert not bouche.parle
        bouche.dire("Le toit est plat.", "reponse")
        sortie.porte.set()
        await laisser_faire()
        assert sortie.envois[2:] == [son(1, "Le toit est plat.")] * 2

    essai(scenario)


def test_couper_le_meublage_garde_la_reponse_deja_en_file() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        sortie.porte.clear()
        bouche.dire("Voyons ça.", "liaison")
        bouche.dire("Le toit est plat.", "reponse")
        bouche.dire("Je lis un fichier.", "etape")
        bouche.dire("Et gris.", "reponse")
        await laisser_faire()

        await bouche.couper("meublage")
        sortie.porte.set()
        await laisser_faire()
        assert sortie.envois[1:] == [("vider", 1)] + [son(1, "Le toit est plat.")] * 2 + [son(1, "Et gris.")] * 2
        assert dites(bouche) == ["Le toit est plat.", "Et gris."]

    essai(scenario)


def test_une_liaison_partie_mais_encore_jouee_est_videe() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        bouche.joue(True, 0)
        await laisser_faire()
        await bouche.couper("meublage")
        assert sortie.envois[-1] == ("vider", 1)
        assert not bouche.parle

    essai(scenario)


def test_une_liaison_deja_entendue_ne_fait_rien_vider() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        await laisser_faire()
        bouche.joue(False, 0)
        await bouche.couper("meublage")
        assert ("vider", 1) not in sortie.envois

    essai(scenario)


def test_une_liaison_dont_le_client_n_a_rien_dit_ne_se_vide_plus() -> None:
    horloge = Horloge()

    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        await laisser_faire()
        horloge.instant += 5.0
        await bouche.couper("meublage")
        assert ("vider", 1) not in sortie.envois

    essai(scenario, horloge=horloge)


def test_couper_le_meublage_ne_vide_pas_la_reponse_qui_sort() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        bouche.dire("Voyons ça.", "liaison")
        bouche.dire("Le toit est plat.", "reponse")
        bouche.joue(True, 0)
        await laisser_faire()
        sortie.porte.clear()
        bouche.dire("Je lis un fichier.", "etape")
        bouche.dire("Et gris.", "reponse")
        await laisser_faire()

        await bouche.couper("meublage")
        assert bouche.parle
        sortie.porte.set()
        await laisser_faire()
        assert ("vider", 1) not in sortie.envois
        assert sortie.envois.count(son(0, "Je lis un fichier.")) == 1, "son envoi s'arrête là"
        assert sortie.envois[-2:] == [son(0, "Et gris.")] * 2

    essai(scenario)


def test_fermer_jette_tout_et_ne_dit_plus_rien() -> None:
    async def scenario(bouche, voix, sortie) -> None:
        au_depart = asyncio.all_tasks()
        sortie.porte.clear()
        bouche.dire("Un.", "reponse")
        bouche.dire("Deux.", "reponse")
        await laisser_faire()

        await bouche.fermer()
        assert voix.annulees == ["Deux."]
        assert asyncio.all_tasks() == au_depart
        bouche.dire("Trois.", "reponse")
        await laisser_faire()
        assert sortie.envois == [son(0, "Un.")]
        assert not bouche.parle

    essai(scenario, VoixDuTexte(bloquees={"Deux."}))


# --- Le dosage -------------------------------------------------------------------------------------------------------


def test_jamais_deux_liaisons_de_suite_ni_la_meme_deux_fois() -> None:
    dosage = Dosage(Horloge())
    liaisons = []
    for _ in range(4):
        liaisons.append(dosage.liaison())
        assert dosage.liaison() is None
        dosage.reponse_dite()
    assert all(liaisons)
    assert all(avant != apres for avant, apres in zip(liaisons, liaisons[1:]))


def test_une_etape_dite_permet_une_nouvelle_liaison() -> None:
    horloge = Horloge()
    dosage = Dosage(horloge)
    premiere = dosage.liaison()
    assert dosage.etape("Read")
    seconde = dosage.liaison()
    assert seconde and seconde != premiere
    assert dosage.etape("Read") is None, "trop tôt"
    assert dosage.liaison() is None, "une étape tue ne compte pas"


def test_une_etape_toutes_les_15_s_au_plus() -> None:
    horloge = Horloge()
    dosage = Dosage(horloge)
    assert dosage.etape("Bash") == "Je lance une commande."
    horloge.instant += 14.75
    assert dosage.etape("Read") is None
    horloge.instant += 0.25
    assert dosage.etape("Read") == "Je lis un fichier."


@pytest.mark.parametrize(
    ("outil", "phrase"),
    [
        ("Grep", "Je cherche dans les fichiers."),
        ("Edit", "Je modifie un fichier."),
        ("WebSearch", "Je cherche sur le web."),
        ("Agent", "Je confie une partie du travail."),
        ("mcp__atelier__atelier_montrer", "J'utilise un outil."),
        ("", "J'utilise un outil."),
    ],
)
def test_une_etape_est_dite_sans_le_nom_de_l_outil(outil: str, phrase: str) -> None:
    assert Dosage(Horloge()).etape(outil) == phrase
