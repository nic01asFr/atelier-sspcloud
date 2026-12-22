// Le selecteur lit le catalogue une fois : ce qui change les modeles (compte Claude, fournisseurs) doit le relire.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal } from "./verifier.mjs";

installerDom();
const { createAbonnementActions } = await import("../../mcp_gateway/atelier/web/js/views/abonnement.js");
const { createReglagesActions } = await import("../../mcp_gateway/atelier/web/js/views/reglages.js");

const AVANT = { default: "a", models: [{ id: "a" }] };
const APRES = { default: "a", models: [{ id: "a" }, { id: "claude-abonnement-opus" }] };

function banc(surcharges = {}) {
  const state = { token: "t", reglages: {}, modelsCatalog: AVANT };
  const api = {
    listModels: async () => APRES,
    validerCodeAbonnement: async () => ({ connecte: true }),
    deconnecterAbonnement: async () => ({ connecte: false }),
    reglerFournisseur: async () => ({}),
    retirerFournisseur: async () => ({}),
    lireFournisseurs: async () => ({ fournisseurs: [] }),
    lireAbonnement: async () => ({}),
    ...surcharges,
  };
  return { state, api, render: () => {} };
}

const ids = (state) => (state.modelsCatalog?.models || []).map((m) => m.id).join(",");
const relus = "a,claude-abonnement-opus";

{
  const b = banc();
  await createAbonnementActions(b).valider();
  egal(ids(b.state), relus, "connecter le compte relit les modeles");
}
{
  const b = banc();
  await createAbonnementActions(b).deconnecter();
  egal(ids(b.state), relus, "deconnecter le compte relit les modeles");
}
{
  const b = banc({
    validerCodeAbonnement: async () => {
      throw new Error("code refuse");
    },
  });
  await createAbonnementActions(b).valider();
  egal(ids(b.state), "a", "un code refuse ne change rien");
}
{
  const b = banc({
    listModels: async () => {
      throw new Error("coupure");
    },
  });
  const a = createAbonnementActions(b);
  await a.valider();
  egal(b.state.modelsCatalog, null, "relecture en echec : le catalogue perime est oublie, il sera relu");
  egal(b.state.reglages.abonnement.erreur, "", "la connexion reste reussie");
}
{
  const b = banc();
  await createReglagesActions(b).retirer("albert");
  egal(ids(b.state), relus, "retirer un fournisseur relit les modeles");
}

bilan("modeles-apres-connexion");
