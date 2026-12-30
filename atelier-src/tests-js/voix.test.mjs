// La liaison avec le service voix : le contrat voix/1 vu de la page, les coupures et les fins.

import { test } from "node:test";
import assert from "node:assert/strict";

import { ouvrirLaVoix } from "../mcp_gateway/atelier/web/js/voix/liaison.js";

const laisserFaire = async () => {
  for (let n = 0; n < 20; n += 1) await Promise.resolve();
};

class FauxSocket {
  constructor(adresse) {
    this.adresse = adresse;
    this.envois = [];
    this.trames = 0;
    this.ferme = false;
    this.readyState = 0;
    this.bufferedAmount = 0;
  }
  send(quoi) {
    if (typeof quoi === "string") this.envois.push(JSON.parse(quoi));
    else this.trames += 1;
  }
  close() {
    this.ferme = true;
    this.readyState = 3;
  }
  // Ce que fait le relais.
  accepter() {
    this.readyState = 1;
    this.onopen?.();
  }
  dire(type, champs = {}) {
    this.onmessage?.({ data: JSON.stringify({ type, ...champs }) });
  }
  son(generation) {
    const octets = new ArrayBuffer(4 + 8);
    new DataView(octets).setUint32(0, generation, true);
    this.onmessage?.({ data: octets });
  }
  couper(code) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
  get types() {
    return this.envois.map((e) => e.type);
  }
}

class FauxSon {
  constructor(rappels, { refus = "", attendre = null } = {}) {
    Object.assign(this, rappels);
    this.refus = refus;
    this.attendre = attendre;
    this.joues = [];
    this.vidages = 0;
    this.aJouer = false;
    this.fermetures = 0;
    this.reglages = [];
  }
  async ouvrir() {
    await this.attendre;
    if (this.refus) throw Object.assign(new Error(this.refus), { code: this.refus });
  }
  async reprendre() {
    this.repris = true;
  }
  jouer(generation, pcm) {
    this.aJouer = true;
    this.joues.push([generation, pcm.byteLength]);
  }
  vider() {
    this.aJouer = false;
    this.vidages += 1;
  }
  baisser(v) {
    this.reglages.push(["baisser", v]);
  }
  volume(v) {
    this.reglages.push(["volume", v]);
  }
  micro(v) {
    this.reglages.push(["micro", v]);
  }
  fermer() {
    this.fermetures += 1;
  }
}

async function ouvrir({ sessionId = "s-1", mode = "conversation", refus = "", attendre = null, accepter = true } = {}) {
  const banc = { sockets: [], etats: [], textes: [], erreurs: [] };
  banc.voix = ouvrirLaVoix({
    sessionId,
    mode,
    surEtat: (e) => banc.etats.push(e),
    surTexte: (t) => banc.textes.push(t),
    surErreur: (e) => banc.erreurs.push(e),
    adresse: (id, m) => `wss://atelier.exemple/${m}/${id}`,
    creerSon: (rappels) => (banc.son = new FauxSon(rappels, { refus, attendre })),
    creerSocket: (adresse) => {
      const socket = new FauxSocket(adresse);
      banc.sockets.push(socket);
      return socket;
    },
  });
  await laisserFaire();
  Object.defineProperty(banc, "socket", { get: () => banc.sockets.at(-1) });
  if (accepter && banc.socket) {
    banc.socket.accepter();
    banc.socket.dire("etat", { etat: "ecoute" });
  }
  return banc;
}
const dernier = (banc) => banc.etats.at(-1);

// ── L'ouverture ─────────────────────────────────────────────────────────

test("« ouvrir » part en premier, le son du micro ensuite", async () => {
  const banc = await ouvrir({ accepter: false });
  assert.equal(banc.socket.adresse, "wss://atelier.exemple/conversation/s-1");
  assert.equal(dernier(banc).etat, "prepare");
  banc.son.surTrame(new ArrayBuffer(1024));
  assert.equal(banc.socket.trames, 0, "rien avant l'ouverture");
  banc.socket.accepter();
  banc.son.surTrame(new ArrayBuffer(1024));
  assert.deepEqual(banc.socket.envois, [{ type: "ouvrir", mode: "conversation", canal: "page", cadence_sortie: 24000 }]);
  assert.equal(banc.socket.trames, 1);
});

