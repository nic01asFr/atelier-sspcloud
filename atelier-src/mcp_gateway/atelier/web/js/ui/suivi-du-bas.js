/** Suivre le bas d'une zone qui s'allonge, tant que la personne ne l'a pas quitté.
 *
 * L'état vient de ses gestes, pas de la distance au bas relue à chaque rendu : remonter, même de
 * quelques points, arrête le suivi ; revenir au bout (ou `recoller`) le reprend. Tant qu'il est
 * arrêté, rien n'écrit la position.
 *
 * @param {HTMLElement} el la zone qui défile
 * @param {{ marge?: number }} [options] à cette distance du bas, on y est
 */
export function creerSuiveur(el, { marge = 24 } = {}) {
  let suit = true;
  let dernier = el.scrollTop;
  const abonnes = [];

  const noter = (valeur) => {
    if (valeur === suit) return;
    suit = valeur;
    for (const f of abonnes) f(suit);
  };

  const allerAuBas = () => {
    el.scrollTop = el.scrollHeight;
    dernier = el.scrollTop;
  };

  el.addEventListener("scroll", () => {
    const position = el.scrollTop;
    const reste = el.scrollHeight - position - el.clientHeight;
    if (position < dernier - 1 && reste > 1) noter(false);
    else if (reste <= marge) noter(true);
    dernier = position;
  });
  // La molette vers le haut se sait avant que la position ait bougé.
  el.addEventListener("wheel", (e) => {
    if (e.deltaY < 0 && el.scrollTop > 0) noter(false);
  }, { passive: true });

  return {
    get suit() {
      return suit;
    },
    apresRendu() {
      if (suit) allerAuBas();
    },
    recoller() {
      noter(true);
      allerAuBas();
    },
    quandChange(f) {
      abonnes.push(f);
    },
  };
}
