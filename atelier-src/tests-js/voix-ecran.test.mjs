// « Parler » à l'écran : le bouton, la bande qui remplace la zone de saisie, et ce qui l'éteint.

import { test } from "node:test";
import assert from "node:assert/strict";

import { cliquer, installerDom } from "../tests/js/dom-minimal.mjs";
import { ceQueDitLaBande } from "../mcp_gateway/atelier/web/js/views/bande-voix.js";
import { createVoix } from "../mcp_gateway/atelier/web/js/controllers/voix.js";
import { createState, setSessionId } from "../mcp_gateway/atelier/web/js/state.js";

const laisserFaire = async () => {
  for (let n = 0; n < 20; n += 1) await Promise.resolve();
};

const SESSIONS = [
  { session_id: "general", kind: "assistant", slug: "assistant", state: "idle" },
  { session_id: "general-2", kind: "assistant", slug: "assistant", state: "idle" },
  { session_id: "code", kind: "code", slug: "demo", state: "idle" },
];

/** La page au minimum, une voix factice, et l'état de l'Atelier. */
async function monter({ session = "general", etat = { installee: true, joignable: true, occupee: false }, sonde = null, preparer, micro = "", enPanne = false } = {}) {
  installerDom();
  globalThis.window = new (document.body.constructor)("window");
  Object.defineProperty(document, "activeElement", { configurable: true, get: () => document.actif });
  const poser = (balise, id, champs = {}) => {
    const n = document.createElement(balise);
    n.id = id;
    Object.assign(n, champs);
    document.body.appendChild(n);
    return n;
  };
  const page = {
    alerte: poser("div", "voix-alerte"),
    bande: poser("section", "bande-voix", { hidden: true }),
    composer: poser("form", "composer", { hidden: false }),
    champ: poser("textarea", "composer-input", { value: "J’ai une question sur" }),
    bouton: poser("button", "btn-parler", { hidden: true }),
    dicter: poser("button", "btn-dicter", { hidden: true }),
  };
  page.dicter.appendChild(document.createElement("span"));
  poser("div", "dictee-calque", { hidden: true });
  poser("span", "dictee-etat");
  const state = createState();
  state.token = "cookie";
  state.projects = [{ slug: "demo", title: "Démo", kind: "code" }];
  state.sessions = SESSIONS.map((s) => ({ ...s }));
  state.view = "code";
  state.espace = session === "code" ? "projets" : "assistant";
  if (session) setSessionId(state, session);
  const banc = { page, state, appels: [], voix: null, ouvertures: [] };
  const noter = (nom) => (...a) => void banc.appels.push([nom, ...a]);
  banc.controleur = createVoix({
    state,
    api: {
      etatDeLaVoix: async () => {
        if (etat instanceof Error) throw etat;
        return (banc.voix && sonde) || etat; // celle du clic peut tarder
      },
      preparerLaVoix: preparer || (async (id) => noter("preparer")(id)),
    },
    render: () => banc.controleur.rendre(),
    ouvrirAssistant: noter("ouvrirAssistant"),
    ouvrirGeneral: noter("ouvrirGeneral"),
    assurerConversation: async (suivre) => {
      noter("assurerConversation")();
      if (suivre("general-2")) setSessionId(state, "general-2");
      return "general-2";
    },
    arreterLeTour: noter("arreterLeTour"),
    ouvrir: (options) => {
      if (enPanne) throw new Error("The number of hardware contexts provided is greater than the maximum bound");
      const voix = { recus: [], arretee: 0, options };
      for (const nom of ["couper", "micro", "volume", "tenir", "reprendre"]) voix[nom] = (...a) => void voix.recus.push([nom, ...a]);
      voix.terminer = () => (voix.arretee += 1);
      banc.voix = voix;
      banc.ouvertures.push(voix);
      options.surEtat({ etat: "prepare", etape: "", accord: null });
      // Comme la liaison : la conversation ne se demande qu'une fois le micro accordé.
      if (micro) Promise.resolve().then(() => options.surErreur({ code: micro, phrase: "" }));
      else voix.conversation = Promise.resolve().then(() => (typeof options.sessionId === "function" ? options.sessionId() : options.sessionId));
      return voix;
    },
  });
  banc.controleur.bind();
  await banc.controleur.charger();
  banc.controleur.rendre();
  banc.etat = (e, plus = {}) => banc.voix.options.surEtat({ etat: e, etape: "", accord: null, ...plus });
  banc.boutonDit = (mot) => page.bande.querySelectorAll("button").find((b) => !b.hidden && b.textContent.includes(mot));
  banc.titre = () => page.bande.querySelector(".bande-voix-etat").textContent;
  banc.phrase = () => page.bande.querySelector(".bande-voix-phrase").textContent;
  return banc;
}
const touche = (type, key, champs = {}) => {
  const e = new Event(type, { bubbles: true, key, ...champs });
  (champs.sur || document.body).dispatchEvent(e);
  return e;
};
async function parler(options) {
  const banc = await monter(options);
  cliquer(banc.page.bouton);
  await laisserFaire();
  return banc;
}

