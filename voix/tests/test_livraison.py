"""Ce qui est livré avec le service : l'image, le workflow qui la construit et le chart."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

VOIX = Path(__file__).parents[1]
DEPOT = VOIX.parent
CHART = DEPOT / "charts" / "voix"
WORKFLOW = DEPOT / ".github" / "workflows" / "image-voix.yml"


def lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


def nom(exigence: str) -> str:
    """Le nom d'un paquet, comme pip le compare."""
    return re.split(r"[<>=!~\[; ]", exigence, maxsplit=1)[0].lower().replace("_", "-")


# --- l'image ---


def test_la_base_de_l_image_est_prise_par_son_empreinte() -> None:
    assert re.search(r"^FROM python:3\.13-slim-bookworm@sha256:[0-9a-f]{64}$", lire(VOIX / "Dockerfile"), re.MULTILINE)


def test_l_image_installe_des_versions_figees() -> None:
    lignes = [ligne for ligne in lire(VOIX / "contraintes.txt").splitlines() if ligne and not ligne.startswith("#")]
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][A-Za-z0-9.]*", ligne) for ligne in lignes), lignes
    projet = tomllib.loads(lire(VOIX / "pyproject.toml"))["project"]
    demandes = {nom(d) for d in [*projet["dependencies"], *projet["optional-dependencies"]["moteurs"]]}
    assert demandes <= {nom(ligne) for ligne in lignes}, "chaque dépendance a sa version"
    assert re.search(r"pip install .*-c contraintes\.txt", lire(VOIX / "Dockerfile"))


# --- le workflow ---


def constructions() -> list[tuple[dict, dict]]:
    """Les travaux qui construisent l'image, avec leur pas de construction."""
    travaux = yaml.safe_load(lire(WORKFLOW))["jobs"].values()
    return [
        (travail, pas["with"])
        for travail in travaux
        for pas in travail["steps"]
        if pas.get("uses", "").startswith("docker/build-push-action")
    ]


def test_une_demande_de_fusion_construit_et_essaie_l_image_sans_la_publier() -> None:
    [(travail, construction)] = [(t, c) for t, c in constructions() if not c["push"]]
    assert travail["if"] == "github.event_name == 'pull_request'"
    assert construction["load"] is True
    assert travail["permissions"] == {"contents": "read"}
    assert not any(pas.get("uses", "").startswith("docker/login-action") for pas in travail["steps"])
    assert any(pas.get("name") == "Fumée" for pas in travail["steps"])
    assert "imagetools" not in str(travail["steps"])


def test_seule_la_branche_main_publie() -> None:
    [(travail, _)] = [(t, c) for t, c in constructions() if c["push"]]
    assert travail["if"] == "github.event_name != 'pull_request' && github.ref == 'refs/heads/main'"
    assert travail["permissions"] == {"contents": "read", "packages": "write"}


# --- le chart ---


def rendre(*options: str) -> subprocess.CompletedProcess[str]:
    helm = shutil.which("helm")
    if helm is None:
        pytest.skip("helm n'est pas installé")
    commande = [helm, "template", "voix", str(CHART), "--set", "atelier.url=https://atelier.exemple.org", *options]
    return subprocess.run(commande, capture_output=True, text=True, encoding="utf-8", timeout=60)


def ports_de_sortie(*options: str) -> list[int]:
    """Ceux ouverts vers n'importe quelle destination."""
    rendu = rendre("--show-only", "templates/networkpolicy.yaml", *options)
    assert rendu.returncode == 0, rendu.stderr
    [regle] = [regle for regle in yaml.safe_load(rendu.stdout)["spec"]["egress"] if "to" not in regle]
    return [port["port"] for port in regle["ports"]]


def test_le_service_ne_sort_qu_en_443_par_defaut() -> None:
    assert ports_de_sortie() == [443]


def test_les_ports_de_sortie_se_reglent() -> None:
    assert ports_de_sortie("--set", "reseau.portsHttps={443,6443}") == [443, 6443]


