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
    she he they there here in at but by so don isn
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
# « Stop. » est parfois lu « T. » : réécouté d'abord, puis tenu pour un « stop ».
_STOP_RATE = "t"
# Ce qu'un bruit a collé à une phrase sans point, relevé à la voix. Rien d'autre : « Joue la chanson Let It Be ».
_BRUITS_COLLES = frozenset({"so she"})
_BRUIT_MAX = 2  # en mots, après un point : au-delà, la personne a pu citer de l'anglais
_CONTRACTION = re.compile(r"(?<=\w)['’](?:s|t|re|ve|ll|m|d)\b")  # « there's », « don't »
_MOT = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")


def mot_seul(texte: str) -> str:
    """Le mot français quand la phrase entière est l'un de ces mots mal lus ; sinon le texte tel quel.

    Se tromper est sans danger pour les accords de l'Atelier, qui se donnent à l'écran, mais pas pour une question
    posée par l'agent : la consigne orale lui demande de faire confirmer avant une action qui ne se défait pas.
    """
    mots = re.findall(r"\w+", texte)
    if len(mots) != 1:
        return texte
    return "Stop." if mots[0].lower() == _STOP_RATE else _MOTS_SEULS.get(mots[0].lower(), texte)


def est_plausible(texte: str) -> bool:
    """Faux seulement sans doute : une écriture non latine, une phrase en mots d'une autre langue, « what », « T ».

    Un bruit se lit souvent « So. » ou « There's » : il est refusé quand tous ses mots sont d'une autre langue. Un mot
    court refusé à tort n'est pas perdu : l'oreille le relit, puis se rabat sur ce qu'elle entendait au fil de la parole.
    """
    normal = unicodedata.normalize("NFKC", texte).lower()
    lettres = [c for c in normal if c.isalpha()]
    etrangeres = sum(not unicodedata.name(c, "").startswith("LATIN") for c in lettres)
    if lettres and 2 * etrangeres >= len(lettres):
        return False
    mots = re.findall(r"[^\W\d_]+", normal)
    if mots in (_INCOMPRIS, [_STOP_RATE]):
        return False
    if mots and all(mot in _MOTS_SEULS for mot in mots):  # « No, no. » est un « non, non »
        return True
    if mots and _tout_etranger(normal):
        return False
    if len(mots) < 4 or any(mot in _MOTS_FRANCAIS for mot in mots):
        return True
    return sum(mot in _MOTS_ETRANGERS for mot in mots) < 2


def _tout_etranger(texte: str) -> bool:
    return all(mot in _MOTS_ETRANGERS for mot in re.findall(r"\w+", _CONTRACTION.sub("", texte.lower())))


def sans_bruit_final(texte: str) -> str:
    """La phrase sans le bout d'anglais qu'un bruit lui a collé : « On fait le point ? There's ».

    Ce qui peut venir de la personne reste : un « No » (un « non » mal lu), un titre, une phrase à traduire.
    """
    debut, mots = None, 0
    for rang, mot in enumerate(reversed(list(_MOT.finditer(texte))), start=1):
        if not _tout_etranger(mot[0]) or mot[0].lower() in _MOTS_SEULS:
            break
        if mot[0][0].isupper() and not mot[0].isupper():  # « IT » est un sigle
            debut, mots = mot.start(), rang
    if debut is None:
        return texte
    phrase, bout = texte[:debut].rstrip(), " ".join(re.findall(r"\w+", texte[debut:].lower()))
    if phrase.endswith((".", "?", "!", "…")):
        return phrase if mots <= _BRUIT_MAX else texte
    return phrase if phrase and bout in _BRUITS_COLLES else texte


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
