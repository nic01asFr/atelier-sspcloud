"""Connecter le compte Claude depuis l'interface, sans terminal.

`claude auth login` affiche une adresse d'autorisation puis attend, sur son
entrée, le code que la page d'Anthropic donne après l'accord. On le pilote en
deux temps : `demarrer` lance le CLI (sans navigateur) et rend l'adresse à
ouvrir ; `terminer` lui passe le code collé par la personne.

Ce qui reste en dehors de tout ce qui s'écrit : le code, qui ne vaut qu'une
fois, n'est ni journalisé ni gardé ; les identifiants que le CLI obtient vont
dans son dossier à part (`abonnement.dossier_de_configuration`, 0700), jamais
dans une réponse de l'Atelier. On ne lit du CLI que de quoi dire « connecté ».
Une seule connexion à la fois, qui s'éteint d'elle-même au bout de dix minutes.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field

from mcp_gateway.atelier import abonnement
from mcp_gateway.atelier.config import AtelierSettings

DUREE_MAX_S = 600
ATTENTE_DE_L_ADRESSE_S = 20
ATTENTE_DU_CODE_S = 45
_ADRESSE = re.compile(r"https://(?:claude\.ai|console\.anthropic\.com|platform\.claude\.com)/\S+")
_CODE = re.compile(r"^[A-Za-z0-9_#.~:\-]{8,600}$")
# Ce qui pourrait faire parler le CLI à un autre compte ou à une autre adresse.
_A_RETIRER = (*abonnement.VARIABLES_A_RETIRER, "CLAUDE_CODE_OAUTH_TOKEN", "BROWSER", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")


class ErreurConnexion(Exception):
    """Un message pour la personne : jamais un détail du CLI."""


@dataclass
class _Connexion:
    proc: subprocess.Popen[str]
    debut: float = field(default_factory=time.monotonic)
    sortie: list[str] = field(default_factory=list)


_EN_COURS: _Connexion | None = None
_VERROU = threading.Lock()


def _env(settings: AtelierSettings) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _A_RETIRER}
    dossier = abonnement.dossier_de_configuration(settings)
    dossier.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        dossier.chmod(0o700)
    except OSError:
        pass
    env["CLAUDE_CONFIG_DIR"] = str(dossier)
    env["BROWSER"] = "true"  # pas de navigateur dans le pod : l'adresse se donne à la personne
    return env


def _cli(settings: AtelierSettings) -> str:
    return str(settings.claude_bin) if settings.claude_bin.exists() else "claude"


def etat(settings: AtelierSettings) -> dict[str, object]:
    """`{connecte, compte, connexion_en_cours}`. Ni jeton ni identifiant de session."""
    connecte = False
    compte = ""
    try:
        sortie = subprocess.run(
            [_cli(settings), "auth", "status", "--json"],
            env=_env(settings),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        ).stdout
        lu = json.loads(sortie)
        # Le CLI peut se dire connecté par une autre voie (variable d'environnement, aide de
        # clé) : seul compte ce que `claude login` a laissé dans NOTRE dossier.
        connecte = bool(lu.get("loggedIn")) and lu.get("authMethod") not in (None, "none") and abonnement.est_connecte(settings)
        for cle in ("email", "subscriptionType", "organization"):
            if isinstance(lu.get(cle), str) and lu[cle]:
                compte = f"{compte} · {lu[cle]}" if compte else lu[cle]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {"connecte": connecte, "compte": compte, "connexion_en_cours": _en_cours() is not None}


def _en_cours() -> _Connexion | None:
    global _EN_COURS
    c = _EN_COURS
    if c is None:
        return None
    if c.proc.poll() is not None or time.monotonic() - c.debut > DUREE_MAX_S:
        _arreter()
        return None
    return c


def _arreter() -> None:
    global _EN_COURS
    c, _EN_COURS = _EN_COURS, None
    if c is not None and c.proc.poll() is None:
        c.proc.kill()
        try:
            c.proc.wait(timeout=5)
        except subprocess.SubprocessError:
            pass


def _lire_les_lignes(c: _Connexion) -> None:
    assert c.proc.stdout is not None
    for ligne in c.proc.stdout:
        c.sortie.append(ligne)


def demarrer(settings: AtelierSettings) -> dict[str, str]:
    """Lance la connexion et rend `{url}`, l'adresse que la personne ouvre dans son navigateur."""
    global _EN_COURS
    with _VERROU:
        _arreter()  # une nouvelle demande remplace la précédente
        try:
            proc = subprocess.Popen(
                [_cli(settings), "auth", "login", "--claudeai"],
                env=_env(settings),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
        except OSError:
            raise ErreurConnexion("Le CLI Claude n'a pas pu être lancé sur ce pod.") from None
        c = _Connexion(proc)
        threading.Thread(target=_lire_les_lignes, args=(c,), daemon=True).start()
        fin = time.monotonic() + ATTENTE_DE_L_ADRESSE_S
        while time.monotonic() < fin:
            trouve = _ADRESSE.search("".join(c.sortie))
            if trouve:
                _EN_COURS = c
                return {"url": trouve.group(0)}
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        c.proc.kill()
        raise ErreurConnexion("Le CLI n'a pas donné d'adresse de connexion. Réessayez dans un instant.")


def terminer(settings: AtelierSettings, code: str) -> dict[str, object]:
    """Passe le code au CLI et rend l'état. Le code n'est ni gardé ni écrit nulle part."""
    code = (code or "").strip()
    if not _CODE.match(code):
        raise ErreurConnexion("Ce code n'a pas la forme attendue : copiez-le en entier depuis la page d'Anthropic.")
    with _VERROU:
        c = _en_cours()
        if c is None:
            raise ErreurConnexion("Aucune connexion en cours (ou elle a expiré) : recommencez par « Se connecter ».")
        try:
            assert c.proc.stdin is not None
            c.proc.stdin.write(code + "\n")
            c.proc.stdin.flush()
        except (OSError, ValueError):
            _arreter()
            raise ErreurConnexion("La connexion s'est interrompue : recommencez.") from None
        try:
            c.proc.wait(timeout=ATTENTE_DU_CODE_S)
        except subprocess.TimeoutExpired:
            _arreter()
            raise ErreurConnexion("Anthropic n'a pas répondu à temps : recommencez.") from None
        _arreter()
    rendu = etat(settings)
    if not rendu["connecte"]:
        raise ErreurConnexion("Le code a été refusé (ou il a expiré) : recommencez par « Se connecter ».")
    return rendu


def annuler() -> None:
    with _VERROU:
        _arreter()


def deconnecter(settings: AtelierSettings) -> dict[str, object]:
    annuler()
    try:
        subprocess.run([_cli(settings), "auth", "logout"], env=_env(settings), capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        pass
    # Le CLI efface ses identifiants ; on s'assure qu'il n'en reste pas.
    (abonnement.dossier_de_configuration(settings) / ".credentials.json").unlink(missing_ok=True)
    return etat(settings)
