/**
 * Le menu déroulant : un bouton qui ouvre une liste de gestes.
 *
 * Un seul comportement pour tous les menus de l'Atelier (« Moi » dans
 * l'en-tête, et ceux que les lots suivants y ajoutent) :
 *
 *   - le bouton porte `aria-haspopup="menu"` et `aria-expanded` ;
 *   - ouvert, le focus va au premier geste ; ↑ ↓ Début Fin se déplacent, en
 *     boucle ; Échap referme et rend le focus au bouton ; Tab referme ;
 *   - un clic ailleurs referme, un clic sur un geste referme puis le laisse agir ;
 *   - ↓ sur le bouton ouvre le menu, comme un clic.
 *
 * Les gestes sont des éléments de la classe `menu-item` (un bouton, un lien).
 */

/**
 * Où va le focus quand on appuie sur une touche de déplacement.
 *
 * @param {string} touche
 * @param {number} courant — indice du geste qui a le focus, -1 si aucun
 * @param {number} total
 * @returns {number} le nouvel indice, ou -1 si la touche ne déplace pas
 */
export function indiceSuivant(touche, courant, total) {
  if (total <= 0) return -1;
  if (touche === "ArrowDown") return courant < 0 ? 0 : (courant + 1) % total;
  if (touche === "ArrowUp") return courant <= 0 ? total - 1 : courant - 1;
  if (touche === "Home") return 0;
  if (touche === "End") return total - 1;
  return -1;
}

/**
 * @param {object} ctx
 * @param {string} ctx.idBouton
 * @param {string} ctx.idMenu
 * @param {string} ctx.idZone — l'élément qui contient le bouton et le menu
 * @param {Document} [ctx.doc]
 */
export function createMenuDeroulant(ctx) {
  const doc = ctx.doc || document;
  const $ = (id) => doc.getElementById(id);

  // Ce que les flèches parcourent : les gestes visibles, et le champ de recherche d'une longue liste. Une option
  // que la recherche a masquée n'y est plus (le filtre masque chaque option, pas seulement son groupe).
  function gestes() {
    const menu = $(ctx.idMenu);
    // Le champ précède les options dans la page : il est le premier de l'ordre des flèches.
    return [...(menu?.querySelectorAll(".choix-recherche") || []), ...(menu?.querySelectorAll(".menu-item") || [])].filter(
      (g) => !g.hidden,
    );
  }

  function ouvert() {
    const menu = $(ctx.idMenu);
    return !!menu && !menu.hidden;
  }

  function basculer(ouvrir) {
    const menu = $(ctx.idMenu);
    const bouton = $(ctx.idBouton);
    if (!menu || !bouton) return;
    const voulu = ouvrir ?? menu.hidden;
    menu.hidden = !voulu;
    bouton.setAttribute("aria-expanded", voulu ? "true" : "false");
    // Ouvert, le focus va à la valeur courante d'un choix, sinon au premier geste. Une longue liste s'ouvre sur son
    // champ de recherche (sur un pointeur précis : au doigt, le clavier de l'écran couvrirait la liste).
    if (voulu) {
      const champ = menu.querySelector?.(".choix-recherche");
      if (champ && champ.hidden !== true && (doc.defaultView?.matchMedia?.("(pointer: fine)")?.matches ?? true)) {
        champ.focus();
      } else {
        (gestes().find((g) => g.getAttribute("aria-checked") === "true") || gestes()[0])?.focus();
      }
    }
  }

  function fermer({ rendreLeFocus = false } = {}) {
    if (!ouvert()) return;
    basculer(false);
    if (rendreLeFocus) $(ctx.idBouton)?.focus();
  }

  function bind() {
    const bouton = $(ctx.idBouton);
    const menu = $(ctx.idMenu);
    bouton?.addEventListener("click", (e) => {
      e.stopPropagation?.();
      basculer();
    });
    bouton?.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" && !ouvert()) {
        e.preventDefault();
        basculer(true);
      }
    });
    menu?.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        fermer({ rendreLeFocus: true });
        return;
      }
      if (e.key === "Tab") {
        fermer();
        return;
      }
      const actif = doc.activeElement || doc.actif;
      // Dans le champ de recherche, Début et Fin déplacent le curseur : le menu ne les prend pas.
      if (actif?.classList?.contains?.("choix-recherche") && (e.key === "Home" || e.key === "End")) return;
      const liste = gestes();
      const suivant = indiceSuivant(e.key, liste.indexOf(actif), liste.length);
      if (suivant >= 0) {
        e.preventDefault();
        liste[suivant].focus();
      }
    });
    menu?.addEventListener("click", (e) => {
      if (e.target?.closest?.(".menu-item")) fermer();
    });
    doc.addEventListener("click", (e) => {
      const zone = $(ctx.idZone);
      if (ouvert() && zone && !zone.contains(e.target)) fermer();
    });
  }

  return { bind, basculer, fermer, ouvert };
}
