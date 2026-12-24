# Le panneau suit l'agent en cours

Approuvé par Nicolas le 24/12/2026, en trois PR, dans cet ordre. Chacune sert seule.

1. **L'onglet « En cours »** (cette note, détaillée ci-dessous).
2. **La disposition** : une seule rangée d'en-tête, largeur réglable (souris et clavier) et gardée, pleine largeur ;
   « Demander un changement » sur la page affichée, qui ouvre le message avec la page déjà citée.
3. **Désigner un endroit dans la page affichée** pour demander un changement dessus. À concevoir : cela ajoute un script
   aux pages servies.

## 1. L'onglet « En cours »

**Pourquoi.** L'étape, le plan, les fichiers et les messages en attente sont dispersés dans un fil qui défile. L'onglet
« Agents » ne dit rien de l'agent de la conversation, et n'existe que s'il en mobilise d'autres.

**Ce que voit la personne.** L'onglet « En cours » remplace « Agents » et reste le premier. De haut en bas : l'étape en
cours avec « Arrêter » ; ce qui attend un accord ; le plan ; les fichiers écrits, avec « Montrer » pour une création ; les
messages en attente, avec « Retirer » ; l'équipe, inchangée. Au repos, le bilan du dernier tour.

**Règles.**

- Il n'ouvre jamais le panneau. Le bouton dit « Panneau · en cours » quand l'agent travaille ; le signal d'accord ne
  change pas.
- Une conversation sans aucun tour n'a pas cet onglet : le panneau s'y ouvre sur le catalogue, comme avant.
- Une seule source, celle du fil (`state.messages`, `state.enFile`, `tourDeLaConversation`). Aucune route nouvelle.
- Le plan se lit sous ses deux formes : `TodoWrite`, et `TaskCreate` / `TaskUpdate`. Un plan achevé avant le tour ne se
  montre plus.
- « Fichiers écrits » compte les outils d'écriture aboutis. Ce qu'une commande du terminal écrit n'y est pas.
- Pas de jauge de contexte : la passerelle rend parfois un usage nul.

**Approches.** Un seul onglet pour l'agent et son équipe (retenu : une seule place où regarder) ; un onglet de plus à côté
d'« Agents » (deux endroits où chercher un accord) ; un bandeau au-dessus du composeur (visible panneau replié, mais prend
la place du fil et ne loge ni plan ni fichiers).

**Code.** `ui/lecture-du-tour.js` (lecture, sans DOM), `views/tour.js` (dessin), `views/equipe.js` (reçoit les deux
blocs), `views/panneau.js` (l'onglet, le bouton).
