"""Les modèles : d'où ils viennent, et leur arrivée sur le volume.

Chacun est pris à une révision fixe et vérifié par sa taille et son empreinte, à chaque démarrage. Un téléchargement
se fait à côté (`.partiel`), se reprend là où il s'est coupé, et ne prend son nom qu'une fois vérifié. Le dossier est
verrouillé le temps de tout cela : deux démarrages ne l'écrivent pas à la fois.

Les poids de Pocket TTS sont rangés comme le cache de Hugging Face les range : le programme les y trouve sans réseau.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx

try:
    import fcntl
except ImportError:  # Windows, pour les essais sur un poste : le service, lui, tourne sous Linux
    fcntl = None

journal = logging.getLogger("atelier_voix.modeles")

ESSAIS = 3  # de suite sans rien recevoir de plus, avant de renoncer
_BLOC = 1 << 20

NEMOTRON = "nemotron"
PARAKEET = "parakeet"
SMART_TURN = "smart-turn/smart-turn-v3.2-cpu.onnx"
SILERO = "silero/silero_vad.onnx"
POCKET = "hf"  # le HF_HOME du programme
_POCKET_DEPOT = "kyutai/pocket-tts-without-voice-cloning"
_POCKET_CACHE = f"{POCKET}/hub/models--{_POCKET_DEPOT.replace('/', '--')}/snapshots"


class ModeleRefuse(Exception):
    """Un modèle n'a pas pu être pris tel qu'attendu : le service ne démarre pas."""


@dataclass(frozen=True)
class Modele:
    chemin: str  # sous le dossier des modèles
    adresse: str
    taille: int
    sha256: str


def _hugging_face(depot: str, revision: str, nom: str) -> str:
    return f"https://huggingface.co/{depot}/resolve/{revision}/{nom}"


def _transducteur(dossier: str, depot: str, revision: str, *fichiers: tuple[str, int, str]) -> tuple[Modele, ...]:
    return tuple(
        Modele(f"{dossier}/{nom}", _hugging_face(depot, revision, nom), taille, sha256)
        for nom, taille, sha256 in fichiers
    )


def _pocket(revision: str, nom: str, taille: int, sha256: str) -> Modele:
    return Modele(f"{_POCKET_CACHE}/{revision}/{nom}", _hugging_face(_POCKET_DEPOT, revision, nom), taille, sha256)


# Nemotron 3.5 ASR en flux, blocs de 320 ms, int8 (OpenMDW-1.1, NVIDIA).
_NEMOTRON = _transducteur(
    NEMOTRON,
    "csukuangfj2/sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-320ms-int8-2026-06-11",
    "424ce58898995b713f84341f2e1492f9207a26aa",
    ("encoder.int8.onnx", 657601518, "f79c3fcc149f268b54b7d5754bdc2ba5c47c16b1fc70d15728a56f6efbf60ca5"),
    ("decoder.int8.onnx", 14978075, "19f9c98fc6d0a2c33a65a43b36fdb2e914c26c0aa9764be3aebc502a1e982fb0"),
    ("joiner.int8.onnx", 9504438, "4101c7c679a0bc30483794b27a059e34e79232aa2068d78d51231a22c8b0d7ce"),
    ("tokens.txt", 131440, "729cc103155bafa785f9cd45746cd41cabe97eab7182fc04d594129587958f8a"),
)

# Parakeet TDT 0.6B v3, int8 (CC-BY-4.0, NVIDIA).
_PARAKEET = _transducteur(
    PARAKEET,
    "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    "1b9656b62082e659d631466eedad15e7fa75b2e0",
    ("encoder.int8.onnx", 653312901, "75746d7d8c3c386eb12e4a853f97bc821c577f2635aba078777ed3466c5dfd2f"),
    ("decoder.int8.onnx", 11845274, "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5"),
    ("joiner.int8.onnx", 6355277, "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98"),
    ("tokens.txt", 93939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
)

MODELES: tuple[Modele, ...] = (
    *_NEMOTRON,
    *_PARAKEET,
    # Smart Turn v3.2 (BSD-2-Clause, Daily).
    Modele(
        SMART_TURN,
        _hugging_face("pipecat-ai/smart-turn-v3", "f766f81d3cfdf7737ac64aad813d91bbfd56bf93", "smart-turn-v3.2-cpu.onnx"),
        8679182,
        "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f",
    ),
    # Silero VAD v5.1.2 (MIT).
    Modele(
        SILERO,
        "https://raw.githubusercontent.com/snakers4/silero-vad/6478567951ae5c9979ad7b234185b5515f4be7a1/"
        "src/silero_vad/data/silero_vad.onnx",
        2327524,
        "2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f",
    ),
    # Pocket TTS en français (CC-BY-4.0, Kyutai) et la voix « estelle » (CC0).
    _pocket(
        "1e08e6a23401048648a9fdcfde2f89348215c2a7",
        "languages/french/model.safetensors",
        219029196,
        "56366cfed6c25bfcd3bf4c61e66e06efaf52e78a5d06e1dcade1c588495bc699",
    ),
    _pocket(
        "8843db76457a91db32077edf8dfcd1c0e3e755fd",
        "languages/french/tokenizer.json",
        246403,
        "6211acffe9cb95172f71f0051f18e26ea305b2b32ea00b331ee976551c70887f",
    ),
    _pocket(
        "a3055dcb533cf2ec90458008a01e7cef550bae2a",
        "languages/french/embeddings/estelle.safetensors",
        7571256,
        "d9efd55657f74ba9483caec23f9fd1d155e121b058feef86af3760d54ea8aa15",
    ),
)


def assurer(dossier: Path, modeles: Iterable[Modele] = MODELES, *, transport: httpx.BaseTransport | None = None) -> None:
    """Rend la main quand chaque modèle est sur le volume, vérifié ; lève `ModeleRefuse` sinon."""
    delais = httpx.Timeout(30.0, read=60.0)
    dossier = Path(dossier)
    with _verrou(dossier), httpx.Client(follow_redirects=True, timeout=delais, transport=transport) as client:
        for modele in modeles:
            _assurer_un(client, dossier, modele)


@contextlib.contextmanager
def _verrou(dossier: Path) -> Iterator[None]:
    """Un seul démarrage à la fois sur ce volume : le second attend, puis trouve les modèles déjà là."""
    dossier.mkdir(parents=True, exist_ok=True)
    if fcntl is None:
        yield
        return
    tenu = os.open(dossier, os.O_RDONLY)
    try:
        fcntl.flock(tenu, fcntl.LOCK_EX)
        yield
    finally:
        os.close(tenu)  # le verrou part avec, comme à la mort du processus


def _assurer_un(client: httpx.Client, dossier: Path, modele: Modele) -> None:
    final = dossier / modele.chemin
    if final.is_file():
        if final.stat().st_size == modele.taille and _empreinte(final) == modele.sha256:
            return
        journal.warning("%s : abîmé sur le volume, il est repris", modele.chemin)
        final.unlink()
    final.parent.mkdir(parents=True, exist_ok=True)
    partiel = final.with_name(final.name + ".partiel")
    journal.info("Téléchargement de %s (%d Mo)", modele.chemin, modele.taille // 1_000_000)
    _telecharger(client, modele, partiel)
    if _empreinte(partiel) != modele.sha256:
        partiel.unlink()
        raise ModeleRefuse(f"{modele.chemin} : empreinte inattendue")
    os.replace(partiel, final)


def _telecharger(client: httpx.Client, modele: Modele, partiel: Path) -> None:
    """Complète `partiel` jusqu'à la taille attendue, en reprenant après chaque coupure."""
    sans_rien = 0
    cause = "réponse incomplète"
    while (recu := _taille(partiel)) != modele.taille:
        if recu > modele.taille:
            partiel.unlink()
            raise ModeleRefuse(f"{modele.chemin} : taille inattendue")
        if sans_rien >= ESSAIS:
            raise ModeleRefuse(f"{modele.chemin} : téléchargement interrompu ({cause})")
        entetes = {"Accept-Encoding": "identity"}
        if recu:
            entetes["Range"] = f"bytes={recu}-"
        try:
            with client.stream("GET", modele.adresse, headers=entetes) as reponse:
                reponse.raise_for_status()
                # Un serveur qui ignore la plage rend tout : on recommence le fichier.
                with partiel.open("ab" if reponse.status_code == 206 else "wb") as fichier:
                    for bloc in reponse.iter_bytes():
                        fichier.write(bloc)
                        if fichier.tell() > modele.taille:
                            break
        except httpx.HTTPError as erreur:
            cause = type(erreur).__name__
        sans_rien = 0 if _taille(partiel) > recu else sans_rien + 1


def _taille(fichier: Path) -> int:
    return fichier.stat().st_size if fichier.is_file() else 0


def _empreinte(fichier: Path) -> str:
    condense = hashlib.sha256()
    with fichier.open("rb") as flux:
        while bloc := flux.read(_BLOC):
            condense.update(bloc)
    return condense.hexdigest()
