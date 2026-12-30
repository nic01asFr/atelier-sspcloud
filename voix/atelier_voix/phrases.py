"""La réponse de l'agent, coupée à mesure qu'elle s'écrit en phrases qu'on peut dire.

Ce qui ne se lit pas (code, tableau, liste de plus de trois points) est annoncé une fois ; le reste perd son
markdown, ses adresses, ses balises et ses emojis, et garde les mots de l'agent. Au-delà de `max_dites` phrases, plus rien n'est dit :
la suite est annoncée dès qu'on est sûr qu'il y en a une.

Une ligne est l'unité de base : son début dit ce qu'elle est, sa fin finit toujours la phrase. Dans une ligne,
une phrase n'est rendue que lorsque la suite montre qu'elle est finie.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection

SUITE = "La suite est à l'écran. Je continue ?"
CODE = "Le code est à l'écran."
TABLEAU = "Le tableau est à l'écran."
LISTE = "La liste est à l'écran."
# Ses blancs sont insécables : la coupe à `LONGUEUR_MAX` ne la partage pas. `_nettoyer` les rend ordinaires.
LIEN = "le\u00a0lien\u00a0à\u00a0l'écran"

VIRGULE_APRES = 60  # la première phrase se coupe aussi à une virgule, au-delà de ce nombre de caractères
LONGUEUR_MAX = 200  # sans aucun signe avant, on coupe à l'espace qui précède
POINTS_MAX = 3  # une liste plus longue est annoncée

# Les marques d'un début de ligne, derrière lesquelles peuvent se cacher du code ou un tableau.
_MARQUES = {
    "citation": re.compile(r">(?:\s+|(?=[>`~|]))"),
    "point": re.compile(r"(?:[-*+]|\d{1,3}[.)])\s+"),
    "titre": re.compile(r"#{1,6}\s+"),
}
_BARRIERE = re.compile(r"(`{3,}|~{3,})")
# Ce qui peut encore devenir une marque ou ouvrir du code.
_MARQUE_INCOMPLETE = re.compile(r"`{1,2}|~{1,2}|#{1,6}|>+|[-*+_]+|\d{1,3}[.)]?")

# Une ponctuation suivie d'un blanc puis d'autre chose : sans ce « autre chose », on ne sait pas encore.
_FIN = re.compile(r"""[.!?…]+[*_~`"'”)\]]*(?:\s?»)?(?=\s+([^\s»]))""")
_NUMERO = re.compile(r"[*_]*\d+(?:\.\d+)*")  # celui d'un titre, seul devant son point
_VIRGULE = re.compile(r",(?=\s)")
# Un point qui les suit ne finit pas la phrase.
_ABREVIATIONS = frozenset("M MM Mme Mlle Dr Pr St Ste p pp n cf av bd env art fig ex tél".split())

_LIEN = re.compile(r"!?\[([^\[\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)")
# Ses parenthèses et ses crochets vont par paires : un crochet seul collé après elle n'en fait pas partie.
_DANS_UNE_ADRESSE = r"(?:[^\s<>()\[]|\([^\s<>()]*\)|\[[^\s<>()\[\]]*\])"
_ADRESSE_ENTRE_CHEVRONS = re.compile(rf"<(?:https?://|www\.){_DANS_UNE_ADRESSE}*>")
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
# Les balises de HTML seulement : « <nom> » est un mot à remplacer. Derrière une apostrophe inverse, on parle d'elle.
_BALISE = re.compile(
    r"(?<!`)</?(?:a|abbr|b|blockquote|br|center|code|dd|del|details|div|dl|dt|em|figcaption|figure|font|h[1-6]|hr|i|img"
    r"|ins|kbd|li|mark|ol|p|picture|pre|s|small|source|span|strong|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul)"
    r"(?=[\s/>])[^<>]*>|<!--.*?-->",
    re.IGNORECASE,
)
_BLANC_DE_TROP = re.compile(r"\s+(?=[.,](?:\s|$))")  # laissé par ce qu'on a ôté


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
        self._genre: str | None = None  # « prose », « point », « suite » ou « muette » ; None : pas encore reconnu
        self._cloture = ""  # la marque qui ouvrit le bloc de code en cours
        self._marques: set[str] = set()  # celles qui la précédaient, qu'on attend aussi devant la fermeture
        self._avale = False  # ce bloc a un contenu
        self._points: list[str] = []  # retenus tant que la liste peut encore dépasser `POINTS_MAX`
        self._points_vus = 0
        self._en_direct = False  # le dernier point, trop long pour être retenu, se dit comme de la prose

    def ajouter(self, fragment: str) -> list[str]:
        """Les phrases que ce fragment achève. Il peut couper n'importe où."""
        premier, *suivants = fragment.split("\n")
        self._continuer(premier)
        for morceau in suivants:
            self._finir_la_ligne()
            self._continuer(morceau)
        return self._rendre()

    def finir(self) -> list[str]:
        """Les dernières phrases, et l'annonce de la suite si le non-dit n'apparaît qu'ici."""
        self._finir_la_ligne()
        self._finir_la_liste()
        if self._cloture and self._avale:  # un bloc jamais fermé : la suite de la réponse a pu y rester
            self._non_dit()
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
        if self._genre in ("point", "suite"):
            self._suivre_le_point()
        if self._genre == "prose":
            self._ligne = self._couper(self._ligne)

    def _finir_la_ligne(self) -> None:
        if self._cloture:
            _, texte = _depouiller(self._ligne, self._marques)
            marque = texte.rstrip()
            # Le même caractère, au moins aussi long, et rien d'autre que des blancs ensuite.
            if len(marque) >= len(self._cloture) and not marque.strip(self._cloture[0]):
                self._cloture = ""
            elif self._ligne.strip():
                self._avale = True
        else:
            if self._genre is None:
                self._reconnaitre(entiere=True)
            if self._genre in ("point", "suite"):
                self._suivre_le_point()
            if self._genre == "prose":
                self._couper(self._ligne, entier=True)
            elif self._genre == "point":
                self._points.append(self._ligne)
            elif self._genre == "suite" and self._points:
                self._points[-1] += " " + self._ligne.strip()
        self._ligne = ""
        self._genre = None

    def _reconnaitre(self, *, entiere: bool) -> None:
        """Fixe le genre de la ligne, et ôte ses marques, dès que son début suffit à le dire."""
        marques, texte = _depouiller(self._ligne)
        if not entiere and (not texte or _MARQUE_INCOMPLETE.fullmatch(texte)):
            return
        if not texte and not marques:
            return  # ligne blanche
        if barriere := _BARRIERE.match(texte):
            marque = barriere[1]
            # Une apostrophe inverse plus loin sur la ligne : c'est du code en ligne, pas un bloc.
            if not (marque[0] == "`" and "`" in texte[len(marque) :]):
                if entiere:
                    self._finir_la_liste()
                    self._annoncer(CODE)
                    self._cloture, self._marques, self._avale = marque, marques, False
                    self._genre = "muette"
                return
        elif texte.startswith("|"):
            self._finir_la_liste()
            self._annoncer(TABLEAU)
            self._genre = "muette"
            return
        if "point" in marques:
            self._ouvrir_un_point()
            self._ligne = texte
        elif marques:  # un titre ou une citation
            self._finir_la_liste()
            self._ligne = texte
            self._genre = "prose"
        elif self._points_vus and self._ligne[0].isspace():
            self._genre = "prose" if self._en_direct else "suite"  # en retrait sous un point : il continue
        else:
            self._finir_la_liste()
            self._genre = "prose"

    def _ouvrir_un_point(self) -> None:
        self._points_vus += 1
        self._en_direct = False
        if self._points_vus <= POINTS_MAX:
            self._genre = "point"
            return
        if self._points_vus == POINTS_MAX + 1:
            self._points.clear()
            self._annoncer(LISTE)
        self._genre = "muette"

    def _suivre_le_point(self) -> None:
        """Un point qui dépasse `LONGUEUR_MAX` n'attend pas sa fin : il se dit comme de la prose."""
        texte = self._ligne
        if self._comptees >= self._max and re.search(r"\w", texte):
            self._non_dit()
        if self._genre == "suite":
            if not self._points:
                return  # la liste est annoncée
            texte = f"{self._points[-1]} {texte.lstrip()}"
        if len(texte.strip()) <= LONGUEUR_MAX:
            return
        if self._genre == "suite":
            self._points.pop()
        self._dire_les_points()  # ceux d'avant d'abord
        self._ligne, self._genre, self._en_direct = texte, "prose", True

    def _dire_les_points(self) -> None:
        points, self._points = self._points, []
        for point in points:
            self._couper(point, entier=True)

    def _finir_la_liste(self) -> None:
        self._dire_les_points()
        self._points_vus, self._en_direct = 0, False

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
            # Un mot de plus que ce qui se dit suffit : la suite s'annonce sans attendre la fin de sa phrase.
            if self._comptees >= self._max and re.search(r"[^\W_]", texte[:limite]):
                self._non_dit()
            return texte
        self._phrase(texte, True)
        return ""

    def _phrase(self, texte: str, compte: bool) -> None:
        """`compte` est faux pour un morceau coupé à une virgule : sa phrase n'est pas finie."""
        dite = _nettoyer(texte)
        if not dite:
            return
        if self._comptees >= self._max:
            self._non_dit()
            return
        self._pretes.append(dite)
        self._comptees += compte
        self._premiere = False

    def _annoncer(self, annonce: str) -> None:
        """Une fois par réponse, sans compter parmi les phrases."""
        if self._comptees >= self._max:
            self._non_dit()
        elif annonce not in self._annonces:
            self._annonces.add(annonce)
            self._pretes.append(annonce)

    def _non_dit(self) -> None:
        """Quelque chose ne sera pas dit : on l'annonce, une fois."""
        if not self.reste:
            self.reste = True
            self._pretes.append(SUITE)


