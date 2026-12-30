"""Les modèles : téléchargés une fois, vérifiés par leur empreinte, jamais à moitié sous leur nom."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import threading
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from atelier_voix import modeles

CONTENU = bytes(range(256)) * 400
ADRESSE = "https://modeles.exemple.test/essai.onnx"


def un_modele(contenu: bytes = CONTENU) -> modeles.Modele:
    return modeles.Modele("essai/essai.onnx", ADRESSE, len(contenu), hashlib.sha256(contenu).hexdigest())


class _Corps(httpx.SyncByteStream):
    """Le corps d'une réponse, qui casse après `coupe` octets."""

    def __init__(self, contenu: bytes, coupe: int | None) -> None:
        self.contenu = contenu
        self.coupe = coupe

    def __iter__(self) -> Iterator[bytes]:
        if self.coupe is None:
            yield self.contenu
            return
        yield self.contenu[: self.coupe]
        raise httpx.ReadError("ligne coupée")


class Depot(httpx.BaseTransport):
    """Sert `contenu`, à partir de l'octet demandé ; `coupes` : après combien d'octets casser chaque réponse."""

    def __init__(self, contenu: bytes = CONTENU, *coupes: int, plages: bool = True) -> None:
        self.contenu = contenu
        self.coupes = list(coupes)
        self.plages = plages
        self.demandes: list[str | None] = []  # l'en-tête Range de chaque demande

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        plage = request.headers.get("range")
        self.demandes.append(plage)
        debut = int(re.fullmatch(r"bytes=(\d+)-", plage)[1]) if plage and self.plages else 0
        coupe = self.coupes.pop(0) if self.coupes else None
        return httpx.Response(206 if debut else 200, stream=_Corps(self.contenu[debut:], coupe))


def fichiers(dossier: Path) -> list[str]:
    return sorted(f.relative_to(dossier).as_posix() for f in dossier.rglob("*") if f.is_file())


def test_telecharge_et_verifie(tmp_path: Path) -> None:
    modeles.assurer(tmp_path, [un_modele()], transport=Depot())
    assert (tmp_path / "essai" / "essai.onnx").read_bytes() == CONTENU
    assert fichiers(tmp_path) == ["essai/essai.onnx"]


def test_empreinte_fausse_refuse_de_demarrer(tmp_path: Path) -> None:
    autre = bytes(len(CONTENU))  # la bonne taille, un autre contenu
    with pytest.raises(modeles.ModeleRefuse, match="essai/essai.onnx : empreinte inattendue"):
        modeles.assurer(tmp_path, [un_modele()], transport=Depot(autre))
    assert fichiers(tmp_path) == [], "rien ne reste d'un contenu refusé"


def test_un_contenu_trop_long_est_refuse(tmp_path: Path) -> None:
    with pytest.raises(modeles.ModeleRefuse, match="taille inattendue"):
        modeles.assurer(tmp_path, [un_modele()], transport=Depot(CONTENU + b"en trop"))
    assert fichiers(tmp_path) == []


def test_telechargement_coupe_reprend_sans_fichier_a_moitie(tmp_path: Path) -> None:
    depot = Depot(CONTENU, 1000, 500, 0, 0, 0, 0, 0, 0)
    with pytest.raises(modeles.ModeleRefuse, match="téléchargement interrompu"):
        modeles.assurer(tmp_path, [un_modele()], transport=depot)
    assert fichiers(tmp_path) == ["essai/essai.onnx.partiel"], "rien sous le nom du modèle"
    assert (tmp_path / "essai" / "essai.onnx.partiel").read_bytes() == CONTENU[:1500]
    assert depot.demandes[:3] == [None, "bytes=1000-", "bytes=1500-"]

    suite = Depot()
    modeles.assurer(tmp_path, [un_modele()], transport=suite)
    assert suite.demandes == ["bytes=1500-"]
    assert (tmp_path / "essai" / "essai.onnx").read_bytes() == CONTENU
    assert fichiers(tmp_path) == ["essai/essai.onnx"]


