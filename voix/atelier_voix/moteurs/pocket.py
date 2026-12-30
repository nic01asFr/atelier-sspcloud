"""La voix : Pocket TTS, son programme compilé, lancé à côté du service et interrogé sur la machine même.

S'il meurt, la phrase en cours est perdue et il est relancé. S'il ne démarre plus, ou si ses synthèses échouent l'une
après l'autre, il se dit en panne. Il sert une phrase à la fois : la seconde demandée attend, et fermer la première en
cours de route la lui fait abandonner.

Il ne reçoit rien de l'environnement du service, et aucun accès au réseau : ses poids sont déjà sur le volume.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import logging
import os
import struct
import subprocess
import threading
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import httpx

journal = logging.getLogger("atelier_voix.pocket")

PORT = 8765
VOIX = "estelle"  # enregistrement de Kyutai, libre de droits (CC0)
EN_TETE = 44  # l'en-tête du WAV en flux, avant le premier échantillon
_DELAIS = httpx.Timeout(10.0, read=30.0)
ECHECS_AVANT_PANNE = 2  # démarrages, ou synthèses, ratés de suite


class PocketMort(RuntimeError):
    """Le programme ne démarre pas."""


class FormatInattendu(RuntimeError):
    """Ce qu'il rend n'est pas du PCM 16 bits mono à 24 kHz : le jouer serait du bruit."""


def commande(binaire: str, port: int = PORT) -> list[str]:
    return [
        binaire, "serve", "--language", "french", "--quantize", "--default-voice", VOIX,
        "--host", "127.0.0.1", "--port", str(port),
    ]  # fmt: skip


def environnement(dossier_hf: Path) -> dict[str, str]:
    """Tout ce que le programme voit. `HF_HUB_OFFLINE` seul ne l'arrête pas : une adresse morte, si."""
    env = {
        "HOME": "/tmp",
        "HF_HOME": str(dossier_hf),
        "HF_ENDPOINT": "http://127.0.0.1:9",
        "HF_HUB_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
    }
    # Sans elles, un programme Windows ne s'ouvre pas : pour les essais sur le poste.
    env.update({nom: os.environ[nom] for nom in ("PATH", "SYSTEMROOT") if nom in os.environ})
    return env


