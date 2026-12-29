"""Figer une création serveur, la mettre en service, y revenir (`docs/vision/diffusion.md`, lot 2).

Un vrai dépôt git, une vraie application lancée par le superviseur, et ce
qu'on lit en l'appelant : la version servie ne bouge pas quand l'arbre de
travail change, l'essai reste ouvert à côté, et une version qui ne démarre pas
laisse la précédente en service.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcp_gateway.atelier.apps.manifeste import instance_de_brouillon
from mcp_gateway.atelier.apps.service import ServiceApps
from mcp_gateway.atelier.apps.superviseur import PRET, ErreurApplication
from mcp_gateway.atelier.apps.versions import ECHEC, EN_COURS, PRETE, ErreurDeVersion
from mcp_gateway.atelier.config import AtelierSettings

pytestmark = pytest.mark.skipif(shutil.which("git") is None or shutil.which("sh") is None, reason="git ou sh absent")

SLUG = "demo"
NOM = "compteur"
ESSAI = instance_de_brouillon(NOM)

APP = '''
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
TEXTE = "un"
class G(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        corps = json.dumps({"texte": TEXTE, "env": dict(os.environ), "ici": os.getcwd()}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(corps))); self.end_headers()
        self.wfile.write(corps)
HTTPServer(("127.0.0.1", int(sys.argv[1])), G).serve_forever()
'''


def _git(racine: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(racine), *args], capture_output=True, text=True, check=True).stdout.strip()


class Banc:
    def __init__(self, tmp: Path) -> None:
        debut = 23000 + (os.getpid() % 150) * 40
        self.settings = AtelierSettings(work_dir=tmp / "work", apps_ports=f"{debut}-{debut + 30}")
        self.settings.ensure_dirs()
        self.racine = self.settings.projects_dir / SLUG
        (self.racine / "artifacts" / NOM).mkdir(parents=True)
        (self.racine / ".atelier").mkdir()
        _git(self.racine, "init", "-q", "-b", "main")
        for cle, valeur in (("user.name", "Essai"), ("user.email", "essai@exemple.fr"), ("core.autocrlf", "false")):
            _git(self.racine, "config", cle, valeur)
        self.app("un")
        self.manifeste()
        self.commandes()
        self.commit("première")
        self.service = ServiceApps(self.settings)
        self.versions = self.service.versions

    def app(self, texte: str) -> None:
        (self.racine / "app.py").write_text(APP.replace('"un"', json.dumps(texte)), encoding="utf-8")

    def manifeste(self, **champs: Any) -> None:
        donnees = {
            "version": 1, "commande": [sys.executable, "app.py", "{port}"], "repertoire": "../..",
            "sante": "/", "demarrage_s": 20, **champs,
        }
        (self.racine / "artifacts" / NOM / "artefact.json").write_text(json.dumps(donnees), encoding="utf-8")

    def commandes(self, **commandes: str) -> None:
        fiche = {"version": 1, "slug": SLUG, "titre": "Démo", "commandes": commandes}
        (self.racine / ".atelier" / "projet.json").write_text(json.dumps(fiche), encoding="utf-8")

    def commit(self, message: str) -> str:
        _git(self.racine, "add", "-A")
        _git(self.racine, "commit", "-q", "--allow-empty", "-m", message)
        return _git(self.racine, "rev-parse", "HEAD")

    async def figer(self, **k: Any) -> dict[str, Any]:
        v = await self.versions.figer(SLUG, NOM, **k)
        return await self.versions.attendre(SLUG, NOM, v["numero"])

    async def lire(self, instance: str = NOM) -> dict[str, Any]:
        await self.service.demarrer(SLUG, instance)
        cible = self.service.superviseur.cible(SLUG, instance)
        assert cible is not None, self.service.superviseur.journal(SLUG, instance)
        async with httpx.AsyncClient(trust_env=False) as client:
            return (await client.get(f"http://127.0.0.1:{cible.port}/")).json()


@pytest.fixture()
def banc(tmp_path: Path) -> Banc:
    return Banc(tmp_path)


def tourner(banc: Banc, scenario: Any) -> None:
    async def tout() -> None:
        try:
            await scenario()
        finally:
            await banc.service.superviseur.fermer()

    asyncio.run(tout())


# ── Figer ───────────────────────────────────────────────────────────────


def test_une_version_est_la_copie_du_commit(banc: Banc) -> None:
    commit = _git(banc.racine, "rev-parse", "HEAD")
    banc.app("pas encore commité")

    async def scenario() -> None:
        v = await banc.figer(resume="la première", par="conversation:a")
        assert (v["etat"], v["numero"], v["commit"]) == (PRETE, 1, commit)
        assert v["resume"] == "la première" and v["par"] == "conversation:a"
        assert v["hors_version"] == ["app.py"]
        copie = banc.versions.copie(SLUG, NOM, 1)
        assert '"un"' in (copie / "app.py").read_text(encoding="utf-8")
        assert not (copie / ".git").exists()
        assert not os.stat(copie / "app.py").st_mode & stat.S_IWGRP
        assert _git(banc.racine, "rev-parse", f"service/{NOM}/1") == commit

    tourner(banc, scenario)


def test_les_tests_du_projet_tournent_dans_la_copie(banc: Banc) -> None:
    """Un fichier oublié au commit se voit : la copie doit se suffire."""
    banc.commandes(tests="test -f oublie.txt")
    banc.commit("avec tests")
    (banc.racine / "oublie.txt").write_text("là", encoding="utf-8")

    async def scenario() -> None:
        v = await banc.figer()
        assert v["etat"] == ECHEC and "tests" in v["raison"]
        assert not banc.versions.copie(SLUG, NOM, 1).exists()
        assert _git(banc.racine, "tag") == ""
        banc.commit("sans oubli")
        v = await banc.figer()
        assert (v["etat"], v["numero"], v["tests"]) == (PRETE, 2, "réussis")

    tourner(banc, scenario)


def test_preparer_passe_avant_les_tests_et_sans_secret(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_OWNER_KEY", "cle-du-proprietaire")
    banc.commandes(preparer="echo pret > prepare.txt", tests='test -f prepare.txt && test -z "$ATELIER_OWNER_KEY"')
    banc.commit("préparer")

    async def scenario() -> None:
        v = await banc.figer()
        assert v["etat"] == PRETE, v
        assert (banc.versions.copie(SLUG, NOM, 1) / "prepare.txt").is_file()

    tourner(banc, scenario)


def test_des_tests_qui_modifient_le_code_ne_changent_pas_la_version(banc: Banc) -> None:
    banc.commandes(tests="echo casse > app.py")
    banc.commit("tests sales")

    async def scenario() -> None:
        v = await banc.figer()
        assert v["etat"] == PRETE
        assert '"un"' in (banc.versions.copie(SLUG, NOM, 1) / "app.py").read_text(encoding="utf-8")

    tourner(banc, scenario)


def test_un_echec_garde_la_fin_de_la_sortie(banc: Banc) -> None:
    banc.commandes(preparer="echo la-cause; exit 3")
    banc.commit("échec")

    async def scenario() -> None:
        v = await banc.figer()
        assert v["etat"] == ECHEC and "code 3" in v["raison"] and "la-cause" in v["sortie"]

    tourner(banc, scenario)


def test_une_commande_trop_longue_est_coupee(banc: Banc) -> None:
    banc.commandes(tests="sleep 60")
    banc.commit("lent")
    banc.versions.delai_s = 1.0

    async def scenario() -> None:
        v = await banc.figer()
        assert v["etat"] == ECHEC and "coupé" in v["raison"]

    tourner(banc, scenario)


def test_ce_qui_ne_se_fige_pas(banc: Banc) -> None:
    async def scenario() -> None:
        with pytest.raises(ErreurDeVersion, match="commit"):
            await banc.versions.figer(SLUG, NOM, commit="--output=/tmp/x")
        with pytest.raises(ErreurDeVersion):
            await banc.versions.figer(SLUG, NOM, commit="inconnu")
        (banc.racine / "artifacts" / "page").mkdir()
        with pytest.raises(ErreurDeVersion, match="serveur"):
            await banc.versions.figer(SLUG, "page")

    tourner(banc, scenario)


def test_le_meme_commit_ne_se_fige_pas_deux_fois(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.figer()
        encore = await banc.versions.figer(SLUG, NOM)
        assert encore["numero"] == 1 and encore["deja_figee"] is True

    tourner(banc, scenario)


def test_une_creation_non_commitee_le_dit(banc: Banc) -> None:
    (banc.racine / "artifacts" / "neuve").mkdir()
    shutil.copy(banc.racine / "artifacts" / NOM / "artefact.json", banc.racine / "artifacts" / "neuve")

    async def scenario() -> None:
        v = await banc.versions.figer(SLUG, "neuve")
        v = await banc.versions.attendre(SLUG, "neuve", v["numero"])
        assert v["etat"] == ECHEC and "commit" in v["raison"]

    tourner(banc, scenario)


def test_un_redemarrage_de_l_atelier_n_oublie_pas_une_version_en_cours(banc: Banc) -> None:
    banc.versions._ecrire(SLUG, NOM, {"numero": 1, "etat": EN_COURS, "commit": "a" * 40})  # noqa: SLF001
    (v,) = ServiceApps(banc.settings).versions.lister(SLUG, NOM)
    assert v["etat"] == ECHEC and "interrompue" in v["raison"]


# ── Servir, essayer, revenir ────────────────────────────────────────────


def test_la_version_servie_ne_bouge_pas_et_l_essai_reste_a_cote(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        banc.app("deux")
        assert (await banc.lire())["texte"] == "un"
        assert (await banc.lire(ESSAI))["texte"] == "deux"
        servie, essai = await banc.lire(), await banc.lire(ESSAI)
        assert servie["env"]["ATELIER_APP_VERSION"].startswith("1 ")
        assert essai["env"]["ATELIER_APP_VERSION"] == "brouillon"
        assert servie["env"]["ATELIER_APP_PREFIX"] == f"/{SLUG}/{NOM}"
        assert essai["env"]["ATELIER_APP_PREFIX"] == f"/{SLUG}/{NOM}/~brouillon"
        fiche = banc.service.fiche(SLUG, NOM, banc.service.manifeste(SLUG, NOM))
        assert fiche["version"] == 1 and fiche["brouillon"]["nom"] == ESSAI

    tourner(banc, scenario)


def test_revenir_a_la_version_precedente_puis_aux_fichiers(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.figer()
        banc.app("deux")
        banc.commit("deux")
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 2)
        assert (await banc.lire())["texte"] == "deux"
        rendu = await banc.service.servir(SLUG, NOM, 1)
        assert (rendu["avant"], rendu["version"]) == (2, 1)
        assert (await banc.lire())["texte"] == "un"
        banc.app("trois")
        await banc.service.servir(SLUG, NOM, None)
        assert (await banc.lire())["texte"] == "trois"
        assert banc.versions.en_service(SLUG, NOM) is None

    tourner(banc, scenario)


def test_une_visite_pendant_le_changement_ne_relance_pas_l_ancienne(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    """La visite vérifie l'ancienne copie au moment où la personne en sert une autre."""
    verifier, appels = banc.versions.verifier, []

    def lentement(slug: str, nom: str, numero: int) -> dict[str, Any]:
        # La vérification de la version 1 finit après l'arrêt de l'application, et
        # avant que la version 2, vérifiée une seconde fois, ne démarre.
        appels.append(numero)
        time.sleep(0.5 if numero == 1 else 0.8 if appels.count(2) == 2 else 0)
        return verifier(slug, nom, numero)

    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        await banc.service.arreter(SLUG, NOM)
        banc.app("deux")
        banc.commit("deux")
        await banc.figer()
        monkeypatch.setattr(banc.versions, "verifier", lentement)
        visite = asyncio.create_task(banc.service.demarrer(SLUG, NOM, attendre=False))
        await asyncio.sleep(0.1)
        await asyncio.gather(visite, banc.service.servir(SLUG, NOM, 2))
        assert (await banc.lire())["texte"] == "deux"

    tourner(banc, scenario)


