// « Dicter » : ce qu'on dit s'écrit dans la zone de saisie, sans toucher à ce que la personne y écrit, et rien ne part.

import { test } from "node:test";
import assert from "node:assert/strict";

import { cliquer, installerDom } from "../tests/js/dom-minimal.mjs";
import { ajuster, creerDictee, laSuite } from "../mcp_gateway/atelier/web/js/voix/dictee.js";
import { createVoix } from "../mcp_gateway/atelier/web/js/controllers/voix.js";
import { createState, setSessionId } from "../mcp_gateway/atelier/web/js/state.js";
import { ouvrirLaVoix } from "../mcp_gateway/atelier/web/js/voix/liaison.js";

const laisserFaire = async () => {
  for (let n = 0; n < 20; n += 1) await Promise.resolve();
};

/** Une zone de texte comme celle du navigateur : son curseur, et ce que Ctrl+Z défait. */
function creerChamp(texte = "") {
  const champ = document.createElement("textarea");
  const passe = [];
  let valeur = texte;
  const placer = (debut, fin = debut) => Object.assign(champ, { selectionStart: debut, selectionEnd: fin });
  const dire = () => champ.dispatchEvent(new Event("input", { bubbles: true }));
  const poser = (v, curseur) => {
    valeur = v;
    placer(curseur);
  };
  Object.defineProperty(champ, "value", {
    get: () => valeur,
    set(v) {
      passe.length = 0; // comme Chrome : une écriture du programme rend l'annulation muette
      poser(v, v.length);
    },
  });
  placer(texte.length);
  champ.setSelectionRange = placer;
  champ.setRangeText = (t, debut, fin) => {
    passe.length = 0;
    poser(valeur.slice(0, debut) + t + valeur.slice(fin), debut + t.length);
  };
  champ.annuler = () => {
    if (!passe.length) return;
    poser(...passe.pop());
    dire();
  };
  /** La personne écrit au curseur. */
  champ.taper = (t) => {
    const { selectionStart: debut, selectionEnd: fin } = champ;
    passe.push([valeur, debut]);
    poser(valeur.slice(0, debut) + t + valeur.slice(fin), debut + t.length);
    dire();
  };
  champ.effacer = (n) => {
    placer(champ.selectionStart - n, champ.selectionEnd);
    champ.taper("");
  };
  champ.cliquer = (debut, fin) => {
    placer(debut, fin);
    document.dispatchEvent(new Event("selectionchange"));
  };
  document.execCommand = (commande, _ui, t) => {
    if (document.actif !== champ) return false;
    if (commande === "undo") champ.annuler();
    else champ.taper(t);
    return true;
  };
  return champ;
}

function dicterDans(texte, { focus = true, curseur } = {}) {
  installerDom();
  Object.defineProperty(document, "activeElement", { configurable: true, get: () => document.actif });
  const champ = creerChamp(texte);
  document.body.appendChild(champ);
  if (focus) champ.focus();
  if (curseur !== undefined) champ.setSelectionRange(curseur);
  const dictee = creerDictee(champ);
  return { champ, dictee, entend: (t) => dictee.recevoir(t, false), finit: (t) => dictee.recevoir(t, true) };
}
const souligne = ({ champ, dictee }) => dictee.provisoire && champ.value.slice(dictee.provisoire.debut, dictee.provisoire.fin);

// ── Le texte ────────────────────────────────────────────────────────────