// ── Le bouton ───────────────────────────────────────────────────────────

test("sans service voix, aucun bouton", async () => {
  assert.equal((await monter({ etat: { installee: false, joignable: false, occupee: false } })).page.bouton.hidden, true);
  assert.equal((await monter({ etat: new Error("404") })).page.bouton.hidden, true);
  assert.equal((await monter()).page.bouton.hidden, false);
});

test("dans une conversation de code, « Parler » mène à l'Assistant du projet, micro fermé", async () => {
  const banc = await parler({ session: "code" });
  assert.deepEqual(banc.appels, [["ouvrirAssistant", "demo"]]);
  assert.equal(banc.voix, null);
  assert.equal(banc.page.composer.hidden, false);
});

test("depuis l'accueil, il mène à l'Assistant général ; sur un projet, à celui du projet", async () => {
  const accueil = await monter({ session: "" });
  accueil.state.espace = "projets";
  cliquer(accueil.page.bouton);
  accueil.state.pendingProjectSlug = "demo";
  cliquer(accueil.page.bouton);
  assert.deepEqual(accueil.appels, [["ouvrirGeneral"], ["ouvrirAssistant", "demo"]]);
});

// ── L'ouverture ─────────────────────────────────────────────────────────

test("la bande prend la place de la zone de saisie et réveille l'agent sans attendre", async () => {
  const banc = await parler({ preparer: async () => { throw new Error("endormi"); } });
  assert.equal(banc.page.bande.hidden, false);
  assert.equal(banc.page.composer.hidden, true);
  assert.equal(banc.titre(), "La voix se prépare");
  assert.equal(banc.voix.options.sessionId, "general");
  assert.equal(banc.voix.arretee, 0, "un réveil manqué ne ferme rien");
});

test("dans une conversation neuve de l'Assistant, la conversation naît une fois le micro accordé", async () => {
  const banc = await monter({ session: "" });
  cliquer(banc.page.bouton);
  assert.ok(banc.voix, "la voix s'ouvre dans le clic");
  assert.deepEqual(banc.appels, []);
  await laisserFaire();
  assert.equal(await banc.voix.conversation, "general-2");
  assert.equal(banc.voix.arretee, 0);
  assert.equal(banc.page.bande.hidden, false);
  assert.deepEqual(banc.appels, [["assurerConversation"], ["preparer", "general-2"]]);
});

test("voix injoignable : la phrase le dit, le micro s'éteint", async () => {
  const banc = await parler({ etat: { installee: true, joignable: false, occupee: false } });
  assert.equal(banc.voix.arretee, 1);
  assert.match(banc.page.alerte.textContent, /La voix est indisponible\./);
  assert.equal(banc.page.composer.hidden, false);
});

