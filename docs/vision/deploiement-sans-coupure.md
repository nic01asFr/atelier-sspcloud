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
4. **[écrit, à relire : zone protégée] Le lancement du pod.** Dans l'image, l'Atelier était le processus principal
   (`exec`) : s'il s'arrêtait, le pod redémarrait. Sur la branche, à la demande de la personne :
   - `install/atelier-init.sh` lance l'Atelier avec `--releve`, le garde en arrière-plan, reste vivant tant qu'**un** Atelier
     tourne (relève comprise), relaie `SIGTERM`, et sort en erreur si plus aucun ne tourne sans qu'on l'ait demandé
     (le pod redémarre, comme avant) ;
   - le chart pose `terminationGracePeriodSeconds: 330` (au moins `ATELIER_ARRET_ATTENTE_S` + marge).
   Éprouvé : le bloc du script, extrait tel quel, dans `tests/test_releve.py` (relève, conteneur qui tient, arrêt relayé).
   Le geste lui-même : [`docs/exploitation/relever-atelier.py`](../exploitation/relever-atelier.py), mode d'emploi dans [`relever.md`](../exploitation/relever.md).
   Premier passage : un dernier redémarrage ordinaire du pod pour entrer dans ce mode.

## Ce qui n'est pas réglé

- Un redémarrage du pod coupe encore ce qui dépasse le délai d'arrêt (Kubernetes arrête le pod
  après son délai de grâce, 30 s par défaut).
- `uvicorn` attend la fin des connexions ouvertes avant d'arrêter ; une connexion de flux inactive peut retarder
  l'arrêt : le délai de grâce du pod reste le plafond.
- Rien n'a été éprouvé sur le pod.
- Pendant la relève, deux Ateliers partagent les fichiers d'état et l'état des applications ; on n'a pas
  éprouvé les écritures concurrentes (fiches de conversations, journal). Elle est courte, mais ce n'est pas démontré.
