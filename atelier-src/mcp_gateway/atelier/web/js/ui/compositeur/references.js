/**
 * Les références `${…}` d'une composition, vues de l'écran.
 *
 * Le moteur lit une seule grammaire (`compositions/refs.py`) ; ce module en
 * reprend ce dont l'écran a besoin : relever ce qu'une étape cite, et proposer
 * ce qu'on peut citer à cet endroit. Il ne résout rien : une référence qui ne
 * mène nulle part, c'est le serveur qui la nomme.
 *
 * Ce qu'on peut citer depuis l'étape n° i :
 *   - une entrée de la composition (`input.x`) ;
 *   - une étape ANTÉRIEURE, par son identifiant (`step_id`), jamais par son
 *     libellé : le libellé change, l'identifiant jamais ;
 *   - les champs réellement rendus à l'essai de cette étape, quand on les a ;
 *   - `_item`, `_index`, `_root` dans le `do` d'une boucle ; `_now` partout.
 * Une étape POSTÉRIEURE n'est jamais proposée : elle n'a pas encore eu lieu.
 */

export const VARIABLES_DE_BOUCLE = Object.freeze(["_item", "_index", "_root"]);

// `$${` est un `${` littéral ; sinon, une référence jusqu'à la première `}`.
const MOTIF = /\$\$\{|\$\{([^}]*)\}/g;

/** Le contenu de chaque `${…}` d'une valeur, structures imbriquées comprises. */
export function expressionsDe(valeur) {
  const trouvees = [];
  const marcher = (v) => {
    if (typeof v === "string") {
      for (const m of v.matchAll(MOTIF)) if (m[1] !== undefined) trouvees.push(m[1]);
    } else if (Array.isArray(v)) {
      v.forEach(marcher);
    } else if (v && typeof v === "object") {
      Object.values(v).forEach(marcher);
    }
  };
  marcher(valeur);
  return trouvees;
}

/** La tête d'une expression : `lister.structured.x ?? 0` donne `lister`. */
export function teteDe(expression) {
  const corps = String(expression).split("??")[0].trim();
  const m = corps.match(/^[A-Za-z_][\w-]*/);
  return m ? m[0] : "";
}

/** Les noms d'entrées qu'une valeur cite, triés : `${input.a.b}` cite `a`. */
export function entreesCiteesDans(valeur) {
  const noms = new Set();
  for (const expression of expressionsDe(valeur)) {
    const corps = String(expression).split("??")[0].trim();
    const m = corps.match(/^input\.([\w-]+)/);
    if (m) noms.add(m[1]);
  }
  return [...noms].sort();
}

/** Les identifiants d'étape qu'une valeur cite (ni entrées, ni variables). */
export function etapesCiteesDans(valeur) {
  const noms = new Set();
  for (const expression of expressionsDe(valeur)) {
    const tete = teteDe(expression);
    if (!tete || tete === "input" || tete.startsWith("_")) continue;
    noms.add(tete.startsWith("step_") ? tete.slice(5) : tete);
  }
  return [...noms];
}

/** Vrai si le texte porte une référence (et pas seulement un `$${` littéral). */
export function contientReference(texte) {
  return typeof texte === "string" && expressionsDe(texte).length > 0;
}

// ── Aplatir ce qu'une étape a réellement rendu ─────────────────────────────

const PROFONDEUR_MAX = 4;
const CHEMINS_MAX = 80;
const CLES_IGNOREES = new Set(["isError", "content", "structuredContent"]);

/**
 * Les chemins d'un échantillon d'essai : `etape.structured.images`,
 * `etape.structured.images[0]`, `etape.structured.images[*]`, `…[*].nom`.
 *
 * Sans échantillon on propose `.structured` et `.text`, les deux champs que
 * toute étape d'outil rend.
 */
