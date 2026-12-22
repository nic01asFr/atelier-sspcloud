/** Mettre la liste des enfants d'un conteneur à jour sans toucher à ce qui est déjà à sa place.
 *
 * `replaceChildren` retire tout puis remet tout : un nœud retiré perd son défilement, et la page
 * est recalculée même quand un seul élément a changé.
 *
 * @param {HTMLElement} conteneur
 * @param {HTMLElement[]} voulus les enfants attendus, dans l'ordre
 */
export function reconcilier(conteneur, voulus) {
  const attendus = new Set(voulus);
  // D'abord retirer : sans cela un nœud qui en remplace un autre ferait déplacer tous les suivants.
  for (const n of [...conteneur.children]) {
    if (!attendus.has(n)) conteneur.removeChild(n);
  }
  voulus.forEach((n, i) => {
    if (conteneur.children[i] !== n) conteneur.insertBefore(n, conteneur.children[i] || null);
  });
}