for (const focus of [true, false]) {
  const ou = focus ? "le curseur dans le champ" : "le focus ailleurs";

  test(`le provisoire se remplace, le définitif s'inscrit, et la phrase suivante vient après (${ou})`, () => {
    const d = dicterDans("Bonjour.", { focus });
    d.entend("peux-tu");
    assert.equal(d.champ.value, "Bonjour. Peux-tu");
    assert.equal(souligne(d), "Peux-tu");
    d.entend("peux tu prévoir");
    assert.equal(d.champ.value, "Bonjour. Peux tu prévoir");
    d.finit("Peux-tu prévoir les essais ?");
    assert.equal(d.champ.value, "Bonjour. Peux-tu prévoir les essais ?");
    assert.equal(d.dictee.provisoire, null);
    d.entend("demain");
    assert.equal(d.champ.value, "Bonjour. Peux-tu prévoir les essais ? Demain");
  });

  test(`au milieu d'un texte, au curseur : le reste ne bouge pas (${ou})`, () => {
    const d = dicterDans("Les essais sont prévus.", { focus, curseur: 10 });
    d.entend("sur");
    d.finit("Sur tablette");
    assert.equal(d.champ.value, "Les essais sur tablette sont prévus.");
    d.finit("Et téléphone");
    assert.equal(d.champ.value, "Les essais sur tablette et téléphone sont prévus.");
  });

  test(`un bruit sans suite : le provisoire s'efface, et lui seul (${ou})`, () => {
    const d = dicterDans("Bonjour ", { focus });
    d.entend("Hm");
    d.entend("");
    assert.equal(d.champ.value, "Bonjour ");
    assert.equal(d.dictee.provisoire, null);
  });

  test(`la page est prévenue de chaque écriture : « Envoyer » s'allume (${ou})`, () => {
    const d = dicterDans("", { focus });
    let ecritures = 0;
    d.champ.addEventListener("input", () => (ecritures += 1));
    d.entend("bonjour");
    assert.equal(ecritures, 1);
  });

  test(`corriger au clavier pendant la dictée : la correction reste, la suite vient au curseur (${ou})`, () => {
    const d = dicterDans("", { focus });
    d.entend("rendez-vous mardi");
    d.champ.effacer(5);
    d.champ.taper("jeudi");
    assert.equal(d.dictee.provisoire, null, "ce n'est plus provisoire");
    d.entend("rendez-vous mardi à neuf");
    assert.equal(d.champ.value, "Rendez-vous jeudi à neuf");
    assert.equal(souligne(d), "à neuf");
    d.finit("Rendez-vous mardi à neuf heures.");
    assert.equal(d.champ.value, "Rendez-vous jeudi à neuf heures.");
    d.finit("Merci.");
    assert.equal(d.champ.value, "Rendez-vous jeudi à neuf heures. Merci.");
  });
}

test("le focus ailleurs, un long texte défile jusqu'à ce qu'on vient de dire", () => {
  const d = dicterDans("Bonjour.", { focus: false });
  d.champ.scrollHeight = 500;
  d.entend("la suite");
  assert.equal(d.champ.scrollTop, 500);
  const milieu = dicterDans("Bonjour à tous.", { focus: false, curseur: 7 });
  milieu.champ.scrollHeight = 500;
  milieu.entend("la suite");
  assert.equal(milieu.champ.scrollTop, 0);
});

test("déplacer le curseur : ce qui est écrit reste, la suite va là où l'on est", () => {
  const d = dicterDans("Bonjour ");
  d.entend("à tous");
  d.champ.cliquer(0);
  assert.equal(d.dictee.provisoire, null);
  d.finit("À tous et merci");
  assert.equal(d.champ.value, "Et merci Bonjour à tous");
});

test("un texte choisi n'est pas remplacé : la phrase vient après", () => {
  const d = dicterDans("Bonjour à tous.");
  d.champ.cliquer(0, 7);
  d.finit("Encore");
  assert.equal(d.champ.value, "Bonjour encore à tous.");
});

test("le texte changé par la page sans le dire compte comme un geste", () => {
  const d = dicterDans("Avant");
  d.entend("la suite");
  d.champ.value = "Tout autre chose";
  d.finit("La suite arrive");
  assert.equal(d.champ.value, "Tout autre chose arrive");
});

test("Ctrl+Z retire la phrase dictée d'un coup, puis rend ce qui était écrit avant", () => {
  const d = dicterDans("");
  d.champ.taper("Bonjour ");
  d.entend("à");
  d.entend("à tous");
  d.finit("À tous.");
  d.champ.annuler();
  assert.equal(d.champ.value, "Bonjour ");
  d.champ.annuler();
  assert.equal(d.champ.value, "");
});

test("si l'annulation du navigateur rend autre chose, le texte d'avant revient tel quel", () => {
  const d = dicterDans("Bonjour ");
  d.entend("à");
  const { execCommand } = document;
  document.execCommand = (c, ...reste) => (c === "undo" ? ((d.champ.value = ""), true) : execCommand(c, ...reste));
  d.entend("à tous");
  assert.equal(d.champ.value, "Bonjour à tous");
});

test("Ctrl+Z pendant le provisoire : seule la suite s'écrit encore", () => {
  const d = dicterDans("Bonjour ");
  d.entend("à tous");
  d.champ.annuler();
  d.finit("À tous et merci.");
  assert.equal(d.champ.value, "Bonjour et merci.");
});

