/**
 * Reprendre à l'écran un tour déjà commencé.
 *
 * On ouvre une conversation pendant que son agent travaille : le fil relu
 * s'arrête au milieu d'une réponse, et le flux en apporte la suite. La suite
 * doit continuer CETTE réponse — mêmes étapes, mêmes outils, la demande
 * d'autorisation à sa place — et non en ouvrir une seconde à côté.
 */

import { motDeLAtelier } from "../api.js";

/**
 * Le tour affiché. `blocs` est le fil, dans son ordre d'arrivée ; `tools` et
 * `decisions` n'en sont que des index : ils pointent sur les mêmes objets.
 *
 * `envoi` : l'envoi de cet onglet, montré avant que le service l'ait pris.
 */
export function nouveauFlux(extra = {}) {
  return { blocs: [], tools: [], decisions: [], phase: "attente", ...extra };
}

/** Ajoute une note du service au tour, sans répéter celle qui vient d'être écrite. */
export function noterAuFlux(flux, texte) {
  const dernier = flux.blocs[flux.blocs.length - 1];
  if (dernier?.type === "systeme" && dernier.text === texte) return;
  flux.blocs.push({ type: "systeme", text: texte });
}

function estUneDemande(m) {
  return (
    m?.role === "system" &&
    !!m.blocks?.length &&
    m.blocks.every((b) => b.type === "decision" && b.etat === "en_attente")
  );
}

/**
 * @param {object[]} messages le fil relu
 * @param {{ ouvert?: {id: string, texte: string}|null, lignes?: Set<string> }} [o]
 *   `ouvert` : le message qui a ouvert le tour ; il n'est écrit au fil qu'une
 *   fois l'agent démarré, quelques secondes plus tard.
 * @returns {{ messages: object[], flux: object }} le fil, terminé par la réponse en cours
 */
export function reprendreLeTour(messages, { ouvert = null, lignes = new Set() } = {}) {
  const fil = [...(messages || [])];
  const demandes = fil.filter(estUneDemande).flatMap((m) => m.blocks);
  const reste = fil.filter((m) => !estUneDemande(m));
  const cartes = [];
  while (reste.length && reste[reste.length - 1].role === "system") cartes.unshift(reste.pop());

  const parole = [...reste].reverse().find((m) => m.role === "user");
  const texte = String(ouvert?.texte || "").trim();
  const mot = motDeLAtelier(texte);
  const manque = !!ouvert && !lignes.has(ouvert.id) && String(parole?.text || "").trim() !== texte;
  if (manque && !mot) reste.push({ role: "user", text: texte || "Fichiers joints" });

  const derniere = reste[reste.length - 1];
  const flux = nouveauFlux();
  let horodatage;
  if (derniere?.role === "assistant") {
    reste.pop();
    horodatage = derniere.horodatage;
    // Ce qui est écrit au fil est entier : la suite s'ouvrira derrière.
    for (const b of derniere.blocks || []) {
      flux.blocs.push(b.type === "tool" ? { inputPartial: "", ...b } : { ...b, clos: true });
    }
  }
  if (manque && mot) noterAuFlux(flux, mot);
  const connues = new Set(flux.blocs.filter((b) => b.type === "decision").map((b) => b.demande?.request_id));
  for (const d of demandes) if (!connues.has(d.demande?.request_id)) flux.blocs.push({ ...d });
  flux.tools = flux.blocs.filter((b) => b.type === "tool");
  flux.decisions = flux.blocs.filter((b) => b.type === "decision");
  if (flux.blocs.length) flux.phase = demandes.length ? "decision" : "reponse";

  return {
    messages: [
      ...reste,
      ...cartes,
      {
        role: "assistant",
        text: "",
        blocks: flux.blocs.map((b) => ({ ...b })),
        streaming: true,
        phase: flux.phase,
        ...(horodatage ? { horodatage } : {}),
      },
    ],
    flux,
  };
}