test("la conversation naît une fois le micro accordé, et la liaison attend les deux", async () => {
  let accorder;
  let naitre;
  let demandes = 0;
  const banc = await ouvrir({
    sessionId: () => {
      demandes += 1;
      return new Promise((r) => (naitre = r));
    },
    attendre: new Promise((r) => (accorder = r)),
    accepter: false,
  });
  assert.equal(demandes, 0);
  accorder();
  await laisserFaire();
  assert.equal(demandes, 1);
  assert.equal(banc.sockets.length, 0);
  naitre("s-2");
  await laisserFaire();
  assert.equal(banc.socket.adresse, "wss://atelier.exemple/conversation/s-2");
});

for (const code of ["refuse", "sans_micro", "indisponible"]) {
  test(`micro ${code} : aucune conversation ne naît`, async () => {
    let demandes = 0;
    const banc = await ouvrir({ sessionId: async () => (demandes += 1), refus: code });
    assert.equal(demandes, 0);
    assert.deepEqual(banc.erreurs, [{ code, phrase: "" }]);
  });
}

test("terminé avant que le micro soit accordé : aucune conversation ne naît", async () => {
  let accorder;
  let demandes = 0;
  const banc = await ouvrir({ sessionId: async () => (demandes += 1), attendre: new Promise((r) => (accorder = r)), accepter: false });
  banc.voix.terminer();
  accorder();
  await laisserFaire();
  assert.equal(demandes, 0);
});

test("une panne du navigateur n'a pas de code à elle : la voix est indisponible", async () => {
  const banc = await ouvrir({ refus: 11 }); // InvalidStateError
  assert.deepEqual(banc.erreurs, [{ code: "indisponible", phrase: "" }]);
});

for (const [nom, erreur, phrase] of [
  ["le service dit pourquoi", Object.assign(new Error("Trop de conversations ouvertes"), { status: 409 }), "Trop de conversations ouvertes"],
  ["le réseau manque", new TypeError("Failed to fetch"), ""],
]) {
  test(`conversation non créée, ${nom} : indisponible`, async () => {
    const banc = await ouvrir({ sessionId: async () => { throw erreur; }, accepter: false });
    assert.deepEqual(banc.erreurs, [{ code: "indisponible", phrase }]);
    assert.equal(banc.son.fermetures, 1);
  });
}

test("terminé pendant que la conversation naît : aucune liaison ne s'ouvre", async () => {
  let naitre;
  const banc = await ouvrir({ sessionId: () => new Promise((r) => (naitre = r)), accepter: false });
  banc.voix.terminer();
  naitre("s-2");
  await laisserFaire();
  assert.equal(banc.sockets.length, 0);
  assert.equal(banc.son.fermetures, 1);
});

for (const code of ["refuse", "sans_micro"]) {
  test(`micro ${code} : l'erreur est dite, aucune place n'est prise`, async () => {
    const banc = await ouvrir({ refus: code });
    assert.deepEqual(banc.erreurs, [{ code, phrase: "" }]);
    assert.equal(banc.sockets.length, 0);
    assert.equal(banc.son.fermetures, 1);
  });
}

// ── Le son reçu ─────────────────────────────────────────────────────────

test("les trames d'une génération passée sont jetées, « vider » vide la lecture", async () => {
  const banc = await ouvrir();
  banc.socket.son(0);
  banc.socket.dire("vider", { generation: 2 });
  assert.equal(banc.son.vidages, 1);
  banc.socket.son(0);
  banc.socket.son(1);
  banc.socket.son(2);
  assert.deepEqual(banc.son.joues, [[0, 8], [2, 8]], "sans les quatre octets de la génération");
});

test("« joue » part une fois au début et une fois à la fin, avec la génération", async () => {
  const banc = await ouvrir();
  banc.socket.dire("vider", { generation: 4 });
  banc.socket.son(4);
  banc.son.surLecture({ actif: true, generation: 4 });
  banc.socket.son(4);
  banc.son.surLecture({ actif: false, generation: 4 });
  assert.deepEqual(banc.socket.envois.slice(1), [
    { type: "joue", actif: true, generation: 4 },
    { type: "joue", actif: false, generation: 4 },
  ]);
});