test("un accent en cours de frappe n'est pas interrompu : la phrase attend qu'il soit posé", () => {
  const d = dicterDans("Bonjour ");
  d.champ.dispatchEvent(new Event("compositionstart"));
  d.entend("à");
  d.finit("À tous.");
  assert.equal(d.champ.value, "Bonjour ");
  d.champ.taper("ê");
  d.champ.dispatchEvent(new Event("compositionend"));
  assert.equal(d.champ.value, "Bonjour ê à tous.");
});

test("déposer : le provisoire devient du texte, et la phrase suivante est neuve", () => {
  const d = dicterDans("");
  d.entend("à neuf heures");
  d.dictee.deposer();
  assert.equal(d.dictee.provisoire, null);
  assert.equal(d.champ.value, "À neuf heures");
  d.entend("à neuf heures");
  assert.equal(d.champ.value, "À neuf heures à neuf heures");
});

test("les espaces et la majuscule suivent l'endroit", () => {
  for (const [avant, texte, apres, attendu] of [
    ["", "et voilà", "", "Et voilà"],
    ["Bonjour", "Matin", "", " matin"],
    ["Bonjour ", "Matin", "", "matin"],
    ["Fini.", "et voilà", "", " Et voilà"],
    ["Fini\n", "et voilà", "", "Et voilà"],
    ["l’", "Atelier", "", "atelier"],
    ["(", "Matin", ")", "matin"],
    ["Avec ", "SNCF Réseau", "", "SNCF Réseau"],
    ["Bon", "Jour", "ami", " jour "],
    ["Demain", "Matin", ", oui", " matin"],
    ["", "À demain", "", "À demain"],
  ]) {
    assert.equal(ajuster(avant, texte, apres), attendu, JSON.stringify([avant, texte, apres]));
  }
});

test("la suite d'une phrase dont le début est déjà écrit", () => {
  for (const [deja, texte, attendu] of [
    ["matin à", "Matin à neuf heures.", "neuf heures."],
    ["matin a neuf", "Demain matin, à neuf heures.", "heures."],
    ["neuf heures", "9 h demain", "demain"],
    ["je voud", "Je voudrais savoir", "voudrais savoir"],
    ["c'est l'", "C’est l’étage", "étage"],
    ["matin", "Matin ?", ""],
    ["un deux trois", "Un", ""],
  ]) {
    assert.equal(laSuite(deja, texte), attendu, JSON.stringify([deja, texte]));
  }
});

// ── À l'écran ───────────────────────────────────────────────────────────

async function monter({ session = "code", etat = { installee: true, joignable: true, occupee: false }, texte = "" } = {}) {
  installerDom();
  globalThis.window = new (document.body.constructor)("window");
  Object.defineProperty(document, "activeElement", { configurable: true, get: () => document.actif });
  const poser = (balise, id, champs = {}, noeud = document.createElement(balise)) => {
    Object.assign(noeud, { id, ...champs });
    document.body.appendChild(noeud);
    return noeud;
  };
  const page = {
    alerte: poser("div", "voix-alerte"),
    bande: poser("section", "bande-voix", { hidden: true }),
    composer: poser("form", "composer", { hidden: false }),
    calque: poser("div", "dictee-calque", { hidden: true }),
    etat: poser("span", "dictee-etat"),
    dicter: poser("button", "btn-dicter", { hidden: true }),
    parler: poser("button", "btn-parler", { hidden: true }),
  };
  page.champ = creerChamp(texte);
  page.champ.id = "composer-input";
  page.composer.appendChild(page.champ);
  page.dicter.appendChild(document.createElement("span")).textContent = "Dicter";
  const state = createState();
  Object.assign(state, {
    token: "cookie",
    view: "code",
    espace: session === "general" ? "assistant" : "projets",
    projects: [{ slug: "demo", title: "Démo", kind: "code" }],
    sessions: [
      { session_id: "code", kind: "code", slug: "demo", state: "idle" },
      { session_id: "general", kind: "assistant", slug: "assistant", state: "idle" },
    ],
  });
  if (session) setSessionId(state, session);
  const banc = { page, state, appels: [], ouvertures: [] };
  const noter = (nom) => (...a) => void banc.appels.push([nom, ...a]);
  banc.controleur = createVoix({
    state,
    api: { etatDeLaVoix: async () => etat, preparerLaVoix: async (id) => noter("preparer")(id) },
    render: () => banc.controleur.rendre(),
    ouvrirAssistant: noter("ouvrirAssistant"),
    ouvrirGeneral: noter("ouvrirGeneral"),
    assurerConversation: noter("assurerConversation"),
    arreterLeTour: noter("arreterLeTour"),
    ouvrir: (options) => {
      const voix = { options, arretee: 0, reprendre() {}, volume() {}, micro() {} };
      voix.terminer = () => (voix.arretee += 1);
      banc.voix = voix;
      banc.ouvertures.push(voix);
      options.surEtat({ etat: "prepare", etape: "", accord: null });
      return voix;
    },
  });
  banc.controleur.bind();
  await banc.controleur.charger();
  banc.controleur.rendre();
  banc.dire = (texteDit, definitif = false) => banc.voix.options.surTexte({ qui: "vous", texte: texteDit, definitif });
  banc.ecouter = () => banc.voix.options.surEtat({ etat: "ecoute", etape: "", accord: null });
  banc.envoyer = () => page.composer.dispatchEvent(new Event("submit"));
  return banc;
}
async function dicter(options) {
  const banc = await monter(options);
  cliquer(banc.page.dicter);
  await laisserFaire();
  banc.ecouter();
  return banc;
}
const echap = (champs = {}) => document.body.dispatchEvent(new Event("keydown", { bubbles: true, key: "Escape", ...champs }));

