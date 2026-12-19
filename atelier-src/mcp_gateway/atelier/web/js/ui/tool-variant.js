/**
 * Règle un outil, paramètre par paramètre, pour en faire une variante réutilisable.
 *
 * Chaque paramètre a un mode :
 *   - exposé : l'appelant le règle lui-même ; on peut le renommer, le redécrire
 *     et lui donner une valeur par défaut ;
 *   - fixé   : la valeur est imposée, et l'appelant la voit ;
 *   - caché  : la valeur est imposée, et l'appelant ne la voit pas.
 *
 * La passerelle représente cela comme une composition à une étape : on suit le
 * même chemin (créer, valider, promouvoir). Le formulaire vit ici plutôt que
 * dans un écran, parce que la même opération se lance depuis la fiche d'un
 * agent comme depuis la page des connecteurs.
 *
 * Le serveur compile la variante ; l'écran lui donne ce que la personne a
 * réglé, avec les bons types, et refuse d'en créer une qui n'apporte rien.
 */

import * as apiReel from "../api.js";
import * as S from "../state.js";
import { openModal as ouvrirLaFenetre } from "./modal.js";
import { refreshPiloteOverview } from "../services/catalog.js";

const IDENTIFIANT = "[A-Za-z_][A-Za-z0-9_]*";
const MODES = [
  { value: "expose", label: "Exposé" },
  { value: "fixe", label: "Fixé" },
  { value: "cache", label: "Caché" },
];
const MODE_EN_MOTS = { fixe: "fixé", cache: "caché" };

/** Le type d'un paramètre, quand le schéma en donne plusieurs (`["string", "null"]`). */
function typeDe(def) {
  const t = def?.type;
  if (Array.isArray(t)) return t.find((x) => x !== "null") || "string";
  return t || "string";
}

/**
 * Les champs de la modale : un choix de mode par paramètre, puis, à la demande,
 * ses réglages. Un réglage qui ne concerne pas le mode choisi n'est pas montré.
 *
 * @param {{props: object, requis: string[], short?: string, suggestions: object}} o
 */
export function champsDeVariante({ props, requis, short, suggestions }) {
  const obligatoires = new Set(requis || []);

  /** Le contrôle adapté au type d'un paramètre : liste fermée, nombre, oui/non, suggestions. */
  const controle = (cle, def, base, vide) => {
    const type = typeDe(def);
    if (Array.isArray(def?.enum) && def.enum.length) {
      return {
        ...base,
        type: "select",
        options: [{ value: "", label: vide }].concat(def.enum.map((v) => ({ value: String(v), label: String(v) }))),
      };
    }
    if (type === "boolean") {
      return {
        ...base,
        type: "select",
        options: [
          { value: "", label: vide },
          { value: "true", label: "oui" },
          { value: "false", label: "non" },
        ],
      };
    }
    if (type === "number" || type === "integer") {
      return { ...base, type: "number", placeholder: "nombre" };
    }
    if (/^(project|current_project)$/.test(cle)) {
      return { ...base, datalist: suggestions.projets, placeholder: "projet" };
    }
    if (/^(repo_path|repo)$/.test(cle)) {
      return { ...base, datalist: suggestions.chemins, placeholder: "dossier du projet" };
    }
    if (cle === "id" && /trigger/.test(short || "")) {
      return { ...base, datalist: suggestions.agents, placeholder: "agent" };
    }
    if (type === "array") {
      return { ...base, placeholder: "valeurs séparées par des virgules" };
    }
    if (type === "object") {
      return { ...base, placeholder: "objet JSON" };
    }
    return { ...base, placeholder: cle };
  };

  const champs = [
    { name: "__nom", label: "Nom affiché", placeholder: "Ex. Mémo de projet", required: true },
    { name: "__desc", label: "Description (optionnel)", placeholder: "Ce que fait cette variante" },
  ];
  const cles = Object.keys(props || {});
  if (!cles.length) {
    champs.push({ type: "section", label: "Cet outil ne prend aucun paramètre." });
    return champs;
  }
  champs.push({ type: "section", label: "Paramètres de l’outil" });
  for (const cle of cles) {
    const def = props[cle] || {};
    const quand = (...modes) =>
      modes.length === 1
        ? { name: `mode__${cle}`, value: modes[0] }
        : { name: `mode__${cle}`, values: modes };
    champs.push({
      name: `mode__${cle}`,
      type: "select",
      label: cle + (obligatoires.has(cle) ? " *" : ""),
      hint: def.description ? String(def.description).slice(0, 120) : "",
      value: "expose",
      options: MODES,
      full: true,
    });
    champs.push({
      name: `nom__${cle}`,
      label: `${cle} : nom vu par l’appelant`,
      value: cle,
      pattern: IDENTIFIANT,
      placeholder: cle,
      full: true,
      showWhen: quand("expose"),
    });
    champs.push({
      name: `desc__${cle}`,
      label: `${cle} : description pour l’appelant`,
      value: def.description ? String(def.description) : "",
      placeholder: "Ce que l’appelant doit y mettre",
      full: true,
      showWhen: quand("expose"),
    });
    champs.push(
      controle(
        cle,
        def,
        { name: `defaut__${cle}`, label: `${cle} : valeur par défaut (facultative)`, full: true, showWhen: quand("expose") },
        "— aucune valeur par défaut —",
      ),
    );
    champs.push(
      controle(
        cle,
        def,
        { name: `valeur__${cle}`, label: `${cle} : valeur imposée`, full: true, showWhen: quand("fixe", "cache") },
        "— choisir une valeur —",
      ),
    );
  }
  return champs;
}

