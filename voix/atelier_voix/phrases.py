"""La réponse de l'agent, coupée à mesure qu'elle s'écrit en phrases qu'on peut dire.

Ce qui ne se lit pas (code, tableau, liste de plus de trois points) est annoncé une fois ; le reste perd son
markdown et ses adresses, et garde les mots de l'agent. Au-delà de `max_dites` phrases, plus rien n'est dit.

Une ligne est l'unité de base : son début dit ce qu'elle est, sa fin finit toujours la phrase. Dans une ligne,
une phrase n'est rendue que lorsque la suite montre qu'elle est finie.
"""

from __future__ import annotations

import re

SUITE = "La suite est à l'écran. Je continue ?"
CODE = "Le code est à l'écran."
TABLEAU = "Le tableau est à l'écran."
LISTE = "La liste est à l'écran."
# Ses blancs sont insécables : la coupe à `LONGUEUR_MAX` ne la partage pas. `_nettoyer` les rend ordinaires.
LIEN = "le\u00a0lien\u00a0à\u00a0l'écran"

VIRGULE_APRES = 60  # la première phrase se coupe aussi à une virgule, au-delà de ce nombre de caractères
LONGUEUR_MAX = 200  # sans aucun signe avant, on coupe à l'espace qui précède
POINTS_MAX = 3  # une liste plus longue est annoncée

# Le début d'une ligne : un point de liste, un titre ou une citation, ou de quoi devenir l'un d'eux ou du code.
_POINT = re.compile(r"(?:[-*+]|\d{1,3}[.)])\s+")
_TITRE = re.compile(r"(?:#{1,6}|>+)\s+")
_MARQUE_INCOMPLETE = re.compile(r"`{1,2}|~{1,2}|#{1,6}|>+|[-*+_]+|\d{1,3}[.)]?")

# Une ponctuation suivie d'un blanc puis d'autre chose : sans ce « autre chose », on ne sait pas encore.
_FIN = re.compile(r"""[.!?…]+[*_~`"'”)\]]*(?:\s?»)?(?=\s+([^\s»]))""")
_VIRGULE = re.compile(r",(?=\s)")
# Un point qui les suit ne finit pas la phrase.
_ABREVIATIONS = frozenset("M MM Mme Mlle Dr Pr St Ste p pp n cf av bd env art fig ex tél".split())

_LIEN = re.compile(r"!?\[([^\[\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)")
_ADRESSE_ENTRE_CHEVRONS = re.compile(r"<(?:https?://|www\.)[^\s<>]*>")
# Ses parenthèses et ses crochets vont par paires : un crochet seul collé après elle n'en fait pas partie.
_DANS_UNE_ADRESSE = r"(?:[^\s<>()\[]|\([^\s<>()]*\)|\[[^\s<>()\[\]]*\])"
_ADRESSE = re.compile(rf"(?:https?://|www\.){_DANS_UNE_ADRESSE}+")
_APRES_UNE_ADRESSE = ".,;:!?…»\"'*_~`]"  # ce qui la suit sans en faire partie
# Un lien ou une adresse que la suite peut encore allonger : on ne coupe pas dedans.
_LIEN_EN_COURS = re.compile(
    r"!?\[[^\[\]\n]{0,200}(?:\](?:\((?:[^()\n]|\([^()\n]*\)){0,500}(?:\([^()\n]*)?)?)?$"
)
_ADRESSE_EN_COURS = re.compile(
    rf"<?(?:https?://|www\.){_DANS_UNE_ADRESSE}*(?:\([^\s<>()]*|\[[^\s<>()\[\]]*)?$"
)

_EMPHASE = re.compile(r"(?<!\w)[*_]+(?=\S)|(?<=\S)[*_]+(?!\w)")  # ni « 2 * 3 » ni « mon_outil »


