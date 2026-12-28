"""Un connecteur réservé aux Assistants : qui s'en sert, et chacun son tour.

Un téléphone n'est pas un service comme un autre : il n'y en a qu'un, il ne
montre qu'un écran, et ce qu'on y fait engage la personne. Elle peut donc
réserver un connecteur à ses sessions Assistant, toutes, et à elles seules.

- **La marque** vit dans `_metadata.atelier.reserve` de l'entrée du pool, à
  côté des accords de secrets. Elle suit le connecteur quand on change son
  adresse, et une réécriture qui l'oublie ne la lève pas
  (`IntegratedMcpStore`).
- **Jamais distribué** : `enabled_mcp_servers` l'écarte. Il n'entre donc dans
  aucun `.mcp.json`, et son jeton dans aucun `claude-env.sh`, que tous les
  agents du pod lisent. On ne l'atteint que par la passerelle.
- **La garde** se pose sur `UpstreamPool.call`, le seul passage vers un
  connecteur : compositions et routes comprises. Elle demande le profil d'un
  Assistant (le général ou celui d'un projet), une conversation nommée, et que
  personne ne l'ait lancée ; tout le reste est refusé. Un agent lancé sans
  projet naît dans le dossier de l'Assistant : il n'en est pas un pour autant.
- **Le tour** : un Assistant garde la main tant qu'il répond, et au plus
  `DUREE_DU_TOUR_S` après sa dernière action. Dès que sa réponse est finie, un
  autre peut la prendre. Une session que l'Atelier ne voit pas travailler (VS
  Code, terminal) n'a que la durée. Celui qui revient après un autre est arrêté une fois, avant d'agir :
  ce qu'il savait de l'écran n'est plus vrai.

Limite : la conversation est un en-tête, pas une preuve, et la clé de la porte
est lisible par tous les agents du pod. C'est une règle entre agents du même
propriétaire, pas une frontière (`commandes/profils.py` dit la même chose).
"""

from __future__ import annotations

import copy
import logging
import math
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from mcp_gateway.upstream.pool import AppelRefuse

log = logging.getLogger("atelier.reserve")

RESERVE = "reserve"
A_L_ASSISTANT = "assistant"
DUREE_DU_TOUR_S = 120.0

# Dire si le service répond ne touche à rien : ni attente, ni prise de main.
OUTILS_SANS_TOUR = frozenset({"device_status"})

# Le service d'en face peut avoir son propre verrou. S'il refuse parce qu'un
# autre le tient, l'Assistant n'a rien fait : il ne prend ni ne prolonge la main.
_OCCUPE_EN_FACE = re.compile(r"occup[ée]e? par un autre", re.IGNORECASE)


# ── La marque ───────────────────────────────────────────────────────────


def _de_l_atelier(config: Any) -> dict[str, Any]:
    meta = config.get("_metadata") if isinstance(config, dict) else None
    atelier = meta.get("atelier") if isinstance(meta, dict) else None
    return atelier if isinstance(atelier, dict) else {}


def est_reserve(config: Any) -> bool:
    """Vrai si l'entrée porte la marque. Une valeur inconnue reste fermée : elle n'ouvre rien aux agents."""
    return bool(_de_l_atelier(config).get(RESERVE))


def avec_reserve(config: dict[str, Any], reserver: bool) -> dict[str, Any]:
    """L'entrée avec (ou sans) la marque ; le reste est intact, l'original aussi."""
    sortie = copy.deepcopy(config)
    if not reserver and not est_reserve(sortie):
        return sortie
    meta = dict(sortie.get("_metadata") or {})
    atelier = dict(_de_l_atelier(sortie))
    if reserver:
        atelier[RESERVE] = A_L_ASSISTANT
    else:
        atelier.pop(RESERVE, None)
    meta["atelier"] = atelier
    sortie["_metadata"] = meta
    return sortie


# ── Le tour ─────────────────────────────────────────────────────────────


@dataclass
class _Main:
    """La main sur un connecteur.

    `jusqu_a` ne suit que les gestes **finis** ; pendant un geste, c'est
    `en_cours` qui tient la main. Un geste que le service a refusé ne laisse
    donc aucune trace : ni durée, ni « dernier à avoir agi ».
    `suivie` : l'Atelier voyait cette session travailler quand elle a pris la
    main ; elle seule peut la rendre en finissant de répondre.
    """

    par: str = ""
    suivie: bool = False
    jusqu_a: float = 0.0
    en_cours: int = 0
    dernier: str = ""
    a_prevenir: set[str] = field(default_factory=set)


