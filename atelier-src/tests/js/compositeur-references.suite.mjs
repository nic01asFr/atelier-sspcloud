// Ce qu'on peut citer depuis une étape, et le réglage « Seulement si… ».

import "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const R = await import("../../mcp_gateway/atelier/web/js/ui/compositeur/references.js");
const C = await import("../../mcp_gateway/atelier/web/js/ui/compositeur/conditions.js");

const chemins = (groupes, groupe) => groupes.filter((g) => g.groupe === groupe).flatMap((g) => g.refs.map((r) => r.chemin));
const etapes = [
  { step_id: "lister", label: "Lister les images", type: "tool", tool: "a__b" },
  { step_id: "controle", type: "tool", tool: "a__c" },
  { step_id: "rendu", type: "tool", tool: "a__d" },
];

// ── Relever les citations ──────────────────────────────────────────────────

egal(R.expressionsDe({ a: "${x.y}", b: ["${z} et ${w ?? 3}", 4], c: "$${non}" }), ["x.y", "z", "w ?? 3"], "les expressions, imbriquées, sans l'échappement");
egal(R.etapesCiteesDans({ a: "${lister.structured.x}", b: "${step_controle.text}", c: "${input.q}", d: "${_item}" }), ["lister", "controle"], "les étapes citées (préfixe step_ accepté), ni entrées ni variables");
egal(R.contientReference("a ${b} c"), true, "une référence se reconnaît");
egal(R.contientReference("a $${b} c"), false, "un ${ littéral n'en est pas une");
egal(R.ecrireReference("lister.text"), "${lister.text}", "écrire une référence");
egal(R.ecrireReference("lister.text", "vide"), "${lister.text ?? vide}", "avec un repli");
egal(R.ecrireReference("lister.text", "  "), "${lister.text}", "un repli blanc est ignoré");

// ── Le sélecteur : entrées, antérieures, variables ─────────────────────────

{
  const g = R.referencesDisponibles({ steps: etapes, indice: 2, entrees: ["sujet", "nombre"] });
  egal(chemins(g, "entrees"), ["input.sujet", "input.nombre"], "les entrées déclarées sont proposées");
  const ids = g.filter((x) => x.groupe === "etape").map((x) => x.etape);
  egal(ids, ["lister", "controle"], "les étapes antérieures, par leur identifiant");
  verifier(!ids.includes("rendu"), "l'étape elle-même n'est pas proposée");
  egal(chemins(g, "etape").slice(0, 2), ["lister.structured", "lister.text"], "sans échantillon : .structured et .text");
  verifier(g.find((x) => x.etape === "lister").titre.includes("Lister les images"), "le libellé aide à reconnaître l'étape");
  verifier(g.find((x) => x.etape === "lister").titre.includes("lister"), "l'identifiant est montré");
  egal(chemins(g, "heure"), ["_now"], "_now partout");
  egal(chemins(g, "boucle"), [], "pas de variables de boucle hors boucle");
}

{
  // Une étape POSTÉRIEURE n'est jamais proposée.
  const g = R.referencesDisponibles({ steps: etapes, indice: 0, entrees: [] });
  egal(g.filter((x) => x.groupe === "etape"), [], "la première étape ne peut citer aucune étape");
  const g1 = R.referencesDisponibles({ steps: etapes, indice: 1, entrees: [] });
  egal(g1.filter((x) => x.groupe === "etape").map((x) => x.etape), ["lister"], "la deuxième ne cite que la première");
}

{
  const g = R.referencesDisponibles({ steps: etapes, indice: 1, entrees: [], dansBoucle: true });
  egal(chemins(g, "boucle"), ["_item", "_index", "_root"], "dans un « pour chaque » : élément, rang, liste entière");
}

// ── Les champs réellement rendus, aplatis ──────────────────────────────────

{
  const echantillon = {
    structured: { images: [{ url: "u1", taille: 3 }, { url: "u2" }], total: 2, meta: { auteur: "x" } },
    text: "ok",
    isError: false,
  };
  const c = R.aplatirEchantillon("lister", echantillon);
  for (const attendu of [
    "lister.structured",
    "lister.structured.images",
    "lister.structured.images[0]",
    "lister.structured.images[*]",
    "lister.structured.images[*].url",
    "lister.structured.total",
    "lister.structured.meta.auteur",
    "lister.text",
  ]) {
    verifier(c.includes(attendu), `le chemin ${attendu} est proposé`);
  }
  verifier(!c.some((x) => x.includes("isError")), "isError n'est pas une donnée à citer");
  verifier(new Set(c).size === c.length, "sans doublon");
  const g = R.referencesDisponibles({ steps: etapes, indice: 2, entrees: [], echantillons: { lister: echantillon } });
  verifier(chemins(g, "etape").includes("lister.structured.images[*]"), "le sélecteur reprend l'échantillon de l'étape");
  verifier(!chemins(g, "etape").includes("controle.structured.images"), "mais seulement pour l'étape essayée");
}

{
  // Un gros résultat ne noie pas la liste.
  const gros = { structured: Object.fromEntries(Array.from({ length: 500 }, (_, i) => [`c${i}`, i])), text: "" };
  verifier(R.aplatirEchantillon("e", gros).length <= 80, "la liste des chemins est bornée");
}

// ── « Seulement si… » : les huit opérateurs, des constantes ────────────────

egal(C.OPERATEURS.map((o) => o.cle), ["equals", "in", "exists", "lt", "lte", "gt", "gte"], "sept opérateurs de comparaison, plus « not »");