test("faire taire vide tout de suite, sans attendre « vider »", async () => {
  const banc = await ouvrir();
  banc.socket.son(0);
  banc.voix.couper();
  assert.equal(banc.son.vidages, 1);
  assert.equal(banc.socket.types.at(-1), "couper");
  banc.socket.son(0);
  assert.equal(banc.son.joues.length, 1, "ce qui était en route ne se joue pas");
  banc.socket.dire("vider", { generation: 1 });
  banc.socket.son(1);
  assert.equal(banc.son.joues.length, 2);
});

test("faire taire quand rien ne se joue ne rend pas muette la réponse à venir", async () => {
  const banc = await ouvrir();
  banc.voix.couper();
  banc.socket.son(0);
  assert.equal(banc.son.joues.length, 1);
});

test("si le service n'avait plus rien à couper, la phrase suivante s'entend", async () => {
  const banc = await ouvrir();
  banc.socket.son(0);
  banc.voix.couper(); // il croyait avoir fini : aucun « vider » ne viendra
  banc.socket.dire("etat", { etat: "parle" });
  banc.socket.son(0);
  assert.equal(banc.son.joues.length, 2);
});

test("« baisser » et le volume vont au son", async () => {
  const banc = await ouvrir();
  banc.socket.dire("baisser", { actif: true });
  banc.socket.dire("baisser", { actif: false });
  banc.voix.volume(0.3);
  assert.deepEqual(banc.son.reglages.slice(-3), [["baisser", true], ["baisser", false], ["volume", 0.3]]);
});

// ── Ce qui se montre ────────────────────────────────────────────────────

test("l'état, l'étape et la demande d'accord suivent le service", async () => {
  const banc = await ouvrir();
  assert.deepEqual(dernier(banc), { etat: "ecoute", etape: "", accord: null });
  banc.socket.dire("etape", { texte: "Je lis un fichier." });
  banc.socket.dire("etat", { etat: "reflechit" });
  assert.deepEqual(dernier(banc), { etat: "reflechit", etape: "Je lis un fichier.", accord: null });
  banc.socket.dire("accord_attendu", { outil: "Bash", objet: "ls" });
  banc.socket.dire("etat", { etat: "parle" });
  banc.socket.dire("etat", { etat: "ecoute" });
  assert.deepEqual(dernier(banc), { etat: "ecoute", etape: "", accord: { outil: "Bash" } }, "dite, la demande attend toujours");
  banc.socket.dire("etat", { etat: "reflechit" });
  assert.equal(dernier(banc).accord, null, "accordée, l'agent reprend");
  banc.socket.dire("accord_attendu", { outil: "Read", objet: "" });
  banc.socket.dire("etat", { etat: "parle" });
  assert.deepEqual(dernier(banc).accord, { outil: "Read" }, "une autre dort encore : le service la redit");
});

test("ce qui est dit remonte avec qui l'a dit", async () => {
  const banc = await ouvrir();
  banc.socket.dire("texte", { qui: "vous", texte: "et les essais", definitif: false });
  assert.deepEqual(banc.textes, [{ qui: "vous", texte: "et les essais", definitif: false }]);
});

test("un type inconnu ou un message illisible ne casse rien", async () => {
  const banc = await ouvrir();
  banc.socket.dire("nouveaute", {});
  banc.socket.onmessage({ data: "{" });
  assert.deepEqual(banc.erreurs, []);
});

// ── Appuyer pour parler ─────────────────────────────────────────────────

test("relâcher après avoir tenu conclut la phrase, une fois le dernier mot parti", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  banc.voix.micro(false);
  banc.voix.tenir(true);
  assert.deepEqual(banc.son.reglages.at(-1), ["micro", true]);
  banc.voix.tenir(false);
  assert.ok(!banc.socket.types.includes("fin_de_parole"));
  t.mock.timers.tick(200);
  assert.deepEqual(banc.son.reglages.at(-1), ["micro", false]);
  assert.equal(banc.socket.types.at(-1), "fin_de_parole");

  banc.voix.tenir(true);
  banc.voix.tenir(false);
  banc.voix.tenir(true);
  t.mock.timers.tick(200);
  assert.deepEqual(banc.son.reglages.at(-1), ["micro", true], "repris aussitôt, le micro reste ouvert");
});

// ── La fin d'une dictée ─────────────────────────────────────────────────

