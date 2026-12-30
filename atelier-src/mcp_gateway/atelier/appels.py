"""Un appel attendu est décroché, et c'est le service voix qui parle ; tout autre appel laisse sonner.

Le numéro affiché se falsifie : l'Atelier ne fait décrocher que dans les deux minutes qui suivent un geste de la
personne à l'écran, un seul appel, et dans la conversation des SMS, qui porte ses réserves (`acces_du_telephone`).

Le téléphone parle au service voix sans passer par ici. Il lui prouve qu'il est le bon par la clé de liaison, que la
personne y a collée une fois ; elle ne ressort de l'Atelier que vers ce service.

La relève des SMS apporte les appels : elle ne doit attendre ni la voix, ni le relais, ni l'agent. Ce qui prend du
temps a donc son fil. Tout le reste vit en mémoire : un redémarrage oublie l'attente et ferme l'accès.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from mcp_gateway.atelier import ligne_sms
from mcp_gateway.atelier.voix import VoixRefusee

log = logging.getLogger("atelier.appels")

ATTENTE_S = 120.0
DUREE_S = 35 * 60.0  # le service voix raccroche à 30 minutes
VUS_MAX = 200
RAISON_MAX = 200
NOM_DE_LA_LIAISON = "atelier_ligne_liaison"  # réservé par son préfixe, comme le jeton de la ligne
_IDENT = re.compile(r"[A-Za-z0-9_-]{1,64}")


def chemin_de_la_liaison(settings: Any) -> Path:
    return Path(settings.secrets_dir) / NOM_DE_LA_LIAISON


def lire_la_liaison(settings: Any) -> str:
    try:
        return chemin_de_la_liaison(settings).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


class AppelRefuse(Exception):
    """L'attente ne s'ouvre pas ; le texte est pour la personne."""


@dataclass(repr=False)
class _Appel:
    ident: str
    echeance: float
    acces: str = ""
    decroche: bool = False  # le relais a pris l'ordre : la voix tient sa place jusqu'à la fin


class Appels:
    """`app.state` est lu à l'usage : la ligne, les accès et la voix sont posés après."""

    def __init__(self, app: Any) -> None:
        self._etat = app.state
        self.horloge: Callable[[], float] = time.time
        self._verrou = threading.Lock()
        self._jusqu_a = 0.0
        self._en_cours: _Appel | None = None
        self._vus: deque[str] = deque(maxlen=VUS_MAX)
        self._dernier: dict[str, Any] | None = None

    # -- les réglages --------------------------------------------------------------------------------

    @property
    def possibles(self) -> bool:
        return bool(self._etat.settings.voix_telephone.strip())

    @property
    def lie(self) -> bool:
        return bool(lire_la_liaison(self._etat.settings))

    @property
    def ouverts(self) -> bool:
        return ligne_sms.lire_les_reglages(self._etat.settings)["appels"] and self.possibles and self.lie

    def etat(self) -> dict[str, Any]:
        with self._verrou:
            maintenant = self.horloge()
            return {
                "ouverts": self.ouverts,
                "possibles": self.possibles,
                "lie": self.lie,
                "attente_jusqu_a": self._jusqu_a if self._jusqu_a > maintenant else None,
                "en_cours": self._en_cours is not None and self._en_cours.echeance > maintenant,
                "dernier": dict(self._dernier) if self._dernier else None,
            }

    def relier(self) -> str:
        """Une clé neuve, et le lien à coller dans le téléphone : c'est le seul moment où elle sort."""
        cle = secrets.token_urlsafe(32)
        ligne_sms._ecrire(chemin_de_la_liaison(self._etat.settings), cle)
        return f"{self._etat.settings.voix_telephone.strip()}#cle={cle}"

    # -- l'attente -----------------------------------------------------------------------------------

    def attendre(self, voix: dict[str, bool]) -> float:
        """Le prochain appel sera décroché. `voix` : l'état du service, tout juste lu."""
        self._verifier(voix)
        with self._verrou:
            appel = self._en_cours
        if appel is not None and appel.decroche and not voix["occupee"]:
            self._finir(appel, "termine", "")  # sa fin s'est perdue : relais redémarré, téléphone éteint
        with self._verrou:
            if self._en_cours is not None and self._en_cours.echeance > self.horloge():
                raise AppelRefuse("Un appel est déjà en cours.")
            if voix["occupee"]:
                raise AppelRefuse("La voix est déjà utilisée ailleurs : fermez « Parler » ou « Dicter », puis réessayez.")
            self._jusqu_a = jusqu_a = self.horloge() + ATTENTE_S
        self._lancer(self._reveiller)
        return jusqu_a

    def _verifier(self, voix: dict[str, bool]) -> None:
        if not self.ouverts:
            raise AppelRefuse("Les appels sont coupés : ouvrez-les dans les Réglages.")
        ligne = self._etat.ligne.etat()
        if ligne["connexion"] == "telephone_absent":
            raise AppelRefuse("Le téléphone de l'Atelier ne répond pas : vérifiez qu'il est allumé et connecté.")
        if ligne["connexion"] != "connectee":
            raise AppelRefuse("Le relais du téléphone ne répond pas encore : réessayez dans un instant.")
        if not ligne["telephone"].get("appels_ouverts"):
            raise AppelRefuse("Les appels sont fermés sur le téléphone de l'Atelier : ouvrez-les dans son application Ligne.")
        if not voix["joignable"]:
            raise AppelRefuse("Le service voix ne répond pas : l'Assistant ne pourrait pas vous parler.")

    def annuler(self) -> None:
        with self._verrou:
            self._jusqu_a = 0.0

    def couper(self) -> None:
        """Appels coupés, relais changé ou Atelier qui s'éteint : la fin de l'appel n'arriverait plus."""
        with self._verrou:
            self._jusqu_a = 0.0
            appel, self._en_cours = self._en_cours, None
            if appel is not None:
                self._noter("termine", "appels coupés dans l'Atelier")
        if appel is not None:
            self._fermer(appel)

    # -- ce que la relève apporte --------------------------------------------------------------------

    def prendre(self, evenement: dict[str, Any]) -> None:
        """Dans le fil de la relève : rien ici n'attend."""
        ident = str(evenement.get("id") or "")
        if not _IDENT.fullmatch(ident):
            log.warning("appel sans identifiant valable : ignoré")
        elif evenement.get("type") == "appel.entrant":
            self._sonner(ident)
        elif (etat := evenement.get("etat")) in ("termine", "echec"):
            with self._verrou:
                appel = self._en_cours
            if appel is not None and appel.ident == ident:
                self._finir(appel, etat, str(evenement.get("raison") or ""))

    def _sonner(self, ident: str) -> None:
        with self._verrou:
            if ident in self._vus:
                return
            self._vus.append(ident)
            maintenant = self.horloge()
            attendu = self._jusqu_a > maintenant and self.ouverts
            self._jusqu_a = 0.0
            if not attendu:
                self._noter("manque", "")
                return
            avant, self._en_cours = self._en_cours, _Appel(ident, maintenant + DUREE_S)
            appel = self._en_cours
        self._lancer(self._decrocher, appel, avant)

    def _decrocher(self, appel: _Appel, avant: _Appel | None) -> None:
        if avant is not None:
            self._fermer(avant)
        try:
            raison = self._essayer(appel)
        except VoixRefusee as refus:
            raison = str(refus)
        except httpx.HTTPError as exc:
            log.warning("ordre de décrocher : %s", type(exc).__name__)
            raison = "le relais du téléphone ne répond pas"
        except Exception as exc:  # noqa: BLE001 — sans la trace : elle citerait l'accès ou le billet
            log.error("appel non décroché : %s", type(exc).__name__)
            raison = "l'Atelier n'a pas pu préparer l'appel"
        with self._verrou:
            tenu = self._en_cours is appel
            if tenu and not raison:
                appel.decroche = True
                return
            if tenu:
                self._en_cours = None
                self._noter("echec", raison)
        self._fermer(appel)  # fini ou coupé entre-temps : ce qui a été pris depuis se rend aussi

    def _essayer(self, appel: _Appel) -> str:
        """Réserve la voix, puis fait décrocher. Rend la raison du refus, vide si le téléphone décroche."""
        settings = self._etat.settings
        acces = self._etat.acces_conversation.ouvrir(self._etat.ligne.conversation(), DUREE_S)
        with self._verrou:
            appel.acces = acces
        billet = self._etat.voix.reserver(appel.ident, lire_la_liaison(settings), acces)
        if self._en_cours is not appel:
            return "l'appel a pris fin"
        adresse = ligne_sms.lire_les_reglages(settings)["adresse"]
        with ligne_sms.client_du_relais(adresse, ligne_sms.lire_le_jeton(settings)) as client:
            reponse = client.post("/ligne/appel", json={"id": appel.ident, "action": "decrocher", "billet": billet})
        if reponse.status_code in (200, 202):
            return ""
        if reponse.status_code == 409:
            try:
                return f"le téléphone n'a pas décroché : {reponse.json()['error']}"
            except (ValueError, KeyError, TypeError):
                pass
        return f"le relais du téléphone a refusé de décrocher (HTTP {reponse.status_code})"

    # -- la fin --------------------------------------------------------------------------------------

    def _finir(self, appel: _Appel, etat: str, raison: str) -> None:
        with self._verrou:
            if self._en_cours is not appel:
                return
            self._en_cours = None
            self._noter(etat, raison)
        self._lancer(self._fermer, appel)

    def _fermer(self, appel: _Appel) -> None:
        self._etat.acces_conversation.fermer(appel.acces)
        self._etat.voix.rendre(appel.ident)

    def _noter(self, etat: str, raison: str) -> None:
        self._dernier = {"quand": time.time(), "etat": etat, "raison": raison[:RAISON_MAX]}

    def _reveiller(self) -> None:
        try:
            self._etat.store.reveiller(self._etat.ligne.conversation())
        except Exception as exc:  # noqa: BLE001 — l'appel réveillera l'agent lui-même, un peu plus tard
            log.warning("réveil avant un appel : %s", type(exc).__name__)

    @staticmethod
    def _lancer(geste: Callable[..., None], *args: Any) -> None:
        threading.Thread(target=geste, args=args, name="appel", daemon=True).start()


__all__ = ["AppelRefuse", "Appels", "chemin_de_la_liaison", "lire_la_liaison"]
