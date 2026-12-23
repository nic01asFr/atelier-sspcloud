// La lecture de la fiche d'un projet : six lectures indépendantes, dont l'échec d'une ne vide pas les autres.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const stockage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage = stockage();
globalThis.sessionStorage = stockage();
installerDom();

import { createState } from "../../mcp_gateway/atelier/web/js/state.js";
import { createFicheProjet } from "../../mcp_gateway/atelier/web/js/controllers/fiche-projet.js";

function api(surcharge = {}) {
  const appels = [];
  const base = {
    getProjectMode: async () => ({ mode: "plan", effectif: "plan", source: "projet" }),
    getProjectMcp: async () => ({ connectors: [{ id: "blender", name: "Blender", active: true }], inherits_pool: false }),
    listApps: async () => ({ artefacts: [], expose: true }),
    getProjectGit: async (_t, slug) => {
      appels.push(`git:${slug}`);
      return { repo: true, branch: "main", commits: 2, pending: 0, remote: "" };
    },
    executerCommande: async (nom, args) => {
      appels.push(`${nom}:${args.forme}:${args.projet}`);
      return {
        statut: "fait",
        resultat: {
          noeud: { atelier: { gabarit: "web", deploiement: null } },
          liens: [{ projet: "geo", type: "proximite" }],
          alertes: [{}, {}],
          a_valider: [{}],
        },
      };
    },
    getMcpProfiles: async () => ({ custom: [{ id: "reco", label: "Reco" }] }),
    getProfilsDuProjet: async () => ({ profils: ["reco"] }),
    poserProfilsDuProjet: async (slug, ids) => {
      appels.push(`profils:${slug}:${ids.join()}`);
      return { profils: ids };
    },
    getMcpOverview: async () => {
      appels.push("overview");
      return { catalog: { personal: [{ id: "blender", name: "Blender", config: { atelier: { vues: [{ nom: "b", titre: "Bureau", genre: "bureau" }] } } }] } };
    },
    ...surcharge,
  };
  return { api: base, appels };
}

async function lireAvec(surcharge, avant = () => {}) {
  const state = createState();
  state.token = "t";
  avant(state);
  const { api: a, appels } = api(surcharge);
  const c = createFicheProjet({ state, render() {}, writeQuery() {}, api: a });
  await c.lire("atlas");
  return { f: state.fiches.atlas, appels, state };
}

{
  const { f, appels } = await lireAvec({});
  verifier(f.charge, "la fiche est lue");
  egal(f.details.depot, [["Branche", "main"], ["Historique", "2 enregistrements"], ["En attente", "Rien en attente"], ["Dépôt distant", "Aucun : le projet n'est pas encore publié"]], "le dépôt est lu");
  egal(f.details.structure[0], ["Structure", "web"], "la structure vient de la carte du projet");
  egal(f.details.gabarit, "web", "le gabarit est passé à la fiche : il commande l'ordre des cartes");
  egal(f.details.bureaux.map((b) => b.titre), ["Bureau"], "les bureaux viennent du catalogue des connecteurs du projet");
  egal(f.details.liens, [{ projet: "geo", mot: "proche" }], "les projets liés viennent de la carte");
  egal([f.details.alertes, f.details.aValider], [2, 1], "alertes et propositions se comptent");
  egal(f.profils, { disponibles: [{ id: "reco", label: "Reco" }], choisis: ["reco"] }, "le profil du projet est lu");
  verifier(appels.includes("atelier_carte:projet:atlas"), "la carte est lue en lecture seule, par la commande existante");
  verifier(appels.includes("overview"), "le catalogue est lu quand il n'est pas déjà là");
}
{
  const { appels } = await lireAvec({}, (s) => {
    s.mcpOverview = { catalog: { personal: [] } };
  });
  verifier(!appels.includes("overview"), "le catalogue déjà chargé n'est pas relu");
}
{
  const { f } = await lireAvec({
    getProjectGit: async () => {
      throw new Error("boum");
    },
    executerCommande: async () => {
      throw new Error("boum");
    },
  });
  egal(f.details.depot, null, "un dépôt illisible se dit non lu");
  egal(f.details.structure, null, "une carte illisible se dit non lue");
  egal(f.details.gabarit, "", "sans carte, aucun gabarit inventé : l'ordre par défaut");
  egal(f.details.liens, null, "et ses liens aussi");
  egal([f.details.alertes, f.details.aValider], [0, 0], "sans carte, aucune alerte inventée");
  egal(f.details.bureaux.map((b) => b.titre), ["Bureau"], "les bureaux restent lus");
  egal(f.mode.mode, "plan", "les lectures d'avant restent lues");
}
{
  const { f } = await lireAvec({
    getMcpOverview: async () => {
      throw new Error("boum");
    },
  });
  egal(f.details.bureaux, null, "un catalogue illisible : bureaux non lus");
  egal(f.details.depot[0], ["Branche", "main"], "le dépôt reste lu");
}
{
  const { f } = await lireAvec({ executerCommande: async () => ({ statut: "fait", resultat: {} }) });
  egal(f.details.structure, null, "une carte sans nœud de projet : non lue");
  egal(f.details.liens, null, "et ses liens avec elle");
}

{
  const { f } = await lireAvec({
    getMcpProfiles: async () => {
      throw new Error("boum");
    },
  });
  egal(f.profils, { nonLu: true }, "des profils illisibles se disent non lus, sans disparaitre");
}

bilan();
