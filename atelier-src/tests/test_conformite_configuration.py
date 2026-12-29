"""C0 : la configuration livrée est conforme, et un test le dit.

Note `docs/vision/profils-et-espace-atelier.md` § 3 bis : on configure, on ne
construit pas, et « conforme » se vérifie par un test, pas par une relecture.
Ce fichier relit ce que l'Atelier livre (profils du catalogue, textes que
reçoivent les agents, liste d'outils d'un profil, recettes) et échoue sur ses
incohérences. Il est piloté par les données : les lots C1 à C4 y ajoutent des
profils, des compositions, des consignes et des recettes, sans toucher aux
tests — il suffit qu'ils apparaissent dans `profils_livres()`,
`textes_generes()` ou `recettes_livrees()`.

Les défauts que la configuration d'aujourd'hui porte déjà sont posés en
`xfail(strict=True)` avec leur raison : le jour où l'on les corrige, le test
passe et le marqueur se retire (strict le force).

Rien ici n'écrit hors d'un dossier jetable, rien n'appelle de modèle, et
aucune valeur secrète n'est lue ni affichée.
"""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import json
import os
import re
import socket
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import pytest
import yaml

import mcp_gateway
from mcp_gateway.atelier import assistant, project_context, socle
from mcp_gateway.atelier.coherence import (
    MOTIFS_DE_JETONS,
    OUTILS_INTERDITS_CODE,
    Dossier,
    Lancement,
    ecarts_du_dossier,
    lancements,
    lire_init,
)
from mcp_gateway.atelier.commandes import profils
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.mcp_sync import configuration_du_profil, lier_le_projet
from mcp_gateway.meta_tools_defs import META_TOOLS

RACINE_SRC = Path(__file__).resolve().parents[1]
RACINE_DEPOT = RACINE_SRC.parent
CATALOGUE_YAML = RACINE_SRC / "mcp" / "catalog.yaml"
ZONES_JSON = RACINE_DEPOT / "zones.json"
VERIFIER_ZONES = RACINE_DEPOT / "scripts" / "verifier-zones.py"

# Un nom de commande de l'Atelier cité dans un texte. Un nom qui finit par « _ »
# est une famille (`atelier_artefact_*`) : on vérifie qu'elle existe, pas qu'elle est un outil.
NOM_DE_COMMANDE = re.compile(r"\batelier_[a-z][a-z0-9_]*")
NOM_DE_META_OUTIL = re.compile(r"\bgateway_[a-z][a-z0-9_]*")
NOMS_DE_META_OUTILS = {d["name"] for d in META_TOOLS}


# ── Les données : une fonction pure par source, que C1 à C4 étendent ─────────


@dataclass(frozen=True)
class VueCatalogue:
    """Le catalogue de commandes tel que le sert une instance neuve."""

    classes: dict[str, str]
    inverses: dict[str, str | None]
    declarees_code: frozenset[str]
    declarees_assistant: frozenset[str]
    cherchables_assistant: frozenset[str]


@contextlib.contextmanager
def _environnement_jetable(maison: str) -> Iterator[None]:
    """HOME à soi le temps de monter l'instance : l'Atelier écrit dans `~/.claude.json`."""
    voulu = {
        "HOME": maison,
        "USERPROFILE": maison,
        "ATELIER_INSTANCE_GIT": "0",
        "ATELIER_ARRET_ATTENTE_S": "0",
    }
    avant = {k: os.environ.get(k) for k in voulu}
    os.environ.update(voulu)
    try:
        yield
    finally:
        for k, v in avant.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _port_sans_personne() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@functools.lru_cache(maxsize=1)
def commandes_du_catalogue() -> VueCatalogue:
    """Toutes les commandes `atelier_*` d'une instance neuve : classe, inverse, et ce que chaque profil en déclare."""
    from fastapi.testclient import TestClient

    from mcp_gateway.atelier.api import build_app

    with tempfile.TemporaryDirectory(prefix="conformite-", ignore_cleanup_errors=True) as dossier:
        with _environnement_jetable(dossier):
            # Les commandes de partage ne s'inscrivent que là où un service de diffusion est installé.
            reglages = AtelierSettings(
                work_dir=Path(dossier) / "work", diffusion_url="http://diffusion.invalid", diffusion_jeton="essai"
            )
            reglages.relais_llm_port = _port_sans_personne()
            with TestClient(build_app(settings=reglages, use_fake=True), base_url="https://testserver") as client:
                catalogue = client.app.state.commandes
                toutes = catalogue.commandes()
                definitions = catalogue._definitions_completes()
                return VueCatalogue(
                    classes={n: c.classe for n, c in toutes.items()},
                    inverses={n: c.inverse for n, c in toutes.items()},
                    declarees_code=frozenset(d["name"] for d in profils.definitions_du_profil(definitions, profils.PROFIL_CODE)),
                    declarees_assistant=frozenset(
                        d["name"] for d in profils.definitions_du_profil(definitions, profils.PROFIL_ASSISTANT)
                    ),
                    cherchables_assistant=frozenset(
                        d["name"]
                        for d in profils.definitions_du_profil(definitions, profils.PROFIL_ASSISTANT, pour_la_recherche=True)
                    ),
                )