/**
 * Une saisie, rendue au type du paramètre : le JSON attend des nombres, des
 * booléens et des listes, pas des chaînes. `undefined` si rien n'a été saisi.
 */
function valeurTypee(cle, def, brut) {
  const texte = String(brut ?? "").trim();
  if (!texte) return undefined;
  const type = typeDe(def);
  if (type === "boolean") return texte === "true";
  if (type === "number" || type === "integer") {
    const n = Number(texte);
    if (!Number.isFinite(n)) {
      throw new Error(`La valeur de « ${cle} » doit être un nombre${type === "integer" ? " entier" : ""}.`);
    }
    if (type === "integer" && !Number.isInteger(n)) {
      throw new Error(`La valeur de « ${cle} » doit être un nombre entier.`);
    }
    return n;
  }
  if (type === "array") {
    const items = texte.split(",").map((v) => v.trim()).filter(Boolean);
    return items.length ? items : undefined;
  }
  if (type === "object") {
    try {
      const objet = JSON.parse(texte);
      if (objet && typeof objet === "object" && !Array.isArray(objet)) return objet;
    } catch {
      /* même message que pour un JSON qui n'est pas un objet */
    }
    throw new Error(`La valeur de « ${cle} » doit être un objet JSON, par exemple {"a": 1}.`);
  }
  return texte;
}

/**
 * Ce que la modale a recueilli, mis en forme pour le serveur : `{tool, name,
 * description, modes}`. Lève une erreur en français si le réglage est
 * incomplet, faux, ou n'apporte rien.
 *
 * Un paramètre exposé sans changement n'est pas cité : le serveur le laisse
 * exposé sous son nom. Les champs masqués par la modale n'arrivent pas dans
 * `data` ; leur absence se lit comme « sans objet ».
 */
