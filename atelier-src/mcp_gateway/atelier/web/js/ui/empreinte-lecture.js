/**
 * L'empreinte d'une lecture des exécutions : de quoi savoir si l'écran a quelque
 * chose de nouveau à montrer.
 *
 * Certains champs changent à chaque lecture sans rien changer à l'écran :
 * `vue_vivante_le`, que le planificateur renouvelle toutes les cinq secondes
 * pour chaque ressource tenue, et `ecoule_s`, le temps écoulé, que l'écran
 * fait avancer lui-même chaque seconde. Les compter ferait redessiner la zone
 * à chaque lecture, et un clic sur « Répondre » tomberait sur un bouton qui
 * n'existe déjà plus.
 */

const VOLATILS = new Set(["vue_vivante_le", "ecoule_s"]);

export function empreinteDeLecture(valeur) {
  return JSON.stringify(valeur, (cle, v) => (VOLATILS.has(cle) ? undefined : v));
}