test("un état arrivé en retard ne ferme pas l'échange qui s'est ouvert entre-temps", async () => {
  for (const suite of ["ecoute", "prepare"]) { // « prepare » : la ligne se reprend, ses essais diront la suite
    let repondre;
    const banc = await parler({ sonde: new Promise((r) => (repondre = r)) });
    banc.etat("ecoute");
    banc.etat(suite);
    repondre({ installee: true, joignable: false, occupee: false });
    await laisserFaire();
    assert.equal(banc.voix.arretee, 0);
    assert.equal(banc.page.bande.hidden, false);
  }
});

test("micro refusé dans une conversation neuve : rien n'est créé, et l'alerte reste", async () => {
  const banc = await parler({ session: "", micro: "refuse" });
  assert.deepEqual(banc.appels, []);
  banc.controleur.rendre();
  assert.match(banc.page.alerte.textContent, /Le micro est bloqué\./);
  assert.equal(banc.page.composer.hidden, false);
});

test("voix injoignable dans une conversation neuve : la phrase reste à l'écran", async () => {
  const banc = await parler({ session: "", etat: { installee: true, joignable: false, occupee: false } });
  banc.controleur.rendre();
  assert.match(banc.page.alerte.textContent, /La voix est indisponible\./);
  assert.equal(banc.page.bande.hidden, true);
});

test("le navigateur refuse le son : la voix est indisponible, la zone de saisie revient", async () => {
  const banc = await parler({ enPanne: true });
  assert.match(banc.page.alerte.textContent, /La voix est indisponible\./);
  assert.equal(banc.page.bande.hidden, true);
  assert.equal(banc.page.composer.hidden, false);
  assert.ok(!banc.appels.length, "personne n'est réveillé pour rien");
});

// ── Les erreurs ─────────────────────────────────────────────────────────

for (const [erreur, phrase, bouton] of [
  [{ code: "refuse", phrase: "" }, "Le micro est bloqué. Autorisez-le dans votre navigateur, à côté de l’adresse du site.", "Réessayer"],
  [{ code: "occupee", phrase: "" }, "La voix est déjà utilisée ailleurs. Terminez l’autre conversation, puis réessayez.", "Réessayer"],
  [{ code: "remplacee", phrase: "" }, "La voix est ouverte ailleurs. Réessayez pour la reprendre ici.", "Réessayer"],
  [{ code: "coupee", phrase: "" }, "La voix est coupée. La conversation continue par écrit.", "Reprendre la voix"],
  [{ code: "coupee", phrase: "Je n'entends plus : continuez par écrit." }, "La voix est coupée. Je n'entends plus : continuez par écrit.", "Reprendre la voix"],
]) {
  test(`« ${phrase} » : la zone de saisie revient avec son texte`, async () => {
    const banc = await parler();
    banc.voix.options.surErreur(erreur);
    assert.equal(banc.page.bande.hidden, true);
    assert.equal(banc.page.composer.hidden, false);
    assert.equal(banc.page.champ.value, "J’ai une question sur");
    assert.ok(banc.page.alerte.textContent.startsWith(phrase), banc.page.alerte.textContent);
    const reprendre = banc.page.alerte.querySelector("button");
    assert.equal(reprendre.textContent, bouton);
    cliquer(reprendre);
    assert.equal(banc.ouvertures.length, 2);
    assert.equal(banc.page.alerte.textContent, "");
    assert.equal(banc.page.composer.hidden, true);
  });
}

test("l'alerte ne suit pas dans une autre conversation", async () => {
  const banc = await parler();
  banc.voix.options.surErreur({ code: "coupee", phrase: "" });
  setSessionId(banc.state, "general-2");
  banc.controleur.rendre();
  assert.equal(banc.page.alerte.textContent, "");
});

