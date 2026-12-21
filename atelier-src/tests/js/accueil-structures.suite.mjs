// L'accueil sans projet : les structures de départ, puis les dépôts GitHub du compte connecté.

import { installerDom, saisir } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const stockage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage = stockage();
globalThis.sessionStorage = stockage();

import { construireAccueil } from "../../mcp_gateway/atelier/web/js/ui/accueil.js";
import {
  STRUCTURES,
  argumentsDeCreation,
  connecteursDeLaStructure,
  depotsDeLAccueil,
  noteDesConnecteurs,
  refusPourConnecteur,
  sansLesConnecteurs,
  structureDe,
} from "../../mcp_gateway/atelier/web/js/ui/structures-de-depart.js";
import { createState } from "../../mcp_gateway/atelier/web/js/state.js";
import { createAccueilActions, slugCree } from "../../mcp_gateway/atelier/web/js/controllers/accueil.js";

const doc = installerDom();
const GABARITS = ["application", "donnees", "service-mcp", "document", "vide"];

// ── Les structures : des données, que le service sait créer ──────────────
{
  const ids = STRUCTURES.map((s) => s.id);
  egal(new Set(ids).size, ids.length, "chaque structure a son identifiant");
  for (const id of ["onyxia", "application", "artefact", "grist", "qgis", "blender"]) {
    verifier(structureDe(id), `la structure « ${id} » existe`);
  }
  verifier(STRUCTURES.every((s) => GABARITS.includes(s.gabarit)), "chaque gabarit est l'un de ceux que le service connaît");
  verifier(STRUCTURES.every((s) => s.titre && s.aide && s.amorce && s.objectif), "chaque structure se décrit et amorce la conversation");
  verifier(STRUCTURES.every((s) => /[:\s]$/.test(s.amorce)), "une amorce se termine pour être complétée");
  egal(structureDe("inconnue"), null, "une structure inconnue n'existe pas");
  verifier(Object.isFrozen(STRUCTURES), "la liste ne se modifie pas en route");
}

// ── Les connecteurs que la structure suppose ─────────────────────────────
{
  const grist = structureDe("grist");
  egal(connecteursDeLaStructure(grist, {}), { trouves: [], absents: [], connu: false }, "catalogue vide : on ne sait pas");
  egal(
    connecteursDeLaStructure(grist, { "Grist-Cerema": {}, onyxia: {} }),
    { trouves: ["Grist-Cerema"], absents: [], connu: true },
    "le connecteur se retrouve par son mot, quelle que soit la casse",
  );
  egal(connecteursDeLaStructure(grist, { onyxia: {} }).absents, ["grist"], "un connecteur absent est dit");
  egal(noteDesConnecteurs(grist, { onyxia: {} }), "Connecteur Grist à ajouter dans Connecteurs : le projet se crée sans.", "la note le nomme");
  egal(noteDesConnecteurs(grist, { grist: {} }), "", "rien à dire s'il est là");
  egal(noteDesConnecteurs(grist, {}), "", "rien à dire si le catalogue n'est pas lu");
  egal(noteDesConnecteurs(structureDe("artefact"), { onyxia: {} }), "", "une structure sans connecteur n'en demande pas");

  egal(
    argumentsDeCreation(grist, "Mon widget", { "grist-prod": {} }),
    { titre: "Mon widget", objectif: grist.objectif, gabarit: "application", connecteurs: ["grist-prod"] },
    "la création lie le connecteur du catalogue",
  );
  egal(argumentsDeCreation(grist, "Mon widget", { onyxia: {} }).connecteurs, undefined, "un connecteur absent n'est pas demandé");
  egal(argumentsDeCreation(grist, "W", {}).connecteurs, ["grist"], "catalogue non lu : on demande, le service tranchera");
  egal(argumentsDeCreation(structureDe("artefact"), "A", {}).connecteurs, undefined, "sans connecteur, la clé n'est pas envoyée");
  verifier(refusPourConnecteur(new Error("connecteurs absents du catalogue : grist. Disponibles : onyxia")), "le refus du service est reconnu");
  verifier(!refusPourConnecteur(new Error("autre chose")), "un autre refus n'est pas pris pour celui-là");
  egal(sansLesConnecteurs({ titre: "T", connecteurs: ["x"] }), { titre: "T" }, "sans la liste des connecteurs");
}

