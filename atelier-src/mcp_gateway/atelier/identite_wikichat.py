"""Le nom sous lequel une conversation se présente à wikichat : une seule règle.

Avant, l'Atelier la tenait en trois endroits (`sessions.py`, `lancements.py`,
`wikichat_mcp.py`), avec trois listes de noms génériques qui ne disaient pas la
même chose. Côté wikichat la règle est `estGenerique` (`src/conversations.mjs`) :
elle doit rester identique. Un nom générique ne désigne personne, et une
connexion qui le porte attend sans réponse.
"""

from __future__ import annotations

import os

# Le même repli que wikichat : `WIKICHAT_NOMS_GENERIQUES`, `atelier` par défaut.
_PAR_DEFAUT = "atelier"
# Refusé en plus pour un agent lancé : c'est le nom du poste, pas d'un agent.
NOM_DU_POSTE = "poste"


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


def nom_refuse_pour_un_agent(nom: str) -> bool:
    return est_generique(nom) or nom.strip().lower() == NOM_DU_POSTE


def nom_de_conversation(*, slug: str, session_id: str, nom_choisi: str = "") -> str:
    """Le nom choisi s'il y en a un, sinon `<projet>-<six premiers de l'identifiant>`."""
    if (nom_choisi or "").strip():
        return nom_choisi.strip()
    return f"{(slug or '').strip()}-{session_id[:6]}"
