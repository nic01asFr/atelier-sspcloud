"""L'échange de fichiers avec un service de bureau (docs/vision/apps-bureau-contrat.md, sections 3 et 4).

Un faux service en mémoire, derrière `httpx.MockTransport`, tient le rôle de
Blender : il vérifie le jeton, sert la liste et les contenus, et refuse un
dépôt dont le sha256 annoncé ne correspond pas.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

from mcp_gateway.atelier.apps.bureaux import Jeton
from mcp_gateway.atelier.apps.echange import (
    CheminRefuse,
    ClientEchange,
    chemin_sur,
    deposer,
    rapatrier,
)
from mcp_gateway.atelier.apps.services_par_projet import ServiceParProjet

JETON = "jeton-blender-secret-0123456789"
SEUIL = 1000
SERVICE = ServiceParProjet(
    connecteur="blender",
    amont="http://blender-remote-mcp:8100",
    echange="/v1/projets/{slug}/fichiers",
    lourds_au_dela_octets=SEUIL,
    jeton=Jeton("entete", "Authorization", "entete", "Authorization"),
)
PREFIXE = "/v1/projets/bati-3d/fichiers"


def _sha(octets: bytes) -> str:
    return hashlib.sha256(octets).hexdigest()


class FauxService:
    def __init__(self) -> None:
        self.fichiers: dict[str, bytes] = {}
        self.liste_en_plus: list[dict] = []
        self.sha_menteur: dict[str, str] = {}
        self.statut: int = 200
        self.lectures: list[str] = []
        self.ouvertures: list[str] = []
        self.occupe_par: str = ""

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        if self.statut != 200:
            return httpx.Response(self.statut, text="refusé")
        if requete.headers.get("authorization") != f"Bearer {JETON}":
            return httpx.Response(401, text="jeton")
        chemin_url = unquote(requete.url.path)
        if requete.method == "POST" and chemin_url.endswith("/ouvrir"):
            slug = chemin_url.split("/")[-2]
            if self.occupe_par:
                return httpx.Response(
                    409,
                    json={"erreur": f"Blender travaille sur {self.occupe_par}", "occupe_par": self.occupe_par,
                          "reessayer_dans_s": 120},
                )
            self.ouvertures.append(slug)
            return httpx.Response(200, json={"projet": slug, "fichier": f"/projects/atelier/{slug}/{slug}.blend",
                                             "bascule": True})
        if not chemin_url.startswith(PREFIXE):
            return httpx.Response(404)
        reste = chemin_url[len(PREFIXE):].lstrip("/")
        if requete.method == "GET" and not reste:
            fichiers = [
                {"chemin": c, "taille": len(o), "sha256": self.sha_menteur.get(c, _sha(o))}
                for c, o in sorted(self.fichiers.items())
            ]
            return httpx.Response(200, json={"fichiers": fichiers + self.liste_en_plus})
        if requete.method == "GET":
            self.lectures.append(reste)
            if reste not in self.fichiers:
                return httpx.Response(404)
            return httpx.Response(200, content=self.fichiers[reste])
        if requete.method == "PUT":
            contenu = requete.read()
            if requete.headers.get("x-sha256") != _sha(contenu):
                return httpx.Response(400, text="sha")
            self.fichiers[reste] = contenu
            return httpx.Response(204)
        return httpx.Response(405)


@pytest.fixture
def service() -> FauxService:
    return FauxService()


@pytest.fixture
def client(service: FauxService) -> ClientEchange:
    return ClientEchange(SERVICE, JETON, transport=httpx.MockTransport(service))


@pytest.fixture
def projet(tmp_path: Path) -> Path:
    dossier = tmp_path / "bati-3d"
    dossier.mkdir()
    return dossier


def _tous_les_fichiers(racine: Path) -> set[str]:
    return {p.relative_to(racine).as_posix() for p in racine.rglob("*") if p.is_file()}


@pytest.mark.parametrize("bon", ["a.png", "rendus/a.png", "x/y/z.blend"])
def test_chemin_sur_accepte(bon: str) -> None:
    assert chemin_sur(bon) == bon


@pytest.mark.parametrize("hostile", ["../x", "/etc/x", "a/../../b", "", "a//b", "./a", "C:/x", "a\\..\\b"])
def test_chemin_sur_refuse(hostile: str) -> None:
    with pytest.raises(CheminRefuse):
        chemin_sur(hostile)


def test_rapatrie_puis_rien_a_faire(service: FauxService, client: ClientEchange, projet: Path) -> None:
    service.fichiers["rendus/a.png"] = b"image"
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.copies == ["rendus/a.png"] and not bilan.erreur
    assert (projet / "apps" / "blender" / "rendus" / "a.png").read_bytes() == b"image"
    service.lectures.clear()
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.inchanges == ["rendus/a.png"] and bilan.copies == []
    assert service.lectures == []


def test_le_service_gagne(service: FauxService, client: ClientEchange, projet: Path) -> None:
    service.fichiers["scene.blend"] = b"version du service"
    rapatrier(client, "bati-3d", projet, "blender")
    local = projet / "apps" / "blender" / "scene.blend"
    local.write_bytes(b"retouche locale")
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.copies == ["scene.blend"]
    assert local.read_bytes() == b"version du service"


def test_lourd_laisse_puis_demande(service: FauxService, client: ClientEchange, projet: Path) -> None:
    service.fichiers["gros.blend"] = b"x" * (SEUIL + 1)
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.laisses == [{"chemin": "gros.blend", "taille": SEUIL + 1}]
    assert not (projet / "apps" / "blender" / "gros.blend").exists()
    bilan = rapatrier(client, "bati-3d", projet, "blender", demandes=["gros.blend"])
    assert bilan.copies == ["gros.blend"]


@pytest.mark.parametrize("hostile", ["../x", "/etc/x", "a/../../b", ""])
def test_chemins_hostiles_refuses(service: FauxService, client: ClientEchange, projet: Path, hostile: str) -> None:
    service.liste_en_plus = [{"chemin": hostile, "taille": 3, "sha256": _sha(b"mal")}]
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.refuses == [hostile]
    assert bilan.copies == []
    assert _tous_les_fichiers(projet.parent) <= {"bati-3d/.gitignore"}


def test_sha_faux_rien_ecrit(service: FauxService, client: ClientEchange, projet: Path) -> None:
    service.fichiers["a.png"] = b"contenu"
    service.sha_menteur["a.png"] = _sha(b"autre chose")
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.erreur and bilan.copies == []
    cible = projet / "apps" / "blender"
    assert not cible.exists() or _tous_les_fichiers(cible) == set()


def test_deposer_envoie_sous_le_meme_chemin(service: FauxService, client: ClientEchange, projet: Path) -> None:
    (projet / "sources").mkdir()
    (projet / "sources" / "facade.jpg").write_bytes(b"photo")
    bilan = deposer(client, "bati-3d", projet, ["sources/facade.jpg"])
    assert bilan.copies == ["sources/facade.jpg"] and not bilan.erreur
    assert service.fichiers["sources/facade.jpg"] == b"photo"


def test_deposer_hors_du_projet_refuse(service: FauxService, client: ClientEchange, projet: Path) -> None:
    autre = projet.parent / "autre"
    autre.mkdir()
    (autre / "x").write_bytes(b"secret")
    demandes = ["../autre/x"]
    try:
        os.symlink(autre / "x", projet / "lien")
        demandes.append("lien")
    except (OSError, NotImplementedError):
        pass  # pas de lien symbolique possible ici (Windows sans droit)
    bilan = deposer(client, "bati-3d", projet, demandes)
    assert bilan.refuses == demandes
    assert service.fichiers == {}


def test_gitignore_complete_une_fois(service: FauxService, client: ClientEchange, projet: Path) -> None:
    (projet / ".gitignore").write_text("node_modules/", encoding="utf-8")
    service.fichiers["a.png"] = b"image"
    rapatrier(client, "bati-3d", projet, "blender")
    rapatrier(client, "bati-3d", projet, "blender")
    lignes = (projet / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert lignes == ["node_modules/", "apps/"]


def test_jeton_absent_du_bilan_et_des_erreurs(service: FauxService, client: ClientEchange, projet: Path) -> None:
    service.statut = 401
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.erreur
    assert JETON not in json.dumps(bilan.as_dict())
    bilan = deposer(client, "bati-3d", projet, [])
    assert JETON not in json.dumps(bilan.as_dict())


def test_service_injoignable_erreur_sans_exception(projet: Path) -> None:
    def tombe(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"injoignable {requete.url}")

    client = ClientEchange(SERVICE, JETON, transport=httpx.MockTransport(tombe))
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.erreur and JETON not in bilan.erreur


# ── Relecture finale : erreurs disque et liens ──────────────────────────


def _lier(lien: Path, cible: Path) -> None:
    """Un lien de dossier : symbolique, ou jonction sous Windows sans droit ; sinon le test est sauté."""
    try:
        os.symlink(cible, lien, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    try:
        import _winapi

        _winapi.CreateJunction(str(cible), str(lien))
    except (ImportError, OSError):
        pytest.skip("ni lien symbolique ni jonction possible ici")


def test_une_erreur_disque_n_arrete_pas_la_synchro(service: FauxService, client: ClientEchange, projet: Path) -> None:
    service.fichiers["a"] = b"fichier"
    service.fichiers["a/b"] = b"sous un fichier"
    service.fichiers["c.png"] = b"image"
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert "a" in bilan.copies and "c.png" in bilan.copies
    assert bilan.erreur


def test_un_lien_dans_le_miroir_ne_fait_rien_creer_dehors(
    service: FauxService, client: ClientEchange, projet: Path
) -> None:
    dehors = projet.parent / "dehors"
    dehors.mkdir()
    (projet / "apps" / "blender").mkdir(parents=True)
    _lier(projet / "apps" / "blender" / "x", dehors)
    service.fichiers["x/y/z"] = b"intrus"
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.refuses == ["x/y/z"]
    assert list(dehors.iterdir()) == []


def test_un_miroir_qui_est_un_lien_est_refuse(service: FauxService, client: ClientEchange, projet: Path) -> None:
    dehors = projet.parent / "dehors"
    dehors.mkdir()
    (projet / "apps").mkdir()
    _lier(projet / "apps" / "blender", dehors)
    service.fichiers["a.png"] = b"image"
    bilan = rapatrier(client, "bati-3d", projet, "blender")
    assert bilan.erreur and bilan.copies == []
    assert list(dehors.iterdir()) == []


# ── Ouvrir le projet chez le service (le bureau montre sa scène) ─────────────

def test_ouvrir_le_projet_chez_le_service(service: FauxService, client: ClientEchange) -> None:
    r = client.ouvrir("bati-3d")
    assert r["ouvert"] is True
    assert service.ouvertures == ["bati-3d"]


def test_ouvrir_un_projet_quand_un_autre_a_la_main(service: FauxService, client: ClientEchange) -> None:
    service.occupe_par = "projet-a"
    r = client.ouvrir("bati-3d")
    assert r["ouvert"] is False
    assert r["occupe_par"] == "projet-a"
    assert r["reessayer_dans_s"] == 120
    assert service.ouvertures == []


def test_ouvrir_service_en_panne_erreur_sans_jeton(service: FauxService, client: ClientEchange) -> None:
    from mcp_gateway.atelier.apps.echange import ErreurEchange

    service.statut = 500
    with pytest.raises(ErreurEchange) as exc:
        client.ouvrir("bati-3d")
    assert JETON not in str(exc.value)


def test_ouvrir_sans_interface_d_ouverture_ne_fait_rien() -> None:
    from dataclasses import replace

    autre = replace(SERVICE, echange="/v2/espace/{slug}/donnees")
    appels: list[httpx.Request] = []
    client = ClientEchange(autre, JETON, transport=httpx.MockTransport(lambda r: appels.append(r) or httpx.Response(200)))
    assert client.ouvrir("bati-3d") == {"ouvert": False, "sans_ouverture": True}
    assert appels == []
