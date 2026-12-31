"""L'oreille : détecter la parole, décider que la phrase est finie, fixer son texte.

Le son est fait de blocs de 32 ms. Le détecteur de l'essai dit, bloc par bloc, lequel est de la parole :
les durées sont donc exactes, et rien n'attend pour de vrai.
"""

from __future__ import annotations

import asyncio
import collections
import logging
import threading

import pytest

from atelier_voix.ecoute import (
    EcouteEnPanne,
    Oreille,
    PhraseFinie,
    PhraseIncomprise,
    PhraseReprise,
    Provisoire,
    Reglages,
    VoixNette,
    VoixPerdue,
    VoixPresente,
)
from atelier_voix.moteurs.base import OCTETS_BLOC, Moteurs
from atelier_voix.moteurs.faux import (
    FauxDetecteur,
    FauxFinDeTour,
    FauxFlux,
    FauxRelecteur,
    FauxTranscripteur,
    FauxVoix,
)

PAROLE, SILENCE = 0.9, 0.0
# Durées en blocs : 10 = 0,32 s ; 25 = 0,8 s ; 38 = 1,216 s.
UNE_SECONDE_DEUX = 38


def son(numero: int) -> bytes:
    """Un bloc qui porte son numéro : on sait ensuite ce qu'un moteur a reçu."""
    return numero.to_bytes(2, "little") * (OCTETS_BLOC // 2)


def numeros(pcm: bytes) -> list[int]:
    return [int.from_bytes(pcm[i : i + 2], "little") for i in range(0, len(pcm), OCTETS_BLOC)]


class Banc:
    """Une oreille sur de faux moteurs. L'horloge de l'essai vaut le numéro du dernier bloc donné."""

    def __init__(self, *, relecture=(), flux=(), tour=(), tour_defaut=1.0, reglages=Reglages(), **moteurs) -> None:
        self.detecteur = moteurs.get("detecteur") or FauxDetecteur()
        self.transcripteur = moteurs.get("transcripteur") or FauxTranscripteur(*flux)
        self.relecteur = moteurs.get("relecteur") or FauxRelecteur(*relecture)
        self.tour = moteurs.get("fin_de_tour") or FauxFinDeTour(*tour, defaut=tour_defaut)
        self.numero = 0
        self.evenements: list = []
        self.oreille = Oreille(
            Moteurs(self.transcripteur, self.relecteur, self.detecteur, self.tour, FauxVoix()),
            reglages,
            moteurs.get("sortie") or self.sortie,
            horloge=lambda: float(self.numero),
        )

    async def sortie(self, evenement) -> None:
        self.evenements.append(evenement)

    async def donner(self, probabilite: float, blocs: int) -> None:
        for _ in range(blocs):
            self.numero += 1
            self.detecteur.probabilites.append(probabilite)
            await self.oreille.ajouter(son(self.numero))
            await self.oreille.attendre()

    async def parler(self, blocs: int = 20) -> None:
        await self.donner(PAROLE, blocs)

    async def taire(self, blocs: int = 10) -> None:
        await self.donner(SILENCE, blocs)

    def de(self, *types) -> list:
        return [e for e in self.evenements if isinstance(e, types)]

    def phrases(self) -> list:
        return self.de(PhraseFinie, PhraseReprise, PhraseIncomprise)


def essai(scenario):
    """Joue un scénario asynchrone et ferme l'oreille."""

    async def jouer():
        banc: list[Banc] = []

        def creer(**options) -> Banc:
            banc.append(Banc(**options))
            return banc[-1]

        try:
            await asyncio.wait_for(scenario(creer), 30)
        finally:
            for b in banc:
                await b.oreille.fermer()

    asyncio.run(jouer())


# --- La fin de la phrase ---------------------------------------------------------------------------------------------


def test_fin_de_phrase_silence_court_et_tour_fini():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(9)
        assert banc.phrases() == []
        await banc.taire(1)
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]

    essai(scenario)


def test_fin_de_phrase_en_suspens_attend_le_silence_long():
    async def scenario(creer):
        banc = creer(flux=[(["Je pars parce que"], "")], relecture=["Je pars parce que"])
        await banc.parler()
        await banc.taire(UNE_SECONDE_DEUX - 1)
        assert banc.phrases() == []
        await banc.taire(1)
        assert [p.texte for p in banc.phrases()] == ["Je pars parce que"]

    essai(scenario)


class FluxCompte(FauxFlux):
    """Un flux qui compte ses clôtures."""

    clos = 0

    def finir(self) -> str:
        self.clos += 1
        return super().finir()


class TranscripteurCompte(FauxTranscripteur):
    def __init__(self, provisoires=(), final="") -> None:
        super().__init__()
        self.scenario = (provisoires, final)

    def flux(self) -> FauxFlux:
        self.ouverts.append(FluxCompte(*self.scenario))
        return self.ouverts[-1]