const cas = [
  [{ path: "input.x", equals: "a" }, { inverse: false, path: "input.x", operateur: "equals", valeur: "a" }],
  [{ path: "input.x", in: ["a", 2] }, { inverse: false, path: "input.x", operateur: "in", valeur: ["a", 2] }],
  [{ path: "lister.text", exists: true }, { inverse: false, path: "lister.text", operateur: "exists", valeur: true }],
  [{ path: "input.n", lt: 3 }, { inverse: false, path: "input.n", operateur: "lt", valeur: 3 }],
  [{ path: "input.n", lte: 3 }, { inverse: false, path: "input.n", operateur: "lte", valeur: 3 }],
  [{ path: "input.n", gt: 0.5 }, { inverse: false, path: "input.n", operateur: "gt", valeur: 0.5 }],
  [{ path: "input.n", gte: 1 }, { inverse: false, path: "input.n", operateur: "gte", valeur: 1 }],
  [{ not: { path: "input.n", lt: 3 } }, { inverse: true, path: "input.n", operateur: "lt", valeur: 3 }],
];
for (const [ecrite, lue] of cas) {
  const l = C.lireCondition(ecrite);
  egal({ inverse: l.inverse, path: l.path, operateur: l.operateur, valeur: l.valeur }, lue, `lire ${JSON.stringify(ecrite)}`);
  egal(C.ecrireCondition(lue), ecrite, `écrire ${JSON.stringify(ecrite)}`);
}
egal(C.lireCondition({ not: { not: { path: "a", equals: 1 } } }).representable, false, "un not imbriqué ne se dessine pas : il est gardé tel quel");
egal(C.lireCondition({ path: "a", equals: 1, gt: 2 }).representable, false, "deux opérateurs : gardé tel quel");
egal(C.lireCondition({ path: "a", futur: 1 }).representable, false, "un opérateur inconnu : gardé tel quel");
egal(C.lireCondition(undefined), null, "pas de condition");

egal(C.valeurDepuisTexte("3", "nombre"), 3, "un nombre saisi devient un nombre");
egal(C.valeurDepuisTexte("0,5", "nombre"), 0.5, "virgule française comprise");
egal(C.valeurDepuisTexte("abc", "nombre"), "abc", "illisible : on garde le texte, le serveur dira non");
egal(C.valeurDepuisTexte("true", "oui_non"), true, "oui/non");
egal(C.valeurDepuisTexte("3", "texte"), "3", "du texte reste du texte");
egal(C.valeursDepuisTexte("a, b ,c", "texte"), ["a", "b", "c"], "une liste, séparée par des virgules");
egal(C.valeursDepuisTexte("1, 2", "nombre"), [1, 2], "une liste de nombres");
egal(C.valeursDepuisTexte("", "texte"), [], "liste vide");
egal(C.typeDeValeur(3), "nombre", "type d'une valeur lue");
egal(C.typeDeValeur(true), "oui_non", "booléen");
egal(C.typeDeValeur("a"), "texte", "texte");
egal(C.typeDeValeur(["a", 2]), "texte", "liste hétérogène : texte");
egal(C.typeDeValeur([1, 2]), "nombre", "liste de nombres");
egal(C.texteDeValeur(["a", "b"]), "a, b", "liste affichée");
egal(C.texteDeValeur(0.5), "0.5", "nombre affiché");

// Une référence n'a pas sa place dans une condition : le serveur la refuse, l'écran le dit.
egal(C.valeurAvecReference({ path: "input.x", equals: "${input.y}" }), true, "une référence dans une valeur est détectée");
egal(C.valeurAvecReference({ not: { path: "input.x", in: ["a", "${b}"] } }), true, "même dans un not et une liste");
egal(C.valeurAvecReference({ path: "input.x", equals: "a" }), false, "une constante passe");
verifier(C.AIDE_CONSTANTES.includes("constantes"), "l'aide dit que les valeurs sont des constantes");
verifier(C.AIDE_CONSTANTES.includes("${"), "et qu'une référence y est refusée");

// ── Le résumé d'une condition ──────────────────────────────────────────────

egal(C.resumeCondition({ path: "input.nombre", gt: 3 }), "si input.nombre > 3", "résumé : comparaison");
egal(C.resumeCondition({ path: "controle.structured.score", lt: 0.7 }), "si controle.structured.score < 0.7", "résumé : inférieur");
egal(C.resumeCondition({ path: "a", lte: 1 }), "si a ≤ 1", "résumé : inférieur ou égal");
egal(C.resumeCondition({ path: "a", gte: 1 }), "si a ≥ 1", "résumé : supérieur ou égal");
egal(C.resumeCondition({ path: "a", equals: "x" }), "si a vaut « x »", "résumé : égalité");
egal(C.resumeCondition({ path: "a", in: ["x", "y"] }), "si a est l’un de x, y", "résumé : liste");
egal(C.resumeCondition({ path: "a", exists: true }), "si a existe", "résumé : existe");
egal(C.resumeCondition({ path: "a", exists: false }), "si a n’existe pas", "résumé : n'existe pas");
egal(C.resumeCondition({ not: { path: "a", lt: 3 } }), "sauf si a < 3", "résumé : not");
egal(C.resumeCondition({ not: { not: { path: "a", lt: 3 } } }), "si condition avancée", "résumé : condition avancée");
egal(C.resumeCondition(undefined), "", "pas de condition, pas de résumé");

bilan("compositeur-references");