def profils_livres() -> dict[str, dict[str, Any]]:
    """Les profils que le dépôt livre : `bundles:` de `mcp/catalog.yaml`. C1 en ajoutera ici (ou ses propres fichiers)."""
    brut = yaml.safe_load(CATALOGUE_YAML.read_text(encoding="utf-8")) or {}
    return {str(nom): dict(spec or {}) for nom, spec in (brut.get("bundles") or {}).items()}


def catalogue_livre() -> dict[str, Any]:
    return yaml.safe_load(CATALOGUE_YAML.read_text(encoding="utf-8")) or {}


def recettes_livrees() -> dict[str, str]:
    """Le texte des recettes (compositions livrées avec le dépôt). Aucune aujourd'hui : C2 les ajoutera ici."""
    return {}


def textes_generes() -> dict[str, str]:
    """Les textes que reçoivent les agents, tels que le code les produit. C3 et C4 y ajoutent les leurs."""
    dossier = Path("/dossier/de/conformite")
    textes = {
        "assistant.texte_des_consignes": assistant.texte_des_consignes(),
        "assistant.texte_des_outils": assistant.texte_des_outils(),
        "assistant.texte_du_claude_md": assistant.texte_du_claude_md(),
        "profils.INSTRUCTIONS_CODE": profils.INSTRUCTIONS_CODE,
        "profils.message_hors_profil": profils.message_hors_profil("atelier_exemple"),
        "project_context.bloc_contexte[assistant]": project_context.bloc_contexte("assistant", dossier, assistant=True),
        "project_context.bloc_contexte[code]": project_context.bloc_contexte("exemple", dossier, titre="Exemple"),
        "project_context.bloc_contexte[systeme]": project_context.bloc_contexte(
            "atelier", dossier, titre="Atelier", systeme=True, connecteurs=["qgis"]
        ),
        "consignes/socle.md": socle.SOURCE.read_text(encoding="utf-8"),
    }
    textes.update({f"recette:{nom}": texte for nom, texte in recettes_livrees().items()})
    return textes


def textes_pour_agents_code() -> dict[str, str]:
    """Parmi les textes, ceux qu'un agent du profil `code` lit : il ne doit y trouver que ses outils."""
    textes = textes_generes()
    return {
        "consignes/socle.md": textes["consignes/socle.md"],
        "project_context.bloc_contexte[code]": textes["project_context.bloc_contexte[code]"],
        "profils.INSTRUCTIONS_CODE": textes["profils.INSTRUCTIONS_CODE"],
    }


def noms_de_commandes_cites(texte: str) -> set[str]:
    return set(NOM_DE_COMMANDE.findall(texte))


def _existe(nom: str, connus: set[str]) -> bool:
    if nom.endswith("_"):  # une famille : au moins une commande y commence
        return any(c.startswith(nom) for c in connus)
    return nom in connus


def _lignes_avec(texte: str, noms: set[str]) -> list[str]:
    return [ligne for ligne in texte.splitlines() if any(re.search(rf"\b{re.escape(n)}\b", ligne) for n in noms)]


# ── Garde : on lit bien CET arbre ────────────────────────────────────────────


def test_le_test_lit_l_arbre_ou_il_vit() -> None:
    """L'installation éditable d'un autre dépôt peut masquer cet arbre : on le dit au lieu de passer au vert à côté."""
    lu = Path(mcp_gateway.__file__).resolve()
    assert RACINE_SRC in lu.parents, (
        f"mcp_gateway est lu dans {lu.parent}, pas dans {RACINE_SRC / 'mcp_gateway'} : lancer pytest depuis "
        "atelier-src (le dossier courant est alors prioritaire), ou PYTHONPATH=."
    )


# ── 1. Les outils cités existent ─────────────────────────────────────────────