// ── Les dépôts montrés d'abord ───────────────────────────────────────────
{
  const depots = [
    { nom: "o/un", description: "Atlas" },
    { nom: "o/deux", archive: true },
    { nom: "o/trois" }, { nom: "o/quatre" }, { nom: "o/cinq" }, { nom: "o/six" }, { nom: "o/sept" },
  ];
  const r = depotsDeLAccueil(depots, "");
  egal(r.visibles.length, 5, "cinq dépôts au plus");
  egal(r.masques, 1, "les autres sont comptés");
  verifier(!r.visibles.some((d) => d.nom === "o/deux"), "un dépôt archivé n'est pas proposé");
  egal(depotsDeLAccueil(depots, "atlas").visibles.map((d) => d.nom), ["o/un"], "la recherche cherche aussi dans la description");
  egal(depotsDeLAccueil(null, "").total, 0, "pas de liste : rien");
}

// ── L'accueil sans projet : structures, GitHub ───────────────────────────
function accueil(extra = {}) {
  const partis = [];
  const a = construireAccueil({
    projets: [], valeur: "", remplir: () => {}, structures: STRUCTURES, serveurs: {},
    partirDe: (s) => partis.push(s.id), doc, ...extra,
  });
  return { a, partis };
}
{
  const { a, partis } = accueil();
  const cartes = a.querySelectorAll(".accueil-structure");
  egal(cartes.length, STRUCTURES.length, "une carte par structure");
  verifier(cartes.every((c) => c.type === "button"), "chaque carte est un bouton");
  verifier(a.textContent.includes("Projet sur un pod Onyxia"), "la carte Onyxia se lit");
  verifier(!a.textContent.includes("Trouve la cause de ce bug"), "les départs génériques ont disparu");
  cartes[0].click();
  egal(partis, ["onyxia"], "un clic dit quelle structure on choisit");
  verifier(a.querySelector(".accueil-github") === null, "sans état GitHub, pas de section dépôts");
  verifier(a.querySelector("h3").id === "accueil-structures-titre", "la section a son titre relié");
}
{
  const { a } = accueil({ serveurs: { onyxia: {} } });
  const grist = a.querySelectorAll(".accueil-structure").find((c) => c.dataset.structure === "grist");
  verifier(grist.textContent.includes("Connecteur Grist à ajouter"), "la carte dit qu'il manque un connecteur");
  const onyxia = a.querySelectorAll(".accueil-structure").find((c) => c.dataset.structure === "onyxia");
  verifier(!onyxia.textContent.includes("à ajouter"), "et ne le dit pas quand il est là");
}
{
  const { a } = accueil({ github: { charge: false, enCours: true } });
  verifier(a.textContent.includes("Lecture de vos dépôts"), "pendant la lecture, il le dit");
}
{
  let reglages = 0;
  const { a } = accueil({ github: { charge: true, connecte: false, depots: [] }, ouvrirReglages: () => reglages++ });
  verifier(a.textContent.includes("Connectez votre compte GitHub"), "non connecté, il invite à connecter");
  const b = a.querySelectorAll("button").find((x) => x.textContent === "Connecter GitHub");
  b.click();
  egal(reglages, 1, "le bouton mène aux réglages");
}
{
  const ouverts = [];
  const choisis = [];
  const cherches = [];
  const depots = [
    { nom: "moi/atlas", prive: true, description: "Atlas des écoles", maj: "2020-01-01T00:00:00Z" },
    { nom: "moi/bati", prive: false, projet: "bati" },
    { nom: "moi/autre" },
  ];
  const github = { charge: true, connecte: true, depots, recherche: "", ouverture: "" };
  const { a } = accueil({
    github, ouvrirDepot: (n) => ouverts.push(n), choisir: (s) => choisis.push(s), chercherDepot: (t) => cherches.push(t),
  });
  const lignes = a.querySelectorAll(".accueil-depot");
  egal(lignes.length, 3, "les dépôts sont listés");
  verifier(lignes[0].textContent.includes("privé"), "le dépôt privé le dit en toutes lettres");
  verifier(lignes[1].textContent.includes("public"), "le dépôt public aussi");
  verifier(lignes[0].textContent.includes("dernière activité"), "la dernière activité est donnée");
  const ouvrir = lignes[0].querySelectorAll("button")[0];
  egal(ouvrir.textContent, "Ouvrir comme projet", "un dépôt neuf s'ouvre comme projet");
  ouvrir.click();
  egal(ouverts, ["moi/atlas"], "le clic ouvre ce dépôt");
  const reprendre = lignes[1].querySelectorAll("button")[0];
  verifier(reprendre.textContent.includes("« bati »"), "un dépôt déjà ouvert propose de reprendre son projet");
  reprendre.click();
  egal(choisis, ["bati"], "reprendre choisit le projet");
  const champ = a.querySelector("input");
  egal(champ.type, "search", "un champ de recherche");
  verifier(champ.getAttribute("aria-label"), "le champ a son libellé");
  github.recherche = "atlas";
  saisir(champ, "atlas");
  egal(cherches, ["atlas"], "la recherche est dite au contrôleur");
}
{
  const github = { charge: true, connecte: true, depots: [{ nom: "moi/a" }], recherche: "", ouverture: "moi/a" };
  const { a } = accueil({ github });
  const b = a.querySelector(".accueil-depot").querySelectorAll("button")[0];
  verifier(b.disabled && b.textContent === "Ouverture…", "pendant l'ouverture, le bouton le dit et se bloque");
}
{
  const github = { charge: true, connecte: true, depots: [{ nom: "moi/a" }], erreur: "GitHub ne répond pas" };
  const { a } = accueil({ github });
  const alerte = a.querySelectorAll("p").find((p) => p.textContent === "GitHub ne répond pas");
  egal(alerte?.getAttribute("role"), "alert", "une erreur de lecture est annoncée");
}
{
  const { a } = accueil({ github: { charge: true, connecte: true, depots: [], recherche: "" } });
  verifier(a.textContent.includes("Aucun dépôt dans ce compte."), "un compte sans dépôt le dit");
}
{
  // Avec un projet choisi : les départs d'un projet, plus de structures.
  const { a } = accueil({ projets: [{ slug: "a", title: "Atlas" }], valeur: "a", github: { charge: true, connecte: true, depots: [] } });
  verifier(a.querySelector(".accueil-structure") === null, "dans un projet, pas de structures");
  verifier(a.querySelector(".accueil-github") === null, "ni de dépôts");
  verifier(a.querySelectorAll(".accueil-depart").length > 0, "mais les départs d'un projet");
  const b = accueil({ projets: [{ slug: "a", title: "Atlas" }], valeur: "a", sansDeparts: true }).a;
  egal(b.querySelectorAll(".accueil-depart").length, 0, "le premier message déjà prêt : aucun autre départ");
}
{
  const { a } = accueil({ note: "Connecteur Grist absent.", erreur: "Échec" });
  egal(a.querySelectorAll("p").find((p) => p.textContent === "Échec").getAttribute("role"), "alert", "l'erreur est annoncée");
  egal(a.querySelectorAll("p").find((p) => p.textContent === "Connecteur Grist absent.").getAttribute("role"), "status", "la note l'est poliment");
}

