/**
 * Changer la cadence d'un son qui arrive par morceaux, et le passer en 16 bits.
 *
 * Le navigateur capte et joue à la cadence de la machine (48 kHz le plus souvent) ; le service voix
 * écoute à 16 kHz et parle à 24 kHz. Le filtre retire ce que la cadence d'arrivée ne peut pas porter :
 * sans lui, les sifflantes se replieraient dans la voix.
 *
 * Module sans DOM ni globale : les worklets du son l'importent.
 */

/** Passages par zéro du filtre de chaque côté : plus il y en a, plus la coupure est nette. */
const ZEROS = 16;
/** Part de la bande gardée ; le reste laisse au filtre la place de descendre. */
const BANDE = 0.92;

const pgcd = (a, b) => (b ? pgcd(b, a % b) : a);

export class Cadence {
  constructor(de, vers) {
    const commun = pgcd(de, vers);
    this.identique = de === vers;
    // Entre deux échantillons rendus, on avance de `pas / phases` échantillons reçus : un compte exact.
    this.pas = de / commun;
    this.phases = vers / commun;
    const coupe = Math.min(1, vers / de) * BANDE;
    this.demi = Math.ceil(ZEROS / coupe);
    this.filtres = Array.from({ length: this.phases }, (_, phase) => filtre(phase / this.phases, coupe, this.demi));
    this.phase = 0;
    this.garde = new Float32Array(this.demi); // ce que le filtre regarde encore ; du silence au départ
  }

  /** @param {Float32Array} entree @returns {Float32Array} ce qu'on peut rendre sans attendre la suite */
  passer(entree) {
    if (this.identique) return entree;
    const { demi, garde } = this;
    const recu = new Float32Array(garde.length + entree.length);
    recu.set(garde);
    recu.set(entree, garde.length);
    const sortie = [];
    let rang = demi;
    while (rang + demi < recu.length) {
      const poids = this.filtres[this.phase];
      const debut = rang - demi + 1;
      let somme = 0;
      for (let k = 0; k < poids.length; k += 1) somme += recu[debut + k] * poids[k];
      sortie.push(somme);
      this.phase += this.pas;
      rang += Math.floor(this.phase / this.phases);
      this.phase %= this.phases;
    }
    this.garde = recu.slice(rang - demi);
    return Float32Array.from(sortie);
  }
}

/** Un sinus cardinal fenêtré, pour un point situé à `part` d'échantillon après le repère. */
function filtre(part, coupe, demi) {
  const poids = Float32Array.from({ length: 2 * demi }, (_, k) => {
    const x = k + 1 - demi - part;
    const angle = Math.PI * coupe * x;
    const fenetre = 0.5 + 0.5 * Math.cos((Math.PI * x) / demi);
    return (angle ? Math.sin(angle) / angle : 1) * fenetre;
  });
  const total = poids.reduce((s, p) => s + p, 0);
  return poids.map((p) => p / total); // un niveau constant reste le même
}

/** @param {Float32Array} son de -1 à 1 @returns {Int16Array} */
export function versPcm16(son) {
  return Int16Array.from(son, (v) => Math.round(Math.max(-1, Math.min(1, v)) * 32767));
}

/** @param {ArrayBuffer} octets @returns {Float32Array} */
export function dePcm16(octets) {
  return Float32Array.from(new Int16Array(octets), (v) => v / 32768);
}
