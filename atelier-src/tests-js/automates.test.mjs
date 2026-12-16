// Le geste « Exposer comme outil » d'un agent du Pilote (agents-parametres §4.4).
import { test } from "node:test";
import assert from "node:assert/strict";

import { createAutomatesActions } from "../mcp_gateway/atelier/web/js/controllers/automates.js";

function monter({ confirme = true } = {}) {
  const commandes = [];
  const questions = [];
  const state = {
    automates: {
      automates: [{ id: "trigger.agent-bati-3d", agent: true, titre: "Bâti 3D", outil: "agent_bati_3d", expose: false }],
    },
  };
  const api = {
    executerCommande: async (nom, args) => commandes.push([nom, args]),
    agirSurAutomate: async () => assert.fail("un agent ne passe pas par le geste générique"),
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
  return { actions, commandes, questions };
}

test("exposer demande confirmation puis passe par la commande réservée", async () => {
  const { actions, commandes, questions } = monter();
  await actions.agir("trigger.agent-bati-3d", "exposer");
  assert.equal(questions.length, 1);
  assert.match(questions[0], /agent_bati_3d/);
  assert.deepEqual(commandes, [["atelier_agent_exposer", { agent: "agent-bati-3d" }]]);
});

test("exposer refusé à la confirmation ne fait rien", async () => {
  const { actions, commandes } = monter({ confirme: false });
  await actions.agir("trigger.agent-bati-3d", "exposer");
  assert.deepEqual(commandes, []);
});

test("masquer passe par sa commande, sans confirmation", async () => {
  const { actions, commandes, questions } = monter();
  await actions.agir("trigger.agent-bati-3d", "masquer");
  assert.equal(questions.length, 0);
  assert.deepEqual(commandes, [["atelier_agent_masquer", { agent: "agent-bati-3d" }]]);
});
