"""Le banc : les vrais moteurs, un faux agent, et un micro qui débite en temps réel.

    python voix/banc/mesurer.py --phrases 20
    python voix/banc/mesurer.py --phrases 20 --fin-de-tour     (plus long : la fin de tour sur un son de téléphone)

Les phrases dites au banc sont fabriquées sur place par la voix elle-même, et restent en mémoire : aucun son n'est
écrit. Ce n'est donc ni une vraie voix ni un vrai micro, et la toux et les clics sont imités.

Mesuré, depuis le service (le réseau et le navigateur n'y sont pas) :
- de la fin de la phrase au texte définitif ;
- de la première phrase de l'agent au premier son ;
- du bouton « couper », puis de la parole qui coupe, au silence.
S'y ajoutent le temps de chaque moteur, ce que font des bruits, la mémoire prise et, sur demande, la fin de tour sur
un son de téléphone.

Le faux agent écrit sa réponse 0,9 s après le message, ce que met le premier mot de Qwen 4. À 0 (`--delai-agent 0`), sa
réponse arrive derrière la liaison « D'accord. », que le programme de voix finit de dire avant la suite.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import dataclasses
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atelier_voix import __main__ as demarrage
from atelier_voix import contrat, ecoute, modeles
from atelier_voix.cadence import Vers16k
from atelier_voix.echange import Echange, Reglages
from atelier_voix.liaisons import LIAISONS
from atelier_voix.moteurs import pocket
from atelier_voix.moteurs.base import OCTETS_BLOC, Moteurs

PHRASES = [
    "Où en est le travail ?",
    "Peux-tu vérifier les essais ?",
    "Oui.",
    "Lance la suite, s'il te plaît.",
    "Qu'est-ce qu'il reste à faire ?",
    "Ajoute une note pour demain.",
    "Non.",
    "Montre-moi la dernière page.",
    "Je voudrais un résumé en deux phrases.",
    "Tu peux recommencer depuis le début ?",
    "Stop.",
    "C'est parfait, merci beaucoup.",
    "Explique-moi ce problème.",
    "Il faut corriger la deuxième partie.",
    "Envoie le compte rendu à l'équipe.",
    "Est-ce que tout fonctionne ?",
    "D'accord, continue.",
    "Non, attends un instant.",
    "Donne-moi le nombre de fichiers modifiés.",
    "Quelle heure est-il ?",
]
# Des phrases où l'on hésite au milieu : la pause ne doit pas les couper.
AVEC_PAUSE = [
    ("Je voudrais savoir", "où en est le travail."),
    ("Ajoute une note pour", "la réunion de demain."),
    ("Il faudrait que tu vérifies", "les essais avant ce soir."),
    ("Est-ce que tu peux", "me lire la dernière page ?"),
    ("La deuxième partie", "n'est pas encore relue."),
    ("Quand tu auras fini,", "préviens-moi."),
]
PAUSES_S = (0.4, 0.7, 1.0)

REPONSE = "Le lot trois est terminé, il reste les essais à relire.\n"
REPONSE_LONGUE = (
    "Voici le détail de ce qui a été fait. Le premier lot est terminé et relu depuis hier soir. "
    "Le second attend encore les essais sur la machine, puis la relecture finale.\n"
)

CADENCE = contrat.CADENCE_ENTREE
TRAME = CADENCE // 50 * 2  # 20 ms
BRUIT_DE_MICRO = -60.0  # dB sous la pleine échelle
BRUIT_DE_TELEPHONE = -90.0
SEUIL_PAROLE = -45.0
HASARD = np.random.default_rng(1)


# --- le son -----------------------------------------------------------------------------------------------------------


def niveau(valeurs: np.ndarray) -> float:
    return 20 * np.log10(np.sqrt(np.mean((valeurs / 32768) ** 2)) + 1e-12)


def bruit(echantillons: int, db: float) -> np.ndarray:
    return HASARD.standard_normal(echantillons) * 32768 * 10 ** (db / 20)


def en_pcm(valeurs: np.ndarray) -> bytes:
    return np.clip(np.rint(valeurs), -32768, 32767).astype("<i2").tobytes()


def bornes_de_la_parole(valeurs: np.ndarray) -> tuple[int, int]:
    pas = CADENCE // 100
    forts = [i for i in range(0, len(valeurs), pas) if niveau(valeurs[i : i + pas]) > SEUIL_PAROLE]
    return (forts[0], min(forts[-1] + pas, len(valeurs))) if forts else (0, len(valeurs))


async def fabriquer(voix: pocket.Pocket, texte: str) -> np.ndarray:
    """La phrase à 16 kHz, sans le silence qui l'entoure."""
    filtre = Vers16k()
    pcm = b"".join([filtre.passer(morceau) async for morceau in voix.dire(texte)])
    valeurs = np.frombuffer(pcm, "<i2").astype(np.float64)
    debut, fin = bornes_de_la_parole(valeurs)
    return valeurs[debut:fin]