def test_le_suspens_se_juge_sur_le_texte_relu():
    async def scenario(creer):
        # Le texte au fil de la parole a du retard : « parce que » ne se lit que dans la relecture.
        banc = creer(transcripteur=TranscripteurCompte(["Je pars"]), relecture=["Je pars parce que"])
        await banc.parler()
        await banc.taire(10)
        assert banc.phrases() == []
        await banc.taire(UNE_SECONDE_DEUX - 10)
        assert [p.texte for p in banc.phrases()] == ["Je pars parce que"]
        assert len(banc.relecteur.recus) == 1

    essai(scenario)


def test_une_bonne_relecture_ne_vide_ni_ne_clot_le_flux():
    async def scenario(creer):
        banc = creer(transcripteur=TranscripteurCompte(["ouvre"]), relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire()
        flux = banc.transcripteur.ouverts[0]
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]
        assert (len(flux.recu), flux.clos) == (30 * OCTETS_BLOC, 0)

    essai(scenario)


@pytest.mark.parametrize("relectures", [[""], ["Стоп", "Стоп", "Стоп"]])
def test_une_relecture_vide_ou_etrangere_et_courte_vide_le_flux(relectures):
    async def scenario(creer):
        banc = creer(transcripteur=TranscripteurCompte(["ouvre"], "ouvre la porte"), relecture=relectures)
        await banc.parler(12)
        await banc.taire()
        flux = banc.transcripteur.ouverts[0]
        assert banc.phrases() == [PhraseFinie("ouvre la porte", 12.0)]
        assert (len(flux.recu), flux.clos) == (22 * OCTETS_BLOC + 19200, 1)

    essai(scenario)


def test_tour_jamais_fini_conclut_au_silence_long():
    async def scenario(creer):
        banc = creer(tour_defaut=0.0, relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(UNE_SECONDE_DEUX - 1)
        assert banc.phrases() == []
        # Le tour est redemandé toutes les 0,3 s de silence, pas à chaque bloc.
        assert len(banc.tour.recus) == 3
        await banc.taire(1)
        assert [p.texte for p in banc.phrases()] == ["Ouvre le fichier."]

    essai(scenario)


def test_la_parole_qui_revient_remet_le_silence_a_zero():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(8)
        await banc.parler(1)
        await banc.taire(9)
        assert banc.phrases() == []
        await banc.taire(1)
        assert [p.fin for p in banc.phrases()] == [29.0]

    essai(scenario)


# --- Le texte --------------------------------------------------------------------------------------------------------


def test_le_texte_provisoire_sort_quand_il_change():
    async def scenario(creer):
        banc = creer(flux=[(["ouvre", "ouvre", "ouvre le"], "")], relecture=["Ouvre le fichier."])
        await banc.parler()
        assert banc.de(Provisoire) == [Provisoire("ouvre"), Provisoire("ouvre le")]

    essai(scenario)


def test_le_texte_final_vient_de_la_relecture():
    async def scenario(creer):
        banc = creer(flux=[(["ouvre le fichié"], "ouvre le fichié")], relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]

    essai(scenario)


@pytest.mark.parametrize("vide", ["", "  ", "..."])
def test_relecture_vide_garde_le_provisoire(vide):
    async def scenario(creer):
        banc = creer(flux=[(["ouvre"], "ouvre le fichier")], relecture=[vide])
        await banc.parler(40)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("ouvre le fichier", 40.0)]
        assert len(banc.relecteur.recus) == 1

    essai(scenario)


@pytest.mark.parametrize("mot", ["oui", "non", "stop"])
def test_mots_courts(mot):
    async def scenario(creer):
        banc = creer(relecture=["", mot])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie(mot, 12.0)]
        nu, borde = banc.relecteur.recus
        demi_seconde = bytes(16000)
        assert borde == demi_seconde + nu + demi_seconde

    essai(scenario)


def test_mots_courts_relus_une_seconde_de_silence_apres_une_demi():
    async def scenario(creer):
        banc = creer(relecture=["Ну", "", "non"])
        await banc.parler(12)
        await banc.taire()
        assert [p.texte for p in banc.phrases()] == ["non"]
        nu, _, large = banc.relecteur.recus
        assert large == bytes(32000) + nu + bytes(32000)

    essai(scenario)


@pytest.mark.parametrize("relectures", [["Стоп", "Стоп", "Стоп"], ["", "Ну", ""]])
def test_mot_court_le_provisoire_francais_vaut_mieux_qu_une_relecture_etrangere(relectures):
    async def scenario(creer):
        banc = creer(flux=[(["stop"], "stop")], relecture=relectures)
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("stop", 12.0)]
        assert len(banc.relecteur.recus) == 3

    essai(scenario)


@pytest.mark.parametrize("texte", ["Стоп", "Ну"])
def test_texte_etranger_court(texte):
    async def scenario(creer):
        banc = creer(relecture=[texte, texte, texte])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseIncomprise()]
        assert len(banc.relecteur.recus) == 3

    essai(scenario)


def test_texte_etranger_long():
    async def scenario(creer):
        banc = creer(relecture=["Nie wiem co to jest"])
        await banc.parler(40)
        await banc.taire()
        assert banc.phrases() == [PhraseIncomprise()]
        assert len(banc.relecteur.recus) == 1

    essai(scenario)


def test_rien_reconnu_mais_un_provisoire_etranger():
    async def scenario(creer):
        banc = creer(flux=[(["Стоп"], "Стоп")])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseIncomprise()]

    essai(scenario)