def test_une_liste_de_ports_vide_est_refusee() -> None:
    """Une règle sans port ouvrirait tout."""
    assert rendre("--set-json", "reseau.portsHttps=[]").returncode != 0


def test_une_liste_de_ports_retiree_est_refusee() -> None:
    """`null` ôte la valeur par défaut : la règle sortirait sans port."""
    assert rendre("--set", "reseau.portsHttps=null").returncode != 0
    assert rendre("--set-json", "reseau.portsHttps=null").returncode != 0


# --- l'adresse du téléphone ---

TELEPHONE = ("--set", "telephone.hostname=voix.exemple.org")


def objets(*options: str) -> dict[str, dict]:
    rendu = rendre(*options)
    assert rendu.returncode == 0, rendu.stderr
    return {objet["kind"]: objet for objet in yaml.safe_load_all(rendu.stdout) if objet}


def test_sans_nom_d_hote_le_service_n_a_pas_d_adresse_publique() -> None:
    rendus = objets()
    assert "Ingress" not in rendus
    assert len(rendus["NetworkPolicy"]["spec"]["ingress"]) == 1
    # Écrite vide, et non absente : ôtée du chart, elle resterait dans le Secret déjà posé.
    assert rendus["Secret"]["stringData"]["telephone"] == ""


def test_des_valeurs_d_avant_les_appels_passent_encore() -> None:
    """`--reuse-values` garde celles de l'ancienne version, où `telephone` n'existe pas."""
    assert "Ingress" not in objets("--set", "telephone=null")


def test_une_mise_a_jour_du_chart_relance_le_service() -> None:
    """Sans cela, l'ancienne image continuerait, et l'Atelier appellerait des routes qu'elle n'a pas."""
    version = yaml.safe_load(lire(CHART / "Chart.yaml"))["version"]
    assert objets()["Deployment"]["spec"]["template"]["metadata"]["annotations"] == {"atelier/chart": f"voix-{version}"}


def test_seule_la_route_du_telephone_est_publique() -> None:
    rendus = objets(*TELEPHONE)
    [regle] = rendus["Ingress"]["spec"]["rules"]
    assert regle["host"] == "voix.exemple.org"
    [chemin] = regle["http"]["paths"]
    assert (chemin["path"], chemin["pathType"]) == ("/telephone", "Exact")
    assert chemin["backend"]["service"] == {"name": "atelier-voix", "port": {"number": 8080}}
    assert rendus["Secret"]["stringData"]["telephone"] == "wss://voix.exemple.org/telephone"


def test_un_appel_n_est_pas_coupe_par_l_entree_du_cluster() -> None:
    notes = objets(*TELEPHONE)["Ingress"]["metadata"]["annotations"]
    for sens in ("read", "send"):
        assert int(notes[f"nginx.ingress.kubernetes.io/proxy-{sens}-timeout"]) >= 1860  # 31 minutes


def test_l_entree_du_cluster_joint_le_service_et_personne_de_plus() -> None:
    atelier, entree = objets(*TELEPHONE)["NetworkPolicy"]["spec"]["ingress"]
    assert list(atelier["from"][0]) == ["podSelector"]
    assert entree["from"] and all(list(source) == ["ipBlock"] for source in entree["from"])
    assert [port["port"] for port in entree["ports"]] == [8080]


@pytest.mark.parametrize("nom_d_hote", ["https://voix.exemple.org", "voix.exemple.org/telephone", "Voix Exemple"])
def test_un_nom_d_hote_mal_forme_est_refuse(nom_d_hote: str) -> None:
    assert rendre("--set", f"telephone.hostname={nom_d_hote}").returncode != 0


def test_une_liste_d_entrees_vide_est_refusee() -> None:
    """Une règle sans source laisserait entrer tout le cluster."""
    assert rendre(*TELEPHONE, "--set-json", "telephone.depuis=[]").returncode != 0
    assert rendre(*TELEPHONE, "--set-json", "telephone.depuis=null").returncode != 0