async function conclure(t, { avant = () => {}, ...options } = {}) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir({ mode: "dictee", ...options });
  avant(banc);
  banc.finie = false;
  banc.voix.conclure().then(() => (banc.finie = true));
  await laisserFaire();
  return banc;
}
const FIN_DE_LA_PHRASE = { qui: "vous", texte: "", definitif: true };

test("conclure : le micro se coupe après la traîne, la ligne attend la fin de la phrase", async (t) => {
  const banc = await conclure(t);
  t.mock.timers.tick(150);
  assert.deepEqual(banc.son.reglages.at(-1), ["micro", false]);
  assert.equal(banc.socket.types.at(-1), "fin_de_parole");
  banc.socket.dire("texte", { qui: "vous", texte: "À dem", definitif: false });
  banc.socket.dire("texte", { qui: "vous", texte: "", definitif: false });
  banc.socket.dire("texte", { qui: "vous", texte: "À demain.", definitif: true });
  await laisserFaire();
  assert.equal(banc.finie, false);
  banc.socket.dire("texte", FIN_DE_LA_PHRASE);
  await laisserFaire();
  assert.deepEqual([banc.finie, banc.socket.types.at(-1), banc.son.fermetures], [true, "fermer", 1]);
  assert.deepEqual(banc.textes.map((x) => x.texte), ["À dem", "", "À demain."], "le signal n'est pas un texte");
});

test("conclure : deux secondes au plus, à partir du geste", async (t) => {
  const banc = await conclure(t);
  t.mock.timers.tick(1999);
  await laisserFaire();
  assert.equal(banc.finie, false);
  t.mock.timers.tick(1);
  await laisserFaire();
  assert.deepEqual([banc.finie, banc.son.fermetures, banc.erreurs], [true, 1, []]);
});

for (const [nom, finir] of [
  ["la ligne se coupe", (b) => b.socket.couper(1006)],
  ["le service échoue", (b) => b.socket.dire("erreur", { code: "ecoute_en_panne", phrase: "Je n'entends plus." })],
  ["on ferme sans attendre", (b) => b.voix.terminer()],
]) {
  test(`conclure, puis ${nom} : c'est fini, sans reprise ni alerte`, async (t) => {
    const banc = await conclure(t);
    finir(banc);
    await laisserFaire();
    t.mock.timers.tick(10000);
    assert.deepEqual([banc.finie, banc.sockets.length, banc.erreurs, banc.son.fermetures], [true, 1, [], 1]);
  });
}

test("conclure sans ligne ouverte n'attend rien", async (t) => {
  const banc = await conclure(t, { avant: (b) => b.socket.couper(1006) });
  assert.equal(banc.finie, true);
  t.mock.timers.tick(10000);
  assert.equal(banc.sockets.length, 1);
});

// ── Les coupures ────────────────────────────────────────────────────────

for (const [nom, code, mode] of [
  ["la page perd l'Atelier", 1006, "conversation"],
  ["l'Atelier perd le service", 1011, "conversation"],
  ["l'Atelier perd le service, en dictée", 1011, "dictee"],
]) {
  test(`${nom} : trois reprises à 1, 2 et 4 s, puis la voix est coupée`, async (t) => {
    t.mock.timers.enable({ apis: ["setTimeout"] });
    const banc = await ouvrir({ mode });
    banc.socket.dire("baisser", { actif: true });
    for (const [n, delai] of [1000, 2000, 4000].entries()) {
      banc.socket.couper(code);
      assert.equal(dernier(banc).etat, "prepare");
      assert.deepEqual(banc.son.reglages.at(-1), ["baisser", false]);
      t.mock.timers.tick(delai - 1);
      assert.equal(banc.sockets.length, n + 1);
      t.mock.timers.tick(1);
      assert.equal(banc.sockets.length, n + 2);
    }
    assert.deepEqual(banc.erreurs, []);
    banc.socket.couper(code);
    assert.deepEqual(banc.erreurs, [{ code: "coupee", phrase: "" }]);
    assert.equal(banc.son.fermetures, 1);
    t.mock.timers.tick(60000);
    assert.equal(banc.sockets.length, 4);
  });
}

