// Parler dans une conversation neuve : la vraie liaison et le vrai contrôleur de conversation, sur un service factice.
// La voix ne se relie qu'à la conversation que l'écran montre.

import { test } from "node:test";
import assert from "node:assert/strict";

import { cliquer, installerDom } from "../tests/js/dom-minimal.mjs";
import { createChatController } from "../mcp_gateway/atelier/web/js/controllers/chat.js";
import { createVoix } from "../mcp_gateway/atelier/web/js/controllers/voix.js";
import { createState, setSessionId } from "../mcp_gateway/atelier/web/js/state.js";
import { ouvrirLaVoix } from "../mcp_gateway/atelier/web/js/voix/liaison.js";

const laisserFaire = () => new Promise((r) => setTimeout(r, 5));

/** Une réponse du service qu'on laisse partir quand on veut. */
function retenue() {
  const r = {};
  r.promesse = new Promise((partir) => (r.partir = partir));
  return r;
}

async function monter({ refus = "", joignable = true } = {}) {
  installerDom();
  globalThis.window = new (document.body.constructor)("window");
  for (const [balise, id] of [["div", "voix-alerte"], ["section", "bande-voix"], ["form", "composer"], ["textarea", "composer-input"], ["button", "btn-parler"], ["button", "btn-dicter"], ["div", "dictee-calque"], ["span", "dictee-etat"]]) {
    const n = document.createElement(balise);
    n.id = id;
    document.body.appendChild(n);
  }
  document.getElementById("btn-dicter").appendChild(document.createElement("span"));
  const banc = { creees: 0, modeles: [], connecteurs: [], preparees: [], liaisons: [], micros: [], naissance: retenue(), liste: retenue(), micro: retenue() };
  const sessions = [{ session_id: "ancienne", kind: "assistant", slug: "assistant", state: "idle" }];
  globalThis.fetch = async (adresse, options = {}) => {
    let corps = {};
    if (options.method === "POST" && adresse === "/v1/sessions") {
      banc.creees += 1;
      await banc.naissance.promesse;
      sessions.push({ session_id: "neuve", kind: "assistant", slug: "assistant", state: "idle" });
      corps = { session_id: "neuve" };
      banc.modeles.push(JSON.parse(options.body).model);
    } else if (options.method === "PATCH") {
      banc.connecteurs.push([adresse, JSON.parse(options.body)]);
    } else if (String(adresse).startsWith("/v1/sessions")) {
      await banc.liste.promesse;
      corps = { sessions };
    }
    return { ok: true, status: 200, json: async () => corps };
  };
  const state = (banc.state = createState());
  Object.assign(state, { token: "cookie", view: "code", espace: "assistant", sessions: [...sessions] });
  Object.assign(state, { modeleEnAttente: "grand-modele", mcpEnAttente: { cartes: true } });
  const chat = createChatController({ state, render: () => {}, views: {}, writeQuery: () => {} });
  const voix = createVoix({
    state,
    api: {
      etatDeLaVoix: async () => ({ installee: true, joignable, occupee: false }),
      preparerLaVoix: async (id) => void banc.preparees.push(id),
    },
    render: () => voix.rendre(),
    assurerConversation: (suivre) => chat.assurerConversation("", { suivre }),
    ouvrir: (options) =>
      ouvrirLaVoix({
        ...options,
        adresse: (id) => id,
        creerSocket: (id) => {
          banc.liaisons.push(id);
          return { close() {} };
        },
        creerSon: (rappels) => {
          const son = { ...rappels, ferme: false, volume() {}, fermer: () => (son.ferme = true) };
          son.ouvrir = async () => {
            await banc.micro.promesse;
            if (refus) throw Object.assign(new Error(refus), { code: refus });
          };
          banc.micros.push(son);
          return son;
        },
      }),
  });
  banc.aller = (id) => {
    setSessionId(state, id);
    voix.rendre();
  };
  banc.alerte = () => document.getElementById("voix-alerte").textContent;
  banc.bande = () => !document.getElementById("bande-voix").hidden;
  voix.bind();
  await voix.charger();
  voix.rendre();
  cliquer(document.getElementById("btn-parler"));
  await laisserFaire();
  return banc;
}

test("la voix se relie à la conversation née, une fois le micro accordé", async () => {
  const banc = await monter();
  assert.equal(banc.creees, 0, "le micro d'abord");
  banc.micro.partir();
  banc.naissance.partir();
  banc.liste.partir();
  await laisserFaire();
  assert.equal(banc.state.sessionId, "neuve");
  assert.deepEqual([banc.liaisons, banc.preparees, banc.micros[0].ferme, banc.bande()], [["neuve"], ["neuve"], false, true]);
});

