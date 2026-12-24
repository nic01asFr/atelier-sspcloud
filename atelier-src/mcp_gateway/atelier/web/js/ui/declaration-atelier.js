/**
 * La déclaration de l'Atelier d'un connecteur, sans écrire de JSON.
 *
 * Un connecteur dit à l'Atelier ce qu'il a à montrer dans le panneau : des **vues** (un bureau, une page web
 * du service) et, pour un bureau qui travaille par projet, l'**échange de fichiers** (clé `atelier` de son
 * entrée, voir `docs/vision/apps-bureau-contrat.md`). Cette clé s'écrivait à la main, en JSON, dans une
 * zone de texte. Ce module la lit et la reconstruit à partir de formulaires : une vue à la fois, un jeton
 * choisi parmi des cas courants, jamais une valeur de secret (on n'y désigne qu'un nom).
 *
 * Fonctions pures. Les clés qu'on ne gère pas (une vue écrite à la main avec un champ de plus) sont
 * conservées telles quelles ; la validation finale reste celle du service, dont le refus se lit dans la fenêtre.
 */

export const GENRES = Object.freeze([
  { value: "bureau", label: "Bureau : un bureau distant que l'on voit et pilote" },
  { value: "application", label: "Page web : l'interface du service" },
]);

const POSE_ENTETE = "entete:Authorization";

/** Les façons courantes de donner son jeton au service ; la dernière laisse tout écrire. */
export const JETONS = Object.freeze([
  { value: "aucun", label: "Aucun : le service n'en demande pas" },
  { value: "entete", label: "Le jeton déjà dans l'en-tête Authorization du connecteur (Bearer)" },
  { value: "secret-bearer", label: "Un jeton rangé dans un secret (Bearer)" },
  { value: "basic", label: "Un identifiant:mot de passe rangé dans un secret (Basic)" },
  { value: "cookie", label: "Un jeton rangé dans un secret, posé en cookie" },
  { value: "autre", label: "Autre (avancé)" },
]);

const NOM_DE_VUE = /^[a-z0-9][a-z0-9_-]{0,39}$/;
const NOM_TECHNIQUE = /^[A-Za-z0-9_.-]{1,64}$/;

/** Le nom de secret que l'Atelier propose : `<connecteur>-<vue>`, comme pour un descripteur. */
export function secretParDefaut(connecteur, vue) {
  return `${connecteur}-${vue || "vue"}`;
}

function objet(v) {
  return v && typeof v === "object" && !Array.isArray(v) ? v : null;
}

/** Ce que la clé `atelier` contient : ses vues, son échange par projet, et le reste, gardé. */
export function lireLaDeclaration(atelier) {
  const a = objet(atelier) || {};
  const { vues, projets, ...autres } = a;
  return {
    vues: Array.isArray(vues) ? vues.filter((v) => objet(v)) : [],
    projets: objet(projets),
    autres,
  };
}

/** La clé `atelier` à envoyer, ou `null` quand il ne reste plus rien (la déclaration est alors retirée). */
export function composerLaDeclaration({ vues = [], projets = null, autres = {} } = {}) {
  const cle = { ...autres };
  if (vues.length) cle.vues = vues;
  if (projets) cle.projets = projets;
  return Object.keys(cle).length ? cle : null;
}

/** La déclaration avec cette vue ajoutée ou, si `ancienNom` la nomme, remplacée à sa place. */
export function avecLaVue(atelier, vue, ancienNom = "") {
  const d = lireLaDeclaration(atelier);
  const prise = d.vues.some((v) => v.nom === vue.nom && v.nom !== ancienNom);
  if (prise) throw new Error(`Une vue s'appelle déjà « ${vue.nom} » : choisissez un autre nom.`);
  const i = ancienNom ? d.vues.findIndex((v) => v.nom === ancienNom) : -1;
  const vues = [...d.vues];
  if (i < 0) vues.push(vue);
  else vues[i] = vue;
  return composerLaDeclaration({ ...d, vues });
}

/** La déclaration sans cette vue. */
export function sansLaVue(atelier, nom) {
  const d = lireLaDeclaration(atelier);
  return composerLaDeclaration({ ...d, vues: d.vues.filter((v) => v.nom !== nom) });
}

/** La déclaration avec cet échange de fichiers par projet (ou sans, si `projets` est null). */
export function avecLEchange(atelier, projets) {
  const d = lireLaDeclaration(atelier);
  return composerLaDeclaration({ ...d, projets: projets || null });
}

// ── Le jeton ─────────────────────────────────────────────────────────────