for (const session of ["code", "general", ""]) {
  test(`dicter dans ${session || "une conversation à naître"} : le champ reste là, aucune conversation, aucun réveil, aucun envoi`, async () => {
    const banc = await dicter({ session, texte: "Bonjour" });
    let envois = 0;
    banc.page.composer.addEventListener("submit", () => (envois += 1));
    banc.page.composer.requestSubmit = () => (envois += 1);
    assert.equal(banc.voix.options.mode, "dictee");
    assert.equal(banc.page.composer.hidden, false);
    assert.equal(banc.page.bande.hidden, true);
    assert.equal(banc.page.parler.hidden, true);
    assert.match(banc.page.dicter.textContent, /Arrêter la dictée/);
    assert.match(banc.page.etat.textContent, /Dictée en cours/);
    banc.dire("envoie");
    banc.dire("Envoie.", true);
    assert.equal(banc.page.champ.value, "Bonjour envoie.");
    assert.deepEqual([envois, banc.appels, banc.voix.arretee], [0, [], 0]);
  });
}

test("sans service voix, pas de bouton ; champ fermé, bouton éteint", async () => {
  assert.equal((await monter({ etat: { installee: false } })).page.dicter.hidden, true);
  const banc = await monter();
  assert.equal(banc.page.dicter.hidden, false);
  assert.match(banc.page.dicter.textContent, /Dicter/);
  banc.page.champ.disabled = true;
  banc.controleur.rendre();
  assert.equal(banc.page.dicter.disabled, true);
});

test("tant que le service n'écoute pas, l'écran ne dit pas « en cours »", async () => {
  const banc = await monter();
  cliquer(banc.page.dicter);
  assert.match(banc.page.etat.textContent, /La voix se prépare/);
  banc.ecouter();
  assert.match(banc.page.etat.textContent, /Dictée en cours/);
});

test("le provisoire se voit souligné, et seulement tant qu'il l'est", async () => {
  const banc = await dicter({ texte: "Bonjour" });
  banc.dire("à tous");
  assert.equal(banc.page.calque.hidden, false);
  assert.equal(banc.page.calque.textContent, "Bonjour à tous");
  assert.equal(banc.page.calque.querySelector(".dictee-provisoire").textContent, "à tous");
  banc.page.champ.taper("!");
  assert.equal(banc.page.calque.hidden, true);
});

test("« Envoyer » à la main : le provisoire est dans le texte, le micro s'éteint, puis le message part", async () => {
  const banc = await dicter();
  banc.dire("à demain");
  let parti = null;
  banc.page.composer.addEventListener("submit", () => (parti = [banc.page.champ.value, banc.voix.arretee]));
  banc.envoyer();
  assert.deepEqual(parti, ["À demain", 1]);
  banc.page.champ.value = "";
  banc.dire("À demain matin.", true);
  assert.equal(banc.page.champ.value, "", "un texte en retard ne s'écrit plus");
  assert.match(banc.page.dicter.textContent, /Dicter/);
});

test("« Entrée » sur un champ vide n'envoie rien, et la dictée continue", async () => {
  const banc = await dicter();
  banc.envoyer();
  assert.equal(banc.voix.arretee, 0);
});