class Pocket:
    """Une `Voix`. `demande` : la commande qui lance le programme, à l'écoute sur `port`."""

    def __init__(
        self,
        demande: Sequence[str],
        port: int = PORT,
        *,
        env: dict[str, str] | None = None,
        delai_pret_s: float = 60.0,
    ) -> None:
        self._commande = list(demande)
        self._url = f"http://127.0.0.1:{port}"
        self._env = env
        self._delai_pret_s = delai_pret_s
        self._processus: subprocess.Popen[bytes] | None = None
        self._pret = False
        self._dit: collections.deque[str] = collections.deque(maxlen=3)  # ses dernières lignes avant d'être prêt
        self._verrou = asyncio.Lock()
        self._echecs = 0  # démarrages ratés depuis le dernier réussi
        self._rates = 0  # synthèses ratées depuis la dernière réussie
        self._mort_comptee: subprocess.Popen[bytes] | None = None  # celui dont la mort est déjà dans ce compte
        self._ferme = False

    @property
    def en_panne(self) -> bool:
        return max(self._echecs, self._rates) >= ECHECS_AVANT_PANNE

    @property
    def pid(self) -> int | None:
        return self._processus.pid if self._processus is not None else None

    async def demarrer(self) -> None:
        """Rend la main quand le programme répond ; le lance s'il ne tourne pas, sauf après `fermer`."""
        async with self._verrou:
            if self._ferme:
                raise PocketMort("la voix est fermée")
            try:
                if self._processus is None or self._processus.poll() is not None:
                    self._lancer()
                if not self._pret:
                    await self._attendre()
            except PocketMort:
                if not self._ferme:  # arrêté par nous, ce n'est pas une panne
                    self._echecs += 1
                raise

    async def dire(self, texte: str) -> AsyncIterator[bytes]:
        await self.demarrer()
        processus = self._processus
        try:
            async with httpx.AsyncClient(verify=False, trust_env=False, timeout=_DELAIS) as client:
                async with client.stream("POST", f"{self._url}/tts", data={"text": texte}) as reponse:
                    reponse.raise_for_status()
                    async for son in _sans_l_en_tete(reponse.aiter_raw()):
                        yield son
        except httpx.ReadTimeout:
            journal.error("Pocket TTS ne répond plus : il est arrêté.")
            await self._tuer(processus)
            self._compter_le_rate(processus)
            raise
        except httpx.HTTPError:
            await self._relancer_s_il_est_mort(processus)
            self._compter_le_rate(processus)
            raise
        except FormatInattendu:
            self._compter_le_rate(processus)
            raise
        self._rates = 0  # une synthèse coupée en route n'arrive pas ici : elle ne dit rien

    async def fermer(self) -> None:
        """Définitive : un démarrage qui attendait son tour ne relance rien."""
        self._ferme = True
        processus, self._processus, self._pret = self._processus, None, False
        if processus is None:
            return
        processus.terminate()
        try:
            await asyncio.to_thread(processus.wait, 3)
        except subprocess.TimeoutExpired:
            processus.kill()
            await asyncio.to_thread(processus.wait)

    def _lancer(self) -> None:
        self._pret = False
        self._dit.clear()
        try:
            self._processus = subprocess.Popen(
                self._commande,
                env=self._env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        except OSError as erreur:
            raise PocketMort(f"programme introuvable ({type(erreur).__name__})") from None
        threading.Thread(target=self._lire, args=(self._processus,), daemon=True).start()

    def _lire(self, processus: subprocess.Popen[bytes]) -> None:
        """Vide sa sortie, sans quoi il finirait par attendre ; rien n'en est gardé une fois prêt."""
        with processus.stdout as sortie:
            for ligne in sortie:
                if not self._pret:
                    self._dit.append(ligne.decode("utf-8", "replace").strip()[:300])

    async def _attendre(self) -> None:
        processus = self._processus
        fin = asyncio.get_running_loop().time() + self._delai_pret_s
        async with httpx.AsyncClient(verify=False, trust_env=False, timeout=2.0) as client:
            while asyncio.get_running_loop().time() < fin:
                if processus.poll() is not None:
                    await asyncio.sleep(0.1)  # que ses dernières lignes soient lues
                    raise PocketMort(f"arrêté au démarrage, code {processus.returncode} : {' | '.join(self._dit)}")
                try:
                    if (await client.get(f"{self._url}/health")).is_success:
                        self._pret = True
                        self._echecs = 0
                        self._dit.clear()
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.05)
        await self._tuer(processus)
        raise PocketMort(f"pas prêt au bout de {self._delai_pret_s:.0f} s")

    async def _tuer(self, processus: subprocess.Popen[bytes]) -> None:
        """Attend sa mort : mourant, il passerait pour vivant, et sa fin compterait pour un second échec."""
        processus.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            await asyncio.to_thread(processus.wait, 3)

    def _compter_le_rate(self, processus: subprocess.Popen[bytes]) -> None:
        """Une mort emporte la phrase en cours et celle qui attendait son tour : elle ne compte qu'une fois."""
        if processus.poll() is not None:
            if processus is self._mort_comptee:
                return
            self._mort_comptee = processus
        self._rates += 1

    async def _relancer_s_il_est_mort(self, processus: subprocess.Popen[bytes]) -> None:
        """Tout de suite, sans attendre la phrase suivante : elle n'aura qu'à attendre qu'il soit prêt."""
        try:
            await asyncio.to_thread(processus.wait, 0.5)
        except subprocess.TimeoutExpired:
            return
        async with self._verrou:
            if self._processus is processus:
                journal.warning("Pocket TTS est mort (code %s) : il est relancé.", processus.returncode)
                self._lancer()


async def _sans_l_en_tete(morceaux: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Le son seul, par échantillons entiers."""
    tete = bytearray()
    reste = b""
    async for morceau in morceaux:
        if len(tete) < EN_TETE:
            manque = EN_TETE - len(tete)
            tete += morceau[:manque]
            morceau = morceau[manque:]
            if len(tete) == EN_TETE:
                _verifier(bytes(tete))
        son = reste + morceau
        entier = len(son) - len(son) % 2
        son, reste = son[:entier], son[entier:]
        if son:
            yield son
    if len(tete) < EN_TETE:
        raise FormatInattendu("réponse sans son")


def _verifier(tete: bytes) -> None:
    pcm, canaux, cadence = struct.unpack_from("<HHI", tete, 20)
    (bits,) = struct.unpack_from("<H", tete, 34)
    if (tete[:4], tete[8:12], tete[36:40]) != (b"RIFF", b"WAVE", b"data") or (pcm, canaux, cadence, bits) != (
        1,
        1,
        24000,
        16,
    ):
        raise FormatInattendu("WAV inattendu")