@pytest.mark.parametrize("nom_du_texte", sorted(textes_generes()))
def test_chaque_commande_citee_existe_au_catalogue(nom_du_texte: str) -> None:
    """Un texte qui nomme `atelier_x` doit nommer une commande du catalogue : sinon l'agent en cherche une qui n'existe pas."""
    connus = set(commandes_du_catalogue().classes)
    absents = sorted(n for n in noms_de_commandes_cites(textes_generes()[nom_du_texte]) if not _existe(n, connus))
    # `atelier_exemple` est le nom factice que `message_hors_profil` reçoit pour l'essai.
    absents = [n for n in absents if n != "atelier_exemple"]
    assert not absents, (
        f"{nom_du_texte} cite des commandes absentes du catalogue : {absents}. "
        "Corriger le texte (le nom), ou déclarer la commande (`commandes/`)."
    )


@pytest.mark.parametrize("nom_du_texte", sorted(textes_generes()))
def test_chaque_meta_outil_cite_existe(nom_du_texte: str) -> None:
    cites = set(NOM_DE_META_OUTIL.findall(textes_generes()[nom_du_texte]))
    absents = sorted(n for n in cites if n not in NOMS_DE_META_OUTILS)
    assert not absents, f"{nom_du_texte} cite des méta-outils inconnus : {absents} (`meta_tools_defs.py`)."


def test_les_outils_du_profil_code_existent_au_catalogue() -> None:
    manquants = sorted(profils.OUTILS_DU_PROFIL_CODE - set(commandes_du_catalogue().classes))
    assert not manquants, (
        f"OUTILS_DU_PROFIL_CODE promet des outils que le catalogue ne sert pas : {manquants}. "
        "Retirer le nom de `commandes/profils.py`, ou déclarer la commande."
    )


def test_le_profil_code_declare_tout_ce_qu_il_promet() -> None:
    """Promesse (la liste) et déclaration (ce que le filtre rend) sont le même ensemble."""
    vue = commandes_du_catalogue()
    assert vue.declarees_code == profils.OUTILS_DU_PROFIL_CODE & set(vue.classes)


@pytest.mark.parametrize("nom_du_texte", sorted(textes_pour_agents_code()))
def test_un_agent_code_ne_lit_que_des_outils_de_son_profil(nom_du_texte: str) -> None:
    """Un texte lu par un agent code qui lui montre un outil que le filtre refuse l'envoie dans un mur."""
    cites = {n for n in noms_de_commandes_cites(textes_pour_agents_code()[nom_du_texte]) if not n.endswith("_")}
    cites -= {"atelier_exemple"}
    hors = sorted(cites - set(profils.OUTILS_DU_PROFIL_CODE))
    assert not hors, f"{nom_du_texte} montre à un agent code des outils hors de son profil : {hors}."


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFAUT RELEVE (21/12) : `project_context._bloc_systeme` (section « Le suivi », lue par les agents code du "
        "projet Atelier) leur dit de lire `atelier_carte`, `atelier_lancements`, `atelier_a_valider`, "
        "`atelier_journal`, qui ne sont pas dans OUTILS_DU_PROFIL_CODE : le filtre les refuse. Il faut soit un profil "
        "pour le projet Atelier (lot P5), soit retirer ces noms du texte."
    ),
)
def test_le_bloc_du_projet_atelier_ne_montre_que_des_outils_du_profil_code() -> None:
    texte = textes_generes()["project_context.bloc_contexte[systeme]"]
    cites = {n for n in noms_de_commandes_cites(texte) if not n.endswith("_")}
    hors = sorted(cites - set(profils.OUTILS_DU_PROFIL_CODE))
    assert not hors, f"le bloc du projet Atelier montre des outils hors du profil code : {hors}"


# ── 2. Les classes ───────────────────────────────────────────────────────────


def test_aucune_commande_reservee_dans_le_profil_code() -> None:
    classes = commandes_du_catalogue().classes
    reservees = sorted(n for n in profils.OUTILS_DU_PROFIL_CODE if classes.get(n) == "reservee")
    assert not reservees, f"le profil code contient des commandes réservées à la personne : {reservees}"


def test_aucune_commande_engageante_dans_le_profil_code_sans_le_dire() -> None:
    """Un agent code qui reçoit une engageante doit pouvoir la lire dans le catalogue : on liste, on ne devine pas."""
    classes = commandes_du_catalogue().classes
    engageantes = {n for n in profils.OUTILS_DU_PROFIL_CODE if classes.get(n) == "engageante"}
    # L'agent tient ses applications ; ce qui engage attend le « Oui » de la personne (docs/vision/diffusion.md).
    assert engageantes == {
        "atelier_version_servir",
        "atelier_diffusion_servir",
        "atelier_diffusion_partager",
        "atelier_diffusion_mises_a_jour",
        "atelier_diffusion_couper",
        "atelier_diffusion_rouvrir",
    }, f"le profil code contient des engageantes {sorted(engageantes)} : le noter ici et dans INSTRUCTIONS_CODE."
    assert "rend un aperçu et n'agit qu'après le « Oui »" in profils.INSTRUCTIONS_CODE