class Phrases:
    """Une réponse : `ajouter` à chaque fragment, `finir` à la fin. Un objet par réponse."""

    def __init__(self, max_dites: int = 3) -> None:
        self.reste = False  # quelque chose ne sera pas dit
        self._max = max_dites
        self._comptees = 0
        self._premiere = True
        self._pretes: list[str] = []
        self._annonces: set[str] = set()
        self._ligne = ""  # ce qui reste à traiter de la ligne en cours
        self._genre: str | None = None  # « prose », « point », « suite », « muette » ; None : pas encore reconnu
        self._cloture = ""  # la marque qui refermera le bloc de code ouvert
        self._points: list[str] = []  # retenus tant que la liste peut encore dépasser `POINTS_MAX`
        self._points_vus = 0

    def ajouter(self, fragment: str) -> list[str]:
        """Les phrases que ce fragment achève. Il peut couper n'importe où."""
        premier, *suivants = fragment.split("\n")
        self._continuer(premier)
        for morceau in suivants:
            self._finir_la_ligne()
            self._continuer(morceau)
        return self._rendre()

    def finir(self) -> list[str]:
        """Les dernières phrases ; la dernière annonce la suite s'il reste quelque chose."""
        self._finir_la_ligne()
        self._finir_la_liste()
        if self.reste:
            self._pretes.append(SUITE)
        return self._rendre()

    def _rendre(self) -> list[str]:
        pretes, self._pretes = self._pretes, []
        return pretes

    # -- les lignes ---------------------------------------------------------------------------------------------------

    def _continuer(self, morceau: str) -> None:
        self._ligne += morceau
        if self._cloture:
            return  # du code : on ne regarde que la ligne entière
        if self._genre is None:
            self._reconnaitre(entiere=False)
        if self._genre == "prose":
            self._ligne = self._couper(self._ligne)

    def _finir_la_ligne(self) -> None:
        if self._cloture:
            if self._ligne.lstrip().startswith(self._cloture):
                self._cloture = ""
        else:
            if self._genre is None:
                self._reconnaitre(entiere=True)
            if self._genre == "prose":
                self._couper(self._ligne, entier=True)
            elif self._genre == "point":
                self._points.append(self._ligne)
            elif self._genre == "suite" and self._points:
                self._points[-1] += " " + self._ligne.strip()
        self._ligne = ""
        self._genre = None

    def _reconnaitre(self, *, entiere: bool) -> None:
        """Fixe le genre de la ligne, et ôte sa marque, dès que son début suffit à le dire."""
        texte = self._ligne.lstrip()
        if not texte:
            return
        if texte.startswith(("```", "~~~")):
            if not entiere:
                return
            # Une autre apostrophe inverse sur la ligne : c'est du code en ligne, pas un bloc.
            if not (texte[0] == "`" and "`" in texte[3:]):
                self._finir_la_liste()
                self._annoncer(CODE)
                self._cloture = texte[:3]
                self._genre = "muette"
                return
        elif texte.startswith("|"):
            self._finir_la_liste()
            self._annoncer(TABLEAU)
            self._genre = "muette"
            return
        elif point := _POINT.match(texte):
            self._ouvrir_un_point()
            self._ligne = texte[point.end() :]
            return
        elif titre := _TITRE.match(texte):
            self._finir_la_liste()
            self._ligne = texte[titre.end() :]
            self._genre = "prose"
            return
        elif not entiere and _MARQUE_INCOMPLETE.fullmatch(texte):
            return
        if self._points_vus and self._ligne[0].isspace():
            self._genre = "suite"  # en retrait sous un point : il continue
        else:
            self._finir_la_liste()
            self._genre = "prose"

    def _ouvrir_un_point(self) -> None:
        self._points_vus += 1
        if self._points_vus <= POINTS_MAX:
            self._genre = "point"
            return
        if self._points_vus == POINTS_MAX + 1:
            self._points.clear()
            self._annoncer(LISTE)
        self._genre = "muette"

    def _finir_la_liste(self) -> None:
        points, self._points, self._points_vus = self._points, [], 0
        for point in points:
            self._couper(point, entier=True)

    # -- les phrases --------------------------------------------------------------------------------------------------

    def _couper(self, texte: str, *, entier: bool = False) -> str:
        """Rend les phrases sûres de `texte`, et retourne ce qui attend sa suite (rien s'il est `entier`)."""
        texte = texte.lstrip()
        limite = len(texte) if entier else _debut_en_cours(texte)
        sur = _sans_adresses(texte[:limite])
        texte, limite = sur + texte[limite:], len(sur)
        while coupe := _coupe(texte[:limite], self._premiere):
            fin, compte = coupe
            self._phrase(texte[:fin], compte)
            suite = texte[fin:].lstrip()
            texte, limite = suite, limite - (len(texte) - len(suite))
        if not entier:
            return texte
        self._phrase(texte, True)
        return ""

    def _phrase(self, texte: str, compte: bool) -> None:
        """`compte` est faux pour un morceau coupé à une virgule : sa phrase n'est pas finie."""
        dite = _nettoyer(texte)
        if not dite:
            return
        if self._comptees >= self._max:
            self.reste = True
            return
        self._pretes.append(dite)
        self._comptees += compte
        self._premiere = False

    def _annoncer(self, annonce: str) -> None:
        """Une fois par réponse, sans compter parmi les phrases."""
        if self._comptees >= self._max:
            self.reste = True
        elif annonce not in self._annonces:
            self._annonces.add(annonce)
            self._pretes.append(annonce)


