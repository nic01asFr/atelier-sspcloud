// Le son de la voix : la cadence, le micro mis en trames, la lecture, et ce que le navigateur en tient.

import { test } from "node:test";
import assert from "node:assert/strict";

const JS = "../mcp_gateway/atelier/web/js/voix/";
const { Cadence, versPcm16, dePcm16 } = await import(`${JS}cadence.js`);
const { creerSon } = await import(`${JS}son.js`);

const TRANCHE = 128; // ce qu'un worklet reçoit à la fois

/** Charge un worklet comme le navigateur : ses globales, puis la classe qu'il déclare. */
async function chargerLeWorklet(nom, cadence) {
  let classe;
  globalThis.sampleRate = cadence;
  globalThis.AudioWorkletProcessor = class {
    constructor() {
      this.envois = [];
      this.port = { onmessage: null, postMessage: (m) => this.envois.push(m) };
    }
  };
  globalThis.registerProcessor = (_nom, c) => (classe = c);
  await import(`${JS}${nom}.worklet.js?cadence=${cadence}-${Math.random()}`);
  return new classe();
}

function sinus(frequence, cadence, duree) {
  return Float32Array.from({ length: cadence * duree }, (_, n) => 0.5 * Math.sin((2 * Math.PI * frequence * n) / cadence));
}

/** La fréquence d'un son pur, d'après ses passages par zéro en montant, et son niveau, loin des bords. */
function mesurer(son, cadence) {
  const milieu = son.slice(Math.floor(son.length * 0.2), Math.floor(son.length * 0.8));
  let premier = -1;
  let dernier = -1;
  let tours = -1;
  for (let n = 1; n < milieu.length; n += 1) {
    if (milieu[n - 1] < 0 && milieu[n] >= 0) {
      dernier = n - milieu[n] / (milieu[n] - milieu[n - 1]);
      if (premier < 0) premier = dernier;
      tours += 1;
    }
  }
  const efficace = Math.sqrt(milieu.reduce((s, v) => s + v * v, 0) / milieu.length);
  return { frequence: (tours * cadence) / (dernier - premier), efficace };
}

function passerParTranches(cadence, son) {
  const morceaux = [];
  for (let n = 0; n < son.length; n += TRANCHE) morceaux.push(...cadence.passer(son.subarray(n, n + TRANCHE)));
  return Float32Array.from(morceaux);
}

// ── La cadence ──────────────────────────────────────────────────────────

for (const [de, vers] of [[48000, 16000], [44100, 16000], [24000, 48000], [24000, 44100]]) {
  test(`de ${de} à ${vers} Hz : un son de 440 Hz reste à 440 Hz, au même niveau, de la même durée`, () => {
    const rendu = passerParTranches(new Cadence(de, vers), sinus(440, de, 1));
    assert.ok(Math.abs(rendu.length - vers) <= vers * 0.032, `longueur ${rendu.length}`);
    const { frequence, efficace } = mesurer(rendu, vers);
    assert.ok(Math.abs(frequence - 440) < 0.5, `fréquence ${frequence}`);
    assert.ok(Math.abs(efficace - 0.5 / Math.SQRT2) < 0.005, `niveau ${efficace}`);
  });
}

test("ce que 16 kHz ne peut pas porter est retiré, au lieu de se replier dans la voix", () => {
  const rendu = passerParTranches(new Cadence(48000, 16000), sinus(11000, 48000, 1));
  assert.ok(mesurer(rendu, 16000).efficace < 0.005);
});

test("les échantillons passent en 16 bits et en reviennent, sans déborder", () => {
  assert.deepEqual([...versPcm16(Float32Array.of(0, 1, -1, 2, -2))], [0, 32767, -32767, 32767, -32767]);
  assert.deepEqual([...dePcm16(Int16Array.of(0, 16384, -32768).buffer)], [0, 0.5, -1]);
});

// ── Le micro ────────────────────────────────────────────────────────────

test("le micro sort en trames de 32 ms à 16 kHz, en 16 bits", async () => {
  const capture = await chargerLeWorklet("capture", 48000);
  const son = sinus(440, 48000, 1);
  for (let n = 0; n < son.length; n += TRANCHE) assert.equal(capture.process([[son.subarray(n, n + TRANCHE)]]), true);
  assert.ok(capture.envois.every((t) => t.byteLength === 1024), "512 échantillons de 2 octets");
  assert.ok(Math.abs(capture.envois.length * 512 - 16000) <= 512, "la durée est juste à une trame près");
  const recu = Float32Array.from(capture.envois.flatMap((t) => [...dePcm16(t)]));
  assert.ok(Math.abs(mesurer(recu, 16000).frequence - 440) < 0.5);
});