#: Les gestes que la consigne de l'Assistant dit « réservés » (`texte_des_consignes`), avec la commande qui les porte.
GESTES_RESERVES_PAR_LE_TEXTE = {
    "partager": "atelier_projet_publier",
    "fusionner": "atelier_reparation_fusionner",
    "accorder": "atelier_connecteur_accorder",
    "activer un agent": "atelier_agent_activer",
    "accepter une proposition d'« À valider »": "atelier_a_valider_accepter",
}


@pytest.mark.parametrize("geste", sorted(GESTES_RESERVES_PAR_LE_TEXTE))
def test_les_gestes_reserves_de_la_consigne_le_sont_au_catalogue(geste: str) -> None:
    commande = GESTES_RESERVES_PAR_LE_TEXTE[geste]
    classes = commandes_du_catalogue().classes
    assert classes.get(commande) == "reservee", (
        f"la consigne de l'Assistant dit « {geste} » réservé à la personne ; "
        f"{commande} est de classe {classes.get(commande)!r} au catalogue."
    )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFAUT RELEVE (21/12), A TRANCHER : `assistant.texte_des_consignes` classe « supprimer » parmi les gestes "
        "réservés ; `atelier_agent_supprimer` est REVERSIBLE au catalogue (`commandes/agents.py`, inverse "
        "atelier_agent_creer) et reste proposé à l'Assistant. Soit le texte précise « supprimer un projet », soit la "
        "commande passe engageante."
    ),
)
def test_supprimer_est_reserve_comme_le_dit_la_consigne() -> None:
    classes = commandes_du_catalogue().classes
    assert classes.get("atelier_agent_supprimer") == "reservee"


def test_l_assistant_ne_cite_pas_de_commande_reservee_comme_un_geste_a_lui() -> None:
    """Hors des phrases qui disent justement qu'il ne peut pas : aucune commande réservée dans le mode d'emploi des outils."""
    classes = commandes_du_catalogue().classes
    cites = noms_de_commandes_cites(assistant.texte_des_outils())
    reservees = sorted(n for n in cites if classes.get(n) == "reservee")
    assert not reservees, f"le mode d'emploi des outils de l'Assistant cite des commandes réservées : {reservees}"


def test_une_commande_engageante_n_est_pas_presentee_comme_annulable() -> None:
    """« Annuler » n'existe qu'après un fait : une engageante rend un aperçu, la ligne qui la nomme ne promet pas d'annulation."""
    classes = commandes_du_catalogue().classes
    engageantes = {n for n, c in classes.items() if c == "engageante"}
    fautes: list[str] = []
    for nom, texte in textes_generes().items():
        for ligne in _lignes_avec(texte, engageantes):
            if re.search(r"annul", ligne, re.IGNORECASE) and "atelier_annuler" not in ligne:
                fautes.append(f"{nom} : {ligne.strip()[:120]}")
    assert not fautes, "une engageante est présentée comme annulable :\n" + "\n".join(fautes)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFAUT RELEVE (21/12), A TRANCHER : `texte_des_consignes` pose comme condition d'agir seul « elle a une inverse "
        "(Annuler) » et définit la classe réversible par « Voir » et « Annuler ». Sept commandes réversibles n'ont aucune "
        "inverse déclarée (atelier_annuler, atelier_app_deposer, atelier_app_rapatrier, atelier_artefact_creer, "
        "atelier_demander_au_lanceur, atelier_interrompre, atelier_navigateur_ouvrir) : ou elles sont des lectures, ou "
        "elles ont une inverse à déclarer."
    ),
)
def test_toute_commande_reversible_a_une_inverse() -> None:
    vue = commandes_du_catalogue()
    sans = sorted(n for n, c in vue.classes.items() if c == "reversible" and not vue.inverses.get(n))
    assert not sans, f"réversibles sans inverse déclarée : {sans}"


def test_l_inverse_d_une_commande_existe() -> None:
    vue = commandes_du_catalogue()
    cassees = sorted(f"{n} -> {i}" for n, i in vue.inverses.items() if i and i not in vue.classes)
    assert not cassees, f"inverses qui visent une commande absente : {cassees}"