test("une reprise réussie repart de la génération zéro, et rend ses trois essais", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  banc.socket.dire("vider", { generation: 7 });
  for (let n = 0; n < 5; n += 1) {
    banc.socket.couper(1006);
    t.mock.timers.tick(1000);
    banc.socket.accepter();
    banc.socket.dire("etat", { etat: "prepare" });
    banc.socket.dire("etat", { etat: "ecoute" });
  }
  assert.equal(banc.sockets.length, 6);
  banc.socket.son(0);
  assert.deepEqual(banc.son.joues, [[0, 8]]);
  assert.deepEqual(banc.erreurs, []);
});

test("une liaison qui n'avance plus est tenue pour perdue", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  const morte = banc.socket;
  morte.bufferedAmount = 32000 * 6;
  banc.son.surTrame(new ArrayBuffer(1024));
  assert.ok(morte.ferme);
  morte.onclose?.({ code: 1006 });
  t.mock.timers.tick(1000);
  assert.equal(banc.sockets.length, 2, "une seule reprise");
});

test("la voix qui n'a jamais répondu est indisponible, non coupée", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir({ accepter: false });
  for (const delai of [1000, 2000, 4000]) {
    banc.socket.couper(1011);
    t.mock.timers.tick(delai);
  }
  banc.socket.couper(1011);
  assert.deepEqual(banc.erreurs, [{ code: "indisponible", phrase: "" }]);
});

for (const [nom, code, attendu] of [
  ["remplacé par un autre échange", 4409, "remplacee"],
  ["session finie", 4401, "coupee"],
  ["accès refusé", 4403, "coupee"],
  ["fin ordinaire", 1000, "coupee"],
]) {
  test(`${nom} (${code}) : aucune reprise`, async (t) => {
    t.mock.timers.enable({ apis: ["setTimeout"] });
    const banc = await ouvrir();
    banc.socket.couper(code);
    t.mock.timers.tick(10000);
    assert.equal(banc.sockets.length, 1);
    assert.deepEqual(banc.erreurs, [{ code: attendu, phrase: "" }]);
  });
}

test("déjà utilisée ailleurs : le service le dit, puis ferme", async () => {
  const banc = await ouvrir({ accepter: false });
  banc.socket.accepter();
  banc.socket.dire("erreur", { code: "occupe", phrase: "La voix est déjà utilisée ailleurs" });
  banc.socket.couper(4409);
  assert.deepEqual(banc.erreurs, [{ code: "occupee", phrase: "" }]);
});

test("à la reprise, notre propre place peut mettre un instant à se libérer", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  banc.socket.couper(1006);
  t.mock.timers.tick(1000);
  banc.socket.accepter();
  banc.socket.dire("erreur", { code: "occupe", phrase: "La voix est déjà utilisée ailleurs" });
  banc.socket.couper(4409);
  assert.deepEqual(banc.erreurs, []);
  t.mock.timers.tick(2000);
  assert.equal(banc.sockets.length, 3);
});

test("ce que le service dit en s'arrêtant est rendu tel quel, sans reprise", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  banc.socket.dire("erreur", { code: "voix_en_panne", phrase: "La voix ne répond plus : la réponse est à l'écran." });
  banc.socket.couper(1000);
  t.mock.timers.tick(10000);
  assert.deepEqual(banc.erreurs, [{ code: "coupee", phrase: "La voix ne répond plus : la réponse est à l'écran." }]);
  assert.equal(banc.sockets.length, 1);
});

test("un micro débranché arrête l'échange", async () => {
  const banc = await ouvrir();
  banc.son.surPerte();
  assert.deepEqual(banc.erreurs, [{ code: "sans_micro", phrase: "" }]);
  assert.ok(banc.socket.ferme);
});

// ── La fin ──────────────────────────────────────────────────────────────

test("« Terminer » ferme l'échange et le micro, une seule fois, sans erreur ni reprise", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  const { socket } = banc;
  banc.voix.terminer();
  banc.voix.terminer();
  assert.equal(socket.types.at(-1), "fermer");
  assert.ok(socket.ferme);
  socket.onclose?.({ code: 1006 });
  t.mock.timers.tick(10000);
  assert.equal(banc.sockets.length, 1);
  assert.equal(banc.son.fermetures, 1);
  assert.deepEqual(banc.erreurs, []);
});

test("terminé pendant une reprise : plus rien ne se rouvre", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const banc = await ouvrir();
  banc.socket.couper(1006);
  banc.voix.terminer();
  t.mock.timers.tick(10000);
  assert.equal(banc.sockets.length, 1);
});