def test_rien_reconnu_par_personne_ne_donne_aucune_phrase():
    async def scenario(creer):
        banc = creer()
        await banc.parler(12)
        await banc.taire(40)
        assert banc.phrases() == []

    essai(scenario)


# --- Le son gardé ----------------------------------------------------------------------------------------------------


def test_le_debut_n_est_pas_mange():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier."])
        await banc.taire(50)
        await banc.parler()
        await banc.taire()
        recu = numeros(banc.relecteur.recus[0])
        # La parole commence au bloc 51 : les 0,6 s d'avant (19 blocs) sont là, pas davantage.
        assert recu == list(range(32, 81))
        assert numeros(bytes(banc.transcripteur.ouverts[0].recu))[0] == 32

    essai(scenario)


def sons_gardes(objet, vus=None) -> list:
    """Tout tampon d'octets atteignable depuis l'oreille, les moteurs et la sortie mis à part."""
    vus = set() if vus is None else vus
    if id(objet) in vus:
        return []
    vus.add(id(objet))
    if isinstance(objet, (bytes, bytearray, memoryview)):
        return [objet] if len(objet) else []
    if isinstance(objet, dict):
        suite = list(objet.values())
    elif isinstance(objet, (list, tuple, set, collections.deque)):
        suite = list(objet)
    elif type(objet).__module__.startswith("atelier_voix"):
        suite = [v for nom, v in getattr(objet, "__dict__", {}).items() if nom not in ("_moteurs", "_sortie")]
    else:
        suite = []
    return [garde for element in suite for garde in sons_gardes(element, vus)]


def test_rien_ne_reste():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier."])
        await banc.taire(5)
        await banc.parler()
        await banc.taire(9)
        assert sons_gardes(banc.oreille), "l'essai ne voit pas le son de la phrase en cours"
        await banc.taire(1)
        assert banc.phrases()
        assert sons_gardes(banc.oreille) == []

    essai(scenario)


def test_la_phrase_est_videe_avant_d_etre_annoncee():
    """La sortie peut durer : pendant ce temps, ceux qui traitaient la phrase la tiennent encore."""

    async def scenario(creer):
        en_cours, a_l_annonce = [], []

        async def regarder(evenement):
            if isinstance(evenement, PhraseFinie):
                a_l_annonce.append((list(en_cours[0].blocs), en_cours[0].flux))

        banc = creer(relecture=["Ouvre le fichier."], sortie=regarder)
        await banc.parler()
        en_cours.append(banc.oreille._phrase)
        await banc.taire()
        assert a_l_annonce == [([], None)]

    essai(scenario)


def test_bruit_bref_sans_evenement():
    async def scenario(creer):
        banc = creer()
        for _ in range(5):
            await banc.parler(2)
            await banc.taire(3)
        assert banc.evenements == []
        assert banc.transcripteur.ouverts == []

    essai(scenario)


def test_les_seuils_de_debut_et_de_suite():
    async def scenario(creer):
        banc = creer()
        await banc.donner(0.4, 10)
        assert banc.evenements == []
        await banc.parler(3)
        await banc.donner(0.4, 20)
        assert banc.de(VoixNette) == [VoixNette()]

    essai(scenario)


# --- La voix : présente, nette, perdue -------------------------------------------------------------------------------


def test_voix_presente_puis_nette_une_seule_fois():
    async def scenario(creer):
        banc = creer()
        await banc.parler(2)
        assert banc.evenements == []
        await banc.parler(1)
        assert banc.evenements == [VoixPresente()]
        await banc.parler(6)
        assert banc.de(VoixNette) == []
        await banc.parler(1)
        assert banc.de(VoixNette) == [VoixNette()]
        await banc.parler(20)
        assert banc.de(VoixPresente, VoixNette, VoixPerdue) == [VoixPresente(), VoixNette()]

    essai(scenario)


def voix(banc: Banc) -> list:
    """Les événements du segment, le texte provisoire mis à part."""
    return [e for e in banc.evenements if not isinstance(e, Provisoire)]


def test_un_mot_de_moins_de_0_3_s_sort_quand_meme():
    async def scenario(creer):
        banc = creer(relecture=["oui"])
        await banc.parler(4)
        await banc.taire(60)
        assert voix(banc) == [VoixPresente(), PhraseFinie("oui", 4.0)]

    essai(scenario)


@pytest.mark.parametrize("blocs, nette", [(4, []), (12, [VoixNette()])])
def test_un_segment_sans_aucun_mot_est_perdu(blocs, nette):
    async def scenario(creer):
        banc = creer()
        await banc.parler(blocs)
        await banc.taire(9)
        assert voix(banc) == [VoixPresente(), *nette]
        await banc.taire(60)
        assert voix(banc) == [VoixPresente(), *nette, VoixPerdue()]
        assert banc.oreille._phrase is None

    essai(scenario)


