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
3. **[à proposer] La bascule bleu/vert, au lancement du pod** : le nouveau service démarre à côté de l'ancien,
   on vérifie qu'il répond (`/health`), il prend les nouvelles connexions, l'ancien reçoit le signal d'arrêt et
   finit ses tours (étape 2). Retour arrière : relancer l'ancien tant qu'il tourne. Cela touche
   `install/atelier-init.sh` et le chart (délai de grâce du pod à régler au moins au niveau de
   `ATELIER_ARRET_ATTENTE_S`) : zone protégée, geste de la personne.

## Ce qui n'est pas réglé

- Sans l'étape 3, un redémarrage du pod coupe encore ce qui dépasse le délai d'arrêt (Kubernetes arrête le pod
  après son délai de grâce, 30 s par défaut).
- `uvicorn` attend la fin des connexions ouvertes avant d'arrêter ; une connexion de flux inactive peut retarder
  l'arrêt : le délai de grâce du pod reste le plafond.
- Rien n'a été éprouvé sur le pod.