/** Le formulaire de jeton d'une vue déjà déclarée : quel cas courant, et ses valeurs. */
export function jetonVersFormulaire(jeton, connecteur, vue) {
  const j = objet(jeton);
  if (!j) return { jeton: "aucun" };
  const depuis = String(j.depuis || "");
  const pose = String(j.pose || "");
  const schema = String(j.schema || "");
  const secret = depuis.startsWith("secret:") ? depuis.slice("secret:".length) : "";
  if (depuis === POSE_ENTETE && pose === POSE_ENTETE && (!schema || schema === "bearer")) return { jeton: "entete" };
  if (secret && pose === POSE_ENTETE && schema === "basic") return { jeton: "basic", secret };
  if (secret && pose === POSE_ENTETE && (!schema || schema === "bearer")) return { jeton: "secret-bearer", secret };
  if (secret && pose.startsWith("cookie:") && !schema) return { jeton: "cookie", secret, cookie: pose.slice("cookie:".length) };
  return { jeton: "autre", jeton_depuis: depuis, jeton_pose: pose, jeton_schema: schema, secret: secret || secretParDefaut(connecteur, vue) };
}

/**
 * Le jeton que le formulaire décrit, ou `undefined` pour « aucun » ; lève avec une phrase si un champ manque.
 *
 * @param {Record<string, string>} data
 * @param {{ connecteur: string, vue: string }} ctx
 */
export function jetonDepuisFormulaire(data, { connecteur, vue }) {
  const cas = String(data?.jeton || "aucun");
  if (cas === "aucun") return undefined;
  if (cas === "entete") return { depuis: POSE_ENTETE, pose: POSE_ENTETE };
  const secret = String(data?.secret || "").trim() || secretParDefaut(connecteur, vue);
  if (cas === "autre") {
    const depuis = String(data?.jeton_depuis || "").trim();
    const pose = String(data?.jeton_pose || "").trim();
    if (!depuis || !pose) throw new Error("Jeton : dites d'où il vient et où le poser.");
    const jeton = { depuis, pose };
    const schema = String(data?.jeton_schema || "").trim();
    if (schema) jeton.schema = schema;
    return jeton;
  }
  if (!NOM_TECHNIQUE.test(secret)) throw new Error("Le nom du secret : lettres, chiffres, point, tiret et soulignement.");
  if (cas === "secret-bearer") return { depuis: `secret:${secret}`, pose: POSE_ENTETE, schema: "bearer" };
  if (cas === "basic") return { depuis: `secret:${secret}`, pose: POSE_ENTETE, schema: "basic" };
  if (cas === "cookie") {
    const cookie = String(data?.cookie || "").trim();
    if (!NOM_TECHNIQUE.test(cookie)) throw new Error("Le nom du cookie : lettres, chiffres, point, tiret et soulignement.");
    return { depuis: `secret:${secret}`, pose: `cookie:${cookie}` };
  }
  throw new Error("Jeton : choisissez l'un des cas proposés.");
}

/** Le jeton, dit en mots pour une fiche : jamais une valeur, seulement d'où il vient. */
export function jetonEnMots(jeton) {
  const j = objet(jeton);
  if (!j) return "aucun";
  const f = jetonVersFormulaire(j, "", "");
  if (f.jeton === "entete") return "l'en-tête Authorization du connecteur";
  if (f.jeton === "secret-bearer") return `secret « ${f.secret} » (Bearer)`;
  if (f.jeton === "basic") return `secret « ${f.secret} » (identifiant:mot de passe)`;
  if (f.jeton === "cookie") return `secret « ${f.secret} », posé en cookie « ${f.cookie} »`;
  return "personnalisé";
}