def test_voix_perdue_a_0_9_s_et_la_phrase_peut_encore_suivre():
    async def scenario(creer):
        banc = creer(tour_defaut=0.0, relecture=["oui"])
        await banc.parler(4)
        await banc.taire(28)
        assert voix(banc) == [VoixPresente()]
        await banc.taire(1)
        assert voix(banc) == [VoixPresente(), VoixPerdue()]
        await banc.taire(9)
        assert voix(banc) == [VoixPresente(), VoixPerdue(), PhraseFinie("oui", 4.0)]

    essai(scenario)


def test_pas_de_voix_perdue_a_0_9_s_apres_la_voix_nette():
    async def scenario(creer):
        banc = creer(tour_defaut=0.0, relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(UNE_SECONDE_DEUX)
        assert voix(banc) == [VoixPresente(), VoixNette(), PhraseFinie("Ouvre le fichier.", 20.0)]

    essai(scenario)


def test_voix_perdue_une_seule_fois_par_segment():
    async def scenario(creer):
        banc = creer(tour_defaut=0.0)
        await banc.parler(4)
        await banc.taire(UNE_SECONDE_DEUX)
        assert voix(banc) == [VoixPresente(), VoixPerdue()]
        # Le segment suivant a droit à la sienne.
        await banc.parler(4)
        await banc.taire(UNE_SECONDE_DEUX)
        assert voix(banc) == [VoixPresente(), VoixPerdue()] * 2

    essai(scenario)


def test_une_voix_nette_apres_une_voix_perdue_se_perd_a_son_tour():
    """Deux bruits dans le même segment : le second devient net, et doit avoir sa fin."""

    async def scenario(creer):
        banc = creer(tour_defaut=0.0)
        await banc.parler(5)
        await banc.taire(30)
        assert voix(banc) == [VoixPresente(), VoixPerdue()]
        await banc.parler(6)
        assert voix(banc) == [VoixPresente(), VoixPerdue(), VoixNette()]
        await banc.taire(UNE_SECONDE_DEUX)
        assert voix(banc) == [VoixPresente(), VoixPerdue(), VoixNette(), VoixPerdue()]
        assert banc.oreille._phrase is None

    essai(scenario)


def test_un_mot_court_etranger_n_est_pas_suivi_de_voix_perdue():
    async def scenario(creer):
        banc = creer(relecture=["Стоп", "Стоп", "Стоп"])
        await banc.parler(4)
        await banc.taire(60)
        assert voix(banc) == [VoixPresente(), PhraseIncomprise()]

    essai(scenario)


# --- Conclure --------------------------------------------------------------------------------------------------------


def test_conclure_finit_la_phrase_tout_de_suite():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]
        assert sons_gardes(banc.oreille) == []

    essai(scenario)


def test_conclure_sans_parole_est_sans_effet():
    async def scenario(creer):
        banc = creer()
        await banc.oreille.conclure()
        await banc.taire(5)
        await banc.parler(2)
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        assert banc.evenements == []
        assert banc.relecteur.recus == []

    essai(scenario)


def test_conclure_une_amorce_sans_rien_leve_la_voix():
    async def scenario(creer):
        banc = creer()
        await banc.parler(4)
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        assert banc.evenements == [VoixPresente(), VoixPerdue()]

    essai(scenario)


def test_conclure_ne_laisse_pas_de_fin_de_bloc():
    async def scenario(creer):
        banc = creer(detecteur=FauxDetecteur(defaut=PAROLE), relecture=["Ouvre le fichier."])
        trame = b"\x07\x00" * 320  # 20 ms
        for _ in range(11):  # 7 040 octets : six blocs et 896 octets
            await banc.oreille.ajouter(trame)
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        assert [p.texte for p in banc.phrases()] == ["Ouvre le fichier."]
        assert banc.relecteur.recus == [trame * 11 + bytes(128)]
        assert sons_gardes(banc.oreille) == []

    essai(scenario)


def test_conclure_sans_phrase_oublie_le_son():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier."])
        await banc.taire(30)
        await banc.parler(2)
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        assert sons_gardes(banc.oreille) == []
        await banc.parler(1)
        assert banc.evenements == []
        await banc.parler(19)
        await banc.taire()
        assert numeros(banc.relecteur.recus[0])[0] == 33

    essai(scenario)


# --- La reprise ------------------------------------------------------------------------------------------------------


def test_reprise_dans_la_seconde():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier.", "de configuration"])
        await banc.parler()
        await banc.taire(25)
        await banc.parler()
        await banc.taire()
        assert banc.phrases() == [
            PhraseFinie("Ouvre le fichier.", 20.0),
            PhraseReprise("Ouvre le fichier de configuration", 65.0, "de configuration"),
        ]

    essai(scenario)


def test_apres_une_seconde_deux_phrases():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier.", "Ferme la porte."])
        await banc.parler()
        await banc.taire(UNE_SECONDE_DEUX)
        await banc.parler()
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0), PhraseFinie("Ferme la porte.", 78.0)]

    essai(scenario)


def test_reprise_de_trois_morceaux_et_ponctuation():
    async def scenario(creer):
        banc = creer(relecture=["Tu viens ?", "Avec moi…", "demain matin."])
        for _ in range(3):
            await banc.parler()
            await banc.taire(20)
        assert [p.texte_reuni for p in banc.de(PhraseReprise)] == [
            "Tu viens ? Avec moi…",
            "Tu viens ? Avec moi demain matin.",
        ]
        assert [p.suite for p in banc.de(PhraseReprise)] == ["Avec moi…", "demain matin."]

    essai(scenario)