export function aplatirEchantillon(identifiant, echantillon) {
  if (!echantillon || typeof echantillon !== "object") {
    return [`${identifiant}.structured`, `${identifiant}.text`];
  }
  const chemins = [];
  const ajouter = (c) => {
    if (chemins.length < CHEMINS_MAX && !chemins.includes(c)) chemins.push(c);
  };
  const descendre = (valeur, chemin, profondeur) => {
    ajouter(chemin);
    if (profondeur >= PROFONDEUR_MAX || valeur === null || typeof valeur !== "object") return;
    if (Array.isArray(valeur)) {
      if (!valeur.length) return;
      ajouter(`${chemin}[0]`);
      ajouter(`${chemin}[*]`);
      const premier = valeur[0];
      if (premier && typeof premier === "object" && !Array.isArray(premier)) {
        for (const cle of Object.keys(premier)) {
          descendre(premier[cle], `${chemin}[*].${cle}`, profondeur + 1);
        }
      }
      return;
    }
    for (const cle of Object.keys(valeur)) descendre(valeur[cle], `${chemin}.${cle}`, profondeur + 1);
  };
  for (const cle of Object.keys(echantillon)) {
    if (CLES_IGNOREES.has(cle) || cle.startsWith("_")) continue;
    descendre(echantillon[cle], `${identifiant}.${cle}`, 1);
  }
  if (!chemins.some((c) => c === `${identifiant}.text`)) ajouter(`${identifiant}.text`);
  if (!chemins.some((c) => c === `${identifiant}.structured`)) ajouter(`${identifiant}.structured`);
  return chemins;
}

// ── Ce qu'on peut citer à cet endroit ──────────────────────────────────────

/**
 * Les références proposables depuis l'étape n° `indice`, en groupes.
 *
 * @param {object} p
 * @param {object[]} p.steps        les étapes du brouillon
 * @param {number} p.indice         rang de l'étape qui écrit
 * @param {string[]} [p.entrees]    noms des entrées (déclarées et citées)
 * @param {object} [p.echantillons] `state.compositionEchantillons`
 * @param {boolean} [p.dansBoucle]  on écrit dans le `do` d'un « pour chaque »
 * @returns {{groupe: string, titre: string, refs: {chemin: string, titre: string}[]}[]}
 */
export function referencesDisponibles({ steps = [], indice, entrees = [], echantillons = {}, dansBoucle = false }) {
  const groupes = [];
  if (entrees.length) {
    groupes.push({
      groupe: "entrees",
      titre: "Entrées de la composition",
      refs: entrees.map((nom) => ({ chemin: `input.${nom}`, titre: `Entrée « ${nom} »` })),
    });
  }
  const anterieures = (steps || []).slice(0, Math.max(0, indice));
  for (const etape of anterieures) {
    const id = etape.step_id;
    if (!id) continue;
    const libelle = etape.label ? `${etape.label} (${id})` : id;
    groupes.push({
      groupe: "etape",
      titre: `Étape « ${libelle} »`,
      etape: id,
      refs: aplatirEchantillon(id, (echantillons || {})[id]).map((chemin) => ({
        chemin,
        titre: chemin,
      })),
    });
  }
  if (dansBoucle) {
    groupes.push({
      groupe: "boucle",
      titre: "Dans la boucle",
      refs: [
        { chemin: "_item", titre: "L’élément en cours" },
        { chemin: "_index", titre: "Son rang, à partir de 0" },
        { chemin: "_root", titre: "La liste entière" },
      ],
    });
  }
  groupes.push({
    groupe: "heure",
    titre: "Heure",
    refs: [{ chemin: "_now", titre: "L’heure de l’appel (ISO 8601, UTC)" }],
  });
  return groupes;
}

/** `${chemin}` ou `${chemin ?? repli}` quand un repli est donné. */
export function ecrireReference(chemin, repli = "") {
  const r = String(repli ?? "").trim();
  return r ? `\${${chemin} ?? ${r}}` : `\${${chemin}}`;
}