test("l'alerte ne suit pas dans l'autre espace, et « Réessayer » vise la conversation à l'écran", async () => {
  const banc = await parler({ session: "", micro: "refuse" });
  const reessayer = banc.page.alerte.querySelector("button");
  banc.state.espace = "projets";
  banc.state.pendingProjectSlug = "demo";
  cliquer(reessayer);
  assert.deepEqual(banc.appels, [["ouvrirAssistant", "demo"]]);
  assert.equal(banc.ouvertures.length, 1);
  banc.controleur.rendre();
  assert.equal(banc.page.alerte.textContent, "");
});

// ── Ce qui éteint le micro ──────────────────────────────────────────────

for (const [nom, partir] of [
  ["changer de conversation", (b) => setSessionId(b.state, "general-2")],
  ["ranger la conversation", (b) => setSessionId(b.state, null)],
  ["changer d'espace", (b) => (b.state.espace = "projets")],
  ["aller dans une autre vue", (b) => (b.state.view = "reglages")],
  ["se déconnecter", (b) => (b.state.token = "")],
  ["fermer l'onglet", () => window.dispatchEvent(new Event("pagehide"))],
  ["« Terminer »", (b) => cliquer(b.boutonDit("Terminer"))],
]) {
  test(`${nom} : le micro s'éteint, la zone de saisie revient intacte`, async () => {
    const banc = await parler();
    banc.etat("ecoute");
    partir(banc);
    banc.controleur.rendre();
    assert.equal(banc.voix.arretee, 1);
    assert.equal(banc.page.bande.hidden, true);
    assert.equal(banc.page.composer.hidden, false);
    assert.equal(banc.page.champ.value, "J’ai une question sur");
    banc.voix.options.surEtat({ etat: "parle", etape: "", accord: null });
    assert.equal(banc.page.bande.hidden, true, "un message en retard ne rouvre rien");
  });
}

test("la bande rend le focus au bouton si elle l'avait, sans le prendre à ce qu'on a choisi", async () => {
  const banc = await parler();
  cliquer(banc.boutonDit("Terminer"));
  assert.equal(document.activeElement, banc.page.bouton);
  cliquer(banc.page.bouton);
  await laisserFaire();
  banc.page.champ.focus();
  setSessionId(banc.state, "general-2");
  banc.controleur.rendre();
  assert.equal(document.activeElement, banc.page.champ);
});

test("au retour de l'arrière-plan, le son reprend", async () => {
  const banc = await parler();
  document.visibilityState = "visible";
  document.dispatchEvent(new Event("visibilitychange"));
  assert.deepEqual(banc.voix.recus, [["reprendre"]]);
});

test("un bouton qui se cache avec le focus le donne au micro", async () => {
  const banc = await parler();
  const micro = document.activeElement;
  banc.etat("parle");
  banc.boutonDit("Le faire taire").focus();
  banc.etat("ecoute");
  assert.equal(document.activeElement, micro);
  banc.page.champ.focus();
  banc.etat("parle");
  banc.etat("ecoute");
  assert.equal(document.activeElement, banc.page.champ, "le focus posé ailleurs y reste");
});

// ── Les gestes ──────────────────────────────────────────────────────────

test("Échap fait taire quand la voix parle, sans fermer la bande", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  touche("keydown", "Escape");
  assert.deepEqual(banc.voix.recus, []);
  banc.etat("parle");
  touche("keydown", "Escape");
  cliquer(banc.boutonDit("Le faire taire"));
  assert.deepEqual(banc.voix.recus, [["couper"], ["couper"]]);
  assert.equal(banc.page.bande.hidden, false);
});

test("une fenêtre ouverte garde Échap et la barre d'espace", async () => {
  const banc = await parler();
  banc.etat("parle");
  cliquer(banc.boutonDit("micro"));
  banc.state.modal = { type: "confirmer" };
  touche("keydown", "Escape");
  assert.ok(!touche("keydown", " ").defaultPrevented);
  assert.deepEqual(banc.voix.recus, [["micro", false]]);
});