# ── 3. Les profils livrés ────────────────────────────────────────────────────


def test_il_y_a_au_moins_un_profil_livre() -> None:
    assert profils_livres(), "mcp/catalog.yaml ne livre aucun profil : la passerelle n'aurait rien à servir"


@pytest.mark.parametrize("nom", sorted(profils_livres()))
def test_un_profil_livre_a_libelle_description_et_consignes(nom: str) -> None:
    spec = profils_livres()[nom]
    vides = [c for c in ("label", "description", "mcp_instructions") if not str(spec.get(c) or "").strip()]
    assert not vides, f"le profil {nom} n'a pas de {vides} : c'est ce que la personne lit, et ce que reçoit le modèle."


@pytest.mark.parametrize("nom", sorted(profils_livres()))
def test_les_meta_outils_d_un_profil_existent(nom: str) -> None:
    inconnus = sorted(set(profils_livres()[nom].get("meta_tools") or []) - NOMS_DE_META_OUTILS)
    assert not inconnus, f"le profil {nom} liste des méta-outils inconnus : {inconnus} (`meta_tools_defs.py`)"


@pytest.mark.parametrize("nom", sorted(profils_livres()))
def test_un_profil_ne_vise_que_des_serveurs_declares(nom: str) -> None:
    declares = set((catalogue_livre().get("servers") or {}).keys())
    vises = set(profils_livres()[nom].get("servers") or [])
    assert vises <= declares, f"le profil {nom} vise des serveurs absents du catalogue : {sorted(vises - declares)}"


def test_les_profils_par_defaut_existent() -> None:
    catalogue = catalogue_livre()
    for cle in ("default_bundle", "mcp_default_bundle"):
        assert catalogue.get(cle) in profils_livres(), f"{cle} = {catalogue.get(cle)!r} n'est pas un profil livré"


#: Du plus étroit au plus large : un profil enfant ne monte jamais.
EXPOSITIONS = ("discover", "full")


def un_profil_restreint(parent: dict[str, Any], enfant: dict[str, Any]) -> list[str]:
    """Pourquoi `enfant` n'est PAS une restriction de `parent` (liste vide : c'est une restriction).

    La règle de `etend` (note § 3 ter) : un profil qui en étend un autre ne fait que retirer.
    - une liste d'éléments (`servers`, `registry_servers`, `meta_tools`, `tool_allowlist`) est incluse dans celle du
      parent ; `None` ou absente veut dire « sans limite » : l'enfant ne peut la laisser telle que si le parent l'est ;
    - `tool_exposure` ne passe pas de `discover` à `full` ;
    - `onyxia_niveau` (0 à 3) ne monte pas ;
    - `natifs_deny` (outils natifs refusés) ne perd rien du parent.
    """
    raisons: list[str] = []
    for cle in ("servers", "registry_servers", "meta_tools", "tool_allowlist"):
        du_parent, de_l_enfant = parent.get(cle), enfant.get(cle)
        if du_parent is None:
            continue  # le parent n'a pas de limite : tout enfant est plus étroit
        if de_l_enfant is None:
            raisons.append(f"{cle} : l'enfant n'a pas de limite, le parent en a une")
        elif not set(de_l_enfant) <= set(du_parent):
            raisons.append(f"{cle} : l'enfant ajoute {sorted(set(de_l_enfant) - set(du_parent))}")
    du_parent_expo = parent.get("tool_exposure", "full")
    de_l_enfant_expo = enfant.get("tool_exposure", du_parent_expo)
    if (
        du_parent_expo in EXPOSITIONS
        and de_l_enfant_expo in EXPOSITIONS
        and EXPOSITIONS.index(de_l_enfant_expo) > EXPOSITIONS.index(du_parent_expo)
    ):
        raisons.append(f"tool_exposure : {du_parent_expo} -> {de_l_enfant_expo} élargit")
    if int(enfant.get("onyxia_niveau", parent.get("onyxia_niveau", 0))) > int(parent.get("onyxia_niveau", 0)):
        raisons.append("onyxia_niveau : l'enfant monte au-dessus du parent")
    # Ce que l'enfant ne dit pas, il l'hérite : seul un `natifs_deny` posé peut perdre un refus.
    refus_enfant = enfant["natifs_deny"] if "natifs_deny" in enfant else parent.get("natifs_deny") or []
    perdus = set(parent.get("natifs_deny") or []) - set(refus_enfant or [])
    if perdus:
        raisons.append(f"natifs_deny : l'enfant ne refuse plus {sorted(perdus)}")
    return raisons


