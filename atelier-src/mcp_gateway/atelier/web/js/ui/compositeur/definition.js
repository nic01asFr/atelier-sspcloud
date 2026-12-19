/**
 * Le brouillon d'une composition, tel que le moteur la lit.
 *
 * Règle d'or : AUCUNE PERTE. Chaque étape du brouillon est l'objet d'étape
 * complet (`{step_id, type, tool, parameters, when, foreach, …}`), et le
 * formulaire ne modifie que les champs qu'il édite. Toute clé qu'il ne connaît
 * pas traverse intacte — c'est ce qui permet d'ouvrir à l'écran une
 * composition écrite par un assistant, puis de l'enregistrer.
 *
 * L'état propre à l'écran (étape repliée, essai en cours…) ne se glisse jamais
 * dans une étape : il vit dans `brouillon.ui`, rangé par identifiant d'étape.
 */

import { entreesCiteesDans } from "./references.js";

/** Les genres d'étape que l'écran sait dessiner, avec leurs mots. */
export const GENRES = Object.freeze({
  tool: { titre: "Outil", base: "outil", aide: "Appelle un outil et retient son résultat.", famille: "action" },
  foreach: {
    titre: "Pour chaque",
    base: "pour_chaque",
    aide: "Appelle un outil pour chaque élément d’une liste (50 au plus).",
    famille: "action",
  },
  subcomposition: {
    titre: "Sous-composition",
    base: "sous_composition",
    aide: "Lance une autre composition et attend sa fin.",
    famille: "action",
  },
  agent: { titre: "Lancer un agent", base: "agent", aide: "Lance un agent et attend sa fin.", famille: "action" },
  elicit: { titre: "Demander", base: "demander", aide: "Suspend l’exécution et demande une valeur.", famille: "pause" },
  approval: {
    titre: "Approbation",
    base: "approbation",
    aide: "Suspend l’exécution jusqu’à un accord.",
    famille: "pause",
  },
  wait_until: { titre: "Attendre", base: "attendre", aide: "Suspend l’exécution pendant une durée.", famille: "pause" },
  wait_job: {
    titre: "Attendre la fin d’un job",
    base: "attendre_job",
    aide: "Interroge un outil de statut jusqu’à la fin du job.",
    famille: "pause",
  },
});