test("Échap referme le menu contextuel sans faire taire la voix", async () => {
  const banc = await parler();
  banc.etat("parle");
  const menu = Object.assign(document.createElement("div"), { id: "context-menu" });
  document.body.appendChild(menu);
  touche("keydown", "Escape");
  assert.deepEqual(banc.voix.recus, []);
  menu.hidden = true;
  touche("keydown", "Escape");
  assert.deepEqual(banc.voix.recus, [["couper"]]);
});

test("un second clic aussitôt après « Parler » tombe à côté des boutons", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await parler();
  assert.ok(banc.page.bande.classList.contains("bande-voix-arrive"));
  t.mock.timers.tick(400);
  assert.ok(!banc.page.bande.classList.contains("bande-voix-arrive"));
});

test("un second clic aussitôt après « Terminer » tombe à côté d'« Envoyer »", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await parler();
  cliquer(banc.boutonDit("Terminer"));
  assert.ok(banc.page.composer.classList.contains("composer-attend"));
  t.mock.timers.tick(399);
  assert.ok(banc.page.composer.classList.contains("composer-attend"));
  t.mock.timers.tick(1);
  assert.ok(!banc.page.composer.classList.contains("composer-attend"));
});

test("« Entrée » maintenue n'agit pas sur le bouton qui reçoit le focus ; relâchée, elle agit de nouveau", async () => {
  const banc = await monter();
  touche("keydown", "Enter", { sur: banc.page.bouton });
  cliquer(banc.page.bouton);
  await laisserFaire();
  const repetee = () => touche("keydown", "Enter", { sur: document.activeElement, repeat: true }).defaultPrevented;
  assert.equal(repetee(), true, "sur « Couper le micro »");
  touche("keyup", "Enter");
  touche("keydown", "Enter", { sur: document.activeElement });
  assert.equal(repetee(), false);
  cliquer(banc.boutonDit("Terminer"));
  assert.equal(document.activeElement, banc.page.bouton);
  assert.equal(repetee(), true, "sur « Parler », qui rouvrirait la voix");
});

test("la voix se ferme pendant qu'on tient le micro : le relâcher ne fait rien, et l'échange suivant repart de zéro", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  cliquer(banc.boutonDit("micro"));
  const micro = banc.boutonDit("Micro coupé");
  micro.dispatchEvent(new Event("pointerdown"));
  banc.voix.options.surErreur({ code: "coupee", phrase: "" });
  micro.dispatchEvent(new Event("pointerup"));
  micro.dispatchEvent(new Event("click", { detail: 1 }));
  assert.equal(banc.page.bande.hidden, true);
  cliquer(banc.page.bouton);
  await laisserFaire();
  cliquer(micro);
  micro.dispatchEvent(new Event("pointerdown"));
  banc.voix.options.surErreur({ code: "coupee", phrase: "" });
  cliquer(banc.page.bouton);
  await laisserFaire();
  assert.ok(!touche("keydown", " ", { sur: micro }).defaultPrevented, "micro ouvert, la touche garde son sens");
});

test("couper et rendre le micro, régler le volume", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  const volume = banc.page.bande.querySelector("input");
  assert.equal(volume.value, "60");
  volume.value = "30";
  volume.dispatchEvent(new Event("input"));
  cliquer(banc.boutonDit("micro"));
  assert.equal(banc.titre(), "Le micro est coupé");
  cliquer(banc.boutonDit("Micro coupé"));
  assert.equal(banc.titre(), "Je vous écoute");
  assert.deepEqual(banc.voix.recus, [["volume", 0.3], ["micro", false], ["micro", true]]);
});