def test_la_regle_de_restriction_voit_un_elargissement() -> None:
    """La règle n'est pas à vide : chaque élargissement possible est nommé, chaque restriction passe."""
    parent = {
        "servers": ["a", "b"],
        "meta_tools": ["gateway_find_tools"],
        "tool_exposure": "discover",
        "onyxia_niveau": 1,
        "natifs_deny": ["WebSearch"],
    }
    assert un_profil_restreint(parent, {**parent, "servers": ["a"]}) == []
    assert un_profil_restreint(parent, dict(parent)) == []
    assert un_profil_restreint(parent, {**parent, "servers": ["a", "c"]}) != []
    assert un_profil_restreint(parent, {**parent, "meta_tools": None}) != []
    assert un_profil_restreint(parent, {**parent, "tool_exposure": "full"}) != []
    assert un_profil_restreint(parent, {**parent, "onyxia_niveau": 2}) != []
    assert un_profil_restreint(parent, {**parent, "natifs_deny": []}) != []
    assert un_profil_restreint(parent, {**parent, "natifs_deny": ["WebSearch", "Bash"]}) == []
    # Un parent sans limite : tout est plus étroit.
    assert un_profil_restreint({"servers": None}, {"servers": ["a"]}) == []


def _heritages_declares() -> list[tuple[str, str]]:
    return sorted((nom, str(spec["etend"])) for nom, spec in profils_livres().items() if spec.get("etend"))


@pytest.mark.parametrize("nom,parent", _heritages_declares() or [pytest.param("-", "-", marks=pytest.mark.skip(reason="aucun profil livré ne déclare `etend` : le champ viendra avec le lot P1"))])
def test_un_profil_qui_etend_un_autre_ne_fait_que_restreindre(nom: str, parent: str) -> None:
    livres = profils_livres()
    assert parent in livres, f"{nom} étend {parent}, qui n'est pas un profil livré"
    assert un_profil_restreint(livres[parent], livres[nom]) == [], f"{nom} élargit {parent}"


def test_aucun_profil_livre_ne_s_etend_en_boucle() -> None:
    livres = profils_livres()
    for depart in livres:
        vus, courant = [], depart
        while livres.get(courant, {}).get("etend"):
            assert courant not in vus, f"boucle dans `etend` : {' -> '.join(vus + [courant])}"
            vus.append(courant)
            courant = str(livres[courant]["etend"])


# ── 4. Aucun secret ni motif de jeton ────────────────────────────────────────


def _sources_a_ne_pas_fuiter() -> dict[str, str]:
    sources = dict(textes_generes())
    sources["mcp/catalog.yaml"] = CATALOGUE_YAML.read_text(encoding="utf-8")
    return sources


@pytest.mark.parametrize("nom_de_la_source", sorted(_sources_a_ne_pas_fuiter()))
def test_aucun_motif_de_jeton_dans_ce_qui_est_livre(nom_de_la_source: str) -> None:
    texte = _sources_a_ne_pas_fuiter()[nom_de_la_source]
    trouves = [m.re.pattern for motif in MOTIFS_DE_JETONS for m in [motif.search(texte)] if m]
    assert not trouves, (
        f"{nom_de_la_source} contient un motif de jeton ({trouves}) : mettre une référence `${{NOM}}`, jamais la valeur."
    )


def test_le_detecteur_de_jeton_voit_un_jeton() -> None:
    """Le test ne passe pas à vide : un faux jeton fabriqué sur place est vu, et jamais écrit en clair ici."""
    faux = "ghp_" + "A" * 36
    assert any(motif.search(f"clé : {faux}") for motif in MOTIFS_DE_JETONS)
    assert any(motif.search("Authorization: Bearer " + "x" * 24) for motif in MOTIFS_DE_JETONS)


# ── 5. Le socle a atteint son plafond ────────────────────────────────────────

PLAFOND_DU_SOCLE_EN_MOTS = 1300


def test_le_socle_est_au_plus_a_son_plafond() -> None:
    """`tests/test_socle.py` tient la limite ; ici, ce que la note exige : à ce plafond, tout ajout se paie par un retrait.

    Le plafond est atteint (1 300 mots le 21/12). Ce test échoue si on le dépasse, et le message dit quoi faire :
    les consignes de profil (lot P4) ne s'ajoutent pas au socle, elles se génèrent à côté.
    """
    mots = len(socle.SOURCE.read_text(encoding="utf-8").split())
    assert mots <= PLAFOND_DU_SOCLE_EN_MOTS, (
        f"consignes/socle.md fait {mots} mots, le plafond est {PLAFOND_DU_SOCLE_EN_MOTS} : tout ajout se paie par "
        "un retrait de même taille (ou va dans les consignes du profil, générées à part)."
    )


