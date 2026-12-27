"""Une réponse écrite vaut-elle « oui » à un aperçu ?

Une commande engageante attend l'accord de la personne. Jusqu'ici, n'importe
quel message écrit après l'aperçu suffisait : « attends » lançait l'agent. Ici,
seul un « oui » sans réserve compte.

La liste est fermée et porte sur le message entier : un mot inconnu fait
refuser, et la question revient. Se tromper dans ce sens coûte une question de
plus ; dans l'autre, une action que personne n'a voulue. « Ok merci » et
« c'est bon merci » refusent exprès : ils servent aussi à clore ou à décliner.

Aucun modèle n'est appelé, et rien n'est gardé du texte.
"""

from __future__ import annotations

import re
import unicodedata

# Le « oui » vaut pour tous les aperçus qui attendent, quel que soit leur nombre.
TOUS = -1

MOTS_AU_PLUS = 8

# « merci » n'est admis qu'avec l'un de ceux-là : avec un simple « ok », il clôt la discussion.
_FORTS = (
    "fais le", "allez y", "allons y", "vas y", "vasy", "bien sur", "oui", "ouais", "yes", "go", "lancez", "lance",
    "valide", "confirme",
)
_SIMPLES = ("d accord", "ca me convient", "ca me va", "ca marche", "okay", "ok")
_LIANTS = frozenset(
    "je tu peux lancer c est bon bien tres parfait super pour moi stp svp s il te vous plait l le la les agent alors voila".split()
)
_NOMBRES = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "2": 2, "3": 3, "4": 4, "5": 5}
_GROUPE = re.compile(r" (?:(?:pour les|les|aux) (deux|trois|quatre|cinq|[2-5])|(?:a |pour )?(?:tout|tous|toutes)) ")


def _mots(texte: str) -> list[str]:
    decompose = unicodedata.normalize("NFKD", texte.lower())
    return re.findall(r"[^\W_]+", "".join(c for c in decompose if not unicodedata.combining(c)))


def _retirer(expressions: tuple[str, ...], phrase: str) -> tuple[bool, str]:
    """La phrase sans ces expressions, et si l'une d'elles y était."""
    trouve = False
    for expression in expressions:
        while f" {expression} " in phrase:
            phrase = phrase.replace(f" {expression} ", " ", 1)
            trouve = True
    return trouve, phrase


def accord_clair(texte: str) -> int:
    """0 : pas un accord. 1 : un « oui ». 2 à 5 : un « oui » pour ce nombre exact d'aperçus. `TOUS` : pour tous."""
    mots = _mots(texte)
    if "?" in texte or not 1 <= len(mots) <= MOTS_AU_PLUS:
        return 0
    phrase = f" {' '.join(mots)} "
    portee = 1
    groupe = _GROUPE.search(phrase)
    if groupe:
        portee = _NOMBRES[groupe.group(1)] if groupe.group(1) else TOUS
        phrase = f"{phrase[: groupe.start()]} {phrase[groupe.end():]}"
    fort, phrase = _retirer(_FORTS, phrase)
    simple, phrase = _retirer(_SIMPLES, phrase)
    admis = _LIANTS | {"merci"} if fort else _LIANTS
    # Un second groupe laisse un nombre ou « tous » dans le reste : il refuse.
    return portee if (fort or simple) and all(mot in admis for mot in phrase.split()) else 0
