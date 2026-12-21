/**
 * Les structures de départ d'un projet, sur l'accueil « Par où commencer ? ».
 *
 * Les départs génériques (« Explore ce projet… ») ne disaient rien de ce que
 * l'Atelier sait faire. Une structure est un projet qu'on sait déjà cadrer :
 * son gabarit (`atelier_projet_creer`), les connecteurs qu'il suppose, et un
 * premier message qui dit à l'agent ce qu'on attend. Choisir une structure
 * demande le nom du projet, le crée, puis laisse le premier message prêt dans
 * le champ : rien ne part sans que la personne l'ait lu.
 *
 * Il n'y a que cinq gabarits côté service (application, donnees, service-mcp,
 * document, vide). Grist, QGIS et Blender n'ont pas le leur : ils prennent le
 * plus proche et leur connecteur, et c'est le premier message qui oriente
 * l'agent. Fonctions pures.
 */

/**
 * `connecteurs` : les mots qui reconnaissent le connecteur dans le catalogue
 * (le nom d'un connecteur déclaré peut être « QGIS » ou « qgis-bureau »).
 */
export const STRUCTURES = Object.freeze([
  {
    id: "onyxia",
    titre: "Projet sur un pod Onyxia",
    aide: "Un service ou un calcul qui tourne sur votre pod, avec son déploiement.",
    icone: "serveur",
    gabarit: "application",
    connecteurs: ["onyxia"],
    objectif: "Un projet déployé sur un pod Onyxia.",
    amorce:
      "Ce projet doit tourner sur un pod Onyxia. Propose la structure du projet et son déploiement (démarrage, port, ressources, volume), puis prépare-le : ",
  },
  {
    id: "application",
    titre: "Application intégrée",
    aide: "Une application servie derrière l'Atelier, avec son interface dans le panneau.",
    icone: "panneau",
    gabarit: "application",
    connecteurs: [],
    objectif: "Une application servie derrière l'Atelier.",
    amorce:
      "Crée une application intégrée à l'Atelier : un serveur qui démarre, une interface, son artefact.json pour que je l'ouvre dans le panneau. Elle doit : ",
  },
  {
    id: "artefact",
    titre: "Artefact",
    aide: "Une page ou un rapport autonome, que je regarde dans le panneau.",
    icone: "fichier",
    gabarit: "document",
    connecteurs: [],
    objectif: "Une page autonome montrée dans le panneau.",
    amorce: "Crée un artefact : une page autonome, sans serveur, que tu me montres dans le panneau. Elle doit présenter : ",
  },
  {
    id: "grist",
    titre: "Widget Grist",
    aide: "Un widget qui lit et écrit dans vos tables Grist.",
    icone: "livre",
    gabarit: "application",
    connecteurs: ["grist"],
    objectif: "Un widget pour des tables Grist.",
    amorce:
      "Crée un widget Grist : regarde d'abord les tables et les colonnes concernées avec le connecteur Grist, puis construis le widget. Il doit : ",
  },
  {
    id: "qgis",
    titre: "Projet QGIS",
    aide: "Cartes et données géographiques, avec le bureau QGIS.",
    icone: "globe",
    gabarit: "donnees",
    connecteurs: ["qgis"],
    objectif: "Un projet de cartographie dans QGIS.",
    amorce:
      "Ouvre un projet QGIS : liste les couches et les données dont on dispose, puis prépare la carte. Je veux : ",
  },
  {
    id: "blender",
    titre: "Projet Blender",
    aide: "Modélisation et rendu 3D, avec le bureau Blender.",
    icone: "cube",
    gabarit: "vide",
    connecteurs: ["blender"],
    objectif: "Un projet de modélisation 3D dans Blender.",
    amorce: "Ouvre un projet Blender : prépare la scène et dis-moi ce que tu y mets, puis modélise. Je veux : ",
  },
]);

/** La structure d'un identifiant, ou null. */
export function structureDe(id) {
  return STRUCTURES.find((s) => s.id === id) || null;
}

/**
 * Les connecteurs d'une structure, retrouvés parmi ceux du catalogue.
 *
 * @param {object} structure
 * @param {Record<string, unknown> | null | undefined} serveurs les connecteurs connus (clés = noms)
 * @returns {{ trouves: string[], absents: string[], connu: boolean }}
 *   `connu` faux : le catalogue n'a pas été lu, on ne sait pas.
 */
export function connecteursDeLaStructure(structure, serveurs) {
  const noms = Object.keys(serveurs || {});
  if (!noms.length) return { trouves: [], absents: [], connu: false };
  const trouves = [];
  const absents = [];
  for (const mot of structure?.connecteurs || []) {
    const nom = noms.find((n) => n.toLowerCase().includes(mot));
    if (nom) trouves.push(nom);
    else absents.push(mot);
  }
  return { trouves, absents, connu: true };
}

/**
 * Les arguments de `atelier_projet_creer` pour une structure et un nom.
 * Sans catalogue lu, on demande les connecteurs par leur mot : le service
 * refusera ceux qu'il ne connaît pas (voir `sansLesAbsents`).
 */
export function argumentsDeCreation(structure, titre, serveurs) {
  const { trouves, connu } = connecteursDeLaStructure(structure, serveurs);
  const connecteurs = connu ? trouves : structure.connecteurs;
  const args = { titre, objectif: structure.objectif, gabarit: structure.gabarit };
  if (connecteurs.length) args.connecteurs = [...connecteurs];
  return args;
}

/** Le service refuse un connecteur qu'il ne connaît pas : le projet se crée alors sans. */
export function refusPourConnecteur(erreur) {
  return /connecteurs absents du catalogue/i.test(String(erreur?.message || erreur || ""));
}

/** Les mêmes arguments, sans la liste des connecteurs. */
export function sansLesConnecteurs(args) {
  const { connecteurs, ...reste } = args;
  return reste;
}

/**
 * Ce qu'on dit de ses connecteurs avant de créer : rien s'ils sont là (ou si
 * la structure n'en suppose aucun), une phrase s'il en manque.
 */
export function noteDesConnecteurs(structure, serveurs) {
  const { absents, connu } = connecteursDeLaStructure(structure, serveurs);
  if (!connu || !absents.length) return "";
  const noms = absents.map((m) => m.charAt(0).toUpperCase() + m.slice(1)).join(", ");
  return `Connecteur ${noms} à ajouter dans Connecteurs : le projet se crée sans.`;
}

// ── Les dépôts GitHub proposés sur l'accueil ───────────────────────────────

/** Les dépôts montrés d'abord : les plus récents, ou ceux qui contiennent la recherche. */
export function depotsDeLAccueil(depots, recherche, max = 5) {
  const q = String(recherche || "").trim().toLowerCase();
  const tous = (Array.isArray(depots) ? depots : []).filter(
    (d) => !d.archive && (!q || String(d.nom || "").toLowerCase().includes(q) || String(d.description || "").toLowerCase().includes(q)),
  );
  return { visibles: tous.slice(0, max), masques: Math.max(0, tous.length - max), total: tous.length };
}