test("sans micro branché, la capture attend", async () => {
  const capture = await chargerLeWorklet("capture", 48000);
  assert.equal(capture.process([[]]), true);
  assert.deepEqual(capture.envois, []);
});

// ── La lecture ──────────────────────────────────────────────────────────

const trame24k = (valeur, ms = 40) => new Int16Array(24 * ms).fill(valeur).buffer;

/** Fait tourner la lecture et rend ce qui sort. */
function ecouter(lecture, ms, cadence = 48000) {
  const sorti = [];
  for (let n = 0; n < (cadence * ms) / 1000; n += TRANCHE) {
    const voie = new Float32Array(TRANCHE);
    lecture.process([], [[voie]]);
    sorti.push(...voie);
  }
  return sorti;
}
const dire = (lecture, generation, ms, valeur = 16384) =>
  lecture.port.onmessage({ data: { generation, pcm: trame24k(valeur, ms) } });

test("la lecture dit une fois qu'elle commence, une fois qu'elle finit, avec la génération", async () => {
  const lecture = await chargerLeWorklet("lecture", 48000);
  ecouter(lecture, 100);
  assert.deepEqual(lecture.envois, [], "le silence ne s'annonce pas");
  for (let n = 0; n < 5; n += 1) dire(lecture, 3, 40);
  const sorti = ecouter(lecture, 150);
  assert.deepEqual(lecture.envois, [{ actif: true, generation: 3 }]);
  assert.ok(Math.abs(sorti.at(-1) - 0.5) < 0.001, "au niveau reçu");
  ecouter(lecture, 200);
  assert.deepEqual(lecture.envois, [{ actif: true, generation: 3 }, { actif: false, generation: 3 }]);
});

test("un son plus court que l'avance prise se joue quand même", async () => {
  const lecture = await chargerLeWorklet("lecture", 48000);
  dire(lecture, 0, 20);
  assert.ok(Math.max(...ecouter(lecture, 200)) > 0.3);
  assert.equal(lecture.envois.length, 2);
});

test("vider se tait aussitôt, et la lecture dit qu'elle a fini", async () => {
  const lecture = await chargerLeWorklet("lecture", 48000);
  dire(lecture, 0, 1000);
  ecouter(lecture, 200);
  lecture.port.onmessage({ data: { vider: true } });
  assert.ok(ecouter(lecture, 100).every((v) => v === 0));
  assert.deepEqual(lecture.envois, [{ actif: true, generation: 0 }, { actif: false, generation: 0 }]);
  dire(lecture, 1, 200);
  ecouter(lecture, 100);
  assert.deepEqual(lecture.envois.at(-1), { actif: true, generation: 1 });
});

// ── Ce que le navigateur tient ──────────────────────────────────────────

/** Un navigateur au minimum : un contexte, un micro, et des nœuds qui retiennent ce qu'on leur envoie. */
function fauxNavigateur({ refus = "", attendre = null, sansModules = false } = {}) {
  const vus = { pistes: [], noeuds: {}, modules: [], demandes: [], contextes: [] };
  class Contexte {
    constructor() {
      this.state = "running";
      this.sampleRate = 48000;
      this.currentTime = 0;
      this.destination = {};
      this.audioWorklet = { addModule: async (u) => {
        vus.modules.push(String(u));
        if (sansModules) throw Object.assign(new Error("Unable to load a worklet's module."), { name: "AbortError", code: 20 });
      } };
      vus.contextes.push(this);
    }
    createGain() {
      this.gain = { gain: { value: 1, setTargetAtTime(v) { this.value = v; } }, connect: () => {} };
      return this.gain;
    }
    createMediaStreamSource() {
      return { connect: () => {}, disconnect: () => {} };
    }
    async resume() {
      this.state = "running";
    }
    async close() {
      this.state = "closed";
    }
  }
  return {
    vus,
    AudioContext: Contexte,
    AudioWorkletNode: class {
      constructor(_contexte, nom) {
        this.recus = [];
        this.port = { postMessage: (m) => this.recus.push(m), onmessage: null };
        vus.noeuds[nom] = this;
      }
      connect() {}
      disconnect() {}
    },
    mediaDevices: {
      async getUserMedia(contraintes) {
        vus.demandes.push(contraintes);
        await attendre;
        if (refus) throw Object.assign(new Error(refus), { name: refus });
        const piste = { enabled: true, arretee: false, stop() { this.arretee = true; }, addEventListener(_t, f) { this.fin = f; } };
        vus.pistes.push(piste);
        return { getTracks: () => [piste], getAudioTracks: () => [piste] };
      },
    },
  };
}

