/**
 * Qui parle, dit à l'œil.
 *
 * La personne est à droite, dans une bulle : on la reconnaît. La réponse de l'agent, elle, est le texte
 * de la page, sans bulle : rien ne disait qui répondait, ni quel modèle. On pose donc, au début de chaque
 * prise de parole de l'agent, son nom : celui du modèle de la conversation (les fournisseurs tiers se
 * nomment eux aussi), ou « Assistant » (celui d'un projet : « Assistant » et son titre). Une parole coupée par des appels d'outils n'est
 * pas ré-étiquetée à chaque morceau.
 *
 * Fonctions pures.
 */

import { descriptionDuModele } from "./choix-du-modele.js";

/**
 * Le nom sous lequel l'agent répond.
 *
 * @param {object} p
 * @param {boolean} p.assistant — la conversation est celle d'un Assistant
 * @param {string} [p.nom] — son nom, pour celui d'un projet
 * @param {string} [p.modele] — le modèle choisi pour la conversation ; vide : celui du service
 * @param {{ default?: string, models?: { id?: string, label?: string }[] } | null} [p.catalogue]
 */
export function nomDeLAuteur({ assistant, nom = "", modele = "", catalogue = null }) {
  if (assistant) return nom || "Assistant";
  const id = String(modele || catalogue?.default || "").trim();
  if (!id) return "Claude";
  const connu = (Array.isArray(catalogue?.models) ? catalogue.models : []).find((m) => m?.id === id);
  return connu ? descriptionDuModele(connu).nom : id;
}

const SMS_RECU = /^\[SMS reçu à ([^\]]+)\] /gm;

/**
 * Un message venu par SMS, tel qu'il se montre : sans les crochets, ni la consigne que l'Atelier y joint pour l'Assistant
 * (`ligne_sms.py`). Tout autre texte revient inchangé.
 */
export function texteDUnSms(texte) {
  const brut = String(texte || "");
  if (!brut.startsWith("[SMS reçu à ")) return brut;
  const consigne = brut.lastIndexOf("\n\n[Atelier] ");
  return (consigne > 0 ? brut.slice(0, consigne) : brut).replace(SMS_RECU, "SMS, $1 : ");
}

/** Ce qui ne coupe pas la parole de l'agent : ses appels d'outils et les notes du système. */
const TRANSPARENTS = new Set(["tool", "system"]);

/**
 * Ce message est-il le début d'une prise de parole de l'agent ? Oui s'il est de l'agent et que le
 * dernier message « qui parle » avant lui (hors outils et notes) n'est pas de l'agent.
 */
export function debuteUneParole(messages, rang) {
  if (messages?.[rang]?.role !== "assistant") return false;
  for (let i = rang - 1; i >= 0; i -= 1) {
    const role = messages[i]?.role;
    if (TRANSPARENTS.has(role)) continue;
    return role !== "assistant";
  }
  return true;
}
