/**
 * La largeur du panneau de droite, réglée par la poignée entre le fil et lui.
 *
 * Elle se tient à la souris, au doigt ou au clavier (← élargit, → rétrécit,
 * Début et Fin vont aux bornes, Entrée ou un double clic rend la largeur
 * d'origine). Elle s'exprime en part de l'écran, et se retient sur cet
 * appareil, comme le repli du volet de gauche (`volet.js`).
 *
 * La feuille de style garde le dernier mot : le fil ne descend jamais sous sa
 * largeur minimale. On repart donc toujours de la largeur mesurée.
 */

export const CLE_LARGEUR = "atelier.panneau-largeur";
export const MINIMUM = 25;
export const MAXIMUM = 75;
const PAS = 2;

/** Une part d'écran dans les bornes, ou null si ce n'en est pas une. */
export function bornee(valeur) {
  const n = Number.parseFloat(valeur);
  return Number.isFinite(n) ? Math.round(Math.min(MAXIMUM, Math.max(MINIMUM, n))) : null;
}

/** La part que demande une touche, `undefined` si elle ne règle rien, null pour l'origine. */
export function partPourLaTouche(touche, part) {
  if (touche === "ArrowLeft") return bornee(part + PAS);
  if (touche === "ArrowRight") return bornee(part - PAS);
  if (touche === "Home") return MINIMUM;
  if (touche === "End") return MAXIMUM;
  if (touche === "Enter") return null;
  return undefined;
}

/**
 * @param {object} ctx
 * @param {Document} [ctx.doc]
 * @param {Storage} [ctx.stockage]
 */
export function createLargeurDuPanneau({ doc = document, stockage = globalThis.localStorage } = {}) {
  const $ = (id) => doc.getElementById(id);
  let voulue = lire();

  function lire() {
    try {
      return bornee(stockage?.getItem(CLE_LARGEUR));
    } catch {
      return null;
    }
  }

  function retenir() {
    try {
      if (voulue === null) stockage?.removeItem(CLE_LARGEUR);
      else stockage?.setItem(CLE_LARGEUR, String(voulue));
    } catch {
      /* stockage refusé : la largeur vaut pour cette page */
    }
  }

  /** La part réellement occupée ; la part voulue tant que rien n'est dessiné. */
  function mesurer() {
    const vue = $("view-code")?.getBoundingClientRect().width;
    const panneau = $("panneau")?.getBoundingClientRect().width;
    return vue && panneau ? (panneau / vue) * 100 : voulue ?? 46;
  }

  function dire() {
    const part = Math.round(mesurer());
    $("panneau-poignee")?.setAttribute("aria-valuenow", String(part));
    $("panneau-poignee")?.setAttribute("aria-valuetext", `${part} % de la largeur`);
  }

  function appliquer(part) {
    voulue = part;
    const style = $("view-code")?.style;
    if (part === null) style?.removeProperty("--panneau-largeur");
    else style?.setProperty("--panneau-largeur", `${part}%`);
    dire();
  }

  function regler(part) {
    appliquer(part);
    retenir();
  }

  function bind() {
    const poignee = $("panneau-poignee");
    if (!poignee) return;
    if (voulue !== null) appliquer(voulue);
    let tenue = false;
    const lacher = () => {
      if (!tenue) return;
      tenue = false;
      $("view-code")?.classList.remove("panneau-se-regle");
      retenir();
    };
    poignee.addEventListener("pointerdown", (ev) => {
      if (ev.button) return;
      tenue = true;
      poignee.setPointerCapture?.(ev.pointerId);
      // Les cadres avalent le pointeur : ils ne l'écoutent pas pendant le geste.
      $("view-code")?.classList.add("panneau-se-regle");
    });
    poignee.addEventListener("pointermove", (ev) => {
      const vue = tenue && $("view-code")?.getBoundingClientRect();
      if (vue && vue.width) appliquer(bornee(((vue.right - ev.clientX) / vue.width) * 100));
    });
    poignee.addEventListener("pointerup", lacher);
    poignee.addEventListener("pointercancel", lacher);
    poignee.addEventListener("dblclick", () => regler(null));
    poignee.addEventListener("keydown", (ev) => {
      const part = partPourLaTouche(ev.key, mesurer());
      if (part === undefined) return;
      ev.preventDefault();
      regler(part);
    });
    poignee.addEventListener("focus", dire);
  }

  return { bind, largeur: () => voulue };
}
