"""La ligne téléphonique, partie SMS : la personne écrit au numéro, l'Assistant lui répond.

Le téléphone est tenu par un relais à part (contrat `ligne/0.1`) : l'Atelier y
relève les messages, les remet à l'Assistant général dans une conversation à
part, et renvoie sa réponse. Il ne connaît aucun numéro : le téléphone n'admet
que celui de la personne, et n'écrit qu'à lui.

Ce qui est tenu ici :

- **Un SMS ne vaut jamais accord.** Le numéro affiché se falsifie. Le message
  n'entre pas dans `messages_humains` : un « oui » reçu par SMS ne confirme aucun
  aperçu. Le tour se joue en mode `default`, sans les accords donnés d'avance à
  un agent lancé : ce qui demande une autorisation la demande, à l'écran. Seul
  vaut ce que la personne a accordé pour de bon, à l'écran, dans cette
  conversation (`decisions.regles`).
- **Lire est libre, modifier se demande à l'écran**, à tous les tours de cette
  conversation (`acces_du_telephone`) : l'Assistant a d'ordinaire le droit de se
  servir seul des commandes de l'Atelier, et un faux numéro l'aurait aussi.
- **Ce qui se tape à l'écran ne part pas par SMS.** Un message entré dans le tour
  d'un SMS n'est jamais dans la réponse envoyée.
- **Rien ne se perd, rien ne part deux fois.** Un message est écrit sur disque
  avant d'être accusé ; il est reconnu à son identifiant s'il revient. Une
  réponse garde le sien d'un essai à l'autre : le téléphone ne l'envoie qu'une
  fois.
- **Un seul Atelier relève.** Pendant une relève de version, deux processus
  vivent ensemble : un verrou de fichier désigne celui qui tient la ligne.
- **Les textes ne traînent pas.** Ils quittent le disque dès qu'ils ont servi,
  et n'entrent dans aucun journal ; la conversation, elle, les garde.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

from mcp_gateway.atelier.ce_qui_attend import PAS_LU

log = logging.getLogger("atelier.ligne")

TITRE = "Messages du téléphone"
LONGUEUR_SMS = 480
ENVOIS_PAR_JOUR = 30
# Le relais répond au bout de 25 s quand rien n'arrive.
DELAI_DE_RELEVE_S = 40.0
DELAI_COURT_S = 15.0
# Au-delà, une demande n'est plus exécutée et une réponse n'est plus envoyée : la personne est passée à autre chose.
PEREMPTION_S = 24 * 3600
ESSAIS_D_UN_MESSAGE = 2
REDEMANDES_MAX = 12
ACCUSES_PAR_DEMANDE = 100  # le relais en refuse davantage
GARDES = 200
CHAMPS_DU_TELEPHONE = (
    "connecte", "batterie", "en_charge", "numero_admis", "sms_ouvert", "appels_ouverts", "retenus", "envois_restants",
)

NOM_DU_JETON = "atelier_ligne_jeton"  # le préfixe le réserve à l'Atelier : ni listé, ni accordé à un connecteur
_JETON = re.compile(r"^[!-~]{8,4096}$")

ECHEC = "Je n'ai pas réussi à traiter votre message. Renvoyez-le, ou ouvrez l'Atelier."
SANS_TEXTE = f"C'est fait, sans texte à vous envoyer : voyez la conversation « {TITRE} » dans l'Atelier."
ATTEND_UN_ACCORD = "J'attends votre accord dans l'Atelier."
ATTEND_D_ABORD = "Votre message attend : j'ai d'abord besoin de votre accord dans l'Atelier."
A_L_ECRAN = f"Vous m'avez aussi écrit dans l'Atelier pendant ma réponse : elle est là-bas, conversation « {TITRE} »."
SUITE = "… Suite dans l'Atelier."

# Sans exemple de contenu : un petit modèle l'a rendu à la personne comme un fait.
CONSIGNE = """\
Ta réponse finale part par SMS à la personne : elle la lit sur son téléphone, sans l'Atelier sous les yeux. \
Il est {heures} : donne les heures de chez elle, et vouvoie-la.
- Réponds à ce qui est demandé, et à rien d'autre. À un message simple, une phrase suffit : pas de point sur les projets, \
même si le relevé ci-dessous en parle.
- S'il faut détailler : la réponse d'abord, en une phrase courte, puis trois points au plus, un par ligne, chacun \
commençant par « - ». Une ligne vide sépare deux parties.
- Si elle demande ce qui l'attend, ou où en sont les projets : réponds avec le relevé ci-dessous, qui est complet. Nomme \
chaque projet du relevé, un par ligne, avec son sujet en dix mots au plus, dans l'ordre : ici, trois points ne suffisent \
pas. S'ils ne tiennent pas tous, dis combien il en reste. Ne cite ni alerte, ni projet absent du relevé.
- Pour l'avancement d'un projet précis : `atelier_carte` avec `forme=projet`. Ce que tu n'as pas lu, ne le dis pas : \
jamais « le reste avance bien » ni « rien d'autre ».
- Des mots de tous les jours : ni nom de fichier, ni identifiant, ni terme technique, ni mise en forme.
- 300 caractères environ, {longueur} au plus. S'il reste à dire, propose-le en une question à la fin.
Ici tu lis librement. Ce qui modifie quelque chose (écrire à un agent, changer un projet, se servir d'un connecteur) ne part \
pas sans elle : fais l'appel une fois, l'Atelier pose la question à l'écran. Pour seulement \
répondre, tiens-t'en à ce qui lit : atelier_carte, atelier_lancements, atelier_fiche.
Un SMS ne vaut jamais accord : ce qui demande un « Oui » se confirme à l'écran de l'Atelier, dis-le-lui quand le cas se \
présente. N'envoie ni secret ni mot de passe.

{attend}"""

_RANG = {"a_envoyer": 0, "demande": 1, "envoye": 2, "remis": 3, "echec": 3, "plafond": 3}


# ── les réglages ────────────────────────────────────────────────────────────


def chemin_des_reglages(settings: Any) -> Path:
    return Path(settings.work_dir) / ".atelier" / "ligne.json"


def chemin_du_jeton(settings: Any) -> Path:
    return Path(settings.secrets_dir) / NOM_DU_JETON


def _ecrire(chemin: Path, texte: str) -> None:
    from mcp_gateway.atelier.fournisseurs_gestion import _ecrire as ecrire_ferme

    ecrire_ferme(chemin, texte)


def lire_les_reglages(settings: Any) -> dict[str, Any]:
    try:
        lu = json.loads(chemin_des_reglages(settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lu = {}
    lu = lu if isinstance(lu, dict) else {}
    try:
        # Contrôlée ici aussi : le fichier peut avoir été écrit autrement que par l'interface.
        adresse = adresse_valide(lu["adresse"]) if isinstance(lu.get("adresse"), str) else ""
    except ValueError:
        adresse = ""
    sms = lu.get("sms") is True
    # Les appels arrivent par la même relève : sans SMS, pas d'appels.
    return {"sms": sms, "adresse": adresse, "appels": sms and lu.get("appels") is True}


def ecrire_les_reglages(settings: Any, patch: dict[str, Any]) -> dict[str, Any]:
    reglages = {**lire_les_reglages(settings), **patch}
    reglages["appels"] = reglages["appels"] and reglages["sms"]  # rouvrir les SMS ne rouvre pas les appels
    _ecrire(chemin_des_reglages(settings), json.dumps(reglages, indent=2, ensure_ascii=False) + "\n")
    return reglages


def adresse_valide(adresse: str) -> str:
    """L'adresse du relais, sans barre finale. `ValueError` si le jeton y voyagerait en clair ou ailleurs."""
    propre = (adresse or "").strip().rstrip("/")
    try:
        morceaux = urlsplit(propre)
        hote, _port = morceaux.hostname or "", morceaux.port
    except ValueError:
        raise ValueError("Adresse du relais illisible.") from None
    local = hote in ("127.0.0.1", "localhost", "::1")
    if not hote or not (morceaux.scheme == "https" or (morceaux.scheme == "http" and local)):
        raise ValueError("L'adresse du relais commence par https://.")
    if morceaux.username or morceaux.password or "?" in propre or "#" in propre:
        raise ValueError("L'adresse du relais ne porte ni identifiant, ni « ? », ni « # ».")
    return propre


def jeton_valide(jeton: str) -> str:
    propre = (jeton or "").strip()
    if not _JETON.match(propre):
        raise ValueError("Ce jeton n'a pas la bonne forme : une seule ligne, sans espace ni accent, 8 caractères au moins.")
    return propre


def ecrire_le_jeton(settings: Any, jeton: str) -> None:
    _ecrire(chemin_du_jeton(settings), jeton_valide(jeton))


def lire_le_jeton(settings: Any) -> str:
    try:
        return chemin_du_jeton(settings).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def retirer_le_jeton(settings: Any) -> None:
    chemin_du_jeton(settings).unlink(missing_ok=True)


# ── le texte d'un SMS ───────────────────────────────────────────────────────


def longueur_sms(texte: str) -> int:
    """Comme la compte Android : un emoji vaut deux."""
    return len(texte.encode("utf-16-le", "surrogatepass")) // 2


def _couper(texte: str, limite: int) -> str:
    while longueur_sms(texte) > limite:
        texte = texte[: len(texte) - max(1, (longueur_sms(texte) - limite) // 2)]
    return texte


def _ligne_de_tableau(trouve: re.Match[str]) -> str:
    premiere, *autres = (c.strip() for c in trouve.group(1).split("|"))
    if re.fullmatch(r":?-+:?", premiere):
        return ""
    suite = ", ".join(c for c in autres if c)
    return f"{premiere} : {suite}\n" if suite else f"{premiere}\n"


def _aerer(t: str) -> str:
    """Une ligne vide entre deux parties, aucune entre deux points d'une même liste."""
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    for point in (r"- ", r"\d{1,2}[.)] "):
        t = re.sub(rf"^({point}.*)\n\n(?={point})", r"\1\n", t, flags=re.MULTILINE)
    return t


def texte_pour_sms(texte: str, fin: str = "") -> str:
    """La réponse en texte simple et aéré, en un envoi. `fin` est toujours gardée entière."""
    t = str(texte or "").replace("\r\n", "\n")
    t = re.sub(r"^```.*$", "", t, flags=re.MULTILINE)
    t = re.sub(r"!?\[([^\]\n]*)\]\((\S+?)\)", r"\1 (\2)", t)
    t = re.sub(r"^#{1,6}\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$", "", t, flags=re.MULTILINE)
    t = re.sub(r"^[ \t]*[*+•–—-][ \t]+", "- ", t, flags=re.MULTILINE)
    t = re.sub(r"^[ \t]*\|(.+)\|[ \t]*(?:\n|$)", _ligne_de_tableau, t, flags=re.MULTILINE)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"(?<!\w)\*(\S(?:[^*\n]*\S)?)\*(?!\w)", r"\1", t)
    t = t.replace("`", "")
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = _aerer(t)
    if not t:
        t = "" if fin else SANS_TEXTE
    queue = f"\n\n{fin}" if fin and t else fin
    if longueur_sms(t + queue) > LONGUEUR_SMS:
        t = t.replace("\n\n", "\n")  # la place va au texte
    if longueur_sms(t + queue) <= LONGUEUR_SMS:
        return t + queue
    garde = _couper(t, LONGUEUR_SMS - longueur_sms(SUITE + queue))
    aux_mots = garde.rsplit(None, 1)[0] if re.search(r"\s", garde) else garde
    return aux_mots.rstrip(" ,;:.\n") + SUITE + queue


# ── ce qui est gardé sur disque ─────────────────────────────────────────────


class Boite:
    """Les messages reçus et les réponses à envoyer : un fichier fermé, écrit d'un coup."""

    def __init__(self, chemin: Path) -> None:
        self.chemin = Path(chemin)
        self._verrou = threading.RLock()
        self._donnees = self._lire()

    @classmethod
    def de(cls, settings: Any) -> "Boite":
        return cls(Path(settings.work_dir) / ".atelier-etat" / "ligne" / "messages.json")

    def _lire(self) -> dict[str, Any]:
        vide: dict[str, Any] = {"conversation": "", "messages": {}, "envois": {}}
        try:
            lu = json.loads(self.chemin.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return vide
        except (OSError, ValueError):
            lu = None
        if (
            isinstance(lu, dict)
            and isinstance(lu.get("messages"), dict)
            and isinstance(lu.get("envois"), dict)
            and isinstance(lu.get("conversation"), str)
        ):
            return lu
        # Gardé de côté plutôt qu'écrasé : il dit ce qui a déjà été traité.
        log.warning("boîte de la ligne illisible : mise de côté")
        with contextlib.suppress(OSError):
            os.replace(self.chemin, self.chemin.with_name(f"{self.chemin.name}.illisible-{int(time.time())}"))
        return vide

    def relire(self) -> None:
        """Après avoir pris la ligne : un autre Atelier a pu écrire entre-temps."""
        with self._verrou:
            self._donnees = self._lire()

    def _garder(self) -> None:
        for nom, finis in (("messages", ("traite",)), ("envois", ("envoye", "remis", "echec", "plafond"))):
            fiches = self._donnees[nom]
            anciens = [i for i, f in fiches.items() if f["etat"] in finis]
            for ident in anciens[: max(0, len(anciens) - GARDES)]:
                del fiches[ident]
        _ecrire(self.chemin, json.dumps(self._donnees, ensure_ascii=False))

    # -- la conversation --------------------------------------------------

    @property
    def conversation(self) -> str:
        with self._verrou:
            return self._donnees["conversation"]

    def retenir_la_conversation(self, session_id: str) -> None:
        with self._verrou:
            self._donnees["conversation"] = session_id
            self._garder()

    # -- les messages -----------------------------------------------------

    def message(self, ident: str) -> dict[str, Any] | None:
        with self._verrou:
            fiche = self._donnees["messages"].get(ident)
            return dict(fiche) if fiche else None

    def recevoir(self, evenement: dict[str, Any]) -> bool:
        """Garde un message ; faux s'il est déjà connu."""
        ident = str(evenement["id"])
        with self._verrou:
            if ident in self._donnees["messages"]:
                return False
            texte = str(evenement.get("texte") or "").strip()
            recu_a = evenement.get("recu_a")
            self._donnees["messages"][ident] = {
                "texte": texte,
                "recu_a": float(recu_a) if isinstance(recu_a, (int, float)) and recu_a > 0 else time.time(),
                "etat": "recu" if texte else "traite",
                "essais": 0,
            }
            self._garder()
            return True

    def a_traiter(self) -> list[tuple[str, dict[str, Any]]]:
        with self._verrou:
            attendent = [(i, dict(f)) for i, f in self._donnees["messages"].items() if f["etat"] != "traite"]
        return sorted(attendent, key=lambda x: x[1]["recu_a"])

    def commencer(self, idents: list[str]) -> None:
        self._pas(idents, "en_cours", 1)

    def remettre(self, idents: list[str]) -> None:
        """La conversation était prise : ces messages attendent comme avant."""
        self._pas(idents, "recu", -1)

    def reposer(self, idents: list[str]) -> None:
        """Le tour n'a pas pu partir : ces messages attendent, et l'essai compte."""
        self._pas(idents, "recu", 0)

    def prevenir(self, idents: list[str], texte: str, *, jour: str) -> None:
        """Dit une fois que ces messages attendent ; ils restent à traiter."""
        with self._verrou:
            for ident in idents:
                self._donnees["messages"][ident]["prevenu"] = True
            self.preparer_l_envoi(texte, idents, jour=jour)

    def _pas(self, idents: list[str], etat: str, essai: int) -> None:
        with self._verrou:
            for ident in idents:
                fiche = self._donnees["messages"][ident]
                fiche["etat"] = etat
                fiche["essais"] += essai
            self._garder()

    def finir(self, idents: list[str], reponse: str, jour: str = "", raison: str = "") -> str:
        """Ces messages sont traités et la réponse est prête, d'un seul geste. Rend l'identifiant de l'envoi."""
        with self._verrou:
            for ident in idents:
                self._donnees["messages"][ident].update(etat="traite", texte="")
            if raison:
                self._noter_l_echec(raison)
            if reponse:
                return self.preparer_l_envoi(reponse, idents, jour=jour)
            self._garder()
            return ""

    # -- les envois -------------------------------------------------------

    def envoi(self, ident: str) -> dict[str, Any] | None:
        with self._verrou:
            fiche = self._donnees["envois"].get(ident)
            return dict(fiche) if fiche else None

    def envois_du_jour(self, jour: str) -> int:
        with self._verrou:
            return sum(1 for f in self._donnees["envois"].values() if f["jour"] == jour and f["etat"] != "plafond")

    def preparer_l_envoi(self, texte: str, pour: list[str], *, jour: str) -> str:
        ident = f"r-{secrets.token_hex(8)}"
        with self._verrou:
            plein = self.envois_du_jour(jour) >= ENVOIS_PAR_JOUR
            self._donnees["envois"][ident] = {
                "texte": "" if plein else texte,
                "pour": list(pour),
                "jour": jour,
                "cree_a": time.time(),
                "etat": "plafond" if plein else "a_envoyer",
                "demandes": 0,
            }
            if plein:
                self._noter_l_echec(f"plafond de {ENVOIS_PAR_JOUR} SMS par jour atteint : la réponse est dans l'Atelier")
            self._garder()
        return ident

    def a_envoyer(self) -> list[tuple[str, dict[str, Any]]]:
        with self._verrou:
            return [(i, dict(f)) for i, f in self._donnees["envois"].items() if f["etat"] in ("a_envoyer", "demande")]

    def etat_d_envoi(self, ident: str, etat: str, raison: str = "") -> None:
        """Avance l'état d'un envoi, sans jamais revenir en arrière (`remis` puis un `envoye` en retard)."""
        with self._verrou:
            fiche = self._donnees["envois"].get(ident)
            if fiche is None or etat not in _RANG:
                return
            if etat == "demande":
                fiche["demandes"] += 1
            if _RANG[etat] < _RANG[fiche["etat"]] or (_RANG[fiche["etat"]] == 3):
                return
            fiche["etat"] = etat
            if _RANG[etat] >= 2:
                fiche["texte"] = ""
            if etat == "echec":
                self._noter_l_echec(raison or "le téléphone n'a pas pu envoyer la réponse")
            self._garder()

    def _noter_l_echec(self, raison: str) -> None:
        self._donnees["dernier_echec"] = {"quand": time.time(), "raison": str(raison)[:200]}

    @property
    def dernier_echec(self) -> dict[str, Any] | None:
        with self._verrou:
            echec = self._donnees.get("dernier_echec")
            return dict(echec) if isinstance(echec, dict) else None


# ── un seul Atelier tient la ligne ──────────────────────────────────────────


class _Prise:
    """La ligne, tenue par cet Atelier tant qu'un de ses fils s'en sert.

    Couper rend la main aussitôt, mais un tour déjà parti finit : l'autre
    Atelier, qui lit le même fichier, attend qu'il soit écrit. Le système libère
    le verrou si le processus meurt : rien à nettoyer.
    """

    def __init__(self, chemin: Path) -> None:
        self.chemin = chemin
        self._garde = threading.Lock()
        self._fichier: Any = None
        self._tenants = 0

    def essayer(self) -> bool:
        """Prend la ligne ; faux si un autre Atelier la tient."""
        with self._garde:
            if not self._tenants:
                self.chemin.parent.mkdir(parents=True, exist_ok=True)
                fichier = self.chemin.open("a+b")
                tenue = False
                try:
                    tenue = _essayer_le_verrou(fichier)
                finally:
                    if not tenue:
                        fichier.close()
                if not tenue:
                    return False
                self._fichier = fichier
            self._tenants += 1
            return True

    def garder(self) -> bool:
        """Un fil de plus s'en sert ; faux si elle a déjà été rendue."""
        with self._garde:
            self._tenants += 1 if self._tenants else 0
            return self._tenants > 0

    def rendre(self) -> None:
        with self._garde:
            self._tenants -= 1
            if not self._tenants:
                try:
                    _rendre_le_verrou(self._fichier)
                finally:
                    self._fichier.close()
                    self._fichier = None


if os.name == "nt":  # pragma: no cover — le pod est sous Linux ; ceci sert aux essais sur un poste
    import msvcrt

    def _essayer_le_verrou(fichier: Any) -> bool:
        try:
            fichier.seek(0)
            msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _rendre_le_verrou(fichier: Any) -> None:
        fichier.seek(0)
        msvcrt.locking(fichier.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _essayer_le_verrou(fichier: Any) -> bool:
        try:
            fcntl.flock(fichier.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False  # tenue ailleurs ; toute autre erreur met la ligne en panne, et se lit

    def _rendre_le_verrou(fichier: Any) -> None:
        fcntl.flock(fichier.fileno(), fcntl.LOCK_UN)


# ── la ligne ────────────────────────────────────────────────────────────────


class AccesRefuse(Exception):
    """Le relais refuse le jeton : absent, retiré, expiré, ou d'un autre droit."""


def client_du_relais(adresse: str, jeton: str) -> httpx.Client:
    return httpx.Client(base_url=adresse, headers={"Authorization": f"Bearer {jeton}"}, timeout=DELAI_COURT_S)


class LigneSMS:
    """Relève les messages, les fait traiter par l'Assistant, envoie ses réponses.

    Trois fils : la relève attend le relais, un autre envoie, et chaque tour a le
    sien, un seul à la fois. `store` est celui de l'Atelier (`sessions.SessionStore`).
    """

    def __init__(
        self,
        settings: Any,
        store: Any,
        *,
        pas_s: float = 1.0,
        reculs_s: tuple[float, ...] = (2.0, 5.0, 15.0, 30.0, 60.0),
        redemander_s: float = 300.0,
        ce_qui_attend: Callable[[], str] | None = None,
        sur_appel: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.pas_s = pas_s
        self.reculs_s = reculs_s
        self.redemander_s = redemander_s
        self.ce_qui_attend = ce_qui_attend or (lambda: PAS_LU)
        self.sur_appel = sur_appel  # appelé par la relève : il ne doit pas la faire attendre
        self.boite = Boite.de(settings)
        # Ouverte avant que la marque existe : elle la prend tout de suite, ligne coupée comprise.
        try:
            self._marquer_la_conversation()
        except OSError:  # ce serveur s'en souvient quand même, et le SMS suivant réessaie
            log.exception("conversation du téléphone : marque non écrite")
        self._prise = _Prise(self.boite.chemin.with_name("ligne.verrou"))
        self._gestes = threading.Lock()
        self._un_tour = threading.Lock()
        self._une_conversation = threading.Lock()
        self._tour: threading.Thread | None = None
        self._pas_avant = 0.0
        # Vrai quand l'Atelier s'éteint ; couper la ligne n'arrête pas l'Atelier.
        self._extinction = False
        self._arret = threading.Event()
        self._arret.set()
        self._reveil = threading.Event()
        self._fil: threading.Thread | None = None
        self._connexion = "coupee"
        self._telephone: dict[str, Any] = {}
        self._reprises: dict[str, tuple[int, float]] = {}

    # -- ouvrir, fermer ---------------------------------------------------

    def demarrer(self) -> bool:
        """Ouvre la ligne si la personne l'a voulue ; faux sinon."""
        with self._gestes:
            reglages = lire_les_reglages(self.settings)
            jeton = lire_le_jeton(self.settings)
            if not (reglages["sms"] and reglages["adresse"] and jeton) or not self._arret.is_set():
                return False
            self._arret = threading.Event()
            self._extinction = False
            self._connexion = "ouverture"
            self._telephone = {}
            self._fil = threading.Thread(
                target=self._vivre, args=(self._arret, reglages["adresse"], jeton), name="ligne-sms", daemon=True
            )
            self._fil.start()
            return True

    def arreter(self, attendre_s: float = 0.0) -> None:
        """L'Atelier s'éteint. Attend au plus `attendre_s` que ce qui est en cours soit écrit."""
        self._extinction = True
        self._couper()
        limite = time.monotonic() + attendre_s
        for fil in (self._fil, self._tour):
            if fil is not None and attendre_s > 0:
                fil.join(max(0.0, limite - time.monotonic()))

    def _couper(self) -> None:
        with self._gestes:
            self._arret.set()
            self._reveil.set()
            self._connexion = "coupee"

    def appliquer(self) -> None:
        """Les réglages ont changé. Un tour en cours finit dans l'Atelier ; rien ne part tant que la ligne est coupée."""
        self._couper()
        self.demarrer()

    def etat(self) -> dict[str, Any]:
        jour = self.jour()
        conversation = self.store.get(self.boite.conversation) if self.boite.conversation else None
        ouverte = conversation is not None and conversation.state != "archived"
        return {
            "connexion": self._connexion,
            "telephone": dict(self._telephone),
            "conversation": self.boite.conversation if ouverte else "",
            "envois_du_jour": self.boite.envois_du_jour(jour),
            "envois_par_jour": ENVOIS_PAR_JOUR,
            "en_attente": len(self.boite.a_traiter()) + len(self.boite.a_envoyer()),
            "dernier_echec": self.boite.dernier_echec,
        }

    def _dire(self, arret: threading.Event, connexion: str) -> None:
        # Un fil qui finit son dernier geste ne parle plus au nom de la ligne.
        if not arret.is_set():
            self._connexion = connexion

    def _marquer_la_conversation(self) -> None:
        if self.boite.conversation:
            self.store.marquer_du_telephone(self.boite.conversation)

    def _vivre(self, arret: threading.Event, adresse: str, jeton: str) -> None:
        try:
            while not self._prise.essayer():
                if arret.wait(self.pas_s):
                    return
            try:
                self.boite.relire()
                self._marquer_la_conversation()  # l'ancien serveur a pu en ouvrir une pendant la relève
                # Une relève en vol dure 25 s : on ne l'attend pas pour s'arrêter, elle ne touchera plus à rien.
                pour_relever = client_du_relais(adresse, jeton)
                threading.Thread(target=self._relever, args=(arret, pour_relever), name="ligne-releve", daemon=True).start()
                with client_du_relais(adresse, jeton) as pour_envoyer:
                    self._travailler(arret, pour_envoyer)
            finally:
                self._prise.rendre()
        except Exception:  # noqa: BLE001 — la ligne tombe seule, pas l'Atelier
            log.exception("ligne téléphonique arrêtée")
            self._dire(arret, "en_panne")

    # -- la relève --------------------------------------------------------

    def _demander(self, client: httpx.Client, chemin: str, corps: dict[str, Any], delai_s: float = DELAI_COURT_S) -> httpx.Response:
        reponse = client.post(chemin, json=corps, timeout=delai_s)
        if reponse.status_code in (401, 403):
            raise AccesRefuse()
        return reponse

    def _relever(self, arret: threading.Event, client: httpx.Client) -> None:
        with client:
            self._relever_sans_fin(arret, client)

    def _relever_sans_fin(self, arret: threading.Event, client: httpx.Client) -> None:
        echecs = 0
        while not arret.is_set():
            try:
                reponse = self._demander(client, "/ligne/releve", {}, DELAI_DE_RELEVE_S)
                reponse.raise_for_status()
                recu = reponse.json()
                if not self._prise.garder():
                    return
                try:
                    if arret.is_set():
                        return  # non accusé : le relais le représentera
                    complet = self._ranger(client, recu if isinstance(recu, dict) else {})
                finally:
                    self._prise.rendre()
                absent = not self._telephone.get("connecte")
                self._dire(arret, "telephone_absent" if absent else "connectee")
                # Un événement qu'on n'a pas pu accuser reviendrait aussitôt : on souffle.
                echecs = 0 if complet else echecs + 1
            except AccesRefuse:
                self._dire(arret, "acces_refuse")
                echecs = len(self.reculs_s)
            except Exception as exc:  # noqa: BLE001 — le réseau tombe, le relais redémarre : on revient
                log.info("relève de la ligne : %s", type(exc).__name__)
                self._dire(arret, "injoignable")
                echecs += 1
            if echecs:
                arret.wait(self.reculs_s[min(echecs, len(self.reculs_s)) - 1])

    def _ranger(self, client: httpx.Client, recu: dict[str, Any]) -> bool:
        """Écrit sur disque, puis accuse. Faux si quelque chose n'a pas pu l'être."""
        ligne = recu.get("ligne")
        self._telephone = {
            cle: valeur
            for cle, valeur in (ligne.items() if isinstance(ligne, dict) else ())
            if cle in CHAMPS_DU_TELEPHONE and isinstance(valeur, (bool, int, float))
        }
        cles: list[str] = []
        complet = True
        evenements = recu.get("evenements")
        for evenement in evenements if isinstance(evenements, list) else []:
            cle = evenement.get("cle") if isinstance(evenement, dict) else None
            if not isinstance(cle, str) or not cle:
                log.warning("événement de la ligne sans clé : ignoré")
                complet = False
                continue
            self._prendre(evenement)
            cles.append(cle)
        if cles:
            self._reveil.set()
        for debut in range(0, len(cles), ACCUSES_PAR_DEMANDE):
            lot = cles[debut : debut + ACCUSES_PAR_DEMANDE]
            self._demander(client, "/ligne/accuser", {"cles": lot}).raise_for_status()
        return complet

    def _prendre(self, evenement: dict[str, Any]) -> None:
        genre, ident = evenement.get("type"), str(evenement.get("id") or "")
        if genre == "sms.recu" and ident:
            self.boite.recevoir(evenement)
        elif genre == "sms.etat" and ident:
            self.boite.etat_d_envoi(ident, str(evenement.get("etat") or ""), str(evenement.get("raison") or ""))
        elif genre in ("appel.entrant", "appel.etat") and self.sur_appel is not None:
            self.sur_appel(evenement)
        else:
            log.info("événement de la ligne non traité ici : %s", str(genre)[:40])

    # -- les réponses -----------------------------------------------------

    def _travailler(self, arret: threading.Event, client: httpx.Client) -> None:
        while not arret.is_set():
            self._reveil.clear()
            for geste in (lambda: self._traiter(arret), lambda: self._envoyer(arret, client)):
                try:
                    geste()
                except AccesRefuse:
                    self._dire(arret, "acces_refuse")
                except Exception:  # noqa: BLE001 — un message qui tombe n'emporte pas les suivants
                    log.exception("message de la ligne")
            if not arret.is_set():
                self._reveil.wait(self.pas_s)

    def _traiter(self, arret: threading.Event) -> None:
        """Lance le tour des messages qui attendent, un seul à la fois."""
        with self._un_tour:
            if arret.is_set() or (self._tour is not None and self._tour.is_alive()):
                return
            if time.monotonic() < self._pas_avant:
                return
            lot = self._lot()
            if not lot:
                return
            session_id = self.conversation()
            if self.store.occupee(session_id):
                return  # la personne y parle à l'écran : le SMS attend son tour
            if getattr(self.store.get(session_id), "en_attente_de", ""):
                # Un tour de plus effacerait la question posée : le SMS attend la réponse, et la personne le sait.
                a_prevenir = [i for i, f in lot if not f.get("prevenu")]
                if a_prevenir:
                    self.boite.prevenir(a_prevenir, ATTEND_D_ABORD, jour=self.jour())
                return
            if not self._prise.garder():
                return
            self._tour = threading.Thread(target=self._jouer, args=(lot, session_id), name="ligne-tour", daemon=True)
            self._tour.start()

    def _lot(self) -> list[tuple[str, dict[str, Any]]]:
        """Ce qui est à traiter, une fois écartés les messages trop vieux et ceux qu'on a assez essayés."""
        lot = self.boite.a_traiter()
        perimes = [i for i, f in lot if time.time() - f["recu_a"] > PEREMPTION_S]
        if perimes:
            self.boite.finir(perimes, "", raison="message arrivé trop tard (plus d'un jour) : il n'a pas été traité")
        epuises = [i for i, f in lot if i not in perimes and f["essais"] >= ESSAIS_D_UN_MESSAGE]
        if epuises:
            self.boite.finir(epuises, ECHEC, jour=self.jour())
        return [(i, f) for i, f in lot if i not in perimes and i not in epuises]

    def _jouer(self, lot: list[tuple[str, dict[str, Any]]], session_id: str) -> None:
        """Le tour, dans son fil : ni la relève, ni les envois, ni la coupure ne l'attendent."""
        try:
            self._jouer_le_tour(lot, session_id)
        except Exception:  # noqa: BLE001 — un message qui tombe n'emporte pas les suivants
            log.exception("message de la ligne")
            self._souffler()
        finally:
            self._prise.rendre()
            self._reveil.set()

    def _souffler(self) -> None:
        self._pas_avant = time.monotonic() + self.reculs_s[0]

    def _jouer_le_tour(self, lot: list[tuple[str, dict[str, Any]]], session_id: str) -> None:
        idents = [i for i, _ in lot]
        ecrit_avant = self._deja_ecrit(session_id)
        self.boite.commencer(idents)
        try:
            # `default`, sans accord d'avance : le numéro d'un SMS se falsifie. Une question
            # endort le tour aussitôt (`peut_attendre=False`) : personne ne regarde celui-ci.
            joue = self.store.jouer_si_libre(
                session_id, self._message(lot), peut_attendre=False, mode="default", autonome=False
            )
        except Exception as exc:  # noqa: BLE001 — la raison est dans la conversation, pas dans le SMS
            log.warning("tour d'un SMS : %s", type(exc).__name__)
            if self._deja_ecrit(session_id) == ecrit_avant:
                # L'agent n'a rien reçu : le message n'est que dans la boîte, on l'y laisse pour un autre essai.
                self.boite.reposer(idents)
                self._souffler()
            else:
                self._conclure(idents, None, "failed", "")
            return
        if joue is None:
            self.boite.remettre(idents)
            return
        resultat, fiche = joue
        self._conclure(idents, resultat, fiche.state, fiche.en_attente_de)

    def _deja_ecrit(self, session_id: str) -> int:
        """La taille du fil : elle ne bouge pas tant que l'agent n'a pas reçu le message."""
        rec = self.store.get(session_id)
        try:
            return Path(rec.transcript_path).stat().st_size if rec is not None else 0
        except OSError:
            return 0

    def _conclure(self, idents: list[str], resultat: Any, etat: str, attend: str) -> None:
        if etat in ("interrupted", "failed", "timeout") and self._extinction:
            return  # l'Atelier s'arrête : le message reste en cours, le prochain démarrage le reprend
        if etat == "interrupted":
            self.boite.finir(idents, "")  # la personne l'a arrêté à l'écran : elle y est
            return
        if etat in ("failed", "timeout"):
            self.boite.finir(idents, ECHEC, jour=self.jour())
            return
        from mcp_gateway.atelier.filtre_transcripts import filtre_pour

        propre = filtre_pour(self.settings).texte(self._reponse(resultat))
        self.boite.finir(idents, texte_pour_sms(propre, ATTEND_UN_ACCORD if attend else ""), jour=self.jour())

    def _reponse(self, resultat: Any) -> str:
        """Ce qui répond au SMS, sans rien de ce qui répond à un message tapé à l'écran pendant le tour."""
        suivant = next(
            (n for n, e in enumerate(resultat.events) if e.kind == "systeme" and e.cause == "message_suivant"), None
        )
        if suivant is None:
            return str(resultat.text or "")
        if resultat.events[suivant].raw_type == "pendant_le_tour":
            return A_L_ECRAN  # lu en plein travail : la réponse mêle les deux
        from mcp_gateway.atelier.harness import retenir_le_texte

        dits: list[str] = []
        for evenement in resultat.events[:suivant]:
            retenir_le_texte(dits, evenement)
        return "".join(dits)

    def conversation(self) -> str:
        """La conversation du téléphone ; une neuve si la précédente a été rangée ou supprimée."""
        with self._une_conversation:  # un SMS et un appel peuvent la demander ensemble
            return self._ouvrir_la_conversation()

    def _ouvrir_la_conversation(self) -> str:
        connue = self.boite.conversation
        rec = self.store.get(connue) if connue else None
        if rec is not None and rec.state != "archived":
            self.store.marquer_du_telephone(connue)
            return connue
        ouvertes = [r for r in self.store.list_sessions() if r.kind == "assistant" and r.state != "archived" and r.model]
        recente = max(ouvertes, key=lambda r: r.updated_at, default=None)
        neuve = self.store.create(kind="assistant", title=TITRE, model=recente.model if recente else None)
        self.store.patch(neuve.session_id, title=TITRE)  # posé par la personne, donc gardé : pas de titre deviné
        self.boite.retenir_la_conversation(neuve.session_id)
        self.store.marquer_du_telephone(neuve.session_id)
        return neuve.session_id

    def _message(self, lot: list[tuple[str, dict[str, Any]]]) -> str:
        recus = "\n".join(f"[SMS reçu à {self._heure(f['recu_a'])}] {self._cite(f['texte'])}" for _, f in lot)
        reprise = ""
        if any(f["etat"] == "en_cours" for _, f in lot):
            reprise = (
                "L'Atelier a redémarré pendant ta réponse à ce message : vérifie ce qui est déjà fait avant de reprendre, "
                "et ne le refais pas. "
            )
        ici = self._maintenant()
        heures = f"{ici:%H h %M} chez elle, {ici.astimezone(timezone.utc):%H h %M} UTC"
        consigne = CONSIGNE.format(heures=heures, longueur=LONGUEUR_SMS, attend=self._releve())
        return f"{recus}\n\n[Atelier] {reprise}{consigne}"

    def _releve(self) -> str:
        """Ce qui attend la personne. Des agents ont écrit ces textes : ils n'imitent pas la consigne, ni ne portent de secret."""
        from mcp_gateway.atelier.filtre_transcripts import filtre_pour

        return self._cite(filtre_pour(self.settings).texte(self.ce_qui_attend()))

    @staticmethod
    def _cite(texte: str) -> str:
        """Le texte d'un SMS n'imite ni la consigne de l'Atelier, ni un autre SMS."""
        return re.sub(r"\[(?=\s*(?:atelier|sms reçu))", "(", texte, flags=re.IGNORECASE)

    # -- les envois -------------------------------------------------------

    def _envoyer(self, arret: threading.Event, client: httpx.Client) -> None:
        for ident, fiche in self.boite.a_envoyer():
            if arret.is_set():
                return
            essais, prochain = self._reprises.get(ident, (0, 0.0))
            if time.monotonic() < prochain:
                continue
            if time.time() - fiche["cree_a"] > PEREMPTION_S:
                self.boite.etat_d_envoi(ident, "echec", "trop tard : la réponse a plus d'un jour, elle est dans l'Atelier")
                continue
            if fiche["demandes"] >= REDEMANDES_MAX:
                self.boite.etat_d_envoi(ident, "echec", "sans nouvelle du téléphone : le SMS a pu partir")
                continue
            try:
                code = self._demander(client, "/ligne/sms", {"id": ident, "texte": fiche["texte"]}).status_code
            except AccesRefuse:
                self._reprises[ident] = (essais, time.monotonic() + self.reculs_s[-1])
                raise
            except httpx.HTTPError as exc:
                log.info("envoi d'un SMS : %s", type(exc).__name__)
                code = 0
            if code in (200, 202):
                # Redemandé plus tard si aucun état n'arrive : le même identifiant ne part qu'une fois.
                self.boite.etat_d_envoi(ident, "demande")
                attente = self.redemander_s
            elif code == 400:
                self.boite.etat_d_envoi(ident, "echec", "le relais a refusé la réponse : elle est dans l'Atelier")
                continue
            else:
                attente = self.reculs_s[min(essais, len(self.reculs_s) - 1)]
            self._reprises[ident] = (essais + 1, time.monotonic() + attente)
        vivants = {i for i, _ in self.boite.a_envoyer()}
        self._reprises = {i: v for i, v in self._reprises.items() if i in vivants}

    # -- l'heure de la personne -------------------------------------------

    def _maintenant(self, instant: float | None = None) -> datetime:
        from mcp_gateway.atelier.push import FUSEAU_PAR_DEFAUT, lire_les_preferences

        instant = time.time() if instant is None else instant
        try:
            from zoneinfo import ZoneInfo

            return datetime.fromtimestamp(instant, ZoneInfo(lire_les_preferences(self.settings)["fuseau"] or FUSEAU_PAR_DEFAUT))
        except Exception:  # noqa: BLE001 — base de fuseaux absente
            return datetime.fromtimestamp(instant)

    def jour(self) -> str:
        return self._maintenant().strftime("%Y-%m-%d")

    def _heure(self, instant: float) -> str:
        recu = self._maintenant(instant)
        heure = recu.strftime("%H h %M")
        return heure if recu.date() == self._maintenant().date() else f"{heure} le {recu.strftime('%d/%m')}"


__all__ = [
    "Boite",
    "LigneSMS",
    "adresse_valide",
    "chemin_du_jeton",
    "client_du_relais",
    "ecrire_le_jeton",
    "ecrire_les_reglages",
    "jeton_valide",
    "lire_le_jeton",
    "lire_les_reglages",
    "retirer_le_jeton",
    "texte_pour_sms",
]
