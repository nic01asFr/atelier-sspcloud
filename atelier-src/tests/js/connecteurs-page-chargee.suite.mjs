// Ouvrir la page Connecteurs charge ce qu'elle montre, quel que soit le chemin.
// La liste des clients distants n'arrivait qu'apres une action sur un connecteur.

import { readFileSync } from "node:fs";

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

installerDom();
const { createConnectorActions } = await import("../../mcp_gateway/atelier/web/js/controllers/connectors.js");
const S = await import("../../mcp_gateway/atelier/web/js/state.js");

const lire = (chemin) => readFileSync(new URL(`../../mcp_gateway/atelier/web/js/${chemin}`, import.meta.url), "utf-8");

{
  const state = S.createState();
  const lus = [];
  const api = {
    listerClientsDistants: async () => (lus.push("clients"), { clients: [{ client_id: "c1", nom: "Claude" }] }),
    listCompositions: async () => (lus.push("compositions"), { compositions: [] }),
    getMcpProfiles: async () => (lus.push("profils"), { org: [], custom: [] }),
    getAutorisations: async () => ({ reglages: {}, lectures: {} }),
  };
  const actions = createConnectorActions({ state, render() {}, renderMcp() {}, logout() {}, api });
  await actions.chargerLaPage();
  egal(state.clientsDistants.length, 1, "les clients distants sont lus a l'ouverture de la page");
  verifier(lus.includes("profils"), "les profils aussi");
}

for (const fichier of ["app.js", "controllers/auth.js"]) {
  verifier(lire(fichier).includes("chargerLaPage"), `${fichier} charge la page par ce seul chemin`);
}

bilan("connecteurs-page-chargee");
