"""La note que l'agent reçoit avec chaque phrase dite, et que le fil ne montre pas."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

_PARIS = ZoneInfo("Europe/Paris")
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip

_A_LA_VOIX = "Reçu à la voix : réponds en une à trois phrases, sans liste ni code, en vouvoyant. "
_AU_TELEPHONE = (
    "Reçu au téléphone : la personne t'entend et n'a pas l'écran sous les yeux. "
    "Réponds en une à trois phrases, sans liste ni code, en vouvoyant. "
)
_ORAL = (
    "Si on te demande une liste, dis combien il y en a, cites-en trois et propose la suite : c'est la réponse "
    "attendue, même si on demande tout. "
    "Tes outils habituels restent là : lire et chercher dans les fichiers (Read, Grep, Glob), lire une page web "
    "(WebFetch), et ceux de tes connecteurs. Regarde-les avant de dire que tu ne peux pas. "
    "Ce qui a été fait avant cette conversation se retrouve avec atelier_conversations et atelier_rappel, et à la ligne "
    "« Derniers travaux » si tu as la carte de l'Atelier : ne dis jamais que tu n'en as pas trace sans avoir regardé. "
    "Une phrase qui n'a pas de sens et aucun rapport avec votre échange est un bruit ou une autre voix : dis seulement que "
    "tu n'as pas compris, sans rien répéter. "
    "Un mot seul peut avoir été mal entendu : avant une action qui ne se défait pas, fais-le confirmer."
)


def note(
    maintenant: datetime,
    entendu: str | None,
    *,
    en_cours: bool = False,
    debut: str | None = None,
    non_dite: str | None = None,
    au_telephone: bool = False,
) -> str:
    """`maintenant` porte son fuseau.

    `entendu` : si l'on a coupé la parole à l'agent, la dernière phrase que la personne a sûrement entendue, vide si
    aucune ne l'est ; None si on ne l'a pas coupé. Dire que « la suite n'a pas été entendue » faisait croire à
    l'agent que son travail avait échoué : la note dit d'abord qu'il est fait.

    `en_cours` : l'agent travaille encore et lira la note au milieu de ce travail. Le dire fait le lui ferait
    abandonner.

    `debut` : la voix a annoncé la suite sans la dire ; la dernière phrase dite avant cette annonce. La personne
    répond à l'annonce, et peut-être pas à ce que l'agent demandait ensuite.

    `non_dite` : la dernière phrase de l'agent retenue pendant que la personne parlait. Sans cela, un « oui » dit au
    même moment passerait pour la réponse à sa question.
    """
    ici = maintenant.astimezone(_PARIS)
    jour = f"{_JOURS[ici.weekday()]} {ici.day}{'er' if ici.day == 1 else ''} {_MOIS[ici.month - 1]} {ici.year}"
    oral = (_AU_TELEPHONE if au_telephone else _A_LA_VOIX) + _ORAL
    lignes = [f"Nous sommes le {jour}, il est {ici.hour} h {ici.minute:02} à Paris.", oral]
    travail = "Ton travail n'a pas été arrêté" if en_cours else "Ton travail est fait"
    if debut:
        lignes.append(
            f"La personne n'a entendu que le début, jusqu'à : « {debut} ». La voix lui a demandé si elle veut la suite : "
            "un oui répond à cela, pas à une question qu'elle n'a pas entendue."
        )
    elif entendu:
        lignes.append(f"{travail} ; la personne a entendu jusqu'à : « {entendu} »")
    elif entendu is not None:
        lignes.append(f"{travail} ; la personne n'a peut-être pas entendu ta réponse.")
    if non_dite:
        lignes.append(
            f"Elle parlait déjà quand tu as écrit « {non_dite} » : elle ne l'a pas entendu, et son message n'y répond pas."
        )
    return "\n".join(lignes)