def memoire(pid: int | str) -> str:
    try:
        etat = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return "non mesurée ici"
    valeurs = dict(re.findall(r"^(VmRSS|VmHWM):\s+(\d+) kB", etat, re.M))
    return f"{int(valeurs['VmRSS']) / 1e6:.2f} Go, {int(valeurs['VmHWM']) / 1e6:.2f} Go au plus"


def mots(texte: str) -> str:
    return " ".join(re.findall(r"\w+", texte.lower()))


# --- le faux agent et le faux client ----------------------------------------------------------------------------------


class _Flux(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.file: asyncio.Queue[bytes] = asyncio.Queue()

    async def __aiter__(self):
        yield b"retry: 1000\n\n"
        while True:
            yield await self.file.get()


class FauxAgent(httpx.AsyncBaseTransport):
    """L'Atelier et son agent : le message entre aussitôt dans le fil, la réponse s'écrit après `delai_s`."""

    def __init__(self, delai_s: float) -> None:
        self.delai_s = delai_s
        self.flux = _Flux()
        self.rang = 0
        self.reponse = REPONSE
        self.repondu_a = 0.0
        self.recus: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/live"):
            return httpx.Response(200, stream=self.flux)
        if request.url.path.endswith("/message"):
            texte = json.loads(request.content)["texte"]
            self.recus.append(texte)
            # Comme l'Atelier : le message entre dans le fil, puis la réponse s'écrit.
            self._publier(kind="systeme", cause="message_parti", text=texte, tool_id=f"message-{len(self.recus)}")
            asyncio.get_running_loop().call_later(self.delai_s, self._repondre)
            return httpx.Response(200, json={"etat": "parti"})
        return httpx.Response(200, json={})

    def _publier(self, **champs: str) -> None:
        self.rang += 1
        self.flux.file.put_nowait(b"data: " + json.dumps(champs | {"seq": self.rang}).encode() + b"\n\n")

    def _repondre(self) -> None:
        self.repondu_a = time.monotonic()
        self._publier(kind="texte", raw_type="content_block_delta", text=self.reponse)
        self._publier(kind="fin", cause="success")


class VoixNotee:
    """La voix, en retenant quelle phrase commence par quel morceau : les liaisons ne sont pas la réponse."""

    def __init__(self, voix) -> None:
        self.voix = voix
        self._debuts: dict[int, tuple[bytes, str]] = {}

    @property
    def en_panne(self) -> bool:
        return self.voix.en_panne

    async def dire(self, texte: str):
        premier = True
        async for son in self.voix.dire(texte):
            if premier:
                premier = False
                self._debuts[id(son)] = son, texte  # le son est gardé : son identité ne sert pas deux fois
            yield son

    def phrase(self, son: bytes) -> str:
        """La phrase que ce morceau commence, sinon rien."""
        return self._debuts.get(id(son), (b"", ""))[1]


class Chrono:
    """Les vrais moteurs, et le temps que prend chacun de leurs appels."""

    def __init__(self) -> None:
        self.temps: dict[str, list[float]] = collections.defaultdict(list)

    def _mesurer(self, nom: str, fonction, *arguments):
        depart = time.monotonic()
        rendu = fonction(*arguments)
        self.temps[nom].append(time.monotonic() - depart)
        return rendu

    def autour(self, moteurs: Moteurs) -> Moteurs:
        chrono = self

        class Flux:
            def __init__(self) -> None:
                self.flux = moteurs.transcripteur.flux()

            def ajouter(self, pcm: bytes) -> str:
                # Un long silence d'un seul tenant : le vidage du flux, avant de conclure.
                vidage = len(pcm) > 8 * OCTETS_BLOC and not any(pcm)
                nom = "Nemotron, vidage" if vidage else "Nemotron, au fil de la parole"
                return chrono._mesurer(nom, self.flux.ajouter, pcm)

            def finir(self) -> str:
                return chrono._mesurer("Nemotron, clôture", self.flux.finir)

        class Transcripteur:
            def flux(self) -> Flux:
                return Flux()

        class Relecteur:
            def relire(self, pcm: bytes) -> str:
                return chrono._mesurer("Parakeet, une relecture", moteurs.relecteur.relire, pcm)

        class FinDeTour:
            def probabilite(self, pcm: bytes) -> float:
                return chrono._mesurer("Smart Turn", moteurs.fin_de_tour.probabilite, pcm)

        return dataclasses.replace(moteurs, transcripteur=Transcripteur(), relecteur=Relecteur(), fin_de_tour=FinDeTour())

    def lignes(self) -> list[str]:
        return [
            f"  {nom:<34} médiane {statistics.median(temps):.2f} s, max {max(temps):.2f} s, n={len(temps)}"
            for nom, temps in sorted(self.temps.items())
        ]


class Client:
    """La sortie du service : ce qui arrive, et quand."""

    def __init__(self, voix: VoixNotee) -> None:
        self.voix = voix
        self.recus: list[tuple[float, str, dict]] = []
        self.nouveau = asyncio.Event()

    def _noter(self, type: str, champs: dict) -> None:
        self.recus.append((time.monotonic(), type, champs))
        self.nouveau.set()

    async def message(self, type: str, **champs) -> None:
        self._noter(type, champs)

    async def son(self, generation: int, pcm: bytes) -> None:
        self._noter("son", {"generation": generation, "phrase": self.voix.phrase(pcm)})

    async def terminer(self) -> None:
        self._noter("fin_de_l_echange", {})

    async def attendre(self, depuis: int, voulu, delai_s: float = 6.0) -> tuple[float, dict] | None:
        fin = time.monotonic() + delai_s
        while True:
            self.nouveau.clear()
            for instant, type, champs in self.recus[depuis:]:
                if voulu(type, champs):
                    return instant, champs
            if (reste := fin - time.monotonic()) <= 0:
                return None
            try:
                await asyncio.wait_for(self.nouveau.wait(), reste)
            except TimeoutError:
                pass


class Micro:
    """Débite une trame toutes les 20 ms : la phrase en attente, sinon le bruit du lieu."""

    def __init__(self, echange: Echange) -> None:
        self.echange = echange
        self.file: collections.deque[tuple[bytes, list]] = collections.deque()
        self.silence_depuis = time.monotonic()

    def dire(self, parole: np.ndarray) -> tuple[asyncio.Future, asyncio.Future]:
        """Rend les instants de la première et de la dernière trame de la phrase."""
        boucle = asyncio.get_running_loop()
        debut, fin = boucle.create_future(), boucle.create_future()
        pcm = en_pcm(parole + bruit(len(parole), BRUIT_DE_MICRO))
        trames = [pcm[i : i + TRAME].ljust(TRAME, b"\x00") for i in range(0, len(pcm), TRAME)]
        for rang, trame in enumerate(trames):
            reperes = ([debut] if rang == 0 else []) + ([fin] if rang == len(trames) - 1 else [])
            self.file.append((trame, reperes))
        return debut, fin

    async def debiter(self) -> None:
        prochain = time.monotonic()
        while True:
            trame, reperes = self.file.popleft() if self.file else (en_pcm(bruit(TRAME // 2, BRUIT_DE_MICRO)), [])
            await self.echange.recevoir_son(trame)
            for repere in reperes:
                repere.set_result(time.monotonic())
            prochain += TRAME / 2 / CADENCE
            await asyncio.sleep(max(0.0, prochain - time.monotonic()))


# --- la conversation --------------------------------------------------------------------------------------------------


async def converser(moteurs: Moteurs, sons: list[tuple[str, np.ndarray]], delai_s: float) -> dict[str, list]:
    voix = VoixNotee(moteurs.voix)
    moteurs = dataclasses.replace(moteurs, voix=voix)
    agent, client = FauxAgent(delai_s), Client(voix)
    echange = Echange(
        contrat.Ouvrir("conversation", "page", 24000),
        "acces-du-banc",
        client,
        moteurs,
        Reglages("http://127.0.0.1:9"),
        transport=agent,
    )
    micro = Micro(echange)
    debit = asyncio.create_task(micro.debiter())
    mesures: dict[str, list] = collections.defaultdict(list)
    deja_dite = None  # la phrase suivante, partie pour couper la parole : ses instants, et où lire la suite
    try:
        await asyncio.sleep(0.3)
        for rang, (texte, son) in enumerate(sons):
            par_la_voix = rang % 4 == 2 and rang + 1 < len(sons)
            agent.reponse = REPONSE_LONGUE if par_la_voix else REPONSE
            if deja_dite is None:
                repere, (_, fin) = len(client.recus), micro.dire(son)
            else:
                (_, fin), repere = deja_dite
                deja_dite = None
            fin_de_phrase = await fin

            definitif = await client.attendre(
                repere, lambda t, c: t == "texte" and c["qui"] == "vous" and c["definitif"]
            )
            if definitif is None:
                mesures["perdues"].append(texte)
                await asyncio.sleep(1.5)
                continue
            mesures["texte"].append(definitif[0] - fin_de_phrase)
            if mots(definitif[1]["texte"]) != mots(texte):
                mesures["mal_entendues"].append((texte, definitif[1]["texte"]))

            sonne = await client.attendre(
                repere, lambda t, c: t == "son" and c["phrase"] != "" and c["phrase"] in agent.reponse
            )
            avant = [i for i, t, c in client.recus[repere:] if t == "son" and c["phrase"] in LIAISONS]
            if sonne is not None and any(i < sonne[0] for i in avant):
                mesures["liaisons"].append(texte)
            if sonne is None:
                mesures["sans_son"].append(texte)
                await asyncio.sleep(1.5)
                continue
            mesures["premier_son"].append(sonne[0] - agent.repondu_a)
            mesures["bout_en_bout"].append(sonne[0] - fin_de_phrase)
            generation = sonne[1]["generation"]
            await echange.recevoir(contrat.Joue(True, generation))
            # Au moins 1,3 s après la phrase : plus tôt, la suivante en serait la suite.
            await asyncio.sleep(max(0.4, fin_de_phrase + 1.3 - time.monotonic()))

            coupe = len(client.recus)
            if par_la_voix:
                suite = micro.dire(sons[rang + 1][1])
                parle_a = await suite[0]
                vide = await client.attendre(coupe, lambda t, c: t == "vider", 3.0)
                if vide is None:
                    mesures["voix_sans_coupure"].append(texte)
                else:
                    mesures["coupure_voix"].append(vide[0] - parle_a)
                baisse = await client.attendre(coupe, lambda t, c: t == "baisser" and c["actif"], 0.1)
                if baisse is not None:
                    mesures["baisser"].append(baisse[0] - parle_a)
                deja_dite = suite, coupe
            else:
                appui = time.monotonic()
                await echange.recevoir(contrat.Couper())
                vide = await client.attendre(coupe, lambda t, c: t == "vider", 3.0)
                if vide is None:
                    mesures["bouton_sans_coupure"].append(texte)
                    continue
                await asyncio.sleep(0.2)
                apres = [i for i, t, c in client.recus[coupe:] if t == "son" and c["generation"] == generation]
                mesures["coupure_bouton"].append(max([vide[0], *apres]) - appui)
    finally:
        debit.cancel()
        await asyncio.gather(debit, return_exceptions=True)
        await echange.fermer()
    return mesures


# --- ce qui se mesure sans temps réel ----------------------------------------------------------------------------------


class _Relevee:
    """La fin de tour, avec ce qu'elle a répondu."""

    def __init__(self, fin_de_tour) -> None:
        self.fin_de_tour = fin_de_tour
        self.rendues: list[float] = []

    def probabilite(self, pcm: bytes) -> float:
        self.rendues.append(self.fin_de_tour.probabilite(pcm))
        return self.rendues[-1]


async def ecouter(moteurs: Moteurs, pcm: bytes) -> tuple[list[ecoute.Evenement], list[float]]:
    """Ce que l'oreille fait d'un son, donné plus vite que le temps : elle compte en son reçu."""
    releve = _Relevee(moteurs.fin_de_tour)
    moteurs = Moteurs(
        moteurs.transcripteur, moteurs.relecteur, moteurs.detecteur, releve, moteurs.voix
    )
    evenements: list[ecoute.Evenement] = []

    async def noter(evenement: ecoute.Evenement) -> None:
        evenements.append(evenement)

    oreille = ecoute.Oreille(moteurs, ecoute.Reglages(), noter)
    try:
        for debut in range(0, len(pcm), OCTETS_BLOC):
            await oreille.ajouter(pcm[debut : debut + OCTETS_BLOC])
            await oreille.attendre()
    finally:
        await oreille.fermer()
    return evenements, releve.rendues


def des_bruits() -> dict[str, np.ndarray]:
    """Imités : des chocs secs, et des souffles brefs filtrés comme une voix."""

    def choc(duree_s: float = 0.004) -> np.ndarray:
        n = int(duree_s * CADENCE)
        return HASARD.standard_normal(n) * 12000 * np.exp(-np.arange(n) / (n / 4))

    def souffle(duree_s: float, bas: float, haut: float, fort: float) -> np.ndarray:
        n = int(duree_s * CADENCE)
        spectre = np.fft.rfft(HASARD.standard_normal(n))
        frequences = np.fft.rfftfreq(n, 1 / CADENCE)
        spectre[(frequences < bas) | (frequences > haut)] = 0
        valeurs = np.fft.irfft(spectre, n)
        temps = np.arange(n) / CADENCE
        enveloppe = np.minimum(1, temps / 0.015) * np.exp(-temps / (duree_s / 3))
        return valeurs / np.abs(valeurs).max() * fort * enveloppe

    def suite(*morceaux: np.ndarray, ecart_s: float = 0.15) -> np.ndarray:
        ecart = np.zeros(int(ecart_s * CADENCE))
        return np.concatenate([p for morceau in morceaux for p in (morceau, ecart)])

    return {
        "un clic": suite(choc()),
        "trois clics": suite(choc(), choc(), choc()),
        "clavier": suite(*[choc(0.008) for _ in range(12)], ecart_s=0.08),
        "toux": suite(souffle(0.25, 150, 4000, 22000), souffle(0.3, 150, 3000, 18000)),
        "toux longue": suite(*[souffle(0.3, 200, 3500, 24000) for _ in range(3)], ecart_s=0.1),
        "raclement de gorge": suite(souffle(0.6, 80, 1200, 12000)),
    }


async def les_bruits(neufs) -> list[str]:
    lignes = []
    for nom, son in des_bruits().items():
        total = np.concatenate((np.zeros(CADENCE), son, np.zeros(2 * CADENCE)))
        moteurs = neufs()
        evenements, _ = await ecouter(moteurs, en_pcm(total + bruit(len(total), BRUIT_DE_MICRO)))
        vus = [
            type(e).__name__ + (f" « {e.texte} »" if isinstance(e, ecoute.PhraseFinie) else "")
            for e in evenements
            if not isinstance(e, ecoute.Provisoire)
        ]
        relu = moteurs.relecteur.relire(en_pcm(son))
        lignes.append(f"  {nom:<20} oreille : {', '.join(vus) or 'rien'} ; Parakeet seul : « {relu} »")
    return lignes


async def le_telephone(neufs, voix: pocket.Pocket, sons: list[tuple[str, np.ndarray]]) -> list[str]:
    """Le son d'un appel : entre les mots, -90 dB, sans bruit de fond. Face à un micro qui souffle."""

    def monter(morceaux: list[np.ndarray], pause_s: float, telephone: bool) -> bytes:
        pause = np.zeros(int(pause_s * CADENCE))
        total = np.zeros(CADENCE // 2)
        for rang, morceau in enumerate(morceaux):
            total = np.concatenate((total, morceau, pause if rang + 1 < len(morceaux) else np.zeros(0)))
        total = np.concatenate((total, np.zeros(2 * CADENCE)))
        if not telephone:
            return en_pcm(total + bruit(len(total), BRUIT_DE_MICRO))
        pas = CADENCE // 100
        for i in range(0, len(total), pas):
            if niveau(total[i : i + pas]) < SEUIL_PAROLE:
                total[i : i + pas] = bruit(len(total[i : i + pas]), BRUIT_DE_TELEPHONE)
        return en_pcm(total)

    async def juger(montages: list[tuple[str, list[np.ndarray]]], pause_s: float, telephone: bool) -> str:
        coupees, reprises, muettes, tours = 0, 0, 0, []
        for _, morceaux in montages:
            evenements, probabilites = await ecouter(neufs(), monter(morceaux, pause_s, telephone))
            finies = [e for e in evenements if isinstance(e, (ecoute.PhraseFinie, ecoute.PhraseReprise))]
            coupees += len(finies) > 1
            reprises += any(isinstance(e, ecoute.PhraseReprise) for e in finies)
            muettes += not finies
            tours += probabilites[:1]
        median = f"{statistics.median(tours):.2f}" if tours else "-"
        return (
            f"{coupees} conclue(s) avant la fin sur {len(montages)} (dont {reprises} réunie(s) par la reprise), "
            f"{muettes} sans texte, "
            f"Smart Turn au premier silence : {median} (médiane)"
        )

    entieres = [(texte, [son]) for texte, son in sons if len(mots(texte).split()) > 2][:10]
    # La première moitié se dit avec une virgule : seule, elle tomberait comme une fin de phrase.
    hesitantes = [
        (f"{debut} {suite}", [await fabriquer(voix, f"{debut.rstrip(',')},"), await fabriquer(voix, suite)])
        for debut, suite in AVEC_PAUSE
    ]
    lignes = []
    for telephone, lieu in ((False, "micro (-60 dB)"), (True, "téléphone (-90 dB)")):
        lignes.append(f"  {lieu:<20} phrases d'un trait : {await juger(entieres, 0, telephone)}")
        for pause_s in PAUSES_S:
            lignes.append(f"  {lieu:<20} pause de {pause_s} s : {await juger(hesitantes, pause_s, telephone)}")
    return lignes


# --- le banc ----------------------------------------------------------------------------------------------------------


def resume(nom: str, valeurs: list[float], attendu: float | None = None) -> str:
    if not valeurs:
        return f"  {nom:<44} aucune mesure"
    tri = sorted(valeurs)
    neuf = tri[min(len(tri) - 1, int(0.9 * len(tri)))]
    ligne = f"  {nom:<44} médiane {statistics.median(tri):.2f} s, p90 {neuf:.2f} s, max {tri[-1]:.2f} s, n={len(tri)}"
    if attendu is not None:
        ligne += f" ; attendu ≤ {attendu} s : {'tenu' if statistics.median(tri) <= attendu else 'MANQUÉ'}"
        ligne += "" if tri[-1] <= attendu else " (au pire : MANQUÉ)"
    return ligne


def _processeurs() -> int:
    """Ceux que ce programme peut prendre."""
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 0


async def mesurer(arguments: argparse.Namespace) -> None:
    depart = time.monotonic()
    modeles.assurer(arguments.modeles)
    assures = time.monotonic()
    dossier_hf = arguments.modeles / modeles.POCKET
    voix = pocket.Pocket(
        pocket.commande(arguments.pocket, arguments.port), arguments.port, env=pocket.environnement(dossier_hf)
    )
    try:
        neufs = demarrage.charger(arguments.modeles, arguments.fils, voix)
        await demarrage.chauffer(neufs())
        pret = time.monotonic()
        print(f"Modèles assurés en {assures - depart:.1f} s, chargés et essayés en {pret - assures:.1f} s")
        print(f"Mémoire après chargement : service {memoire('self')} ; Pocket TTS {memoire(voix.pid)}")

        textes = [PHRASES[i % len(PHRASES)] for i in range(arguments.phrases)]
        sons = [(texte, await fabriquer(voix, texte)) for texte in textes]
        fabriques = time.monotonic()
        chrono = Chrono()
        mesures = await converser(chrono.autour(neufs()), sons, arguments.delai_agent)
        converse = time.monotonic()

        print(
            f"\n{arguments.phrases} phrases, faux agent à {arguments.delai_agent} s, "
            f"{arguments.fils} fils par transcription, {_processeurs()} processeurs"
        )
        print(resume("fin de phrase -> texte", mesures["texte"], 0.6))
        print(resume("phrase de l'agent -> premier son", mesures["premier_son"], 0.35))
        print(resume("fin de phrase -> premier son", mesures["bout_en_bout"]))
        print(resume("bouton couper -> silence", mesures["coupure_bouton"], 0.3))
        print(resume("parole qui coupe -> silence (dès son début)", mesures["coupure_voix"], 0.3))
        print(resume("parole qui coupe -> volume baissé", mesures["baisser"]))
        for cle, nom in (
            ("perdues", "phrases sans texte"),
            ("sans_son", "réponses sans son"),
            ("voix_sans_coupure", "paroles qui n'ont pas coupé"),
            ("bouton_sans_coupure", "boutons sans effet"),
        ):
            if mesures[cle]:
                print(f"  {nom} : {mesures[cle]}")
        print(f"  réponses précédées d'une liaison : {len(mesures['liaisons'])}")
        print(f"  texte différent de ce qui était dit : {len(mesures['mal_entendues'])}")
        for dit, entendu in mesures["mal_entendues"]:
            print(f"    dit « {dit} », entendu « {entendu} »")

        print("\nTemps des moteurs pendant la conversation")
        print("\n".join(chrono.lignes()))

        print("\nBruits (imités)")
        print("\n".join(await les_bruits(neufs)))
        if arguments.fin_de_tour:
            print("\nFin de tour")
            print("\n".join(await le_telephone(neufs, voix, sons)))

        print(f"\nMémoire à la fin : service {memoire('self')} ; Pocket TTS {memoire(voix.pid)}")
        print(f"Durée : {time.monotonic() - depart:.0f} s, dont conversation {converse - fabriques:.0f} s")
    finally:
        await voix.fermer()


def main() -> None:
    lecture = argparse.ArgumentParser(description="Le banc de la voix")
    lecture.add_argument("--phrases", type=int, default=20)
    lecture.add_argument("--modeles", type=Path, default=Path("/donnees/modeles"))
    lecture.add_argument("--pocket", default="/opt/pocket-tts/pocket-tts")
    lecture.add_argument("--port", type=int, default=pocket.PORT)
    lecture.add_argument("--fils", type=int, default=4)
    lecture.add_argument("--delai-agent", type=float, default=0.9)
    lecture.add_argument("--fin-de-tour", action="store_true")
    asyncio.run(mesurer(lecture.parse_args()))


if __name__ == "__main__":
    main()