/** Un identifiant lisible : sans accents, en minuscules, avec des soulignés. */
function lisible(texte) {
  return String(texte || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

/** `outil`, puis `outil2`, `outil3`… : le premier libre. */
export function identifiantUnique(base, existants = []) {
  const racine = lisible(base) || "etape";
  const pris = new Set(existants);
  if (!pris.has(racine)) return racine;
  for (let n = 2; ; n += 1) {
    if (!pris.has(`${racine}${n}`)) return `${racine}${n}`;
  }
}

/** Le genre de formulaire d'une étape : `wait_until` se partage en durée et en job. */
export function genreDEtape(etape) {
  const type = etape?.type || "tool";
  if (type === "wait_until") return etape.wait_until && etape.wait_until.poll ? "wait_job" : "wait_until";
  return GENRES[type] ? type : "inconnu";
}

const clone = (v) => JSON.parse(JSON.stringify(v));

/**
 * Une étape neuve, dans la forme du moteur, avec un identifiant libre.
 *
 * @param {string} genre un des `GENRES` (ou `tool` par défaut)
 * @param {string[]} existants les identifiants déjà pris
 */
export function etapeVierge(genre = "tool", existants = []) {
  const g = GENRES[genre] ? genre : "tool";
  const step_id = identifiantUnique(GENRES[g].base, existants);
  switch (g) {
    case "elicit":
      return {
        step_id,
        type: "elicit",
        elicit: {
          message: "",
          schema: { type: "object", properties: { reponse: { type: "string" } }, required: ["reponse"] },
        },
      };
    case "approval":
      return { step_id, type: "approval", approval: { message: "", reponse_par: "personne" } };
    case "wait_until":
      return { step_id, type: "wait_until", wait_until: { wait_seconds: 60 } };
    case "wait_job":
      return {
        step_id,
        type: "wait_until",
        rejouable: true,
        wait_until: {
          poll: {
            tool: "",
            parameters: {},
            done_when: { path: "structured.state", in: ["done", "succeeded"] },
            failed_when: { path: "structured.state", in: ["error", "failed"] },
            every_seconds: 30,
            max_seconds: 3600,
            max_errors: 3,
          },
        },
      };
    case "foreach":
      return {
        step_id,
        type: "foreach",
        foreach: { items: "", do: { tool: "", parameters: {} }, max_items: 50, concurrency: 1, on_error: "stop" },
      };
    case "subcomposition":
      return { step_id, type: "subcomposition", subcomposition: { composition: "", inputs: {} } };
    case "agent":
      return { step_id, type: "agent", agent: "", parameters: {} };
    default:
      return { step_id, type: "tool", tool: "", parameters: {} };
  }
}

/** Une copie profonde de l'étape, sous un nouvel identifiant. */
export function dupliquerEtape(etape, existants = []) {
  const copie = clone(etape);
  copie.step_id = identifiantUnique(etape.step_id || "etape", existants);
  return copie;
}

// ── Le brouillon ───────────────────────────────────────────────────────────

const SCHEMA_VIDE = () => ({ type: "object", properties: {}, required: [] });

/** L'état propre à l'écran : jamais envoyé au serveur. */
function interfaceVierge() {
  return { ouvertes: {}, brut: {}, modeRef: {}, nouvelles: {}, essais: {}, focus: null };
}

/** Un brouillon neuf : une étape outil, aucune entrée. */
export function brouillonVide() {
  return {
    id: null,
    name: "",
    description: "",
    input_schema: SCHEMA_VIDE(),
    steps: [etapeVierge("tool", [])],
    reste: {},
    erreur: "",
    schemas: {},
    ui: interfaceVierge(),
  };
}

/** Une étape écrite à la main peut n'avoir pas d'identifiant : le serveur lui en donne un, l'écran fait de même. */
function donnerUnIdentifiant(etapes) {
  const pris = new Set(etapes.map((e) => (typeof e.step_id === "string" ? e.step_id.trim() : "")).filter(Boolean));
  for (const e of etapes) {
    if (typeof e.step_id === "string" && e.step_id.trim()) continue;
    const base = e.label || String(e.tool || "").split("__").pop() || e.type || "etape";
    e.step_id = identifiantUnique(base, [...pris]);
    pris.add(e.step_id);
  }
}

const CLES_DE_LA_DEFINITION = new Set(["name", "description", "status", "steps", "input_schema"]);

/**
 * Le brouillon d'une composition existante (`GET /v1/compositions/{id}`).
 *
 * Les étapes sont copiées telles que le serveur les rend, sans traduction.
 */
export function brouillonDepuis(detail, { copie = false } = {}) {
  const definition = (detail && detail.definition) || {};
  const etapes = Array.isArray(definition.steps) ? clone(definition.steps) : [];
  const reste = {};
  for (const cle of Object.keys(definition)) {
    if (!CLES_DE_LA_DEFINITION.has(cle)) reste[cle] = clone(definition[cle]);
  }
  const schema =
    definition.input_schema && typeof definition.input_schema === "object"
      ? clone(definition.input_schema)
      : SCHEMA_VIDE();
  const nom = detail.name || definition.name || "";
  donnerUnIdentifiant(etapes);
  return {
    id: copie ? null : detail.id || null,
    name: copie ? `${nom}_copie` : nom,
    description: detail.description || definition.description || "",
    input_schema: schema,
    steps: etapes.length ? etapes : [etapeVierge("tool", [])],
    reste,
    erreur: "",
    schemas: {},
    ui: interfaceVierge(),
  };
}

// ── Les entrées ────────────────────────────────────────────────────────────

/** Les entrées que les étapes citent, triées. */
export function entreesCitees(steps) {
  return entreesCiteesDans(steps);
}

/**
 * Les entrées à montrer : celles que la composition déclare, puis celles que
 * les étapes citent sans les avoir déclarées (le serveur les ajoute en texte).
 */
export function entreesAffichees(brouillon) {
  const schema = brouillon.input_schema || {};
  const proprietes = schema.properties || {};
  const requises = new Set(schema.required || []);
  const lignes = Object.keys(proprietes).map((nom) => ({
    nom,
    type: proprietes[nom]?.type || "string",
    description: proprietes[nom]?.description || "",
    requis: requises.has(nom),
    declaree: true,
  }));
  for (const nom of entreesCitees(brouillon.steps)) {
    if (!(nom in proprietes)) {
      lignes.push({ nom, type: "string", description: "", requis: true, declaree: false });
    }
  }
  return lignes;
}

/** Le schéma d'entrée complété comme le serveur le fait : citée, non déclarée, donc texte et obligatoire. */
function schemaComplete(brouillon) {
  const declare = clone(brouillon.input_schema || SCHEMA_VIDE());
  const proprietes = declare.properties || {};
  const citees = entreesCitees(brouillon.steps).filter((nom) => !(nom in proprietes));
  if (!citees.length) return declare;
  const requises = Array.isArray(declare.required) ? [...declare.required] : [];
  for (const nom of citees) {
    proprietes[nom] = { type: "string", title: nom };
    requises.push(nom);
  }
  declare.properties = proprietes;
  declare.required = [...new Set(requises)].sort();
  return declare;
}

/** La définition complète que le serveur reçoit : les étapes telles quelles, le schéma d'entrée. */
export function definitionDuBrouillon(brouillon) {
  return { ...clone(brouillon.reste || {}), steps: clone(brouillon.steps), input_schema: schemaComplete(brouillon) };
}

/** Le corps de `POST /v1/compositions`, `PUT …/{id}` et `POST …/verifier`. */
export function corpsPourServeur(brouillon) {
  return {
    name: String(brouillon.name || "").trim(),
    description: String(brouillon.description || "").trim(),
    definition: definitionDuBrouillon(brouillon),
  };
}

/**
 * Renomme une entrée dans les citations des étapes : `${input.a}` et les
 * chemins `input.a` des conditions. Modifie les étapes en place.
 */
export function renommerEntree(steps, ancien, nouveau) {
  const citation = new RegExp(`(\\$\\{\\s*)input\\.${ancien.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w-])`, "g");
  const chemin = new RegExp(`^(\\s*)input\\.${ancien.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w-])`);
  const marcher = (valeur, cle) => {
    if (typeof valeur === "string") {
      let v = valeur.replace(citation, `$1input.${nouveau}`);
      if (cle === "path") v = v.replace(chemin, `$1input.${nouveau}`);
      return v;
    }
    if (Array.isArray(valeur)) return valeur.map((x) => marcher(x, ""));
    if (valeur && typeof valeur === "object") {
      for (const k of Object.keys(valeur)) valeur[k] = marcher(valeur[k], k);
      return valeur;
    }
    return valeur;
  };
  for (let i = 0; i < steps.length; i += 1) steps[i] = marcher(steps[i], "");
  return steps;
}

