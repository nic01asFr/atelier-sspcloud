"""Hook `PostToolUse` : après un outil d'une application de bureau, ce qu'elle a écrit.

Lancé par Claude Code avec l'adresse de l'Atelier en argument. L'Atelier
recopie dans le projet les fichiers que l'application vient d'écrire ; son
texte est ajouté à côté du résultat de l'outil, et l'agent regarde le rendu du
jour, pas celui du tour d'avant.

Bibliothèque standard seulement, et rien n'est importé de l'Atelier : il part
à chaque appel. Il n'envoie ni le code ni le résultat de l'outil. Une panne ne
se voit pas : le hook n'écrit rien et le tour continue.
"""

import json
import os
import sys
import urllib.request

DELAI_S = 12


def main() -> None:
    cle = os.environ.get("ATELIER_MCP_KEY", "")
    entree = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if not cle:
        return
    corps = {
        "outil": str(entree.get("tool_name") or ""),
        "conversation": os.environ.get("ATELIER_SESSION") or str(entree.get("session_id") or ""),
        "dossier": str(entree.get("cwd") or ""),
    }
    requete = urllib.request.Request(
        sys.argv[1].rstrip("/") + "/v1/crochets/apres-outil",
        data=json.dumps(corps).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {cle}"},
    )
    # Pas de mandataire : l'Atelier est sur la boucle locale.
    ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with ouvreur.open(requete, timeout=DELAI_S) as reponse:
        texte = json.loads(reponse.read().decode("utf-8")).get("texte")
    if texte:
        sortie = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": texte}}
        sys.stdout.write(json.dumps(sortie))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 — jamais une gêne pour le tour
        pass