def test_un_morceau_incompris_rompt_la_reprise():
    async def scenario(creer):
        # La fenêtre est élargie pour que le troisième morceau tombe encore près du premier.
        banc = creer(reglages=Reglages(reprise_s=5.0), relecture=["Ouvre le fichier.", "Nie wiem co to jest", "merci"])
        for _ in range(3):
            await banc.parler(40)
            await banc.taire()
        assert banc.phrases()[1:] == [PhraseIncomprise(), PhraseFinie("merci", 140.0)]

    essai(scenario)


def test_conclure_clot_la_reprise():
    async def scenario(creer):
        # « Appuyer pour parler » : entre deux appuis aucun son n'arrive, le temps du son ne passe pas.
        banc = creer(relecture=["Ouvre le fichier.", "Ferme la porte.", "Merci."])
        await banc.parler()
        await banc.oreille.conclure()
        await banc.parler()
        await banc.taire()
        await banc.oreille.conclure()
        await banc.parler()
        await banc.taire()
        assert [type(p) for p in banc.phrases()] == [PhraseFinie] * 3

    essai(scenario)


def test_une_parole_de_plus_de_trente_secondes_est_coupee_et_enchainee():
    async def scenario(creer):
        banc = creer(relecture=["Voici le début,", "et la suite."])
        await banc.parler(1875)
        await banc.taire()
        assert banc.phrases() == [
            PhraseFinie("Voici le début,", 938.0),
            PhraseReprise("Voici le début et la suite.", 1875.0, "et la suite."),
        ]
        premier, second = (numeros(pcm) for pcm in banc.relecteur.recus)
        assert premier == list(range(1, 939))
        # Rien n'est perdu à la couture. Le second morceau atteint lui aussi la limite, au premier bloc de silence.
        assert second == list(range(939, 1877))

    essai(scenario)


# --- La robustesse ---------------------------------------------------------------------------------------------------


def test_les_blocs_sont_recoupes():
    async def scenario(creer):
        banc = creer()
        entier = son(1) + son(2) + son(3)
        for debut in range(0, len(entier), 700):
            await banc.oreille.ajouter(entier[debut : debut + 700])
        await banc.oreille.attendre()
        assert banc.detecteur.blocs == [son(1), son(2), son(3)]

    essai(scenario)


class DetecteurRetenu(FauxDetecteur):
    """Ne répond qu'une fois la porte ouverte."""

    def __init__(self) -> None:
        super().__init__()
        self.entre = threading.Event()
        self.porte = threading.Event()

    def parole(self, bloc: bytes) -> float:
        self.entre.set()
        assert self.porte.wait(10), "le détecteur n'a pas été relâché"
        return super().parole(bloc)


def test_ajouter_rend_la_main_et_la_file_est_bornee(caplog):
    async def scenario(creer):
        detecteur = DetecteurRetenu()
        banc = creer(detecteur=detecteur)
        await banc.oreille.ajouter(son(1))
        assert await asyncio.to_thread(detecteur.entre.wait, 5)
        # Le moteur travaille toujours : ajouter ne l'attend pas.
        for numero in range(2, 626):
            await banc.oreille.ajouter(son(numero))
        detecteur.porte.set()
        await banc.oreille.attendre()
        # Le bloc en cours, puis les 312 derniers (10 s).
        assert [numeros(b)[0] for b in detecteur.blocs] == [1, *range(314, 626)]

    with caplog.at_level(logging.WARNING, logger="atelier_voix.ecoute"):
        essai(scenario)
    assert len(caplog.records) == 1


def test_fermer_pendant_qu_un_moteur_travaille():
    async def scenario(creer):
        detecteur = DetecteurRetenu()
        banc = creer(detecteur=detecteur)
        for numero in range(1, 50):
            await banc.oreille.ajouter(son(numero))
        assert await asyncio.to_thread(detecteur.entre.wait, 5)
        fermeture = asyncio.create_task(banc.oreille.fermer())
        await asyncio.sleep(0.02)
        assert not fermeture.done(), "le fil tient encore du son"
        detecteur.porte.set()
        await fermeture
        assert len(detecteur.blocs) == 1
        assert sons_gardes(banc.oreille) == []
        assert not [f for f in threading.enumerate() if f.name.startswith("oreille")]
        assert banc.evenements == []
        await banc.oreille.ajouter(son(50))
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        await banc.oreille.fermer()
        assert len(detecteur.blocs) == 1
        assert sons_gardes(banc.oreille) == []

    essai(scenario)


def test_fermer_annulee_a_deja_oublie_le_son():
    async def scenario(creer):
        detecteur = DetecteurRetenu()
        detecteur.porte.set()
        banc = creer(detecteur=detecteur)
        await banc.parler()
        assert sons_gardes(banc.oreille)
        detecteur.porte.clear()
        detecteur.entre.clear()
        await banc.oreille.ajouter(son(21))
        assert await asyncio.to_thread(detecteur.entre.wait, 5)
        fermeture = asyncio.create_task(banc.oreille.fermer())
        await asyncio.sleep(0)
        fermeture.cancel()
        with pytest.raises(asyncio.CancelledError):
            await fermeture
        assert sons_gardes(banc.oreille) == []
        detecteur.porte.set()

    essai(scenario)