def _depouiller(ligne: str, admises: Collection[str] = _MARQUES) -> tuple[set[str], str]:
    """Ôte les marques du début d'une ligne : des citations, et un point de liste ou un titre.

    Rend leurs noms et le reste. Après un titre ou un point, « 1. » est du texte.
    """
    trouvees: set[str] = set()
    texte = ligne.lstrip()
    while True:
        for nom in admises:
            if (nom == "point" and trouvees & {"point", "titre"}) or (nom == "titre" and "titre" in trouvees):
                continue
            if marque := _MARQUES[nom].match(texte):
                trouvees.add(nom)
                texte = texte[marque.end() :]
                break
        else:
            return trouvees, texte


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
    """Un point suivi d'une minuscule, ou après une abréviation, une initiale ou un numéro en tête, ne finit rien."""
    if signe[0][0] not in ".…":
        return True
    if _NUMERO.fullmatch(texte, 0, signe.start()):
        return False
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
    """La phrase sans son markdown, ses balises ni ses emojis ; rien s'il ne lui reste ni lettre ni chiffre."""
    propre = "".join(c for c in _BALISE.sub(" ", texte) if not _est_un_symbole(c))
    if propre != texte:
        propre = _BLANC_DE_TROP.sub("", propre)
    propre = _EMPHASE.sub("", propre.replace("`", "").replace("~~", ""))
    propre = " ".join(propre.split())
    return propre if re.search(r"\w", propre) else ""


def _est_un_symbole(c: str) -> bool:
    """Un emoji ou un pictogramme, et ce qui le compose. Les degrés, l'euro et les signes de calcul restent."""
    if c in "°℃℉№":
        return False
    return (
        unicodedata.category(c) == "So"
        or c in "\ufe0e\ufe0f\u200d\u20e3"  # variantes, liant et touche
        or "\U0001f3fb" <= c <= "\U0001f3ff"  # teintes de peau
        or "\U000e0020" <= c <= "\U000e007f"  # drapeaux composés
    )