def test_une_version_qui_ne_demarre_pas_laisse_la_precedente(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        (banc.racine / "app.py").write_text("raise SystemExit('cassee')\n", encoding="utf-8")
        banc.commit("cassee")
        await banc.figer()
        with pytest.raises(ErreurApplication, match="version 1 reste en service") as exc:
            await banc.service.servir(SLUG, NOM, 2)
        assert "cassee" in str(exc.value)
        assert banc.versions.en_service(SLUG, NOM) == 1
        assert (await banc.lire())["texte"] == "un"

    tourner(banc, scenario)


def test_une_copie_modifiee_ne_se_sert_pas(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.figer()
        fichier = banc.versions.copie(SLUG, NOM, 1) / "app.py"
        os.chmod(fichier, 0o644)
        fichier.write_text("print('autre')\n", encoding="utf-8")
        with pytest.raises(ErreurDeVersion, match="modifiée"):
            await banc.service.servir(SLUG, NOM, 1)
        with pytest.raises(ErreurDeVersion, match="n'existe pas"):
            await banc.service.servir(SLUG, NOM, 9)

    tourner(banc, scenario)


def test_un_manifeste_casse_dans_l_arbre_ne_coupe_pas_la_version_servie(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        (banc.racine / "artifacts" / NOM / "artefact.json").write_text("{", encoding="utf-8")
        (fiche,) = banc.service.lister(SLUG)
        assert (fiche["mode"], fiche["etat"], fiche["version"]) == ("serveur", PRET, 1)
        assert (await banc.lire())["texte"] == "un"

    tourner(banc, scenario)


# ── Données ─────────────────────────────────────────────────────────────


def test_les_donnees_survivent_aux_versions_et_l_essai_a_les_siennes(banc: Banc) -> None:
    banc.manifeste(donnees=True)
    banc.commit("données")

    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        servie = Path((await banc.lire())["env"]["ATELIER_APP_DONNEES"])
        essai = Path((await banc.lire(ESSAI))["env"]["ATELIER_APP_DONNEES"])
        assert servie == (banc.racine / "artifacts" / NOM / "donnees").resolve() and servie != essai
        (servie / "note.txt").write_text("à garder", encoding="utf-8")
        assert _git(banc.racine, "status", "--porcelain") == ""
        banc.app("deux")
        banc.commit("deux")
        await banc.figer()
        rendu = await banc.service.servir(SLUG, NOM, 2)
        assert Path(rendu["sauvegarde"]).is_file()
        assert (servie / "note.txt").read_text(encoding="utf-8") == "à garder"

    tourner(banc, scenario)


def test_sans_donnees_declarees_rien_n_est_cree(banc: Banc) -> None:
    async def scenario() -> None:
        assert "ATELIER_APP_DONNEES" not in (await banc.lire())["env"]
        assert not (banc.racine / "artifacts" / NOM / "donnees").exists()

    tourner(banc, scenario)


# ── Ménage ──────────────────────────────────────────────────────────────


def test_les_anciennes_copies_partent_sauf_celle_en_service(banc: Banc) -> None:
    banc.versions.copies_gardees = 2

    async def scenario() -> None:
        # Une préparation morte avec l'Atelier a laissé sa copie.
        banc.versions._ecrire(SLUG, "autre", {"numero": 1, "etat": EN_COURS, "commit": "a" * 40})
        banc.versions.copie(SLUG, "autre", 1).mkdir()
        await banc.versions._menage(SLUG, "autre")
        assert not banc.versions.copie(SLUG, "autre", 1).exists()
        for i in range(4):
            banc.commit(f"v{i}")
            await banc.figer()
            if i == 0:
                await banc.service.servir(SLUG, NOM, 1)
        presentes = [n for n in range(1, 5) if banc.versions.copie(SLUG, NOM, n).exists()]
        assert presentes == [1, 3, 4]
        with pytest.raises(ErreurDeVersion, match="copie"):
            await banc.service.servir(SLUG, NOM, 2)
        assert _git(banc.racine, "tag").count("service/") == 4

    tourner(banc, scenario)


def test_les_donnees_reviennent_quand_la_version_ne_demarre_pas(banc: Banc) -> None:
    """La version refusée a pu les convertir avant d'échouer : l'ancienne ne saurait plus les lire."""
    banc.manifeste(donnees=True)
    banc.commit("données")

    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        note = Path((await banc.lire())["env"]["ATELIER_APP_DONNEES"]) / "note.txt"
        note.write_text("forme 1", encoding="utf-8")
        (banc.racine / "app.py").write_text(
            "import os, pathlib\n"
            "pathlib.Path(os.environ['ATELIER_APP_DONNEES'], 'note.txt').write_text('forme 2')\n"
            "raise SystemExit(1)\n",
            encoding="utf-8",
        )
        banc.commit("convertit puis échoue")
        await banc.figer()
        with pytest.raises(ErreurDeVersion):
            await banc.service.servir(SLUG, NOM, 2)
        assert note.read_text(encoding="utf-8") == "forme 1"

    tourner(banc, scenario)


@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt", reason="liens symboliques")
def test_la_lecture_seule_ne_suit_pas_les_liens(banc: Banc, tmp_path: Path) -> None:
    """`.venv/bin/python` est un lien vers le Python du système : on n'y touche pas."""
    ailleurs = tmp_path / "ailleurs.txt"
    ailleurs.write_text("x", encoding="utf-8")
    ailleurs.chmod(0o644)
    banc.commandes(preparer=f"ln -s {ailleurs} lien")
    banc.commit("lien")

    async def scenario() -> None:
        v = await banc.figer()
        assert v["etat"] == PRETE, v
        assert stat.S_IMODE(ailleurs.stat().st_mode) == 0o644
        assert not os.stat(banc.versions.copie(SLUG, NOM, 1)).st_mode & stat.S_IWUSR

    tourner(banc, scenario)


# ── Ce que voient un agent et la personne ───────────────────────────────


def test_un_agent_n_arrete_pas_ce_qui_est_en_service(banc: Banc) -> None:
    from mcp_gateway.atelier.outils_conversation import OutilsAtelier

    outils = OutilsAtelier(store=None, projects=None, harness=None, apps=banc.service)

    async def appeler(outil: str, **args: Any) -> dict[str, Any]:
        r = await outils.appeler(outil, {"projet": SLUG, "nom": NOM, **args})
        assert not r["isError"], r
        return json.loads(r["content"][0]["text"])

    async def scenario() -> None:
        await banc.figer()
        await banc.service.servir(SLUG, NOM, 1)
        assert (await appeler("atelier_artefact_demarrer"))["nom"] == ESSAI
        assert (await appeler("atelier_artefact_verifier"))["artefact"]["nom"] == ESSAI
        assert (await appeler("atelier_artefact_arreter"))["nom"] == ESSAI
        assert banc.service.superviseur.etat(SLUG, NOM).etat == PRET
        assert (await appeler("atelier_artefact_journal"))["nom"] == ESSAI
        assert (await appeler("atelier_artefact_journal", en_service=True))["nom"] == NOM

    tourner(banc, scenario)


def test_sans_version_le_brouillon_n_existe_pas(banc: Banc) -> None:
    async def scenario() -> None:
        assert banc.service.instance_de_travail(SLUG, NOM) == NOM
        with pytest.raises(ErreurDeVersion, match="aucune version"):
            await banc.service.demarrer(SLUG, ESSAI)

    tourner(banc, scenario)


# ── Commandes ───────────────────────────────────────────────────────────


def _executer(atelier: Any, nom: str, arguments: dict[str, Any], ctx: Any = None) -> Any:
    from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte

    ctx = ctx or Contexte(acteur="conversation:a", origine=ORIGINE_MCP)
    return atelier.portal.call(lambda: atelier.app.state.commandes.executer(nom, arguments, ctx))


def test_les_commandes_figent_montrent_puis_servent_avec_accord(atelier: Any) -> None:
    from mcp_gateway.atelier.commandes.catalogue import APERCU, FAIT, REFUSE
    from mcp_gateway.atelier.commandes.modele import ORIGINE_INTERFACE, Contexte

    accord = Contexte(acteur="personne", origine=ORIGINE_INTERFACE, confirme=True)

    apps = atelier.app.state.apps
    banc = Banc.__new__(Banc)
    banc.settings, banc.racine = apps.settings, apps.settings.projects_dir / SLUG
    (banc.racine / "artifacts" / NOM).mkdir(parents=True)
    (banc.racine / ".atelier").mkdir()
    _git(banc.racine, "init", "-q", "-b", "main")
    for cle, valeur in (("user.name", "Essai"), ("user.email", "essai@exemple.fr"), ("core.autocrlf", "false")):
        _git(banc.racine, "config", cle, valeur)
    banc.app("un")
    banc.manifeste()
    banc.commandes()
    banc.commit("première")
    ou = {"projet": SLUG, "nom": NOM}

    fige = _executer(atelier, "atelier_version_figer", {**ou, "resume": "la première"})
    assert fige.statut == FAIT and "atelier_versions" in fige.charge["suite"]
    atelier.portal.call(lambda: apps.versions.attendre(SLUG, NOM, 1))
    vu = _executer(atelier, "atelier_versions", ou).charge
    assert (vu["en_service"], vu["versions"][0]["etat"]) == ("brouillon", PRETE)
    assert "aucun test" in vu["versions"][0]["tests"]

    # Un agent n'obtient qu'un aperçu : la personne met en service.
    apercu = _executer(atelier, "atelier_version_servir", {**ou, "version": 1})
    assert apercu.statut == APERCU
    assert apps.versions.en_service(SLUG, NOM) is None
    vue = apercu.charge["apercu"]
    assert vue["apres"] == "la version 1" and "aucun test" in vue["tests"]

    fait = _executer(atelier, "atelier_version_servir", {**ou, "version": 1}, accord)
    assert fait.statut == FAIT, fait.charge
    assert apps.versions.en_service(SLUG, NOM) == 1
    for version in (7, "zero", True, None):
        assert _executer(atelier, "atelier_version_servir", {**ou, "version": version}).statut == REFUSE
    retour = _executer(atelier, "atelier_version_servir", {**ou, "version": "brouillon"}, accord)
    assert retour.statut == FAIT and apps.versions.en_service(SLUG, NOM) is None