class RelecteurEnPanne(FauxRelecteur):
    def relire(self, pcm: bytes) -> str:
        if not self.recus:
            self.recus.append(pcm)
            raise RuntimeError("un secret dicté")
        return super().relire(pcm)


def test_un_moteur_en_panne_n_arrete_pas_l_ecoute(caplog):
    async def scenario(creer):
        banc = creer(relecteur=RelecteurEnPanne("Ferme la porte."))
        await banc.parler()
        await banc.taire()
        assert banc.phrases() == []
        assert sons_gardes(banc.oreille) == []
        await banc.parler()
        await banc.taire()
        assert [p.texte for p in banc.phrases()] == ["Ferme la porte."]

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)
    assert "RuntimeError" in caplog.text
    assert "test_ecoute.py:" in caplog.text
    assert "secret" not in caplog.text


class FluxEnPanne(FauxFlux):
    def ajouter(self, pcm: bytes) -> str:
        raise RuntimeError("panne")


class TranscripteurEnPanne(FauxTranscripteur):
    def flux(self) -> FauxFlux:
        return FluxEnPanne()


def test_une_panne_en_cours_d_amorce_leve_la_voix(caplog):
    async def scenario(creer):
        banc = creer(transcripteur=TranscripteurEnPanne())
        await banc.parler(3)
        assert banc.evenements == [VoixPresente(), VoixPerdue()]

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)


def test_une_panne_apres_la_voix_nette_la_declare_perdue(caplog):
    async def scenario(creer):
        banc = creer(relecteur=RelecteurEnPanne())
        await banc.parler()
        await banc.taire()
        assert voix(banc) == [VoixPresente(), VoixNette(), VoixPerdue()]

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)


def test_une_tache_d_ecoute_morte_est_recreee():
    async def scenario(creer):
        recus = []

        async def annulee_une_fois(evenement):
            recus.append(evenement)
            if len(recus) == 1:
                raise asyncio.CancelledError

        banc = creer(relecture=["Ouvre le fichier."], sortie=annulee_une_fois)
        for numero in range(1, 4):
            banc.detecteur.probabilites.append(PAROLE)
            await banc.oreille.ajouter(son(numero))
        morte = banc.oreille._tache
        finies, _ = await asyncio.wait([morte], timeout=5)
        assert finies == {morte}
        await banc.parler()
        await banc.taire()
        assert banc.oreille._tache is not morte
        await banc.parler()
        await banc.taire()
        assert [type(e) for e in recus if isinstance(e, PhraseFinie)] == [PhraseFinie]

    essai(scenario)


class DetecteurEnPanne(FauxDetecteur):
    def __init__(self) -> None:
        super().__init__()
        self.erreur: type[Exception] = RuntimeError

    def parole(self, bloc: bytes) -> float:
        raise self.erreur("panne")


def test_une_panne_qui_dure_n_est_dite_qu_une_fois(caplog):
    async def scenario(creer):
        detecteur = DetecteurEnPanne()
        banc = creer(detecteur=detecteur)
        await banc.parler(20)
        assert len(caplog.records) == 1
        detecteur.erreur = ValueError
        await banc.parler(20)
        assert len(caplog.records) == 2
        # Un nouvel échange la redit.
        await creer(detecteur=DetecteurEnPanne()).parler(3)
        assert len(caplog.records) == 3

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)


def test_une_sortie_en_panne_n_arrete_pas_l_ecoute(caplog):
    async def scenario(creer):
        recus = []

        async def capricieuse(evenement):
            recus.append(evenement)
            raise RuntimeError("un secret dicté")

        banc = creer(relecture=["Ouvre le fichier."], sortie=capricieuse)
        await banc.parler()
        await banc.taire()
        assert recus[-1] == PhraseFinie("Ouvre le fichier.", 20.0)

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)
    assert "secret" not in caplog.text


# --- Devenue sourde --------------------------------------------------------------------------------------------------


class FluxImpossible(FauxTranscripteur):
    def flux(self) -> FauxFlux:
        raise RuntimeError("panne")


@pytest.mark.parametrize(
    ("moteur", "panne", "blocs"),
    [
        ("detecteur", DetecteurEnPanne, 32),  # une seconde de son reçu
        ("transcripteur", TranscripteurEnPanne, 33),  # une tentative tous les 3 blocs, qui en perd 3
        ("transcripteur", FluxImpossible, 33),
    ],
)
def test_une_seconde_d_echecs_de_suite_se_dit_une_fois(moteur, panne, blocs):
    async def scenario(creer):
        banc = creer(**{moteur: panne()})
        await banc.parler(blocs - 1)
        assert banc.de(EcouteEnPanne) == []
        await banc.parler(1)
        assert banc.de(EcouteEnPanne) == [EcouteEnPanne()]
        await banc.parler(60)
        assert banc.de(EcouteEnPanne) == [EcouteEnPanne()]

    essai(scenario)


