// Designer un delegue : en deux temps, avec sa consequence dite, et revocable d'un geste.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const doc = installerDom();
const { renderClientsDistants } = await import("../../mcp_gateway/atelier/web/js/views/connectors.js");

function rendre(etat, client) {
  const corps = doc.createElement("div");
  const vus = [];
  const actions = {
    revoquerClientDistant: () => vus.push("debrancher"),
    demanderDelegation: (id) => vus.push(`demander ${id}`),
    deleguerClientDistant: (c, oui) => vus.push(`deleguer ${c.client_id} ${oui}`),
  };
  renderClientsDistants({ clientsDistants: [client], ...etat }, actions, corps);
  const boutons = [...corps.querySelectorAll("button")];
  const cliquer = (libelle) => boutons.find((b) => b.textContent === libelle)?.click();
  return { texte: corps.textContent, libelles: boutons.map((b) => b.textContent), cliquer, vus };
}

const simple = { client_id: "c1", nom: "Claude", accorde: true, jetons: 1, delegue: false };

{
  const r = rendre({}, simple);
  r.cliquer("Laisser décider à ma place");
  egal(r.vus.join(), "demander c1", "le premier geste demande confirmation, il ne designe pas");
  verifier(!r.texte.includes("tout accorder"), "rien a confirmer tant qu'on n'a rien demande");
}
{
  const r = rendre({ delegationAConfirmer: "c1" }, simple);
  verifier(r.texte.includes("tout accorder"), "la consequence est dite avant");
  r.cliquer("Confirmer la délégation");
  r.cliquer("Annuler");
  egal(r.vus.join(), "deleguer c1 true,demander ", "confirmer designe, annuler referme");
}
{
  const r = rendre({}, { ...simple, delegue: true });
  verifier(r.texte.includes("décide à ma place"), "la delegation se lit en mots");
  r.cliquer("Retirer la délégation");
  egal(r.vus.join(), "deleguer c1 false", "retirer se fait d'un seul geste");
}

bilan("clients-distants-delegue");