test("micro refusé : aucune conversation n'est créée", async () => {
  const banc = await monter({ refus: "refuse" });
  banc.micro.partir();
  await laisserFaire();
  assert.deepEqual([banc.creees, banc.state.sessionId, banc.bande()], [0, null, false]);
  assert.match(banc.alerte(), /Le micro est bloqué/);
});

test("voix injoignable : aucune conversation n'est créée, et la phrase reste", async () => {
  const banc = await monter({ joignable: false });
  banc.micro.partir();
  banc.naissance.partir();
  banc.liste.partir();
  await laisserFaire();
  banc.aller(banc.state.sessionId);
  assert.equal(banc.creees, 0);
  assert.match(banc.alerte(), /La voix est indisponible/);
});

test("le micro se perd pendant la naissance : l'écran suit la conversation née, avec ses réglages, et l'alerte reste", async () => {
  const banc = await monter();
  banc.micro.partir();
  await laisserFaire();
  banc.micros[0].surPerte();
  banc.naissance.partir();
  banc.liste.partir();
  await laisserFaire();
  banc.aller(banc.state.sessionId);
  assert.deepEqual([banc.state.sessionId, banc.liaisons, banc.bande()], ["neuve", [], false]);
  assert.match(banc.alerte(), /Le micro ne répond pas/);
  assert.deepEqual(banc.modeles, ["grand-modele"]);
  assert.deepEqual(banc.connecteurs.map(([, corps]) => corps), [{ overlay: { cartes: true } }]);
  assert.deepEqual([banc.state.modeleEnAttente, banc.state.mcpEnAttente], ["", {}], "ils servent une fois");
});

test("« Terminer » puis « Parler » pendant la naissance : une seule conversation, et la voix s'y relie", async () => {
  const banc = await monter();
  banc.micro.partir();
  await laisserFaire();
  cliquer(document.getElementById("bande-voix").querySelector(".bouton-voix-principal"));
  cliquer(document.getElementById("btn-parler"));
  await laisserFaire();
  banc.naissance.partir();
  banc.liste.partir();
  await laisserFaire();
  assert.deepEqual([banc.creees, banc.state.sessionId, banc.liaisons, banc.bande()], [1, "neuve", ["neuve"], true]);
});

test("on change de conversation avant la naissance : l'écran y reste, micro fermé, aucune liaison", async () => {
  const banc = await monter();
  banc.micro.partir();
  await laisserFaire();
  assert.equal(banc.creees, 1);
  banc.aller("ancienne");
  assert.deepEqual([banc.micros[0].ferme, banc.bande()], [true, false]);
  banc.naissance.partir();
  banc.liste.partir();
  await laisserFaire();
  assert.equal(banc.state.sessionId, "ancienne");
  assert.deepEqual([banc.liaisons, banc.preparees], [[], []]);
  assert.deepEqual([banc.state.modeleEnAttente, banc.state.mcpEnAttente], ["grand-modele", { cartes: true }], "les choix attendent la prochaine");
});

test("on change d'espace pendant la naissance : le modèle choisi reste, pas les connecteurs, qui étaient ceux de l'Assistant", async () => {
  const banc = await monter();
  banc.micro.partir();
  await laisserFaire();
  Object.assign(banc.state, { espace: "projets", mcpEnAttente: {} });
  banc.aller(null);
  banc.naissance.partir();
  await laisserFaire();
  assert.deepEqual([banc.state.sessionId, banc.state.modeleEnAttente, banc.state.mcpEnAttente], [null, "grand-modele", {}]);
});

test("on change de conversation pendant que la liste se relit : micro fermé, aucune liaison", async () => {
  const banc = await monter();
  banc.micro.partir();
  banc.naissance.partir();
  await laisserFaire();
  assert.equal(banc.state.sessionId, "neuve");
  banc.aller("neuve");
  assert.equal(banc.bande(), true, "un rendu pendant la naissance ne ferme rien");
  banc.aller("ancienne");
  assert.deepEqual([banc.micros[0].ferme, banc.bande()], [true, false]);
  banc.liste.partir();
  await laisserFaire();
  assert.equal(banc.state.sessionId, "ancienne");
  assert.deepEqual([banc.liaisons, banc.preparees], [[], []]);
});