class DetecteurParIntermittence(FauxDetecteur):
    """Il échoue tant que `echecs` n'est pas épuisé."""

    echecs = 0

    def parole(self, bloc: bytes) -> float:
        if self.echecs:
            self.echecs -= 1
            raise RuntimeError("panne")
        return super().parole(bloc)


def test_des_echecs_coupes_d_un_bloc_reussi_ne_ferment_rien():
    async def scenario(creer):
        detecteur = DetecteurParIntermittence()
        banc = creer(detecteur=detecteur)
        for _ in range(4):
            detecteur.echecs = 31
            await banc.taire(31)
            await banc.taire(1)
        assert banc.de(EcouteEnPanne) == []

    essai(scenario)


class TranscripteurUneFoisSurDeux(FauxTranscripteur):
    def flux(self) -> FauxFlux:
        self.demandes = getattr(self, "demandes", 0) + 1
        return FluxEnPanne() if self.demandes % 2 else super().flux()


def test_une_transcription_qui_repart_ne_ferme_rien():
    async def scenario(creer):
        banc = creer(transcripteur=TranscripteurUneFoisSurDeux(), relecture=["Ouvre le fichier."] * 20)
        for _ in range(20):
            await banc.parler()
            await banc.taire(UNE_SECONDE_DEUX)
        assert banc.phrases() and banc.de(EcouteEnPanne) == []

    essai(scenario)


@pytest.mark.parametrize("panne", [{"fin_de_tour": "tour"}, {"relecteur": "relecture"}])
def test_la_fin_de_tour_ou_la_relecture_en_panne_ne_rendent_pas_sourd(panne):
    async def scenario(creer):
        moteurs = {"tour": TourEnPanne(), "relecture": RelecteurToujoursEnPanne()}
        banc = creer(flux=[(["ouvre"], "ouvre")] * 5, **{nom: moteurs[quoi] for nom, quoi in panne.items()})
        for _ in range(5):
            await banc.parler()
            await banc.taire(UNE_SECONDE_DEUX)
        assert banc.de(EcouteEnPanne) == []

    essai(scenario)


# --- La fin de tour et la relecture, en même temps -------------------------------------------------------------------


def test_tour_non_fini_la_relecture_est_jetee_et_l_ecoute_continue():
    async def scenario(creer):
        banc = creer(tour=[0.0], relecture=["Ouvre le", "Ouvre le fichier."])
        await banc.parler()
        await banc.taire()
        assert banc.phrases() == []
        await banc.parler()
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 50.0)]
        premier, second = (numeros(pcm) for pcm in banc.relecteur.recus)
        assert (premier, second) == (list(range(1, 31)), list(range(1, 61)))

    essai(scenario)


def test_une_meme_pause_ne_fait_qu_une_relecture():
    async def scenario(creer):
        banc = creer(tour=[0.0, 0.0], relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(30)
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]
        assert (len(banc.tour.recus), len(banc.relecteur.recus)) == (3, 1)

    essai(scenario)


def test_le_bouton_reprend_la_relecture_deja_faite():
    async def scenario(creer):
        banc = creer(tour_defaut=0.0, relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(12)
        await banc.oreille.conclure()
        await banc.oreille.attendre()
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]
        assert len(banc.relecteur.recus) == 1

    essai(scenario)


class Retenue:
    """Un moteur qui ne répond qu'une fois la porte ouverte."""

    def __init__(self, porte: threading.Event) -> None:
        self.entre = threading.Event()
        self.porte = porte

    def attendre(self) -> None:
        self.entre.set()
        assert self.porte.wait(10), "le moteur n'a pas été relâché"


class RelecteurRetenu(FauxRelecteur):
    def __init__(self, porte: threading.Event, *textes: str) -> None:
        super().__init__(*textes)
        self.retenue = Retenue(porte)

    def relire(self, pcm: bytes) -> str:
        self.retenue.attendre()
        return super().relire(pcm)


class TourRetenu(FauxFinDeTour):
    def __init__(self, porte: threading.Event) -> None:
        super().__init__()
        self.retenue = Retenue(porte)

    def probabilite(self, pcm: bytes) -> float:
        self.retenue.attendre()
        return super().probabilite(pcm)


async def jusqu_aux_deux_moteurs(creer, *textes: str):
    """Un banc arrêté au silence de 0,3 s, la fin de tour et la relecture en cours toutes les deux."""
    porte = threading.Event()
    relecteur, tour = RelecteurRetenu(porte, *textes), TourRetenu(porte)
    banc = creer(relecteur=relecteur, fin_de_tour=tour)
    await banc.parler()
    await banc.taire(9)
    banc.numero += 1
    banc.detecteur.probabilites.append(SILENCE)
    await banc.oreille.ajouter(son(banc.numero))
    for moteur in (tour, relecteur):
        assert await asyncio.to_thread(moteur.retenue.entre.wait, 5), "les deux ne travaillent pas en même temps"
    return banc, porte


