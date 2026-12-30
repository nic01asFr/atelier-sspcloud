/** Le micro : ce qu'il capte part en trames de 32 ms, à 16 kHz, en 16 bits (contrat voix/1). */

import { Cadence, versPcm16 } from "./cadence.js";

const CADENCE_DU_SERVICE = 16000;
const TRAME = 512;

class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.cadence = new Cadence(sampleRate, CADENCE_DU_SERVICE);
    this.trame = new Float32Array(TRAME);
    this.remplis = 0;
  }

  process([entree]) {
    const voie = entree?.[0];
    if (!voie) return true;
    for (const valeur of this.cadence.passer(voie)) {
      this.trame[this.remplis] = valeur;
      this.remplis += 1;
      if (this.remplis === TRAME) {
        const { buffer } = versPcm16(this.trame);
        this.port.postMessage(buffer, [buffer]);
        this.remplis = 0;
      }
    }
    return true;
  }
}

registerProcessor("capture", Capture);
