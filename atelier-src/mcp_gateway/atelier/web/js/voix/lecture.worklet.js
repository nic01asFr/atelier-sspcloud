/**
 * La lecture : joue à la suite ce qu'on lui envoie, et dit quand elle commence et quand elle finit.
 *
 * Reçoit `{ generation, pcm }` (24 kHz, 16 bits) ou `{ vider: true }` ; envoie `{ actif, generation }`.
 */

import { Cadence, dePcm16 } from "./cadence.js";

const CADENCE_DU_SERVICE = 24000;
/** Ce qu'on garde d'avance avant de commencer : un réseau irrégulier hacherait les premiers mots. */
const AVANCE_S = 0.08;

class Lecture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.port.onmessage = ({ data }) => (data.vider ? this.vider() : this.ajouter(data));
    this.avance = AVANCE_S * sampleRate;
    this.actif = false;
    this.generation = 0;
    this.oublier();
  }

  oublier() {
    this.cadence = new Cadence(CADENCE_DU_SERVICE, sampleRate);
    this.file = [];
    this.pris = 0; // dans le premier morceau de la file
    this.restent = 0; // en tout
    this.attendu = 0; // depuis le premier morceau reçu
  }

  ajouter({ generation, pcm }) {
    const son = this.cadence.passer(dePcm16(pcm));
    this.file.push({ generation, son });
    this.restent += son.length;
  }

  vider() {
    this.oublier();
    this.annoncer(false);
  }

  annoncer(actif) {
    if (actif === this.actif) return;
    this.actif = actif;
    this.port.postMessage({ actif, generation: this.generation });
  }

  process(_entrees, [sortie]) {
    const voie = sortie[0];
    if (!this.restent) return true;
    if (!this.actif) {
      this.attendu += voie.length;
      // Le temps compte autant que l'avance : un son très court ne l'atteindrait jamais.
      if (this.restent < this.avance && this.attendu < this.avance) return true;
      this.generation = this.file[0].generation;
      this.annoncer(true);
    }
    for (let n = 0; n < voie.length && this.restent; n += 1) voie[n] = this.prendre();
    if (!this.restent) {
      this.file = [];
      this.pris = this.attendu = 0;
      this.annoncer(false);
    }
    return true;
  }

  prendre() {
    while (this.pris >= this.file[0].son.length) {
      this.file.shift();
      this.pris = 0;
    }
    this.generation = this.file[0].generation;
    this.restent -= 1;
    this.pris += 1;
    return this.file[0].son[this.pris - 1];
  }
}

registerProcessor("lecture", Lecture);