export function corpsDeVariante({ outil, props, data }) {
  const nom = String(data.__nom || "").trim();
  if (!nom) throw new Error("Un nom est nécessaire.");
  const modes = {};
  const noms = new Map(); // nom vu par l'appelant -> paramètre source
  for (const [cle, def] of Object.entries(props || {})) {
    const mode = String(data[`mode__${cle}`] || "expose");
    if (mode === "fixe" || mode === "cache") {
      const valeur = valeurTypee(cle, def || {}, data[`valeur__${cle}`]);
      if (valeur === undefined) {
        throw new Error(`Indiquez la valeur imposée pour « ${cle} » (paramètre ${MODE_EN_MOTS[mode]}).`);
      }
      modes[cle] = { mode, value: valeur };
      continue;
    }
    const regle = { mode: "expose" };
    const public_ = String(data[`nom__${cle}`] || "").trim() || cle;
    if (!new RegExp(`^${IDENTIFIANT}$`).test(public_)) {
      throw new Error(
        `Le nom « ${public_} » n’est pas un identifiant valide : lettres, chiffres et _, sans commencer par un chiffre.`,
      );
    }
    if (noms.has(public_)) {
      throw new Error(
        `Le nom « ${public_} » est donné à deux paramètres exposés (${noms.get(public_)} et ${cle}) : choisissez des noms différents.`,
      );
    }
    noms.set(public_, cle);
    if (public_ !== cle) regle.name = public_;
    const description = String(data[`desc__${cle}`] || "").trim();
    if (description && description !== String(def?.description || "").trim()) regle.description = description;
    const defaut = valeurTypee(cle, def || {}, data[`defaut__${cle}`]);
    if (defaut !== undefined) regle.default = defaut;
    if (Object.keys(regle).length > 1) modes[cle] = regle;
  }
  if (!Object.keys(modes).length) {
    throw new Error(
      "Cette variante n’apporte rien : fixez ou cachez au moins un paramètre, donnez une valeur par défaut, ou renommez ou redécrivez un paramètre exposé.",
    );
  }
  return {
    tool: outil.name,
    name: nom,
    description: String(data.__desc || "").trim(),
    modes,
  };
}

/**
 * @param {{state: object, outil: {name: string, short?: string}, render?: Function,
 *          onCreated?: Function, api?: object, openModal?: Function}} o
 */
export async function ouvrirVariante({ state, outil, render, onCreated, api = apiReel, openModal = ouvrirLaFenetre }) {
  // Les suggestions viennent de l'état : si la liste des agents n'a pas
  // encore été chargée, le champ retomberait en saisie libre.
  if (!state.piloteOverview) {
    try {
      await refreshPiloteOverview(state);
    } catch {
      /* on proposera la saisie libre */
    }
  }
  let infos;
  try {
    infos = await api.mcpToolSchema(state.token, outil.name);
  } catch (err) {
    S.setError(state, err.message || String(err));
    render?.();
    return;
  }
  const props = infos.schema?.properties || {};
  const requis = infos.schema?.required || [];

  // Ce que l'Atelier sait déjà : inutile de faire taper un identifiant
  // d'agent ou un nom de projet qu'il a sous la main.
  const suggestions = {
    projets: (state.projects || [])
      .filter((p) => p.kind !== "assistant")
      .map((p) => ({ value: p.slug, label: p.title || p.slug })),
    chemins: (state.projects || []).map((p) => ({ value: p.path, label: p.title || p.slug })),
    agents: (state.piloteOverview?.agents || []).map((a) => ({
      value: a.id,
      label: `${a.name || a.id} (${a.id})`,
    })),
  };

  openModal(state, {
    title: "Personnaliser un outil",
    lead:
      `Basé sur : ${infos.short || outil.short}. Pour chaque paramètre : exposé (l’appelant le règle lui-même), ` +
      "fixé (valeur imposée, que l’appelant voit) ou caché (valeur imposée, que l’appelant ne voit pas).",
    size: "lg",
    submitLabel: "Enregistrer et activer",
    fields: champsDeVariante({ props, requis, short: infos.short, suggestions }),
    onSubmit: async (data) => {
      const corps = corpsDeVariante({ outil, props, data });
      const creee = await api.createToolVariant(state.token, corps);
      await onCreated?.(creee);
      // Ce que le serveur a accepté mais qui mérite un regard (une valeur
      // fixée sous un nom qui évoque un secret) : montré, sans rien bloquer.
      const avis = (creee?.avertissements || []).map((a) => String(a).trim()).filter(Boolean);
      if (avis.length) {
        S.setError(state, `Variante créée, à vérifier : ${avis.join(" ")}`);
        render?.();
      }
    },
  });
}
