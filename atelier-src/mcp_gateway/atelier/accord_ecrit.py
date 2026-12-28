"""Une réponse écrite vaut-elle « oui » à un aperçu ?

Une commande engageante attend l'accord de la personne. Jusqu'ici, n'importe
quel message écrit après l'aperçu suffisait : « attends » lançait l'agent. Ici,
seul un « oui » sans réserve compte.

La liste est fermée et porte sur le message entier : un mot inconnu fait
refuser, et la question revient. Se tromper dans ce sens coûte une question de
plus ; dans l'autre, une action que personne n'a voulue. « Ok merci » et
« c'est bon merci » refusent exprès : ils servent aussi à clore ou à décliner.
« C'est lancé » aussi : on l'écrit pour demander si c'est fait.

Aucun modèle n'est appelé, et rien n'est gardé du texte.
"""

from __future__ import annotations

import re
import unicodedata

# Le « oui » vaut pour tous les aperçus qui attendent, quel que soit leur nombre.
TOUS = -1

MOTS_AU_PLUS = 10

# Accents retirés, apostrophes et tirets devenus des espaces. Les plus longues d'abord.
# « merci » n'est admis qu'avec l'une des fortes : avec un simple « ok », il clôt la discussion.
_FORTS = (
    "tu peux y aller", "tu peux lancer", "je veux bien", "tout a fait", "fais le", "fais ca", "allez y", "allons y",
    "on y va", "vas y", "vasy", "bien sur", "absolument", "volontiers", "accepte", "autorise", "confirme", "valide",
    "lancez", "lance", "oui", "ouais", "yes", "go",
)
_SIMPLES = ("je suis d accord", "ca me convient", "ca me va", "ca marche", "c est ok", "d accord", "okay", "ok")
# Ce qui accompagne un « oui » sans rien y changer, et n'en est pas un seul.
_NEUTRES = ("c est parfait", "c est parti", "c est bon", "c est ca", "tout de suite")
_LIANTS = frozenset(
    "ah alors ajoute bien cree deploie envoie il installe j je l la lancer le les maintenant moi parfait plait pour "
    "restaure s stp super svp te tres tu peux voila vous".split()
)
_REMERCIEMENTS = frozenset({"merci", "beaucoup"})
_NOMBRES = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "2": 2, "3": 3, "4": 4, "5": 5}
_GROUPE = re.compile(
    r" (?:pour |a )?(?:(?:(?:tous|toutes) )?(?:les|aux) (deux|trois|quatre|cinq|[2-5])|(?:tous|toutes)(?: les)?|tout) "
)

_PARTICIPE = re.compile(r"\b(?:accept|ajout|autoris|confirm|déploy|install|lanc|restaur|valid)é")
_SIGNES_OUI = "\N{THUMBS UP SIGN}\N{OK HAND SIGN}\N{WHITE HEAVY CHECK MARK}"
_SIGNES_ADMIS = (
    _SIGNES_OUI
    + "\N{SLIGHTLY SMILING FACE}\N{SMILING FACE WITH SMILING EYES}\N{GRINNING FACE}\N{PERSON WITH FOLDED HANDS}"
)
_SIGNE_NON = "\N{THUMBS DOWN SIGN}"
_MOUE = re.compile(r"[:;]-?[(/\\|]")
_POINTS_D_INTERROGATION = "?？؟"

_REFUS_EN_TETE = frozenset("non annule annuler annulez arrete arretez refuse stop stoppe".split())
_REFUS = ("laisse tomber", "surtout pas", "pas la peine", "ne lance pas", "ne fais pas", "je refuse")


def _phrase(texte: str) -> str:
    """Le message en mots simples, séparés et bordés par des espaces."""
    for signe in _SIGNES_OUI:
        texte = texte.replace(signe, " ok ")
    decompose = unicodedata.normalize("NFKD", texte.lower())
    mots = re.findall(r"[^\W_]+", "".join(c for c in decompose if not unicodedata.combining(c)))
    return f" {' '.join(mots)} "


def _retirer(expressions: tuple[str, ...], phrase: str) -> tuple[bool, str]:
    """La phrase sans ces expressions, et si l'une d'elles y était."""
    trouve = False
    for expression in expressions:
        while f" {expression} " in phrase:
            phrase = phrase.replace(f" {expression} ", " ", 1)
            trouve = True
    return trouve, phrase


def _douteux(texte: str) -> bool:
    """Une question, un participe passé, ou un signe qui n'est pas un « oui »."""
    normal = unicodedata.normalize("NFC", texte.lower())
    return (
        any(c in _POINTS_D_INTERROGATION for c in texte)
        or bool(_PARTICIPE.search(normal))
        or bool(_MOUE.search(texte))
        or any(unicodedata.category(c) == "So" and c not in _SIGNES_ADMIS for c in texte)
    )


def accord_clair(texte: str, *, lancement: bool = False) -> int:
    """0 : pas un accord. 1 : un « oui ». 2 à 5 : un « oui » pour ce nombre exact d'aperçus. `TOUS` : pour tous.

    `lancement` : ce qui attend est le lancement d'un agent. « Lance l'agent »
    ne vaut qu'alors ; il n'accorde pas l'ajout d'un connecteur.
    """
    phrase = _phrase(texte)
    if _douteux(texte) or not 1 <= len(phrase.split()) <= MOTS_AU_PLUS:
        return 0
    # Les expressions d'abord : « tout à fait » et « tout de suite » ne parlent pas de tous les aperçus.
    _, phrase = _retirer(_NEUTRES, phrase)
    fort, phrase = _retirer(_FORTS, phrase)
    simple, phrase = _retirer(_SIMPLES, phrase)
    if not (fort or simple):
        return 0
    portee = 1
    groupe = _GROUPE.search(phrase)
    if groupe:
        portee = _NOMBRES[groupe.group(1)] if groupe.group(1) else TOUS
        phrase = f"{phrase[: groupe.start()]} {phrase[groupe.end():]}"
    admis = set(_LIANTS)
    if fort:
        admis |= _REMERCIEMENTS
    if lancement:
        admis |= {"agent", "agents"}
    # Un second groupe laisse un nombre ou « tous » dans le reste : il refuse.
    return portee if all(mot in admis for mot in phrase.split()) else 0


def refus_clair(texte: str) -> bool:
    """La personne dit non : l'aperçu se ferme, un « oui » donné ensuite à autre chose ne le ranime pas."""
    if any(c in _POINTS_D_INTERROGATION for c in texte):
        return False
    phrase = _phrase(texte)
    return _SIGNE_NON in texte or phrase.split(" ")[1] in _REFUS_EN_TETE or any(f" {e} " in phrase for e in _REFUS)