def _coupe(texte: str, premiere: bool) -> tuple[int, bool] | None:
    """Où finit la prochaine phrase, et si elle compte ; None tant qu'il faut attendre."""
    fin = next((signe.end() for signe in _FIN.finditer(texte) if _finit_la_phrase(texte, signe)), None)
    if premiere and (virgule := _VIRGULE.search(texte, VIRGULE_APRES)):
        if virgule.end() <= LONGUEUR_MAX and (fin is None or virgule.end() < fin):
            return virgule.end(), False
    if fin is not None and fin <= LONGUEUR_MAX:
        return fin, True
    if len(texte.rstrip()) <= LONGUEUR_MAX:
        return None
    espace = texte.rfind(" ", 0, LONGUEUR_MAX)
    return (espace if espace > 0 else LONGUEUR_MAX), True


def _finit_la_phrase(texte: str, signe: re.Match[str]) -> bool:
    """Un point suivi d'une minuscule, ou après une abréviation ou une initiale, ne finit rien."""
    if signe[0][0] not in ".…":
        return True
    if signe[1].islower():
        return False
    if signe[0] != ".":
        return True
    mot = re.search(r"\w*$", texte[: signe.start()])[0]
    return not (mot in _ABREVIATIONS or (len(mot) == 1 and mot.isupper()))


def _debut_en_cours(texte: str) -> int:
    """Où commence le lien ou l'adresse encore ouverts à la fin du texte ; sa longueur s'il n'y en a pas."""
    ouverts = (motif.search(texte) for motif in (_LIEN_EN_COURS, _ADRESSE_EN_COURS))
    return min((ouvert.start() for ouvert in ouverts if ouvert), default=len(texte))


def _sans_adresses(texte: str) -> str:
    """Un lien devient son texte, une adresse seule est annoncée."""
    texte = _ADRESSE_ENTRE_CHEVRONS.sub(LIEN, _LIEN.sub(r"\1", texte))
    return _ADRESSE.sub(lambda adresse: LIEN + adresse[0][len(adresse[0].rstrip(_APRES_UNE_ADRESSE)) :], texte)


def _nettoyer(texte: str) -> str:
    """La phrase sans son markdown ; rien s'il ne lui reste ni lettre ni chiffre."""
    texte = _EMPHASE.sub("", texte.replace("`", "").replace("~~", ""))
    texte = " ".join(texte.split())
    return texte if re.search(r"\w", texte) else ""