def test_le_socle_n_a_plus_de_marge() -> None:
    """Avertissement, pas une exigence : si de la marge apparaît, relever ce test (et la note § 3 bis)."""
    mots = len(socle.SOURCE.read_text(encoding="utf-8").split())
    marge = PLAFOND_DU_SOCLE_EN_MOTS - mots
    if marge > 0:
        pytest.skip(f"le socle a {marge} mot(s) de marge : le plafond n'est plus atteint, la note le dit encore")


# ── 6. Preuve par `system/init` ──────────────────────────────────────────────

#: Un faux `claude` qui annonce ce qu'annonce le vrai : les serveurs de `--mcp-config`, le mode de
#: `--permission-mode`, et les outils `mcp__atelier__*` que son profil déclare (liste donnée par FAUX_OUTILS).
FAUX_CLI = r'''
import json, os, sys, time
args = sys.argv[1:]
def valeur(nom):
    return args[args.index(nom) + 1] if nom in args else None
mode = valeur("--permission-mode") or "default"
try:
    serveurs = json.load(open(valeur("--mcp-config")))["mcpServers"]
except Exception:
    serveurs = {}
atelier = [o for o in os.environ.get("FAUX_OUTILS_ATELIER", "").split(",") if o]
outils = ["Bash", "Read"] + ["mcp__atelier__" + o for o in atelier if "atelier" in serveurs]
sys.stdin.readline()
print(json.dumps({"type": "system", "subtype": "init", "claude_code_version": "2.1.282", "permissionMode": mode,
                  "model": "qwen3-6-35b-moe", "tools": outils,
                  "mcp_servers": [{"name": n, "status": "connected"} for n in serveurs],
                  "strict": "--strict-mcp-config" in args}), flush=True)
time.sleep(600)
'''


def _lancer_le_faux_cli(reglages: AtelierSettings, tmp_path: Path, outils_declares: frozenset[str]) -> tuple[Any, Dossier, list[str]]:
    faux = tmp_path / "faux_cli.py"
    faux.write_text(FAUX_CLI, encoding="utf-8")
    projet = reglages.projects_dir / "essai"
    lier_le_projet(reglages, projet)
    dossier = Dossier("essai", projet, "code")
    config = tmp_path / "config"
    config.mkdir()
    app = next(l for l in lancements(reglages, dossier, config, avec_wikichat=False, claude=faux) if l.surface == "app")
    ligne = [sys.executable, str(faux), *app.commande[1:]]
    env = {**os.environ, **app.env, "FAUX_OUTILS_ATELIER": ",".join(sorted(outils_declares))}
    vu = lire_init(Lancement("app", ligne, env, app.cwd, effort=app.effort), delai=30)
    return vu, dossier, ligne


def test_ce_que_le_profil_code_promet_est_ce_que_le_cli_annonce(reglages: AtelierSettings, tmp_path: Path) -> None:
    """La promesse (OUTILS_DU_PROFIL_CODE + serveurs de `configuration_du_profil`) contre `system/init` du faux CLI.

    Le faux CLI reçoit la ligne de commande RÉELLE du harnais (`coherence.lancements`, surface `app`) : ses serveurs
    viennent du `--mcp-config` que le harnais écrit, son mode de `--permission-mode`. Ses outils `atelier` sont
    ceux que le filtre du profil déclare : c'est une projection, pas une observation (voir la limite dans le rapport).
    """
    vue = commandes_du_catalogue()
    promis = set(profils.OUTILS_DU_PROFIL_CODE) & set(vue.classes)
    vu, dossier, ligne = _lancer_le_faux_cli(reglages, tmp_path, vue.declarees_code)
    assert vu.ok, vu.erreur
    assert "--strict-mcp-config" in ligne, "le harnais doit passer --strict-mcp-config : sinon le CLI charge d'autres serveurs"
    assert set(vu.serveurs) == set(configuration_du_profil(reglages, profil="code", cwd=dossier.chemin)), (
        "les serveurs annoncés par le CLI ne sont pas ceux que le profil promet"
    )
    annonces = {o.split("__", 2)[2] for o in vu.outils if o.startswith("mcp__atelier__")}
    assert annonces == promis, f"écart promesse / init : en trop {sorted(annonces - promis)}, en moins {sorted(promis - annonces)}"
    assert not [o for o in vu.outils if o.startswith(OUTILS_INTERDITS_CODE)]
    assert ecarts_du_dossier(reglages, dossier, {"app": vu}, "2.1.282", avec_wikichat=False) == []