def test_fermer_pendant_la_fin_de_tour_et_la_relecture():
    async def scenario(creer):
        au_depart = asyncio.all_tasks()  # avant Python 3.12, le harnais en ajoute une à la tâche courante
        banc, porte = await jusqu_aux_deux_moteurs(creer, "Ouvre le fichier.")
        fermeture = asyncio.create_task(banc.oreille.fermer())
        await asyncio.sleep(0.02)
        assert not fermeture.done(), "les fils tiennent encore du son"
        porte.set()
        await fermeture
        assert banc.phrases() == []
        assert sons_gardes(banc.oreille) == []
        assert not [f for f in threading.enumerate() if f.name.startswith("oreille")]
        assert asyncio.all_tasks() == au_depart

    essai(scenario)


def test_le_bouton_et_le_son_arrives_pendant_l_attente_se_traitent_apres():
    async def scenario(creer):
        banc, porte = await jusqu_aux_deux_moteurs(creer, "Ouvre le fichier.", "Ferme la porte.")
        for numero in range(31, 41):
            banc.detecteur.probabilites.append(PAROLE)
            await banc.oreille.ajouter(son(numero))
        await banc.oreille.conclure()
        porte.set()
        await banc.oreille.attendre()
        assert [type(p) for p in banc.phrases()] == [PhraseFinie, PhraseReprise]
        assert [numeros(pcm)[-1] for pcm in banc.relecteur.recus] == [30, 40]

    essai(scenario)


class TourEnPanne(FauxFinDeTour):
    def probabilite(self, pcm: bytes) -> float:
        raise RuntimeError("un secret dicté")


class RelecteurToujoursEnPanne(FauxRelecteur):
    def relire(self, pcm: bytes) -> str:
        self.recus.append(pcm)
        raise RuntimeError("un secret dicté")


def test_sans_fin_de_tour_la_relecture_conclut_au_silence_long(caplog):
    async def scenario(creer):
        banc = creer(fin_de_tour=TourEnPanne(), relecture=["Ouvre le fichier."])
        await banc.parler()
        await banc.taire(UNE_SECONDE_DEUX - 1)
        assert banc.phrases() == []
        await banc.taire(1)
        assert banc.phrases() == [PhraseFinie("Ouvre le fichier.", 20.0)]
        assert len(banc.relecteur.recus) == 1

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)
    assert len(caplog.records) == 1
    assert "secret" not in caplog.text


def test_sans_relecture_le_texte_au_fil_de_la_parole_suffit(caplog):
    async def scenario(creer):
        banc = creer(flux=[(["ouvre le fichier"], "ouvre le fichier")], relecteur=RelecteurToujoursEnPanne())
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("ouvre le fichier", 12.0)]
        assert len(banc.relecteur.recus) == 1, "un moteur en panne n'est pas relancé sur les mêmes mots"

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)
    assert len(caplog.records) == 1
    assert "secret" not in caplog.text


def test_les_deux_en_panne_la_voix_est_perdue_et_rien_ne_reste(caplog):
    async def scenario(creer):
        banc = creer(fin_de_tour=TourEnPanne(), relecteur=RelecteurToujoursEnPanne())
        await banc.parler()
        await banc.taire(UNE_SECONDE_DEUX)
        assert voix(banc) == [VoixPresente(), VoixNette(), VoixPerdue()]
        assert sons_gardes(banc.oreille) == []

    with caplog.at_level(logging.ERROR, logger="atelier_voix.ecoute"):
        essai(scenario)


# --- Les mots seuls --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("lu, dit", [("We", "Oui."), ("Way.", "Oui."), ("No.", "Non."), ("Top.", "Stop."), ("T.", "Stop.")])
def test_un_mot_seul_mal_lu_est_rendu_en_francais(lu, dit):
    async def scenario(creer):
        banc = creer(relecture=[lu])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie(dit, 12.0)]

    essai(scenario)


def test_un_stop_lu_en_une_lettre_est_repeche():
    async def scenario(creer):
        banc = creer(relecture=["T.", "Stop."])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("Stop.", 12.0)]

    essai(scenario)


def test_un_bout_d_anglais_en_fin_de_phrase_n_est_pas_transmis():
    async def scenario(creer):
        banc = creer(relecture=["On fait le point sur les projets. So she"])
        await banc.parler(60)
        await banc.taire()
        assert [phrase.texte for phrase in banc.phrases()] == ["On fait le point sur les projets."]

    essai(scenario)


def test_what_seul_n_est_pas_compris():
    async def scenario(creer):
        banc = creer(relecture=["What?", "What?", "What?"])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseIncomprise()]

    essai(scenario)


def test_what_seul_relu_entoure_de_silence_peut_rendre_quoi():
    async def scenario(creer):
        banc = creer(relecture=["What?", "Quoi ?"])
        await banc.parler(12)
        await banc.taire()
        assert banc.phrases() == [PhraseFinie("Quoi ?", 12.0)]

    essai(scenario)


def test_dans_une_phrase_reprise_seul_le_dernier_morceau_est_corrige():
    async def scenario(creer):
        banc = creer(relecture=["Ouvre le fichier.", "top"])
        await banc.parler()
        await banc.taire(20)
        await banc.parler()
        await banc.taire()
        assert banc.phrases()[1] == PhraseReprise("Ouvre le fichier top", 60.0, "Stop.")

    essai(scenario)
