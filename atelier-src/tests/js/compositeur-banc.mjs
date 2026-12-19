// Le banc des suites du compositeur : monter l'écran, y chercher, y agir.
//
// L'écran se monte avec le vrai contrôleur (`composition-brouillon.js`) et un
// faux serveur : on voit donc ce que la personne voit, et ce qui part au
// serveur. Rien ne dépend de la structure interne des formulaires : on trouve
// un champ par le mot de son étiquette, un bouton par son texte.

import { EvenementSimule, installerDom, saisir } from "./dom-minimal.mjs";

const RACINE = "../../mcp_gateway/atelier/web/js";
const S = await import(`${RACINE}/state.js`);
const { createBrouillonActions } = await import(`${RACINE}/controllers/composition-brouillon.js`);
const { renderCompositionBuilder } = await import(`${RACINE}/views/composition-builder.js`);
const { brouillonDepuis, brouillonVide } = await import(`${RACINE}/ui/compositeur/definition.js`);

/** Une minuterie à la main (celle de la vérification en direct). */
export function fausseMinuterie() {
  const taches = new Map();
  let n = 0;
  return {
    planifier: (fn, ms) => {
      n += 1;
      taches.set(n, { fn, ms });
      return n;
    },
    annuler: (id) => taches.delete(id),
    en_attente: () => taches.size,
    declencher: async () => {
      const liste = [...taches.entries()];
      taches.clear();
      for (const [, t] of liste) await t.fn();
    },
  };
}

export const OUTILS = [
  {
    key: "genimg",
    label: "Images",
    tools: [
      { name: "genimg__list", label: "Lister", resume: "Liste des images" },
      { name: "genimg__vignette", label: "Vignette" },
    ],
  },
  { key: "x", label: "Divers", tools: [{ name: "x__check", label: "Contrôler" }, { name: "h3video__job_status", label: "Statut du job" }] },
];

export const SCHEMAS = {
  genimg__list: {
    schema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Quoi chercher" },
        limite: { type: "integer" },
        format: { type: "string", enum: ["png", "jpg"] },
        brut: { type: "boolean" },
        filtres: { type: "object" },
      },
      required: ["query"],
    },
  },
  genimg__vignette: { schema: { type: "object", properties: { image: { type: "string" }, taille: { type: "number" } } } },
  h3video__job_status: { schema: { type: "object", properties: { job_id: { type: "string" } } } },
};

/**
 * Monte le compositeur.
 *
 * @param {object} o
 * @param {object} [o.detail]  une composition à éditer (sinon : un brouillon neuf)
 * @param {object} [o.api]     remplace des fonctions du faux serveur
 */
export async function monter({ detail = null, api = {}, compositions = [], echantillons = {}, agents = [] } = {}) {
  const document = installerDom();
  const corps = document.createElement("div");
  corps.id = "connectors-detail-body";
  document.body.appendChild(corps);

  const state = S.createState();
  state.token = "session";
  state.toolsByService = OUTILS;
  state.compositions = compositions;
  state.piloteOverview = { agents };

  const appels = { verifier: [], creer: [], mettre: [], essayer: [], schema: [], lire: [], lancer: [] };
  const faux = {
    mcpToolSchema: async (_t, nom) => {
      appels.schema.push(nom);
      return SCHEMAS[nom] || { schema: { type: "object", properties: {} } };
    },
    verifierComposition: async (_t, c) => {
      appels.verifier.push(c);
      return { ok: true, errors: [] };
    },
    createComposition: async (_t, c) => {
      appels.creer.push(c);
      return { id: "nouvelle", name: c.name, definition: c.definition };
    },
    updateComposition: async (_t, id, c) => {
      appels.mettre.push({ id, corps: c });
      return { id, name: c.name, definition: c.definition };
    },
    essayerEtape: async (_t, c) => {
      appels.essayer.push(c);
      return { status: "ok", resultat: { structured: { images: ["a", "b"] }, text: "ok", isError: false }, duree_ms: 12 };
    },
    getComposition: async (_t, id) => {
      appels.lire.push(id);
      return detail;
    },
    ...api,
  };
  const minuterie = fausseMinuterie();
  const deconnexions = [];
  const selections = [];
  let rendus = 0;

  const ctx = {
    state,
    api: faux,
    minuterie,
    render: () => {
      rendus += 1;
      renderCompositionBuilder(state, actions);
    },
    logout: (m) => deconnexions.push(m),
    refreshAll: async () => {},
    selectComposition: async (id) => selections.push(id),
  };
  const actions = createBrouillonActions(ctx);
  actions.runComposition = async (comp) => appels.lancer.push(comp);

  if (detail) {
    state.compositionDetail = detail;
    await actions.editerComposition({ id: detail.id, name: detail.name });
  } else {
    actions.ouvrirBuilder();
  }
  // Ce que des essais précédents ont rendu : posé après l'ouverture, qui repart de zéro.
  if (Object.keys(echantillons).length) {
    state.compositionEchantillons = echantillons;
    ctx.render();
  }
  return { state, actions, corps, appels, minuterie, deconnexions, selections, rendus: () => rendus, brouillon: () => state.compositionDraft };
}