def test_un_ecart_promesse_init_est_vu(reglages: AtelierSettings, tmp_path: Path) -> None:
    """Pas à vide : un outil de plus, annoncé par le CLI mais hors du profil, est nommé."""
    vue = commandes_du_catalogue()
    vu, dossier, _ = _lancer_le_faux_cli(reglages, tmp_path, vue.declarees_code | {"gateway_find_tools"})
    assert vu.ok, vu.erreur
    ecarts = ecarts_du_dossier(reglages, dossier, {"app": vu}, "2.1.282", avec_wikichat=False)
    assert any("outils hors du profil code" in e for e in ecarts), ecarts


# ── 7. Une recette ne vise pas la zone protégée ──────────────────────────────


def _charger_les_zones() -> Any:
    spec = importlib.util.spec_from_file_location("verifier_zones", VERIFIER_ZONES)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: Un chemin de dépôt cité dans un texte : au moins un « / » ou une extension de fichier connue.
_CHEMIN = re.compile(r"[A-Za-z0-9_.@-]+(?:/[A-Za-z0-9_.@*-]+)+|[A-Za-z0-9_-]+\.(?:py|md|json|yml|yaml|sh|toml|js|mjs)\b")


def chemins_proteges_vises(texte: str, zones_json: Path = ZONES_JSON) -> list[str]:
    """Les chemins du texte qui tombent en zone protégée (`zones.json`), classés comme le fait `scripts/verifier-zones.py`."""
    module = _charger_les_zones()
    zones = module.charger(zones_json)
    vus: list[str] = []
    for brut in _CHEMIN.findall(texte):
        chemin = brut.strip("`'\"()[]").rstrip(".,;:")
        if chemin.startswith(("~", "http")) or chemin in vus:
            continue
        if module.classer(chemin, zones) == "protegee":
            vus.append(chemin)
    return vus


def test_chemins_proteges_vises_voit_la_zone_protegee() -> None:
    """La fonction n'est pas à vide : elle nomme les chemins protégés et laisse passer les autres."""
    assert chemins_proteges_vises("modifier `atelier-src/mcp_gateway/atelier/harness.py` puis tester") == [
        "atelier-src/mcp_gateway/atelier/harness.py"
    ]
    assert chemins_proteges_vises("éditer zones.json et CLAUDE.md") == ["zones.json", "CLAUDE.md"]
    assert chemins_proteges_vises("écrire dans .github/workflows/ci.yml") == [".github/workflows/ci.yml"]
    assert chemins_proteges_vises("ajouter docs/vision/profils-et-espace-atelier.md et atelier-src/tests/test_x.py") == []
    assert chemins_proteges_vises("lire ~/work/projects/CLAUDE.md sur https://exemple.org/zones.json") == []


def test_aucune_recette_livree_ne_vise_la_zone_protegee() -> None:
    """Aujourd'hui `recettes_livrees()` est vide : le test devient exigeant dès que C2 y pose une composition."""
    fautes = {nom: chemins_proteges_vises(texte) for nom, texte in recettes_livrees().items()}
    fautes = {nom: chemins for nom, chemins in fautes.items() if chemins}
    assert not fautes, f"des recettes visent la zone protégée (zones.json) : {fautes}"


def test_une_recette_fabriquee_qui_vise_la_zone_protegee_est_vue(tmp_path: Path) -> None:
    """Preuve de bout en bout sur une recette de papier, avec sa propre copie de `zones.json`."""
    zones = tmp_path / "zones.json"
    zones.write_text(json.dumps({"version": 1, "protegee": ["secret/**"], "libre": ["docs/**"]}), encoding="utf-8")
    assert chemins_proteges_vises("étape 1 : écrire secret/cle.txt", zones) == ["secret/cle.txt"]
    assert chemins_proteges_vises("étape 1 : écrire docs/note.md", zones) == []


def test_zones_json_est_lisible_et_garde_ses_gardiens() -> None:
    """Si `zones.json` perd ses entrées protégées, la vérification 7 ne protégerait plus rien."""
    donnees = json.loads(ZONES_JSON.read_text(encoding="utf-8"))
    protegees = set(donnees.get("protegee") or [])
    assert {"zones.json", "CLAUDE.md"} <= protegees
    assert any("harness.py" in p for p in protegees)