def test_une_coupure_passagere_se_reprend_dans_le_meme_demarrage(tmp_path: Path) -> None:
    depot = Depot(CONTENU, 1000)
    modeles.assurer(tmp_path, [un_modele()], transport=depot)
    assert depot.demandes == [None, "bytes=1000-"]
    assert (tmp_path / "essai" / "essai.onnx").read_bytes() == CONTENU


def test_un_serveur_sans_plages_recommence(tmp_path: Path) -> None:
    depot = Depot(CONTENU, 1000, plages=False)
    modeles.assurer(tmp_path, [un_modele()], transport=depot)
    assert (tmp_path / "essai" / "essai.onnx").read_bytes() == CONTENU


def test_deja_la_ne_retelecharge_pas(tmp_path: Path) -> None:
    modeles.assurer(tmp_path, [un_modele()], transport=Depot())
    depot = Depot()
    modeles.assurer(tmp_path, [un_modele()], transport=depot)
    assert depot.demandes == []


def test_un_fichier_abime_sur_le_volume_est_repris(tmp_path: Path) -> None:
    modeles.assurer(tmp_path, [un_modele()], transport=Depot())
    (tmp_path / "essai" / "essai.onnx").write_bytes(bytes(len(CONTENU)))
    depot = Depot()
    modeles.assurer(tmp_path, [un_modele()], transport=depot)
    assert depot.demandes == [None]
    assert (tmp_path / "essai" / "essai.onnx").read_bytes() == CONTENU


@pytest.mark.parametrize("contenu", [CONTENU, bytes(len(CONTENU))], ids=["accepte", "refuse"])
def test_le_dossier_reste_verrouille_le_temps_de_la_prise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contenu: bytes
) -> None:
    """Le verrou se rend aussi quand le modèle est refusé."""
    vu: list[object] = []

    @contextlib.contextmanager
    def verrou(dossier: Path):
        vu.append(("pris", dossier))
        try:
            yield
        finally:
            vu.append("rendu")

    class DepotVu(Depot):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            vu.append("demande")
            return super().handle_request(request)

    monkeypatch.setattr(modeles, "_verrou", verrou)
    with contextlib.suppress(modeles.ModeleRefuse):
        modeles.assurer(tmp_path, [un_modele()], transport=DepotVu(contenu))
    assert vu == [("pris", tmp_path), "demande", "rendu"]


def test_un_second_demarrage_attend_le_premier(tmp_path: Path) -> None:
    fcntl = pytest.importorskip("fcntl")  # Linux seulement, comme le service
    tenu = os.open(tmp_path, os.O_RDONLY)
    fcntl.flock(tenu, fcntl.LOCK_EX)
    depot = Depot()
    second = threading.Thread(target=modeles.assurer, args=(tmp_path, [un_modele()]), kwargs={"transport": depot})
    second.start()
    try:
        second.join(0.3)
        assert second.is_alive() and depot.demandes == []
    finally:
        os.close(tenu)
    second.join(10)
    assert not second.is_alive() and depot.demandes == [None]


def test_les_modeles_sont_figes() -> None:
    """Chaque adresse porte une révision fixe, et chaque fichier sa taille et son empreinte."""
    assert len({m.chemin for m in modeles.MODELES}) == len(modeles.MODELES)
    for m in modeles.MODELES:
        assert m.adresse.startswith(("https://huggingface.co/", "https://raw.githubusercontent.com/")), m.chemin
        assert re.search(r"/[0-9a-f]{40}/", m.adresse), m.chemin
        assert m.taille > 0 and re.fullmatch(r"[0-9a-f]{64}", m.sha256), m.chemin
        assert not Path(m.chemin).is_absolute() and ".." not in m.chemin, m.chemin


@pytest.mark.parametrize(
    ("chemin", "debut"),
    [
        ("nemotron/encoder.int8.onnx", "f79c3fcc149f"),
        ("parakeet/encoder.int8.onnx", "75746d7d8c3c"),
        ("smart-turn/smart-turn-v3.2-cpu.onnx", "2bb026316b14"),
        ("silero/silero_vad.onnx", "2623a2953f6f"),
    ],
)
def test_les_empreintes_sont_celles_de_l_essai(chemin: str, debut: str) -> None:
    (modele,) = [m for m in modeles.MODELES if m.chemin == chemin]
    assert modele.sha256.startswith(debut)