// ── Le contrôleur : partir d'une structure ───────────────────────────────
function controleur({ api, state, github = {} } = {}) {
  const dit = [];
  const fenetres = [];
  const remplis = [];
  const st = Object.assign(createState(), {
    token: "t", projects: [], mcpServers: { onyxia: {}, "grist-prod": {} }, sessions: [], messages: [],
    reglages: null, ...state,
  });
  const c = createAccueilActions({
    state: st,
    render: () => dit.push("render"),
    writeQuery: () => dit.push("query"),
    api,
    github: { charger: async () => { dit.push("github"); }, ouvrir: async (n) => dit.push(`ouvrir ${n}`), ...github },
    ouvrirReglages: () => dit.push("reglages"),
    ouvrirFenetre: (_s, f) => fenetres.push(f),
    relire: async () => { st.projects = [...st.projects, ...(state?.apresCreation || [])]; },
    apres: (f) => remplis.push(f),
  });
  return { c, st, dit, fenetres, remplis };
}

{
  const { c, dit } = controleur({ api: {} });
  const d = c.donnees();
  egal(d.structures.length, STRUCTURES.length, "le contrôleur donne les structures");
  c.donnees();
  egal(dit.filter((x) => x === "github").length, 1, "le compte GitHub n'est lu qu'une fois par connexion");
  c.ouvrirDepot("moi/a");
  verifier(dit.includes("ouvrir moi/a"), "ouvrir un dépôt passe par la commande de Réglages");
  c.ouvrirReglages();
  verifier(dit.includes("reglages"), "mène aux réglages");
}
{
  egal(slugCree({ resultat: { projet: "p" } }), "p", "le slug se lit dans le résultat");
  egal(slugCree({ resultat: { charge: { projet: "q" } } }), "q", "ou dans la charge");
  egal(slugCree({}), "", "ou reste vide");
}
{
  // Création réussie : le projet est lié au connecteur, choisi, et l'amorce part dans le champ.
  const appels = [];
  const api = { executerCommande: async (nom, args) => { appels.push([nom, args]); return { statut: "fait", resultat: { projet: "mon-widget" } }; } };
  const { c, st, fenetres } = controleur({ api });
  c.partirDe(structureDe("grist"));
  egal(fenetres.length, 1, "une fenêtre demande le nom");
  egal(fenetres[0].title, "Widget Grist", "elle porte le nom de la structure");
  egal(fenetres[0].fields[0].name, "nom", "elle demande le nom du projet");
  let refus = "";
  try { await fenetres[0].onSubmit({ nom: "   " }); } catch (e) { refus = e.message; }
  egal(refus, "Donnez un nom au projet.", "un nom vide est refusé avant tout appel");
  egal(appels.length, 0, "rien n'est créé");
  st.projects = [{ slug: "x", title: "Doublon" }];
  refus = "";
  try { await fenetres[0].onSubmit({ nom: "doublon" }); } catch (e) { refus = e.message; }
  verifier(refus.includes("porte déjà ce nom"), "un nom pris est refusé");
  egal(appels.length, 0, "et rien n'est créé non plus");
}
{
  // Création réussie : projet choisi, connecteur lié, amorce prête dans le champ, rien d'envoyé.
  const appels = [];
  const api = { executerCommande: async (nom, args) => { appels.push([nom, args]); return { statut: "fait", resultat: { projet: "mon-widget" } }; } };
  const { c, st, fenetres, remplis } = controleur({ api });
  c.partirDe(structureDe("grist"));
  await fenetres[0].onSubmit({ nom: "  Mon   widget " });
  egal(appels.length, 1, "un seul appel de création");
  egal(appels[0][0], "atelier_projet_creer", "c'est la commande de l'Assistant");
  egal(appels[0][1].titre, "Mon widget", "le nom est nettoyé");
  egal(appels[0][1].connecteurs, ["grist-prod"], "le connecteur du catalogue est lié");
  egal(st.slug, "mon-widget", "le projet créé est ouvert");
  egal(st.pendingProjectSlug, "mon-widget", "la prochaine conversation y ira");
  egal(c.donnees().note, "", "rien à signaler");
  egal(remplis.length, 1, "le premier message est planifié");
  egal(c.donnees().sansDeparts, true, "le premier message est prêt : pas d'autres départs");
  c.oublier();
  egal(c.donnees().sansDeparts, false, "changer de projet rend les départs");
}
{
  // Le service refuse le connecteur : le projet se crée sans, et on le dit.
  const appels = [];
  let n = 0;
  const api = {
    executerCommande: async (nom, args) => {
      appels.push(args);
      if (n++ === 0) throw new Error("connecteurs absents du catalogue : grist. Disponibles : onyxia");
      return { statut: "fait", resultat: { projet: "w" } };
    },
  };
  const { c, fenetres, st } = controleur({ api, state: { mcpServers: {} } });
  c.partirDe(structureDe("grist"));
  await fenetres[0].onSubmit({ nom: "W" });
  egal(appels.length, 2, "après le refus, la création est retentée");
  verifier(appels[0].connecteurs && !appels[1].connecteurs, "la seconde tentative est sans connecteur");
  egal(appels[1].gabarit, "application", "le gabarit reste celui de la structure");
  verifier(c.donnees().note.includes("absent du catalogue"), "l'accueil dit que le connecteur manquait");
  egal(st.pendingProjectSlug, "w", "le projet créé est celui de la prochaine conversation");
}
{
  // Un autre refus n'est pas masqué.
  let appels = 0;
  const api = { executerCommande: async () => { appels++; throw new Error("disque plein"); } };
  const { c, fenetres } = controleur({ api });
  c.partirDe(structureDe("artefact"));
  let refus = "";
  try { await fenetres[0].onSubmit({ nom: "A" }); } catch (e) { refus = e.message; }
  egal(refus, "disque plein", "un échec réel remonte à la fenêtre");
  egal(appels, 1, "sans nouvelle tentative");
}

bilan("accueil-structures");
