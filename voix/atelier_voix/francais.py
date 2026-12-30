"""Ce que l'oreille demande à un texte transcrit : est-ce du français, la phrase est-elle en suspens ?

Refuser une vraie phrase coûte plus que laisser passer une étrange : dans le doute, un texte est accepté.
"""

from __future__ import annotations

import re
import unicodedata

# Une phrase qui finit par l'un de ces mots attend sa suite. Pas après un trait d'union : « ouvre-le » est complet.
SUSPENS = re.compile(
    r"(?<![\w-])(et|ou|mais|donc|car|de|du|des|le|la|les|un|une|à|au|aux|en|que|qui|parce que|pour|avec|dans|sur|si"
    r"|euh|l|d|qu)$",
    re.IGNORECASE,
)
_PONCTUATION_FINALE = " .?!…,;:'’"
_HESITATION = re.compile(r"e+u+h+|h+e+u+h*|h*m{2,}h*|h+u*m+|m+h+", re.IGNORECASE)

# Des listes courtes : il suffit d'un mot français pour accepter.
_MOTS_FRANCAIS = frozenset(
    """le la les l un une des de du d et ou mais donc car que qu qui quoi dont où est sont suis ai as a avons avez
    ont je j tu il elle on nous vous ils elles me m te t se s ce c cet cette ces ça y ne n pas plus pour par avec sans
    sur sous dans en au aux à son sa ses mon ma mes ton ta tes notre votre leur si oui non très bien alors comme moi
    toi lui là fait faut peux peut""".split()
)
# Anglais, polonais, allemand, espagnol, italien, portugais : sans les mots que le français écrit aussi.
_MOTS_ETRANGERS = frozenset(
    """the and is are you of to it that this what with for not have can be we my your how was
    nie się jest że czy jak tak co na to już tylko bardzo jestem mam
    das ist und ich nicht ein eine für auf wir wie kann auch
    el los por para una está pero como qué yo muy lo del no
    che è sono gli della questo cosa anche perché io so
    não uma você eu isso esse obrigado também muito""".split()
)


# La relecture ne se règle pas sur une langue : dit seul, un mot français lui paraît parfois anglais.
_MOTS_SEULS = {"we": "Oui.", "way": "Oui.", "no": "Non.", "top": "Stop."}
# « What » peut être un « quoi ? » mal lu : un « Oui. » à sa place répondrait à la question de l'agent.
_INCOMPRIS = ["what"]


def mot_seul(texte: str) -> str:
    """Le mot français quand la phrase entière est l'un de ces mots mal lus ; sinon le texte tel quel.

    Se tromper est sans danger pour les accords de l'Atelier, qui se donnent à l'écran, mais pas pour une question
    posée par l'agent : la consigne orale lui demande de faire confirmer avant une action qui ne se défait pas.
    """
    mots = re.findall(r"\w+", texte)
    return _MOTS_SEULS.get(mots[0].lower(), texte) if len(mots) == 1 else texte


def est_plausible(texte: str) -> bool:
    """Faux seulement sans doute : une écriture non latine, une phrase toute en mots d'une autre langue, ou « what »."""
    normal = unicodedata.normalize("NFKC", texte).lower()
    lettres = [c for c in normal if c.isalpha()]
    etrangeres = sum(not unicodedata.name(c, "").startswith("LATIN") for c in lettres)
    if lettres and 2 * etrangeres >= len(lettres):
        return False
    mots = re.findall(r"[^\W\d_]+", normal)
    if mots == _INCOMPRIS:
        return False
    if len(mots) < 4 or any(mot in _MOTS_FRANCAIS for mot in mots):
        return True
    return sum(mot in _MOTS_ETRANGERS for mot in mots) < 2


def est_une_hesitation(texte: str) -> bool:
    """Rien que des « euh » et des « hum » : la personne n'a encore rien dit."""
    mots = re.findall(r"\w+", texte)
    return bool(mots) and all(_HESITATION.fullmatch(mot) for mot in mots)


def est_un_allo(texte: str) -> bool:
    """« Allô », répété ou avec un « oui », et rien d'autre."""
    sans_accent = "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if not unicodedata.combining(c))
    mots = set(re.findall(r"\w+", sans_accent))
    return "allo" in mots and mots <= {"allo", "oui"}


def reste_en_suspens(texte: str) -> bool:
    """La phrase s'arrête sur un mot qui en appelle un autre (« et », « de », « parce que »...)."""
    return SUSPENS.search(texte.rstrip(_PONCTUATION_FINALE)) is not None