test("le contexte naît dans le clic, le micro s'ouvre avec ses trois corrections", async () => {
  const nav = fauxNavigateur();
  const son = creerSon({ nav });
  assert.equal(nav.vus.contextes.length, 1, "avant toute attente");
  await son.ouvrir();
  const { audio } = nav.vus.demandes[0];
  assert.deepEqual([audio.echoCancellation, audio.noiseSuppression, audio.autoGainControl], [true, true, true]);
  assert.equal(nav.vus.modules.length, 2);
});

test("en dictée, rien ne se joue : la lecture ne se charge pas", async () => {
  const nav = fauxNavigateur();
  const trames = [];
  const son = creerSon({ nav, avecLecture: false, surTrame: (t) => trames.push(t) });
  await son.ouvrir();
  assert.deepEqual([nav.vus.modules.length, Object.keys(nav.vus.noeuds)], [1, ["capture"]]);
  nav.vus.noeuds.capture.port.onmessage({ data: new ArrayBuffer(1024) });
  son.jouer(1, new ArrayBuffer(8));
  son.vider();
  assert.deepEqual([trames.length, son.aJouer], [1, false]);
});

test("le volume part de 60 %, baisse à 12 % pendant qu'on parle, puis revient", async () => {
  const nav = fauxNavigateur();
  const son = creerSon({ nav });
  await son.ouvrir();
  const { gain } = nav.vus.contextes[0].gain;
  assert.equal(gain.value, 0.6);
  son.baisser(true);
  assert.equal(gain.value, 0.12);
  son.volume(0.8);
  assert.equal(gain.value, 0.12, "régler le volume pendant ce temps ne remonte pas la voix");
  son.baisser(false);
  assert.equal(gain.value, 0.8);
  son.volume(0.05);
  son.baisser(true);
  assert.equal(gain.value, 0.05, "baisser ne monte jamais le son");
});

for (const [nom, code] of [["NotAllowedError", "refuse"], ["NotFoundError", "sans_micro"], ["NotReadableError", "sans_micro"]]) {
  test(`${nom} : ${code}, et rien ne reste ouvert`, async () => {
    const nav = fauxNavigateur({ refus: nom });
    const son = creerSon({ nav });
    await assert.rejects(son.ouvrir(), { code });
    son.fermer();
    assert.equal(nav.vus.contextes[0].state, "closed");
  });
}

test("un module de son qui ne se charge pas : la voix est indisponible, le micro n'y est pour rien", async () => {
  const nav = fauxNavigateur({ sansModules: true });
  const son = creerSon({ nav });
  await assert.rejects(son.ouvrir(), { code: "indisponible" });
  son.fermer();
  assert.ok(nav.vus.pistes[0].arretee);
});

test("fermer arrête la piste du micro, même accordée après coup", async () => {
  const nav = fauxNavigateur();
  const son = creerSon({ nav });
  await son.ouvrir();
  son.fermer();
  son.fermer();
  assert.ok(nav.vus.pistes[0].arretee);
  assert.equal(nav.vus.contextes[0].state, "closed");

  let accorder;
  const lent = fauxNavigateur({ attendre: new Promise((r) => (accorder = r)) });
  const parti = creerSon({ nav: lent });
  const ouverture = parti.ouvrir();
  parti.fermer();
  accorder();
  await ouverture;
  assert.ok(lent.vus.pistes[0].arretee, "accordé une fois la bande fermée, le micro s'éteint aussitôt");
});

test("un micro débranché se signale, un micro qu'on arrête non", async () => {
  const nav = fauxNavigateur();
  let pertes = 0;
  const son = creerSon({ nav, surPerte: () => (pertes += 1) });
  await son.ouvrir();
  nav.vus.pistes[0].fin();
  assert.equal(pertes, 1);
  son.fermer();
  nav.vus.pistes[0].fin();
  assert.equal(pertes, 1);
});

test("un contexte suspendu en arrière-plan se reprend au retour", async () => {
  const nav = fauxNavigateur();
  const son = creerSon({ nav });
  await son.ouvrir();
  nav.vus.contextes[0].state = "suspended";
  await son.reprendre();
  assert.equal(nav.vus.contextes[0].state, "running");
});
