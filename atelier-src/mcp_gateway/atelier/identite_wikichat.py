"""Le nom sous lequel une conversation se présente à wikichat : une seule règle.

Avant, l'Atelier la tenait en trois endroits (`sessions.py`, `lancements.py`,
`wikichat_mcp.py`), avec trois listes de noms génériques qui ne disaient pas la
même chose. Côté wikichat la règle est `estGenerique` (`src/conversations.mjs`) :
elle doit rester identique. Un nom générique ne désigne personne, et une
connexion qui le porte attend sans réponse.
"""

from __future__ import annotations

import hashlib
import os
import re

# Le même repli que wikichat : `WIKICHAT_NOMS_GENERIQUES`, `atelier` par défaut.
_PAR_DEFAUT = "atelier"
# Refusé en plus pour un agent lancé : c'est le nom du poste, pas d'un agent.
NOM_DU_POSTE = "poste"
# La fin réservée aux Assistants de projet (`adresse_de_l_assistant`).
SUFFIXE_ASSISTANT = "-assistant"
# wikichat ne garde que 32 caractères, `[a-z0-9-]`, de chaque nom dans la clé d'un
# message direct (`dmChannelKey`) : au-delà, deux noms qui commencent pareil
# partagent leur courrier. 22 laissent la place du plus long suffixe.
_CLE_MAX = 32
_SLUG_MAX = 22
_SLUG_SANS_PERTE = re.compile(rf"[a-z0-9-]{{1,{_SLUG_MAX}}}")


def noms_generiques() -> frozenset[str]:
    brut = os.environ.get("WIKICHAT_NOMS_GENERIQUES")
    brut = _PAR_DEFAUT if brut is None else brut
    return frozenset(n.strip().lower() for n in brut.split(",") if n.strip())


def est_generique(nom: str | None) -> bool:
    """Vide, anonyme, non développé (`${…}`), `session-…` ou commun."""
    n = (nom or "").strip()
    if not n:
        return True
    if "${" in n:
        return True
    if n.lower().startswith("session-"):
        return True
    return n.lower() in noms_generiques()


def _cle_du_courrier(nom: str) -> str:
    """Ce que wikichat garde d'un nom (`dmChannelKey`) : deux noms de même clé partagent leur courrier."""
    return re.sub(r"[^a-z0-9-]", "", nom.lower())[:_CLE_MAX]


def nom_refuse_pour_un_agent(nom: str) -> bool:
    """Un nom qui ne désigne personne, ou qui prendrait le courrier d'un Assistant de projet."""
    propre = (nom or "").strip().lower()
    return est_generique(nom) or propre == NOM_DU_POSTE or _cle_du_courrier(propre).endswith(SUFFIXE_ASSISTANT)


def slug_court(slug: str) -> str:
    """Le slug tel quel s'il passe sans perte dans wikichat, sinon son début et son empreinte."""
    slug = (slug or "").strip()
    if not slug or _SLUG_SANS_PERTE.fullmatch(slug):
        return slug
    debut = re.sub(r"[^a-z0-9-]", "", slug.lower())[:17].strip("-")
    empreinte = hashlib.sha256(slug.encode("utf-8")).hexdigest()[:4]
    return f"{debut}-{empreinte}" if debut else empreinte


def adresse_de_l_assistant(slug: str) -> str:
    """Le nom de l'Assistant de ce projet auprès de wikichat.

    Un suffixe, pas un préfixe : devant un nom absent, wikichat prend le seul
    qui commence pareil, et `assistant-atlas` irait à `assistant-atlas-grist`.
    """
    return f"{slug_court(slug)}{SUFFIXE_ASSISTANT}"


def nom_de_conversation(*, slug: str, session_id: str, nom_choisi: str = "") -> str:
    """Le nom choisi s'il y en a un, sinon `<projet>-<six premiers de l'identifiant>`."""
    if (nom_choisi or "").strip():
        return nom_choisi.strip()
    return f"{slug_court(slug)}-{session_id[:6]}"