// ── Chercher ───────────────────────────────────────────────────────────────

export const tous = (racine) => racine.descendants();

/** Le contrôle dont l'étiquette dit ce texte (le premier, ou le n-ième). */
export function champ(racine, texte, rang = 0) {
  const trouves = tous(racine).filter((n) => n.tagName === "label" && n.textContent.includes(texte));
  const label = trouves[rang];
  if (!label) throw new Error(`aucune étiquette « ${texte} » (rang ${rang}) parmi : ${tous(racine).filter((n) => n.tagName === "label").map((n) => n.textContent).join(" | ")}`);
  const cible = label.htmlFor ? document.getElementById(label.htmlFor) : label.descendants().find((n) => ["input", "select", "textarea"].includes(n.tagName));
  if (!cible) throw new Error(`l'étiquette « ${texte} » ne mène à aucun contrôle`);
  return cible;
}

export const aUneEtiquette = (racine, texte) => tous(racine).some((n) => n.tagName === "label" && n.textContent.includes(texte));

/** Un bouton, par son texte ou son nom accessible. */
export function bouton(racine, texte, rang = 0) {
  const trouves = tous(racine).filter(
    (n) => n.tagName === "button" && (n.textContent.includes(texte) || (n.getAttribute("aria-label") || "").includes(texte))
  );
  if (!trouves[rang]) throw new Error(`aucun bouton « ${texte} » (rang ${rang})`);
  return trouves[rang];
}

export const aUnBouton = (racine, texte) =>
  tous(racine).some((n) => n.tagName === "button" && (n.textContent.includes(texte) || (n.getAttribute("aria-label") || "").includes(texte)));

/** Les cartes d'étape, dans l'ordre. */
export const cartes = (corps) => tous(corps).filter((n) => n.tagName === "details" && n.classList.contains("composition-step"));

/** Une carte, par rang. */
export function carte(corps, rang) {
  const c = cartes(corps)[rang];
  if (!c) throw new Error(`pas d'étape n° ${rang + 1}`);
  return c;
}

// ── Agir ───────────────────────────────────────────────────────────────────

export { saisir };

/** Choisir dans une liste : la valeur change, puis `change`. */
export function choisir(noeud, valeur) {
  noeud.value = valeur;
  noeud.dispatchEvent(new EvenementSimule("change", { bubbles: true }));
}

/** Cocher ou décocher. */
export function cocher(noeud, etat = true) {
  noeud.checked = etat;
  noeud.dispatchEvent(new EvenementSimule("change", { bubbles: true }));
}

/** Les options d'une liste, à plat : `[{value, texte, groupe}]`. */
export function options(select) {
  const sortie = [];
  for (const n of select.children) {
    if (n.tagName === "optgroup") for (const o of n.children) sortie.push({ value: o.value, texte: o.textContent, groupe: n.label });
    else if (n.tagName === "option") sortie.push({ value: n.value, texte: n.textContent, groupe: "" });
  }
  return sortie;
}

export const texteDe = (n) => n.textContent;

/** Laisse les promesses en suspens se terminer. */
export async function attendre() {
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
  await new Promise((r) => setTimeout(r, 0));
}

export { S, brouillonDepuis, brouillonVide };

/** Un bouton dont le texte est exactement celui-ci. */
export function boutonExact(racine, texte) {
  const b = tous(racine).find((n) => n.tagName === "button" && (n.textContent.trim() === texte || n.getAttribute("aria-label") === texte));
  if (!b) throw new Error(`aucun bouton « ${texte} »`);
  return b;
}

/** Le groupe (fieldset ou région) qui porte ce nom : légende ou aria-label. */
export function groupe(racine, nom) {
  const g = tous(racine).find(
    (n) =>
      (n.tagName === "fieldset" && n.children.some((c) => c.tagName === "legend" && c.textContent.includes(nom))) ||
      (n.tagName === "details" && n.children.some((c) => c.tagName === "summary" && c.textContent.includes(nom))) ||
      (n.getAttribute("aria-label") || "") === nom
  );
  if (!g) throw new Error(`aucun groupe « ${nom} »`);
  return g;
}

/** Les textes des boutons d'un groupe. */
export const boutonsDe = (racine) => tous(racine).filter((n) => n.tagName === "button").map((b) => b.textContent.trim());

/** Le champ de recherche d'outil d'une carte. */
export function rechercheOutil(racine, rang = 0) {
  const r = tous(racine).filter((n) => n.tagName === "input" && n.getAttribute("aria-label") === "Chercher un outil");
  if (!r[rang]) throw new Error("pas de champ de recherche d'outil");
  return r[rang];
}