test("micro coupé, tenir la barre d'espace fait parler ; pas dans un champ ni sur un bouton", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  touche("keydown", " ");
  assert.deepEqual(banc.voix.recus, [], "micro ouvert, la barre d'espace garde son sens");
  cliquer(banc.boutonDit("micro"));
  touche("keydown", " ", { sur: banc.page.champ });
  touche("keydown", " ", { sur: banc.page.bouton });
  assert.ok(touche("keydown", " ").defaultPrevented);
  touche("keydown", " ", { repeat: true });
  assert.equal(banc.titre(), "Je vous écoute");
  touche("keyup", " ");
  assert.equal(banc.titre(), "Le micro est coupé");
  assert.deepEqual(banc.voix.recus, [["micro", false], ["tenir", true], ["tenir", false]]);
});

test("tenir le bouton du micro coupé fait parler ; un appui bref le rouvre", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1000 });
  const banc = await parler();
  banc.etat("ecoute");
  cliquer(banc.boutonDit("micro"));
  const bouton = banc.boutonDit("Micro coupé");
  const appuyer = (ms) => {
    bouton.dispatchEvent(new Event("pointerdown"));
    t.mock.timers.tick(ms);
    bouton.dispatchEvent(new Event("pointerup"));
    bouton.dispatchEvent(new Event("click", { detail: 1 }));
  };
  appuyer(900);
  assert.equal(banc.titre(), "Le micro est coupé");
  appuyer(80);
  assert.equal(banc.titre(), "Je vous écoute");
  assert.deepEqual(banc.voix.recus, [["micro", false], ["tenir", true], ["tenir", false], ["tenir", true], ["micro", true]]);
});

test("tenir puis perdre la main : le micro se recoupe, et l'appui suivant compte encore", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1000 });
  const banc = await parler();
  banc.etat("ecoute");
  cliquer(banc.boutonDit("micro"));
  const bouton = banc.boutonDit("Micro coupé");
  bouton.dispatchEvent(new Event("pointerdown"));
  window.dispatchEvent(new Event("blur"));
  assert.equal(banc.titre(), "Le micro est coupé");
  bouton.dispatchEvent(new Event("pointerdown"));
  assert.equal(banc.titre(), "Je vous écoute");
});

test("la barre d'espace relâchée sur un bouton recoupe quand même le micro", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  cliquer(banc.boutonDit("micro"));
  touche("keydown", " ");
  touche("keyup", " ", { sur: banc.page.bouton });
  assert.equal(banc.titre(), "Le micro est coupé");
});

test("le volume choisi vaut encore à la conversation suivante", async () => {
  const banc = await parler();
  const volume = banc.page.bande.querySelector("input");
  volume.value = "30";
  volume.dispatchEvent(new Event("input"));
  cliquer(banc.boutonDit("Terminer"));
  cliquer(banc.page.bouton);
  await laisserFaire();
  assert.equal(banc.ouvertures.length, 2);
  assert.deepEqual(banc.voix.recus, [["volume", 0.3]]);
});

for (const [nom, montrer] of [
  ["je parle", (b) => b.etat("parle")],
  ["accord", (b) => b.etat("parle", { accord: { outil: "Bash" } })],
  ["écoute", (b) => b.etat("ecoute")],
]) {
  test(`un tour travaille, « ${nom} » : « Arrêter le travail » reste à l'écran`, async () => {
    const banc = await parler();
    banc.state.sessions[0].state = "running";
    montrer(banc);
    assert.ok(banc.boutonDit("Arrêter le travail"));
    assert.equal(!!banc.boutonDit("Le faire taire"), nom !== "écoute");
  });
}

test("« Arrêter le travail » arrête le tour et fait taire la voix, sans fermer l'échange", async () => {
  const banc = await parler();
  banc.etat("reflechit");
  assert.equal(banc.boutonDit("Arrêter le travail"), undefined, "sans tour, rien à arrêter");
  banc.state.sessions[0].state = "running";
  banc.controleur.rendre();
  cliquer(banc.boutonDit("Arrêter le travail"));
  assert.deepEqual(banc.appels.at(-1), ["arreterLeTour"]);
  assert.deepEqual(banc.voix.recus, [["couper"]], "sans attendre que l'agent se soit arrêté");
  banc.state.arretDemande = "general";
  banc.controleur.rendre();
  assert.ok(banc.boutonDit("Arrêt…"));
  assert.equal(banc.voix.arretee, 0);
});