class TourDeRole:
    """Une main par connecteur. En mémoire : un redémarrage la rend, ce qui convient."""

    def __init__(
        self,
        *,
        horloge: Callable[[], float] = time.monotonic,
        duree_s: float = DUREE_DU_TOUR_S,
        au_travail: Callable[[str], bool] = lambda _: False,
    ) -> None:
        self._horloge = horloge
        self._duree = duree_s
        self.au_travail = au_travail
        self._mains: dict[str, _Main] = {}

    def _reste(self, main: _Main) -> float:
        """Combien de temps la main est encore tenue ; zéro ou moins si elle est libre."""
        if main.en_cours:  # pendant un geste, sa durée pleine reste à courir après lui
            return self._duree
        if main.suivie and not self.au_travail(main.par):
            return 0.0
        return main.jusqu_a - self._horloge()

    def prendre(self, connecteur: str, conversation: str) -> None:
        """Donne la main pour un geste, ou refuse en disant quand revenir."""
        main = self._mains.setdefault(connecteur, _Main())
        reste = self._reste(main)
        if main.par != conversation and reste > 0:
            raise AppelRefuse(
                f"« {connecteur} » est occupé par un autre Assistant. Rien n'a été fait. N'insiste pas et ne lance pas "
                "d'attente : dis à la personne qu'il est pris, et termine ta réponse. Il se libère dès que l'autre a fini, "
                f"ou dans {math.ceil(reste)} s s'il n'agit plus."
            )
        main.par, main.suivie = conversation, self.au_travail(conversation)
        if conversation in main.a_prevenir:
            main.a_prevenir.discard(conversation)
            main.jusqu_a = self._horloge() + self._duree
            raise AppelRefuse(
                f"Un autre Assistant s'est servi de « {connecteur} » depuis ta dernière action. Rien n'a été fait. "
                "Tu as la main maintenant : relis d'abord son état, sans réutiliser ce que tu en savais."
            )
        main.en_cours += 1

    def finir(self, connecteur: str) -> None:
        """Le geste a pu agir, réussi ou non : la main reste à qui l'a fait, pour une durée pleine."""
        main = self._mains[connecteur]
        main.en_cours -= 1
        main.jusqu_a = self._horloge() + self._duree
        if main.dernier and main.dernier != main.par:
            main.a_prevenir.add(main.dernier)
        main.dernier = main.par

    def rendre(self, connecteur: str) -> None:
        """Le service a refusé parce qu'un autre le tient : rien n'a été fait, la main n'est pas prolongée."""
        self._mains[connecteur].en_cours -= 1


# ── La garde ────────────────────────────────────────────────────────────


def _occupe_en_face(reponse: Any) -> bool:
    if not isinstance(reponse, dict) or not reponse.get("isError"):
        return False
    blocs = reponse.get("content")
    textes = [str(b.get("text") or "") for b in blocs if isinstance(b, dict)] if isinstance(blocs, list) else []
    return any(_OCCUPE_EN_FACE.search(t) for t in textes)


class GardeDesAssistants:
    """Ce que `UpstreamPool` consulte avant de joindre un connecteur."""

    def __init__(
        self,
        *,
        tour: TourDeRole | None = None,
        journal: Callable[[], Any] | None = None,
        lancee: Callable[[str], bool] = lambda _: False,
    ) -> None:
        self.tour = tour or TourDeRole()
        self._lancee = lancee
        self._journal = journal or (lambda: None)

    def _assistant(self) -> str:
        """La conversation de l'Assistant qui appelle ; vide si ce n'en est pas un."""
        from mcp_gateway.atelier.commandes.profils import PROFIL_ASSISTANT, PROFIL_ASSISTANT_PROJET, profil_courant
        from mcp_gateway.atelier.outils_conversation import CONVERSATION_APPELANTE

        if profil_courant() not in (PROFIL_ASSISTANT, PROFIL_ASSISTANT_PROJET):
            return ""
        conversation = CONVERSATION_APPELANTE.get()
        return "" if self._lancee(conversation) else conversation

    def motif_de_refus(self, entree: Any) -> str | None:
        if not est_reserve(entree.config) or self._assistant():
            return None
        return (
            f"« {entree.server_id} » est réservé aux sessions Assistant de l'Atelier. "
            "Un agent qui en a besoin le demande à l'Assistant."
        )

    async def appeler(self, entree: Any, outil: str, appel: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
        motif = self.motif_de_refus(entree)
        if motif is not None:
            raise AppelRefuse(motif)
        if not est_reserve(entree.config) or outil in OUTILS_SANS_TOUR:
            return await appel()
        connecteur, conversation = entree.server_id, self._assistant()
        self.tour.prendre(connecteur, conversation)
        try:
            reponse = await appel()
        except BaseException:
            self.tour.finir(connecteur)
            self._noter(conversation, connecteur, outil, "erreur")
            raise
        if _occupe_en_face(reponse):
            self.tour.rendre(connecteur)
            self._noter(conversation, connecteur, outil, "refus")
            return reponse
        self.tour.finir(connecteur)
        rate = isinstance(reponse, dict) and reponse.get("isError")
        self._noter(conversation, connecteur, outil, "erreur" if rate else "fait")
        return reponse

    def _noter(self, conversation: str, connecteur: str, outil: str, resultat: str) -> None:
        """Qui, quel outil, quand. Ni ce qui a été saisi, ni ce que l'écran montrait."""
        journal = self._journal()
        if journal is None:
            return
        from mcp_gateway.atelier.commandes.journal import Evenement, nouvel_identifiant

        try:
            journal.ecrire(
                Evenement(
                    id=nouvel_identifiant(),
                    source="commande",
                    acteur=f"conversation:{conversation}",
                    objet={"type": "connecteur", "id": connecteur},
                    action={"commande": "connecteur_reserve_appel", "outil": outil, "origine": "mcp"},
                    resultat=resultat,
                )
            )
        except (OSError, ValueError) as exc:  # le geste est fait : le journal ne le défait pas
            log.warning("journal non écrit pour %s : %s", connecteur, exc)


def brancher_la_garde(app: Any) -> None:
    """Pose la garde sur le pool de l'Atelier. Le journal et les sessions se lisent à l'usage : ils peuvent être posés après."""

    def au_travail(conversation: str) -> bool:
        sessions = getattr(app.state, "store", None)
        return sessions is not None and sessions.occupee(conversation)

    def lancee(conversation: str) -> bool:
        from mcp_gateway.atelier.commandes.profils import fiche_de_la_conversation

        fiche = fiche_de_la_conversation(getattr(app.state, "store", None), conversation)
        return bool(getattr(fiche, "lance_par", ""))

    app.state.pool.garde = GardeDesAssistants(
        tour=TourDeRole(au_travail=au_travail),
        journal=lambda: getattr(app.state, "journal_unique", None),
        lancee=lancee,
    )