/** Les champs de jeton, communs à une vue et à l'échange par projet. */
function champsDeJeton(formulaire, connecteur, vue) {
  const valeur = (k, defaut = "") => (formulaire[k] !== undefined ? formulaire[k] : defaut);
  return [
    {
      name: "jeton", label: "Jeton du service", type: "select", full: true, value: valeur("jeton", "aucun"),
      options: JETONS.map((o) => ({ ...o })),
      hint: "On ne saisit jamais la valeur : on dit d'où elle vient. Un secret se range dans Réglages, « Secrets », pour les bureaux et applications.",
    },
    {
      name: "secret", label: "Nom du secret", type: "text", full: true, value: valeur("secret"),
      placeholder: vue ? secretParDefaut(connecteur, vue) : `${connecteur}-nom-de-la-vue`,
      showWhen: { name: "jeton", values: ["secret-bearer", "basic", "cookie", "autre"] },
      hint: "Le fichier rangé pour les bureaux et applications. Vide : le nom du connecteur suivi de celui de la vue.",
    },
    {
      name: "cookie", label: "Nom du cookie", type: "text", full: true, value: valeur("cookie"),
      showWhen: { name: "jeton", value: "cookie" }, placeholder: "blender_token",
    },
    {
      name: "jeton_depuis", label: "Le jeton vient de", type: "text", full: true, value: valeur("jeton_depuis"),
      showWhen: { name: "jeton", value: "autre" }, placeholder: "entete:Authorization ou secret:nom",
    },
    {
      name: "jeton_pose", label: "Où le poser", type: "text", full: true, value: valeur("jeton_pose"),
      showWhen: { name: "jeton", value: "autre" }, placeholder: "cookie:nom, entete:Nom ou requete:nom",
    },
    {
      name: "jeton_schema", label: "Forme de la valeur", type: "text", full: true, value: valeur("jeton_schema"),
      showWhen: { name: "jeton", value: "autre" }, placeholder: "bearer, basic ou brut (facultatif)",
    },
  ];
}

// ── Une vue ──────────────────────────────────────────────────────────────

/**
 * Les champs de la fenêtre d'une vue.
 *
 * @param {string} connecteur
 * @param {object | null} [vue] la vue à modifier ; null : une nouvelle
 */
export function champsDeVue(connecteur, vue = null) {
  const v = vue || {};
  const genre = v.genre || "bureau";
  return [
    {
      name: "nom", label: "Nom de la vue", type: "text", required: true, full: true, value: v.nom || "",
      placeholder: "bureau", hint: "Un mot en minuscules (lettres, chiffres, tiret) : bureau, canvas, editeur.",
    },
    { name: "genre", label: "Ce que c'est", type: "select", full: true, value: genre, options: GENRES.map((o) => ({ ...o })) },
    {
      name: "titre", label: "Titre dans le panneau", type: "text", full: true, value: v.titre || "",
      placeholder: `Bureau ${connecteur}`, hint: "Facultatif : sans titre, le panneau dit « connecteur : vue ».",
    },
    {
      name: "amont", label: "Adresse du service", type: "text", required: true, full: true, value: v.amont || "",
      placeholder: "http://nom-du-service:6080",
      hint: "L'adresse interne du service dans le namespace, qui s'arrête au port. Jamais l'adresse de ce pod.",
    },
    {
      name: "vnc", label: "Chemin du flux du bureau", type: "text", full: true, value: v.vnc || "",
      placeholder: "/websockify", showWhen: { name: "genre", value: "bureau" },
      hint: "Facultatif : /websockify par défaut.",
    },
    {
      name: "accueil", label: "Page d'accueil du service", type: "text", full: true, value: v.accueil || "",
      placeholder: "/", showWhen: { name: "genre", value: "application" },
      hint: "Le chemin de la page à ouvrir. Facultatif : / par défaut.",
    },
    {
      name: "portee", label: "Qui s'en sert", type: "select", full: true, value: v.par_projet ? "projet" : "commun",
      showWhen: { name: "genre", value: "bureau" },
      options: [
        { value: "commun", label: "Un seul bureau, commun à tous les projets" },
        { value: "projet", label: "Un bureau par projet" },
      ],
    },
    {
      name: "chemin", label: "Chemin envoyé au service", type: "select", full: true, value: v.chemin === "garde" ? "garde" : "retire",
      options: [
        { value: "retire", label: "Sans le préfixe de l'Atelier (le plus courant)" },
        { value: "garde", label: "Avec le préfixe : le service est réglé pour y vivre (comme n8n)" },
      ],
    },
    ...champsDeJeton(jetonVersFormulaire(v.jeton, connecteur, v.nom), connecteur, v.nom),
  ];
}

/**
 * La vue que décrit la fenêtre, prête pour la clé `atelier` ; lève avec une phrase sinon.
 *
 * @param {Record<string, string>} data
 * @param {string} connecteur
 * @param {object | null} [ancienne] la vue d'avant : ses clés qu'on ne gère pas sont gardées
 */