// ── Ce que dit la bande ─────────────────────────────────────────────────

test("la phrase en cours se montre, puis s'efface quand elle est dans le fil", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  banc.voix.options.surTexte({ qui: "vous", texte: "et est-ce que les essais", definitif: false });
  assert.equal(banc.phrase(), "« et est-ce que les essais… »");
  banc.voix.options.surTexte({ qui: "assistant", texte: "Oui.", definitif: true });
  assert.equal(banc.phrase(), "« et est-ce que les essais… »", "la réponse n'est que dans le fil");
  banc.voix.options.surTexte({ qui: "vous", texte: "Et est-ce que les essais sont prévus ?", definitif: true });
  assert.ok(!banc.phrase().includes("essais"));
});

test("une coupure oublie la phrase commencée", async () => {
  const banc = await parler();
  banc.etat("ecoute");
  banc.voix.options.surTexte({ qui: "vous", texte: "et est-ce que", definitif: false });
  banc.etat("prepare");
  banc.etat("ecoute");
  assert.ok(!banc.phrase().includes("est-ce que"));
});

test("l'accord renvoie à la carte du fil, et s'efface avec elle", async () => {
  const banc = await parler();
  const accord = { outil: "Bash" };
  banc.etat("ecoute", { accord });
  assert.equal(banc.titre(), "Votre accord se donne à l’écran");
  banc.controleur.rendre();
  assert.equal(banc.titre(), "Votre accord se donne à l’écran", "la carte peut arriver après l'annonce");
  const bloc = { type: "decision", demande: { request_id: "d-1" }, etat: "en_attente" };
  banc.state.messages = [{ role: "assistant", blocks: [bloc] }];
  banc.controleur.rendre();
  bloc.etat = "deny";
  banc.controleur.rendre();
  assert.equal(banc.titre(), "Je vous écoute");
});

test("chaque état a son titre et sa phrase", () => {
  const dit = (vue) => {
    const { titre, phrase } = ceQueDitLaBande({ etat: "ecoute", etape: "", accord: null, dit: "", coupe: false, ...vue });
    return `${titre} | ${phrase.join("")}`;
  };
  assert.equal(dit({ etat: "prepare" }), "La voix se prépare | Quelques secondes. Vous pourrez parler juste après.");
  assert.equal(dit({ etat: "reflechit", etape: "Je lis un fichier." }), "Je réfléchis | Je lis un fichier.");
  assert.equal(dit({ etat: "parle" }), "Je parle | Parlez pour m’interrompre, ou touchez Échap.");
  assert.equal(dit({ accord: { outil: "Bash" } }), "Votre accord se donne à l’écran | Touchez « Autoriser » ou « Refuser » juste au-dessus.");
  assert.equal(dit({ accord: { outil: "AskUserQuestion" } }), "Votre réponse se donne à l’écran | Répondez à la question juste au-dessus.");
});

test("l'état s'annonce, et ne se redit pas quand rien n'a changé", async () => {
  const banc = await parler();
  const titre = banc.page.bande.querySelector(".bande-voix-etat");
  assert.equal(titre.getAttribute("role"), "status");
  banc.etat("ecoute");
  let ecritures = 0;
  const { set, get } = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(titre), "textContent");
  Object.defineProperty(titre, "textContent", { get, set(v) { ecritures += 1; set.call(this, v); } });
  banc.controleur.rendre();
  banc.voix.options.surTexte({ qui: "vous", texte: "et", definitif: false });
  assert.equal(ecritures, 0);
});
