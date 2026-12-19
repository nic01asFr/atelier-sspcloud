/**
 * Le réglage « Seulement si… » : une condition `{path, <opérateur>: <valeur>}`.
 *
 * Une étape dont la condition est fausse est ignorée, sans faire échouer le
 * run. Les opérateurs sont ceux du moteur (`compositions/conditions.py`) ;
 * `not` enveloppe une condition. Pas de logique plus riche : au-delà, on écrit
 * une sous-composition ou on délègue à un agent.
 *
 * Les valeurs sont des CONSTANTES : le moteur ne lit pas de `${…}` dans une
 * condition, et le serveur en refuse une à l'enregistrement.
 */

import { expressionsDe } from "./references.js";

export const OPERATEURS = Object.freeze([
  { cle: "equals", titre: "est égal à" },
  { cle: "in", titre: "est l’un de" },
  { cle: "exists", titre: "existe" },
  { cle: "lt", titre: "est inférieur à" },
  { cle: "lte", titre: "est inférieur ou égal à" },
  { cle: "gt", titre: "est supérieur à" },
  { cle: "gte", titre: "est supérieur ou égal à" },
]);

export const AIDE_CONSTANTES =
  "Les valeurs sont des constantes : une référence ${…} n’y est pas lue, et le serveur la refuse. "
  + "Pour comparer deux résultats, passez par une sous-composition.";

const CLES = new Set(OPERATEURS.map((o) => o.cle));
const SIGNES = { lt: "<", lte: "≤", gt: ">", gte: "≥" };

/**
 * Lit une condition pour le formulaire.
 *
 * @returns {null | {representable: false} | {representable: true, inverse: boolean, path: string, operateur: string, valeur: *}}
 *   `null` sans condition ; `representable: false` quand la condition sort de
 *   ce que le formulaire dessine (elle est alors gardée telle quelle).
 */
export function lireCondition(condition) {
  if (condition === undefined || condition === null) return null;
  if (typeof condition !== "object" || Array.isArray(condition)) return { representable: false };
  let inverse = false;
  let corps = condition;
  if ("not" in corps) {
    if (Object.keys(corps).length !== 1 || !corps.not || typeof corps.not !== "object") return { representable: false };
    inverse = true;
    corps = corps.not;
    if ("not" in corps) return { representable: false };
  }
  const autres = Object.keys(corps).filter((k) => k !== "path");
  if (autres.length !== 1 || !CLES.has(autres[0]) || typeof corps.path !== "string") return { representable: false };
  return { representable: true, inverse, path: corps.path, operateur: autres[0], valeur: corps[autres[0]] };
}

/** La condition que le formulaire a saisie, dans la forme du moteur. */
export function ecrireCondition({ inverse = false, path = "", operateur = "equals", valeur = "" }) {
  const interne = { path, [operateur]: valeur };
  return inverse ? { not: interne } : interne;
}

/** Une condition neuve : le chemin à choisir, l'égalité à un texte vide. */
export function conditionVierge() {
  return { path: "", equals: "" };
}

// ── Les valeurs saisies ────────────────────────────────────────────────────

/** Un texte saisi, lu selon le type choisi. Illisible : le texte reste, le serveur dira non. */
export function valeurDepuisTexte(texte, type) {
  const t = String(texte ?? "").trim();
  if (type === "nombre") {
    const n = Number(t.replace(",", "."));
    return t !== "" && Number.isFinite(n) ? n : texte;
  }
  if (type === "oui_non") return t === "true" || t === "oui";
  return String(texte ?? "");
}

/** Une liste saisie « a, b, c », chaque élément lu selon le type. */
export function valeursDepuisTexte(texte, type) {
  return String(texte ?? "")
    .split(",")
    .map((p) => p.trim())
    .filter((p) => p !== "")
    .map((p) => valeurDepuisTexte(p, type));
}

/** Le type de saisie qui convient à une valeur déjà écrite. */
export function typeDeValeur(valeur) {
  if (Array.isArray(valeur)) {
    return valeur.length && valeur.every((v) => typeof v === "number") ? "nombre" : "texte";
  }
  if (typeof valeur === "number") return "nombre";
  if (typeof valeur === "boolean") return "oui_non";
  return "texte";
}

/** Une valeur à afficher dans un champ de saisie. */
export function texteDeValeur(valeur) {
  if (Array.isArray(valeur)) return valeur.map((v) => String(v)).join(", ");
  if (valeur === undefined || valeur === null) return "";
  return String(valeur);
}

/** Vrai si une `${…}` s'est glissée dans une valeur de la condition. */
export function valeurAvecReference(condition) {
  return expressionsDe(condition).length > 0;
}

// ── Le résumé ──────────────────────────────────────────────────────────────

/** « si input.nombre > 3 » : la condition, en une ligne ; vide sans condition. */
export function resumeCondition(condition) {
  const l = lireCondition(condition);
  if (!l) return "";
  if (!l.representable) return "si condition avancée";
  const debut = l.inverse ? "sauf si" : "si";
  const { path, operateur, valeur } = l;
  if (operateur === "exists") return `${debut} ${path} ${valeur === false ? "n’existe pas" : "existe"}`;
  if (operateur === "equals") return `${debut} ${path} vaut ${typeof valeur === "string" ? `« ${valeur} »` : texteDeValeur(valeur)}`;
  if (operateur === "in") return `${debut} ${path} est l’un de ${texteDeValeur(valeur)}`;
  return `${debut} ${path} ${SIGNES[operateur]} ${texteDeValeur(valeur)}`;
}
