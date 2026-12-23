// La fiche d'un connecteur, rangée en onglets : Aperçu, Accès, Panneau, Réglages ; et la colonne de gauche réordonnée.

import { cliquer, installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const stockage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage = stockage();
globalThis.sessionStorage = stockage();
globalThis.confirm = () => true;

installerDom();
const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const F = await import("../../mcp_gateway/atelier/web/js/views/fiche-connecteur.js");
const { createConnectorsView } = await import("../../mcp_gateway/atelier/web/js/views/connectors.js");

const SECRET = "VALEUR-TRES-SECRETE-123";
const ENTREE = {
  id: "blender", name: "blender", enabled: true, url: "http://blender:8100/mcp", transport: "http", online: true, tools: 4,
  config: {
    type: "http", url: "http://blender:8100/mcp", headers: { Authorization: `Bearer ${SECRET}`, "X-Cle": SECRET },
    atelier: { vues: [{ nom: "bureau", genre: "bureau", amont: "http://b:6080", titre: "Bureau Blender" }] },
  },
};
const LOCAL = { id: "outil", name: "outil", enabled: true, config: { command: "node", env: { TOKEN: SECRET } } };

// ── Les onglets et les noms accordés ─────────────────────────────────────
{
  egal(F.ONGLETS_CONNECTEUR.map((o) => o.id), ["apercu", "acces", "panneau", "reglages"], "quatre onglets");
  const state = S.createState();
  egal(F.ongletConnecteur(state, "blender"), "apercu", "« Aperçu » d'abord");
  state.connecteurOnglet = { de: "blender", onglet: "acces" };
  egal(F.ongletConnecteur(state, "blender"), "acces", "l'onglet choisi");
  egal(F.ongletConnecteur(state, "autre"), "apercu", "un autre connecteur repart sur « Aperçu »");
  state.connecteurOnglet = { de: "blender", onglet: "n'importe quoi" };
  egal(F.ongletConnecteur(state, "blender"), "apercu", "un onglet inconnu retombe sur « Aperçu »");
  egal(F.champsAccordes(ENTREE), { bloc: "headers", noms: ["Authorization", "X-Cle"] }, "un service distant : des en-têtes, par leur nom");
  egal(F.champsAccordes(LOCAL), { bloc: "env", noms: ["TOKEN"] }, "un serveur local : des variables");
  egal(F.champsAccordes({}), { bloc: "headers", noms: [] }, "rien d'accordé");
  nePorte(JSON.stringify(F.champsAccordes(ENTREE)), SECRET, "jamais une valeur");
}

// ── Les onglets Accès et Réglages ────────────────────────────────────────
{
  const dit = [];
  const actions = {
    accorderSecret: () => dit.push("accorder"), renouvelerSecret: () => dit.push("renouveler"),
    modifierConnecteur: () => dit.push("modifier"), supprimerConnecteur: () => dit.push("supprimer"),
  };
  const acces = F.construireAcces({ entry: ENTREE, actions });
  porte(texte(acces), "Authorization", "l'accès dit où un secret est rangé");
  porte(texte(acces), "valeur non affichée", "et que la valeur ne l'est pas");
  nePorte(texte(acces), SECRET, "aucune valeur à l'écran");
  const b = (n, l) => n.querySelectorAll("button").find((x) => x.textContent === l);
  cliquer(b(acces, "Accorder un secret")); egal(dit.at(-1), "accorder", "Accorder");
  cliquer(b(acces, "Renouveler le secret")); egal(dit.at(-1), "renouveler", "Renouveler");
  porte(texte(F.construireAcces({ entry: { id: "x", config: {} }, actions })), "Aucun secret accordé", "sans secret, il le dit");
  const reg = F.construireReglages({ entry: ENTREE, actions });
  const reglable = document.createElement("div");
  reglable.textContent = "Demander ou exécuter";
  const ordre = F.construireReglages({ entry: ENTREE, actions, avantSupprimer: reglable }).textContent;
  verifier(
    ordre.indexOf("Demander ou exécuter") > 0 && ordre.indexOf("Demander ou exécuter") < ordre.indexOf("Supprimer"),
    "ce qui se regle passe avant la suppression, qui ferme l'onglet",
  );
  cliquer(b(reg, "Modifier l'adresse ou la déclaration")); egal(dit.at(-1), "modifier", "Modifier");
  cliquer(b(reg, "Supprimer ce connecteur")); egal(dit.at(-1), "supprimer", "Supprimer, à part, dans sa zone");
  porte(texte(reg), "Désactiver suffit", "avec l'alternative douce");
  verifier([acces, reg].every((n) => n.querySelectorAll("button").every((x) => x.type === "button")), "aucun bouton n'envoie un formulaire");
}

// ── L'écran ──────────────────────────────────────────────────────────────
function monde(entrees = [ENTREE]) {
  document.body.children.length = 0;
  for (const id of ["connectors-detail-body", "connectors-groups", "mcp-pool-summary"]) {
    const n = document.createElement("div");
    n.id = id;
    document.body.appendChild(n);
  }
  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  state.mcpOverview = { catalog: { personal: entrees, org: [] }, upstream: {}, compositions: [] };
  state.selectedConnectorId = `registry:${entrees[0].id}`;
  state.mcpProfiles = { org: [], custom: [] };
  const appels = [];
  const holder = {
    select: () => {}, toggleMcp: (id, activer) => appels.push(["toggle", id, activer]), deleteMcp: (id) => appels.push(["supprimer", id]),
    accorderSecret: () => appels.push("accorder"), modifierConnecteur: () => appels.push("modifier"),
    profils: { estActif: () => false, selectionner: () => {}, nouveau: () => {} },
  };
  const vue = createConnectorsView({ state, actions: holder });
  return { state, vue, appels, corps: document.getElementById("connectors-detail-body"), groupes: document.getElementById("connectors-groups") };
}
const tabs = (corps) => corps.querySelectorAll("button").filter((b) => b.getAttribute("role") === "tab");
{
  const { state, vue, corps, appels } = monde();
  vue.renderMcp();
  egal(tabs(corps).map((b) => b.textContent.replace(/\d+$/, "")), ["Aperçu", "Accès", "Panneau", "Réglages"], "quatre onglets sur la fiche");
  porte(texte(corps), "Identifiant", "« Aperçu » montre les infos");
  nePorte(texte(corps), "Accorder un secret", "sans les gestes des autres onglets");
  nePorte(texte(corps), "Supprimer ce connecteur", "ni la suppression");
  verifier(corps.querySelectorAll("button").filter((b) => b.getAttribute("role") !== "tab").length === 1, "l'en-tête ne garde qu'un geste : activer ou non");
  cliquer(corps.querySelectorAll("button").find((b) => b.textContent === "Désactiver"));
  egal(appels.at(-1), ["toggle", "blender", false], "Désactiver");
  porte(tabs(corps)[2].getAttribute("aria-label") || "", ", 1", "« Panneau » dit combien de vues il a");

  cliquer(tabs(corps)[1]);
  egal(state.connecteurOnglet, { de: "blender", onglet: "acces" }, "un clic ouvre « Accès »");
  porte(texte(corps), "Secrets accordés", "il se montre");
  nePorte(texte(corps), "Identifiant", "à la place de l'aperçu");
  nePorte(texte(corps), SECRET, "sans valeur");
  cliquer(tabs(corps)[2]);
  porte(texte(corps), "Bureau Blender", "« Panneau » montre les vues");
  cliquer(tabs(corps)[3]);
  cliquer(corps.querySelectorAll("button").find((b) => b.textContent === "Supprimer ce connecteur"));
  egal(appels.at(-1), ["supprimer", "blender"], "supprimer depuis « Réglages », après confirmation");
  egal(corps.querySelector("#panneau-connecteur").getAttribute("aria-labelledby"), "onglet-connecteur-reglages", "le panneau est relié à son onglet");
}
{
  // Un connecteur du socle n'a pas d'onglets : sa fiche reste simple.
  const { vue, corps } = monde([{ id: "org-x", name: "org-x", config: {} }]);
  vue.renderMcp();
  verifier(tabs(corps).length === 4, "un connecteur du registre a ses onglets");
}
{
  // La colonne de gauche : ce que la personne a branché d'abord, le socle de l'Atelier en dernier et replié.
  const { vue, groupes } = monde();
  vue.renderMcp();
  const titres = groupes.querySelectorAll("details").map((d) => d.children[0].textContent);
  const iMiens = titres.indexOf("Mes connecteurs");
  const iSocle = titres.indexOf("Connecteurs de l’Atelier");
  verifier(iMiens >= 0 && iSocle > iMiens, "« Mes connecteurs » avant le socle de l'Atelier");
  verifier(titres.indexOf("Créer ses outils") > iMiens && titres.indexOf("Créer ses outils") < iSocle, "les outils sur mesure entre les deux");
  const socle = groupes.querySelectorAll("details")[iSocle];
  verifier(!socle.open, "le socle est replié par défaut");
  verifier(groupes.querySelectorAll("details")[iMiens].open, "« Mes connecteurs » est ouvert");
}

bilan("fiche-connecteur");
