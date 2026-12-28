/**
 * Un connecteur réservé aux sessions Assistant (`atelier/reserve_assistant.py`) : aucun projet ne le reçoit.
 *
 * La marque est dans `_metadata`, à côté des accords, et non dans la clé `atelier` que la personne modifie à la main.
 */
export const PASTILLE_RESERVE = "Réservé aux Assistants";

export function estReserve(entry) {
  return Boolean(entry?.config?._metadata?.atelier?.reserve);
}
