# Déployer sans couper : ce qui est fait, ce qui reste

> Question du 04/12 : l'agent peut-il changer l'Atelier sans coupure ? Réponse : oui, par étapes, et la
> promotion reste le geste de la personne (`CLAUDE.md`). `[fait]` = dans le code ; `[à proposer]` = zone protégée.

## Le constat

- L'**interface** (`web/`) se sert fichier par fichier, sans cache : elle peut changer à chaud.
- Le **service** ne recharge pas son code. Un redémarrage coupe les tours en cours, parce que chaque `claude`
  parle au service par des tubes : si le service meurt, les tubes se rompent.
- Faire survivre un tour à un redémarrage exigerait de remplacer ces tubes par des fichiers ou une prise
  locale, dans `harness.py` (zone protégée) : un gros chantier, pour peu de gain. On préfère **laisser
  l'ancien service finir ses tours** pendant que le nouveau sert.

## Les étapes

1. **[fait] Prévenir l'interface** : `/v1/ui/version` rend l'empreinte de `web/` ; une bannière « Recharger »
   s'affiche une fois, la page ne se recharge jamais seule.
2. **[fait] Finir les tours avant d'éteindre** : `drain.py`. À l'arrêt, le service attend (au plus
   `ATELIER_ARRET_ATTENTE_S`, 300 s par défaut, 0 pour couper tout de suite) que les tours en cours finissent, puis
   s'éteint. Ce qui est coupé passé le délai est journalisé (identifiants seulement).
3. **[fait pour la moitié cadrée] La relève** : `python3 -m mcp_gateway.atelier.app --releve` écoute sur des prises
   partagées (`SO_REUSEPORT`). Une version plus récente démarre avec `--releve --sonde-port P` : elle sert d'abord à
   l'écart sur `P`, où l'on vérifie `/health`, ne nettoie pas les applications de l'ancienne
   (`ATELIER_RELEVE_EN_COURS`), et n'écoute sur les vrais ports qu'à `SIGUSR1`. L'ancienne reçoit alors `SIGTERM` :
   elle cesse d'accepter, finit ses connexions ouvertes (un tour en cours) puis attend ses tours (étape 2).
   Éprouvé : deux Ateliers factices sur le même port, la relève, le port public toujours servi (`tests/test_releve.py`).
   Non éprouvé : un tour réel en vol pendant la relève, et tout sur le pod.
4. **[à proposer, zone protégée] Le lancement du pod.** Dans l'image, l'Atelier est le processus principal
   (`exec` à la fin de `install/atelier-init.sh`) : s'il s'arrête, le pod redémarre. Une relève dans le pod demande donc :
   - lancer l'Atelier avec `--releve` (premier démarrage) ;
   - remplacer le `exec` par une boucle qui garde le conteneur vivant tant qu'**un** Atelier tourne ;
   - un geste de la personne qui lance la nouvelle version avec `--sonde-port`, vérifie `/health` sur la sonde,
     envoie `SIGUSR1` à la nouvelle puis `SIGTERM` à l'ancienne, et la retire si la sonde ne répond pas
     (retour arrière : l'ancienne n'a rien perdu) ;
   - un délai de grâce du pod (chart) au moins égal à `ATELIER_ARRET_ATTENTE_S`.
   Le geste lui-même est écrit : [`docs/exploitation/relever-atelier.py`](../exploitation/relever-atelier.py), mode d'emploi dans [`relever.md`](../exploitation/relever.md).
   Je n'ai pas touché au lancement : `install/atelier-init.sh` et `charts/**` sont protégés.

## Ce qui n'est pas réglé

- Sans l'étape 4, un redémarrage du pod coupe encore ce qui dépasse le délai d'arrêt (Kubernetes arrête le pod
  après son délai de grâce, 30 s par défaut).
- `uvicorn` attend la fin des connexions ouvertes avant d'arrêter ; une connexion de flux inactive peut retarder
  l'arrêt : le délai de grâce du pod reste le plafond.
- Rien n'a été éprouvé sur le pod.
- Pendant la relève, deux Ateliers partagent les fichiers d'état et l'état des applications ; on n'a pas
  éprouvé les écritures concurrentes (fiches de conversations, journal). Elle est courte, mais ce n'est pas démontré.
