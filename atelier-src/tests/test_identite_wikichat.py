"""Le nom d'une conversation pour wikichat : une règle, la même partout (D-86 voisin)."""

import hashlib
import itertools
import re

import pytest

from mcp_gateway.atelier import identite_wikichat as ident
from mcp_gateway.atelier.wikichat_mcp import url_de_la_passerelle


@pytest.mark.parametrize("nom", ["", "  ", "atelier", "ATELIER", "session-ab12", "${ATELIER_X}", None])
def test_noms_generiques(nom):
    assert ident.est_generique(nom)


def test_un_nom_propre_n_est_pas_generique():
    assert not ident.est_generique("atelier-sspcloud-12ab34")


def test_la_liste_se_regle_comme_chez_wikichat(monkeypatch):
    monkeypatch.setenv("WIKICHAT_NOMS_GENERIQUES", "atelier, Banal")
    assert ident.est_generique("banal")
    monkeypatch.delenv("WIKICHAT_NOMS_GENERIQUES")
    assert not ident.est_generique("banal")


def test_le_poste_est_refuse_a_un_agent_seulement():
    assert ident.nom_refuse_pour_un_agent("poste")
    assert not ident.est_generique("poste")


def test_nom_de_conversation():
    assert ident.nom_de_conversation(slug="demo", session_id="abcdef123") == "demo-abcdef"
    assert ident.nom_de_conversation(slug="demo", session_id="abcdef123", nom_choisi=" veille ") == "veille"


def test_la_passerelle_suit_la_meme_liste(monkeypatch):
    monkeypatch.setenv("WIKICHAT_NOMS_GENERIQUES", "atelier,banal")
    assert "agent=passerelle-atelier" in url_de_la_passerelle("http://x/sse?agent=banal")
    assert url_de_la_passerelle("http://x/sse?agent=veille") == "http://x/sse?agent=veille"


# ── L'adresse d'un Assistant de projet ─────────────────────────────────
#
# Des noms du genre de ceux d'un vrai Atelier : longs, voisins, composés. Les
# deux longs commencent par les mêmes trente-deux caractères.

SLUGS = [
    "ab",
    "atlas",
    "atlas-grist",
    "atlas-donnees-biodiv",
    "projet-sans-nom",
    "projet-sans-nom-2",
    "vingt-deux-caracteres-",
    "avec_souligne",
    "avecsouligne",
    "analyse-des-images-de-stationnement",
    "analyse-des-images-de-stationnement-2",
    "un-nom-de-projet-vraiment-tres-long-1",
    "un-nom-de-projet-vraiment-tres-long-2",
]


def _cle_de_wikichat(nom: str) -> str:
    """Ce que `dmChannelKey` (src/state.mjs de wikichat) garde d'un nom."""
    return re.sub(r"[^a-z0-9-]", "", nom.lower())[:32]


def test_l_adresse_d_un_assistant_est_le_projet_suivi_d_assistant():
    assert ident.adresse_de_l_assistant("reconstitution") == "reconstitution-assistant"


def test_un_nom_long_est_raccourci_avec_son_empreinte():
    slug = "analyse-des-images-de-stationnement"
    empreinte = hashlib.sha256(slug.encode()).hexdigest()[:4]
    assert ident.adresse_de_l_assistant(slug) == f"analyse-des-image-{empreinte}-assistant"


def test_les_adresses_tiennent_dans_wikichat_et_sont_toutes_differentes():
    adresses = [ident.adresse_de_l_assistant(s) for s in SLUGS]
    assert max(map(len, adresses)) <= 32
    assert [_cle_de_wikichat(a) for a in adresses] == adresses
    assert len(set(adresses)) == len(SLUGS)


def test_wikichat_ne_peut_pas_prendre_un_assistant_pour_un_autre():
    # Devant un nom absent, il prend le seul qui commence pareil, puis le seul qui le contient.
    for a, b in itertools.permutations([ident.adresse_de_l_assistant(s) for s in SLUGS], 2):
        assert a not in b


@pytest.mark.parametrize("slug", SLUGS)
def test_le_courrier_de_l_assistant_n_est_pas_celui_d_un_agent_du_projet(slug):
    agents = [ident.nom_de_conversation(slug=slug, session_id=i) for i in ("aaaaaa1", "bbbbbb2")]
    assert len({_cle_de_wikichat(n) for n in [*agents, ident.adresse_de_l_assistant(slug)]}) == 3


@pytest.mark.parametrize("nom", ["demo-assistant.", "demo-assistant:", "demo-_assistant", "demo-@assistant", "demo-assis_tant", "x" * 22 + "-assistant-bis"])
def test_un_signe_que_wikichat_retire_n_ouvre_pas_ce_courrier(nom):
    assert _cle_de_wikichat(nom).endswith("-assistant")
    assert ident.nom_refuse_pour_un_agent(nom)


def test_un_agent_lance_ne_prend_pas_l_adresse_d_un_assistant():
    assert ident.nom_refuse_pour_un_agent("Reconstitution-Assistant ")
    assert not ident.nom_refuse_pour_un_agent("assistant-de-saisie")
