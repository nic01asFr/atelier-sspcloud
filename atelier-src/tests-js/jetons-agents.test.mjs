// L'écran des jetons d'un agent (agents-parametres §4.5) : émettre, montrer une fois, révoquer.
import { test } from "node:test";
import assert from "node:assert/strict";

import { createAutomatesActions } from "../mcp_gateway/atelier/web/js/controllers/automates.js";

const ID = "trigger.agent-bati-3d";

function monter({ confirme = true } = {}) {
  const commandes = [];
  const questions = [];
  const state = {
    automates: {
      automates: [{ id: ID, agent: true, titre: "Bâti 3D", outil: "agent_bati_3d", expose: true, jetons: [] }],
    },
  };
  const api = {
    executerCommande: async (nom, args) => {
      commandes.push([nom, args]);
      if (nom === "atelier_agent_jeton_emettre") {
        return { statut: "fait", resultat: { jeton: "valeur-de-test", ident: "id1", outil: "agent_bati_3d", note: "Copiez-le" } };
      }
      return { statut: "fait", resultat: {} };
    },
    agirSurAutomate: async () => assert.fail("les jetons ne passent pas par le geste générique"),
    getGardiens: async () => ({ gardiens: [] }),
    getAutomates: async () => state.automates,
  };
  const actions = createAutomatesActions({
    state,
    api,
    render: () => {},
    confirmer: (q) => {
      questions.push(q);
      return confirme;
    },
  });
  return { actions, commandes, questions, state };
}

test("le geste jetons ouvre puis ferme le panneau sans rien appeler", async () => {
  const { actions, commandes, state } = monter();
  await actions.agir(ID, "jetons");
  assert.equal(state.jetonsOuverts, ID);
  await actions.agir(ID, "jetons");
  assert.equal(state.jetonsOuverts, "");
  assert.deepEqual(commandes, []);
});

test("emettreJeton appelle la commande réservée et garde la valeur une fois", async () => {
  const { actions, commandes, state } = monter();
  await actions.agir(ID, "jetons");
  await actions.emettreJeton(ID, "Script RNB", 7);
  assert.deepEqual(commandes, [
    ["atelier_agent_jeton_emettre", { agent: "agent-bati-3d", libelle: "Script RNB", duree_jours: 7 }],
  ]);
  assert.equal(state.jetonNeuf.id, ID);
  assert.equal(state.jetonNeuf.valeur, "valeur-de-test");
});

test("la valeur neuve s'efface quand le panneau se ferme", async () => {
  const { actions, state } = monter();
  await actions.agir(ID, "jetons");
  await actions.emettreJeton(ID, "Script RNB", 30);
  await actions.agir(ID, "jetons");
  assert.equal(state.jetonNeuf, null);
});

test("emettreJeton sans libellé ne fait rien", async () => {
  const { actions, commandes, state } = monter();
  await actions.emettreJeton(ID, "   ", 30);
  assert.deepEqual(commandes, []);
  assert.match(state.error || "", /libellé/i);
});

test("revoquerJeton demande confirmation puis passe par la commande réservée", async () => {
  const { actions, commandes, questions } = monter();
  await actions.revoquerJeton(ID, "id1", "Script RNB");
  assert.equal(questions.length, 1);
  assert.match(questions[0], /Script RNB/);
  assert.deepEqual(commandes, [["atelier_agent_jeton_revoquer", { agent: "agent-bati-3d", ident: "id1" }]]);
});

test("revoquerJeton refusé à la confirmation n'appelle rien", async () => {
  const { actions, commandes } = monter({ confirme: false });
  await actions.revoquerJeton(ID, "id1", "Script RNB");
  assert.deepEqual(commandes, []);
});
