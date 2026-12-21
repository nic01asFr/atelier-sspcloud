/**
 * Les profils d'outils, nommés partout de la même façon.
 *
 * Un profil porte un libellé écrit par la personne ou son organisation ; à défaut,
 * on lit son identifiant comme un nom (« veille-geo » devient « Veille geo »). Les
 * profils se rangent en deux groupes : ceux de l'organisation, et les siens.
 */

export const GROUPE_ORGANISATION = "Profils de l'organisation";
export const GROUPE_PERSONNEL = "Mes profils";

/** « veille-geo_v2 » devient « Veille geo v2 ». */
export function lireCommeUnNom(id) {
  const t = String(id || "")
    .replace(/[-_]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
}

export function nomDuProfil(p) {
  const libelle = String(p?.label || "").trim();
  return libelle || lireCommeUnNom(p?.id) || "Profil sans nom";
}

/**
 * Les options d'un choix de profil, dans l'ordre : organisation, puis les siens.
 * @param {{ org?: object[], custom?: object[] } | null} profils
 * @returns {{ value: string, label: string, groupe: string }[]}
 */
export function optionsDesProfils(profils) {
  const out = [];
  for (const p of profils?.org || []) out.push({ value: `org:${p.id}`, label: nomDuProfil(p), groupe: GROUPE_ORGANISATION });
  for (const p of profils?.custom || []) out.push({ value: `custom:${p.id}`, label: nomDuProfil(p), groupe: GROUPE_PERSONNEL });
  return out;
}