export function vueDepuisFormulaire(data, connecteur, ancienne = null) {
  const nom = String(data?.nom || "").trim();
  if (!NOM_DE_VUE.test(nom)) throw new Error("Le nom de la vue : un mot en minuscules, chiffres ou tiret (40 caractères au plus).");
  const genre = String(data?.genre || "bureau");
  if (!GENRES.some((g) => g.value === genre)) throw new Error("Dites si c'est un bureau ou une page web.");
  const amont = String(data?.amont || "").trim();
  if (!/^https?:\/\/[^/\s]+$/.test(amont.replace(/\/+$/, "")) || /\s/.test(amont)) {
    throw new Error("L'adresse du service ressemble à http://nom-du-service:6080, sans chemin.");
  }
  const geree = new Set(["nom", "genre", "titre", "amont", "vnc", "accueil", "par_projet", "chemin", "jeton"]);
  const reste = {};
  for (const [k, v] of Object.entries(ancienne || {})) if (!geree.has(k)) reste[k] = v;
  const vue = { ...reste, nom, genre };
  const titre = String(data?.titre || "").trim();
  if (titre) vue.titre = titre;
  vue.amont = amont.replace(/\/+$/, "");
  const vnc = String(data?.vnc || "").trim();
  const accueil = String(data?.accueil || "").trim();
  if (genre === "bureau" && vnc) vue.vnc = vnc;
  if (genre === "application" && accueil) vue.accueil = accueil;
  if (String(data?.chemin || "") === "garde") vue.chemin = "garde";
  if (genre === "bureau" && String(data?.portee || "") === "projet") vue.par_projet = true;
  const jeton = jetonDepuisFormulaire(data, { connecteur, vue: nom });
  if (jeton) vue.jeton = jeton;
  return vue;
}

/** Une vue en deux lignes pour sa fiche : ce que c'est, et d'où elle vient. */
export function resumeDeVue(vue) {
  const v = vue || {};
  const genre = v.genre === "application" ? "Page web" : "Bureau";
  const portee = v.genre === "application" ? "" : v.par_projet ? "un par projet" : "commun à tous les projets";
  return {
    titre: v.titre || v.nom || "—",
    marques: [genre, portee].filter(Boolean),
    lignes: [`Service : ${v.amont || "—"}`, `Jeton : ${jetonEnMots(v.jeton)}`],
  };
}

// ── L'échange de fichiers par projet ─────────────────────────────────────

export const SEUIL_PAR_DEFAUT_MO = 50;

export function champsDeLEchange(connecteur, projets = null) {
  const p = projets || {};
  return [
    {
      name: "amont", label: "Adresse du service", type: "text", required: true, full: true, value: p.amont || "",
      placeholder: "http://nom-du-service:8100", hint: "L'adresse interne du service, qui s'arrête au port.",
    },
    {
      name: "echange", label: "Chemin des fichiers d'un projet", type: "text", required: true, full: true,
      value: p.echange || "", placeholder: "/v1/projets/{slug}/fichiers",
      hint: "Le chemin chez le service, avec {slug} une fois : l'Atelier y met le projet.",
    },
    {
      name: "seuil", label: "Fichier lourd à partir de (Mo)", type: "number", full: true,
      value: String(p.lourds_au_dela_mo ?? SEUIL_PAR_DEFAUT_MO),
      hint: "Au-delà, l'échange se fait par un transfert à part plutôt que dans la conversation.",
    },
    ...champsDeJeton(jetonVersFormulaire(p.jeton, connecteur, "projets"), connecteur, "projets"),
  ];
}

/** L'échange que décrit la fenêtre, ou une phrase qui dit ce qui manque. */
export function echangeDepuisFormulaire(data, connecteur, ancien = null) {
  const amont = String(data?.amont || "").trim().replace(/\/+$/, "");
  if (!/^https?:\/\/[^/\s]+$/.test(amont)) throw new Error("L'adresse du service ressemble à http://nom-du-service:8100, sans chemin.");
  const echange = String(data?.echange || "").trim();
  if ((echange.match(/\{slug\}/g) || []).length !== 1 || echange.includes("?") || !echange.startsWith("/")) {
    throw new Error("Le chemin commence par / et contient {slug} une seule fois, par exemple /v1/projets/{slug}/fichiers.");
  }
  const seuil = Number.parseInt(String(data?.seuil || SEUIL_PAR_DEFAUT_MO), 10);
  if (!Number.isFinite(seuil) || seuil < 1) throw new Error("Le seuil des fichiers lourds est un nombre de Mo, au moins 1.");
  const reste = {};
  for (const [k, v] of Object.entries(ancien || {})) if (!["amont", "echange", "lourds_au_dela_mo", "jeton"].includes(k)) reste[k] = v;
  const projets = { ...reste, amont, echange, lourds_au_dela_mo: seuil };
  const jeton = jetonDepuisFormulaire(data, { connecteur, vue: "projets" });
  if (jeton) projets.jeton = jeton;
  return projets;
}
