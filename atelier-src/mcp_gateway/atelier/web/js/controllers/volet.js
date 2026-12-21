/**
 * Le panneau de gauche, repliable.
 *
 * Code, Assistant, Agents et Connecteurs ont une colonne de gauche (projets,
 * agents, connecteurs). On la replie pour donner la place au fil ou au
 * détail, et on la rouvre d'un geste. Le choix est retenu sur cet appareil :
 * il dépend de la taille de l'écran, pas de la personne, donc il ne part pas
 * chez le service comme le thème.
 *
 * Sur un téléphone la colonne est déjà une page à part (liste, puis détail) :
 * le bouton n'y est pas montré.
 */

export const CLE_VOLET = "atelier.volet-replie";

/** Les vues qui ont une colonne de gauche. */
export const VUES_A_VOLET = Object.freeze(["code", "assistant", "agent", "connecteurs"]);

/** Cette vue a-t-elle une colonne à replier ? */
export function vueAVolet(vue) {
  return VUES_A_VOLET.includes(vue);
}

/** Le choix retenu ; replié seulement si on l'a dit. */
export function lireRepli(stockage = globalThis.localStorage) {
  try {
    return stockage?.getItem(CLE_VOLET) === "1";
  } catch {
    return false;
  }
}

function retenir(repli, stockage) {
  try {
    if (repli) stockage?.setItem(CLE_VOLET, "1");
    else stockage?.removeItem(CLE_VOLET);
  } catch {
    /* stockage refusé : le choix vaut pour cette page */
  }
}

/**
 * @param {object} ctx
 * @param {() => string} ctx.vue — la vue affichée
 * @param {Document} [ctx.doc]
 * @param {Storage} [ctx.stockage]
 */
export function createVolet(ctx) {
  const doc = ctx.doc || document;
  const stockage = ctx.stockage || globalThis.localStorage;
  const $ = (id) => doc.getElementById(id);
  let replie = lireRepli(stockage);

  /** Pose l'état sur la page : la classe du hub, le bouton, son libellé. */
  function appliquer() {
    const hub = $("hub");
    const bouton = $("btn-volet");
    const present = vueAVolet(ctx.vue());
    hub?.classList.toggle("volet-replie", replie && present);
    if (!bouton) return;
    bouton.hidden = !present;
    bouton.setAttribute("aria-expanded", replie ? "false" : "true");
    const libelle = replie ? "Déplier le panneau de gauche" : "Replier le panneau de gauche";
    bouton.setAttribute("aria-label", libelle);
    bouton.setAttribute("title", libelle);
  }

  function basculer(voulu) {
    replie = voulu ?? !replie;
    retenir(replie, stockage);
    appliquer();
  }

  function bind() {
    $("btn-volet")?.addEventListener("click", () => basculer());
    appliquer();
  }

  return { bind, appliquer, basculer, replie: () => replie };
}
