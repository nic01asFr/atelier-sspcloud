"""La réponse de l'agent : des événements du direct aux phrases à dire.

Seul ce qui s'écrit sous nos yeux se dit : ni le raisonnement, ni le bloc entier, ni le résultat, qui redisent le
même texte. Le bloc entier ne sert qu'après une coupure du flux, pour les fragments qu'elle a fait perdre.

Un outil sépare deux réponses : ce que l'agent dit avant n'entame pas les trois phrases de ce qu'il dira après.
"""

from __future__ import annotations

from .agent import Evenement
from .phrases import Phrases


class Reponse:
    """`lire` chaque événement, dans l'ordre. `ecrit` : l'agent a écrit depuis son dernier outil."""

    def __init__(self) -> None:
        self.ecrit = False
        self.depassee = False  # l'agent est interrompu : tout ce qui arrive avant le prochain message est ancien
        # Le reste de cette réponse ne se dit pas. Vrai au départ : le flux peut s'ouvrir au milieu d'une phrase.
        self._muette = True
        self._phrases: Phrases | None = None
        self._bloc = ""  # les fragments reçus du bloc de texte en cours
        self._trou = False  # le flux a été coupé pendant ce tour

    def lire(self, ev: Evenement) -> list[str]:
        """Les phrases que cet événement permet de dire."""
        match ev.kind:
            case "texte" if ev.raw_type == "content_block_delta":
                self._bloc += ev.text
                return self._ecrire(ev.text)
            case "texte" if ev.raw_type == "assistant":
                recu, self._bloc = self._bloc, ""
                manque = ev.text[len(recu) :] if self._trou and ev.text.startswith(recu) else ""
                dites = self._ecrire(manque) if manque else []
                # La fin du bloc finit sa phrase : sans cela, elle attendrait tout l'outil qui suit.
                return dites + (self._phrases.ajouter("\n") if self._phrases else [])
            case "outil_debut" if ev.tool_id and not self.depassee:
                return self._clore()
            case "fin" | "erreur":
                self._trou = False
                if ev.kind == "erreur" or ev.cause == "interrompu":
                    self._phrases = None
                return self._clore()
            case "systeme":
                return self._lire_un_signe(ev.cause)
        return []

    def taire(self) -> None:
        """Le reste de ce qu'il écrit ne se dira pas ; ce qui suivra un outil, si."""
        self._phrases = None
        self._muette = self._muette or self.ecrit

    def abandonner(self) -> None:
        """L'agent est interrompu : plus rien ne se dit avant le prochain message."""
        self._phrases = None
        self.ecrit = False
        self.depassee = True

    def reprendre(self) -> None:
        """Il ne s'est pas arrêté : ce qu'il écrit reste tu, mais ce qu'il fait compte de nouveau."""
        self.ecrit = self._muette = True
        self.depassee = False

    def _lire_un_signe(self, cause: str) -> list[str]:
        if cause in ("message_parti", "message_suivant"):
            dites = self._clore()  # « message_suivant » tient lieu de fin à la réponse qui précède
            self.depassee = False
            self._bloc = ""
            return dites
        if cause == "reprise":
            self._trou = True
        elif cause == "relire":  # ce qui manque ne reviendra pas : le fil est à l'écran
            self._phrases = None
            self._bloc = ""
            self.ecrit = self.depassee = False
            self._muette = True
        return []

    def _ecrire(self, texte: str) -> list[str]:
        if self.depassee:
            return []
        self.ecrit = True
        if self._muette:
            return []
        if self._phrases is None:
            self._phrases = Phrases()
        return self._phrases.ajouter(texte)

    def _clore(self) -> list[str]:
        """Finit cette réponse ; la suivante repart de rien."""
        phrases, self._phrases = self._phrases, None
        self.ecrit = self._muette = False
        return phrases.finir() if phrases else []