for (const [nom, partir] of [
  ["Échap", () => echap()],
  ["« Arrêter la dictée »", (b) => cliquer(b.page.dicter)],
  ["changer de conversation", (b) => setSessionId(b.state, "general")],
  ["aller dans une autre vue", (b) => (b.state.view = "reglages")],
  ["se déconnecter", (b) => (b.state.token = "")],
  ["fermer l'onglet", () => window.dispatchEvent(new Event("pagehide"))],
]) {
  test(`${nom} : le micro s'éteint, le texte dicté reste`, async () => {
    const banc = await dicter({ texte: "Bonjour" });
    banc.dire("à tous");
    partir(banc);
    banc.controleur.rendre();
    assert.equal(banc.voix.arretee, 1);
    assert.equal(banc.page.champ.value, "Bonjour à tous");
    assert.equal(banc.page.calque.hidden, true);
    assert.equal(banc.page.etat.textContent, "");
    assert.equal(banc.page.parler.hidden, false);
    banc.dire("À tous et à demain.", true);
    assert.equal(banc.page.champ.value, "Bonjour à tous");
  });
}

test("Échap est d'abord à la fenêtre ouverte, et à l'accent en cours de frappe", async () => {
  const banc = await dicter();
  banc.state.modal = { type: "confirmer" };
  echap();
  banc.state.modal = null;
  echap({ isComposing: true });
  assert.equal(banc.voix.arretee, 0);
});

test("une erreur : la phrase de « Parler », le texte reste, et « Réessayer » reprend la dictée", async () => {
  const banc = await dicter({ texte: "Bonjour" });
  banc.dire("à tous");
  banc.voix.options.surErreur({ code: "occupee", phrase: "" });
  assert.ok(banc.page.alerte.textContent.startsWith("La voix est déjà utilisée ailleurs. Terminez l’autre conversation, puis réessayez."));
  assert.equal(banc.page.champ.value, "Bonjour à tous");
  cliquer(banc.page.alerte.querySelector("button"));
  assert.equal(banc.ouvertures.length, 2);
  assert.equal(banc.voix.options.mode, "dictee");
  assert.equal(banc.page.alerte.textContent, "");
  assert.deepEqual(banc.appels, [], "dans une conversation de code, on ne part pas chez l'Assistant");
});

test("la ligne se coupe et reprend : le provisoire reste, la phrase suivante est neuve", async () => {
  const banc = await dicter();
  banc.dire("à demain");
  banc.voix.options.surEtat({ etat: "prepare", etape: "", accord: null });
  banc.ecouter();
  banc.dire("Bonne journée.", true);
  assert.equal(banc.page.champ.value, "À demain bonne journée.");
});

test("« Parler » et « Dicter » s'excluent : ouvrir l'un ferme l'autre", async () => {
  const banc = await dicter({ session: "general" });
  banc.dire("à demain");
  cliquer(banc.page.parler);
  await laisserFaire();
  assert.equal(banc.ouvertures[0].arretee, 1);
  assert.equal(banc.voix.options.mode, "conversation");
  assert.equal(banc.page.champ.value, "À demain");
  assert.equal(banc.page.composer.hidden, true);
  cliquer(banc.page.dicter);
  assert.equal(banc.ouvertures[1].arretee, 1);
  assert.equal(banc.voix.options.mode, "dictee");
  assert.equal(banc.page.composer.hidden, false);
  assert.equal(banc.page.bande.hidden, true);
});

test("un double clic sur « Dicter » ou « Arrêter la dictée » ne touche pas le bouton qui arrive", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await dicter();
  const garde = () => banc.page.composer.classList.contains("composer-attend");
  assert.ok(garde());
  t.mock.timers.tick(400);
  assert.ok(!garde());
  cliquer(banc.page.dicter);
  assert.ok(garde());
});

test("le curseur va dans le champ, sauf au doigt, où le clavier couvrirait l'écran", async () => {
  const banc = await dicter();
  assert.equal(document.activeElement, banc.page.champ);
  const autre = await monter();
  window.matchMedia = () => ({ matches: false });
  cliquer(autre.page.dicter);
  assert.equal(document.activeElement, autre.page.dicter);
});

test("la dictée passe par sa route, et ne demande aucune lecture", async () => {
  const demandes = [];
  const voix = ouvrirLaVoix({
    mode: "dictee",
    adresse: (id, mode) => (demandes.push([id, mode]), "wss://essai"),
    creerSon: ({ avecLecture }) => (demandes.push(avecLecture), { ouvrir: async () => {}, fermer() {} }),
    creerSocket: () => ({ close() {} }),
  });
  await laisserFaire();
  assert.deepEqual(demandes, [false, ["", "dictee"]]);
  voix.terminer();
});
