// Un connecteur réservé aux Assistants, à l'écran : la pastille, le geste dans « Réglages », et le choix d'outils
// d'un agent qui ne le propose pas.

import { cliquer, installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const stockage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage = stockage();
globalThis.sessionStorage = stockage();
installerDom();

const JS = "../../mcp_gateway/atelier/web/js";
const S = await import(`${JS}/state.js`);
const { estReserve } = await import(`${JS}/ui/connecteur-reserve.js`);
const F = await import(`${JS}/views/fiche-connecteur.js`);
const { createConnectorsView } = await import(`${JS}/views/connectors.js`);
const { createAccordsActions } = await import(`${JS}/controllers/accords.js`);
const { renderToolPicker } = await import(`${JS}/ui/tool-picker.js`);
const { phraseDeLEvenement } = await import(`${JS}/views/journal.js`);

const TEL = {
  id: "tel", name: "tel", enabled: true, online: true, tools: 4, url: "http://tel/mcp",
  config: { type: "http", url: "http://tel/mcp", _metadata: { name: "tel", atelier: { reserve: "assistant" } } },
};
const OUVERT = { id: "meteo", name: "meteo", enabled: true, online: true, tools: 1, url: "http://m/mcp", config: { type: "http", url: "http://m/mcp" } };
const bouton = (n, l) => n.querySelectorAll("button").find((b) => b.textContent === l);

// ── La marque ────────────────────────────────────────────────────────────
egal([estReserve(TEL), estReserve(OUVERT), estReserve(null), estReserve({ config: { atelier: { reserve: "assistant" } } })], [true, false, false, false], "la marque se lit au bon endroit");

// ── « Réglages » dit qui s'en sert, et change ────────────────────────────
{
  const dit = [];
  const actions = { reserverConnecteur: (e, v) => dit.push([e.id, v]) };
  const reserve = F.construireReglages({ entry: TEL, actions });
  porte(texte(reserve), "Réservé aux sessions Assistant", "il dit qui s'en sert");
  porte(texte(reserve), "chacune leur tour", "et comment");
  cliquer(bouton(reserve, "Ouvrir aux agents des projets"));
  const ouvert = F.construireReglages({ entry: OUVERT, actions });
  porte(texte(ouvert), "Les agents des projets", "ouvert, il le dit aussi");
  cliquer(bouton(ouvert, "Réserver aux sessions Assistant"));
  egal(dit, [["tel", false], ["meteo", true]], "chaque bouton demande l'autre état");
}

// ── La pastille ──────────────────────────────────────────────────────────
for (const [entree, attendu] of [[TEL, true], [OUVERT, false]]) {
  document.body.children.length = 0;
  for (const id of ["connectors-detail-body", "connectors-groups", "mcp-pool-summary"]) {
    const n = document.createElement("div");
    n.id = id;
    document.body.appendChild(n);
  }
  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  state.mcpOverview = { catalog: { personal: [entree], org: [] }, upstream: {}, compositions: [] };
  state.selectedConnectorId = `registry:${entree.id}`;
  state.mcpProfiles = { org: [], custom: [] };
  const vue = createConnectorsView({ state, actions: { select: () => {}, profils: { estActif: () => false, selectionner: () => {}, nouveau: () => {} } } });
  vue.renderMcp();
  const fiche = texte(document.getElementById("connectors-detail-body"));
  const liste = texte(document.getElementById("connectors-groups"));
  egal([fiche.includes("Réservé aux Assistants"), liste.includes("Réservé aux Assistants")], [attendu, attendu], `pastille de ${entree.id}, sur la fiche et dans la liste`);
}

// ── Le geste ─────────────────────────────────────────────────────────────
{
  const state = S.createState();
  state.token = "session";
  const appels = [];
  let ouverte = null;
  let relu = 0;
  const api = { executerCommande: async (nom, args) => { appels.push([nom, args]); return { resultat: { avertissement: "des agents ont pu lire son secret" } }; } };
  const accords = createAccordsActions({ state, api, render: () => {}, openModal: (_s, o) => (ouverte = o), apresConnecteur: async () => { relu += 1; } });
  accords.reserverConnecteur(OUVERT, true);
  egal(appels, [], "rien ne part avant l'accord");
  porte(ouverte.title, "meteo", "la fenêtre nomme le connecteur");
  porte(ouverte.lead, "ne le recevront plus", "et dit ce que perdent les projets");
  porte(ouverte.lead, "des agents ont pu le lire", "avant le geste, elle dit de changer un secret déjà distribué");
  await ouverte.onSubmit({});
  egal(appels, [["atelier_connecteur_modifier", { nom: "meteo", reserve_assistant: true }]], "réserver");
  egal(relu, 1, "les connecteurs se relisent");
  porte(String(state.error || ""), "ont pu lire son secret", "l'avertissement se voit");
  accords.reserverConnecteur(TEL, false);
  porte(ouverte.lead, "pourront lire son secret", "rouvrir dit ce que cela expose");
  await ouverte.onSubmit({});
  egal(appels.at(-1), ["atelier_connecteur_modifier", { nom: "tel", reserve_assistant: false }], "rouvrir");
}

// ── Le choix d'outils d'un agent ─────────────────────────────────────────
{
  const outils = (id) => ({ key: `registry:${id}`, label: id, group: "Mes connecteurs", count: 1, tools: [{ name: `${id}__a`, short: "a", description: "" }] });
  const vu = texte(renderToolPicker({ builtins: [], catalog: { personal: [TEL, OUVERT], org: [] }, toolsByService: [outils("tel"), outils("meteo")], selection: new Set() }));
  porte(vu, "meteo", "un connecteur ouvert se choisit");
  nePorte(vu, "tel", "un connecteur réservé ne se propose pas : l'agent ne le recevrait jamais");
  const sansOutils = texte(renderToolPicker({ builtins: [], catalog: { personal: [TEL, OUVERT], org: [] }, toolsByService: [], selection: new Set() }));
  nePorte(sansOutils, "tel", "même quand ses outils ne sont pas encore connus");
}

// ── Le journal ───────────────────────────────────────────────────────────
{
  const e = { source: "commande", acteur: "conversation:a", objet: { type: "connecteur", id: "tel" }, action: { commande: "connecteur_reserve_appel", outil: "device_action" }, resultat: "fait" };
  const phrase = phraseDeLEvenement(e).texte;
  porte(phrase, "s’est servi du connecteur", "le journal le dit en français");
  porte(phrase, "tel", "et nomme le connecteur");
}

verifier(true, "fin");
bilan("connecteur des Assistants");
