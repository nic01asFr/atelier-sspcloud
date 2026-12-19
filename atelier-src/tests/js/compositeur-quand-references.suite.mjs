// « Seulement si… » et l'aide à la saisie des références, à l'écran.

import { EvenementSimule, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";
import { definitionRiche, detailDe, copie } from "./compositeur-fixtures.mjs";
import { aUneEtiquette, boutonExact, carte, champ, choisir, cocher, groupe, monter, options, saisir, tous } from "./compositeur-banc.mjs";

const etapeDe = (m, i) => m.brouillon().steps[i];
const focus = (n) => n.dispatchEvent(new EvenementSimule("focus"));

/** Un brouillon à trois étapes : lister, controle, rendu (sans condition). */
function detailSimple() {
  return detailDe({
    name: "simple",
    description: "",
    input_schema: { type: "object", properties: { sujet: { type: "string" }, nombre: { type: "number" } }, required: ["sujet"] },
    steps: [
      { step_id: "lister", label: "Lister", type: "tool", tool: "genimg__list", parameters: { query: "chat" } },
      { step_id: "controle", type: "tool", tool: "x__check", parameters: {} },
      { step_id: "rendu", type: "tool", tool: "genimg__vignette", parameters: {} },
    ],
  });
}

// ── Cocher « Seulement si… » ───────────────────────────────────────────────

{
  const m = await monter({ detail: detailSimple() });
  verifier(!("when" in etapeDe(m, 1)), "pas de condition tant qu'on ne la demande pas");
  cocher(champ(carte(m.corps, 1), "Seulement si…"), true);
  egal(etapeDe(m, 1).when, { path: "", equals: "" }, "la case ouvre une condition vierge");
  verifier(aUneEtiquette(carte(m.corps, 1), "Valeur à tester"), "et ses champs");
  porte(texte(carte(m.corps, 1)), "constantes", "l'aide dit que les valeurs sont des constantes");
  porte(texte(carte(m.corps, 1)), "${…}", "et qu'une référence y est refusée");
  cocher(champ(carte(m.corps, 1), "Seulement si…"), false);
  verifier(!("when" in etapeDe(m, 1)), "la décocher la retire");
}

// ── Les opérateurs ─────────────────────────────────────────────────────────

{
  const m = await monter({ detail: detailSimple() });
  cocher(champ(carte(m.corps, 1), "Seulement si…"), true);
  const g = () => groupe(carte(m.corps, 1), "Condition de l’étape");
  const cas = [
    ["equals", "chat", { path: "input.sujet", equals: "chat" }, "Valeur de comparaison"],
    ["lt", "3", { path: "input.sujet", lt: 3 }, "Valeur de comparaison"],
    ["lte", "3,5", { path: "input.sujet", lte: 3.5 }, "Valeur de comparaison"],
    ["gt", "0", { path: "input.sujet", gt: 0 }, "Valeur de comparaison"],
    ["gte", "10", { path: "input.sujet", gte: 10 }, "Valeur de comparaison"],
  ];
  saisir(champ(g(), "Valeur à tester"), "input.sujet");
  for (const [operateur, saisie, attendu, libelle] of cas) {
    choisir(champ(g(), "Opérateur"), operateur);
    saisir(champ(g(), libelle), saisie);
    egal(etapeDe(m, 1).when, attendu, `opérateur ${operateur}`);
  }
  choisir(champ(g(), "Opérateur"), "in");
  saisir(champ(g(), "Valeurs possibles (séparées par des virgules)"), "chat, chien");
  egal(etapeDe(m, 1).when, { path: "input.sujet", in: ["chat", "chien"] }, "opérateur in");
  choisir(champ(g(), "Type de la valeur"), "nombre");
  saisir(champ(g(), "Valeurs possibles (séparées par des virgules)"), "1, 2");
  egal(etapeDe(m, 1).when, { path: "input.sujet", in: [1, 2] }, "in avec des nombres");
  choisir(champ(g(), "Opérateur"), "exists");
  egal(etapeDe(m, 1).when, { path: "input.sujet", exists: true }, "opérateur exists : la valeur existe");
  choisir(champ(g(), "Existence"), "false");
  egal(etapeDe(m, 1).when, { path: "input.sujet", exists: false }, "n'existe pas");
  choisir(champ(g(), "Opérateur"), "equals");
  choisir(champ(g(), "Type de la valeur"), "oui_non");
  saisir(champ(g(), "Valeur de comparaison"), "true");
  egal(etapeDe(m, 1).when, { path: "input.sujet", equals: true }, "un oui/non");
  cocher(champ(g(), "Inverser la condition"), true);
  egal(etapeDe(m, 1).when, { not: { path: "input.sujet", equals: true } }, "not enveloppe la condition");
  cocher(champ(g(), "Inverser la condition"), false);
  egal(etapeDe(m, 1).when, { path: "input.sujet", equals: true }, "et la déballe");
}

{
  // Une référence dans une valeur : l'écran prévient avant le serveur.
  const m = await monter({ detail: detailSimple() });
  cocher(champ(carte(m.corps, 1), "Seulement si…"), true);
  const g = () => groupe(carte(m.corps, 1), "Condition de l’étape");
  saisir(champ(g(), "Valeur à tester"), "input.sujet");
  saisir(champ(g(), "Valeur de comparaison"), "${input.nombre}");
  const alerte = tous(g()).find((n) => n.getAttribute("role") === "alert");
  porte(alerte.textContent, "constante", "une ${…} dans une condition est signalée");
  saisir(champ(g(), "Valeur de comparaison"), "chat");
  egal(alerte.textContent, "", "puis l'alerte disparaît");
}

{
  // Lire une condition existante.
  const m = await monter({ detail: detailDe() });
  const c = groupe(carte(m.corps, 1), "Condition de l’étape");
  egal(champ(c, "Valeur à tester").value, "input.nombre", "le chemin d'une condition lue");
  egal(champ(c, "Opérateur").value, "lt", "son opérateur");
  egal(champ(c, "Valeur de comparaison").value, "3", "sa valeur");
  egal(champ(c, "Inverser la condition").checked, true, "son not");
}

{
  // Ce que l'écran ne sait pas dessiner est gardé tel quel.
  const imbriquee = copie(definitionRiche);
  imbriquee.steps[1].when = { not: { not: { path: "input.nombre", lt: 3 } } };
  const m2 = await monter({ detail: detailDe(imbriquee) });
  porte(texte(carte(m2.corps, 1)), "Condition avancée", "une condition avancée est dite");
  egal(etapeDe(m2, 1).when, { not: { not: { path: "input.nombre", lt: 3 } } }, "et reste intacte");
  boutonExact(carte(m2.corps, 1), "Remplacer par une condition simple").click();
  egal(etapeDe(m2, 1).when, { path: "", equals: "" }, "on peut la remplacer");
}

// ── Le chemin se choisit dans une liste : entrées et étapes antérieures ────

{
  const m = await monter({ detail: detailSimple(), echantillons: { lister: { structured: { score: 0.5, images: ["a"] }, text: "x" } } });
  cocher(champ(carte(m.corps, 1), "Seulement si…"), true);
  const liste = tous(groupe(carte(m.corps, 1), "Condition de l’étape")).find((n) => n.tagName === "datalist");
  const valeurs = liste.children.map((o) => o.value);
  for (const attendu of ["input.sujet", "input.nombre", "lister.structured", "lister.text", "lister.structured.score", "lister.structured.images[0]"]) {
    verifier(valeurs.includes(attendu), `le chemin ${attendu} est proposé`);
  }
  verifier(!valeurs.some((v) => v.startsWith("rendu") || v.startsWith("controle")), "ni l'étape elle-même ni une étape postérieure");
  verifier(!valeurs.some((v) => v.includes("${")), "des chemins, pas des références");
  const champChemin = champ(groupe(carte(m.corps, 1), "Condition de l’étape"), "Valeur à tester");
  verifier(!!champChemin.getAttribute("list"), "le champ est relié à sa liste");
  egal(champChemin.getAttribute("list"), liste.id, "la bonne");
}

// ── Le sélecteur de références ─────────────────────────────────────────────

const selecteur = (m, i) => champ(carte(m.corps, i), "Insérer une référence");

{
  const m = await monter({ detail: detailSimple() });
  const sel = selecteur(m, 2);
  const opts = options(sel);
  egal(opts[0].value, "", "une première ligne qui dit quoi faire");
  const valeurs = opts.map((o) => o.value);
  for (const attendu of ["input.sujet", "input.nombre", "lister.structured", "lister.text", "controle.structured", "_now"]) {
    verifier(valeurs.includes(attendu), `le sélecteur propose ${attendu}`);
  }
  verifier(!valeurs.some((v) => v.startsWith("rendu.")), "jamais l'étape elle-même");
  verifier(!valeurs.includes("_item"), "pas de variable de boucle hors boucle");
  verifier(opts.find((o) => o.value === "lister.text").groupe.includes("lister"), "groupé par étape, avec son identifiant");
  verifier(opts.find((o) => o.value === "lister.text").groupe.includes("Lister"), "et son libellé");
  const premier = selecteur(m, 0);
  verifier(!options(premier).some((o) => o.value.startsWith("lister") || o.value.startsWith("controle") || o.value.startsWith("rendu")), "la première étape ne cite aucune étape");
  const second = selecteur(m, 1);
  verifier(options(second).some((o) => o.value === "lister.text") && !options(second).some((o) => o.value.startsWith("rendu")), "la deuxième ne cite que la première : jamais une étape postérieure");
}

{
  // Écrire la référence dans le champ où l'on se trouvait.
  const m = await monter({ detail: detailSimple() });
  const c = carte(m.corps, 2);
  const image = champ(c, "image");
  focus(image);
  choisir(selecteur(m, 2), "lister.text");
  egal(image.value, "${lister.text}", "la référence est écrite dans le champ");
  egal(etapeDe(m, 2).parameters, { image: "${lister.text}" }, "et dans l'étape");
  // Avec un repli.
  saisir(champ(c, "Valeur de repli (facultative)"), "rien");
  focus(champ(c, "taille"));
  choisir(selecteur(m, 2), "input.nombre");
  egal(etapeDe(m, 2).parameters.taille, "${input.nombre ?? rien}", "un repli s'écrit après « ?? »");
  egal(etapeDe(m, 2).parameters.image, "${lister.text}", "sans toucher aux autres champs");
}

{
  // Sans champ choisi, on le dit au lieu d'écrire n'importe où.
  const m = await monter({ detail: detailSimple() });
  choisir(selecteur(m, 2), "lister.text");
  verifier(tous(carte(m.corps, 2)).some((n) => n.textContent.includes("Cliquez d’abord dans le champ")), "le sélecteur dit où cliquer");
  egal(etapeDe(m, 2).parameters, {}, "et n'écrit rien");
}

{
  // Les champs réellement rendus, après un essai.
  const m = await monter({ detail: detailSimple(), echantillons: { lister: { structured: { images: ["u1", "u2"], total: 2 }, text: "ok" } } });
  const valeurs = options(selecteur(m, 2)).map((o) => o.value);
  for (const attendu of ["lister.structured.images", "lister.structured.images[0]", "lister.structured.images[*]", "lister.structured.total"]) {
    verifier(valeurs.includes(attendu), `après un essai : ${attendu}`);
  }
  // Un essai fait après le rendu de l'écran : la liste se relit à l'ouverture.
  const m2 = await monter({ detail: detailSimple() });
  const sel = selecteur(m2, 2);
  verifier(!options(sel).some((o) => o.value === "lister.structured.total"), "avant l'essai : seulement .structured et .text");
  m2.state.compositionEchantillons = { lister: { structured: { total: 2 }, text: "" } };
  focus(sel);
  verifier(options(sel).some((o) => o.value === "lister.structured.total"), "à l'ouverture de la liste, elle se relit");
  // Une entrée déclarée après coup.
  m2.actions.ajouterEntree();
  focus(sel);
  verifier(options(sel).some((o) => o.value === "input.entree"), "une entrée ajoutée est proposée sans redessiner l'étape");
}

{
  // Variables de boucle : seulement dans le `do` d'un « pour chaque ».
  const m = await monter({ detail: detailDe() });
  const c = carte(m.corps, 2);
  const sel = selecteur(m, 2);
  focus(champ(c, "Liste à parcourir"));
  focus(sel);
  verifier(!options(sel).some((o) => o.value === "_item"), "dans « Liste à parcourir », pas de _item : la liste se lit avant la boucle");
  const image = champ(c, "image");
  saisir(image, "");
  focus(image);
  focus(sel);
  const v = options(sel).map((o) => o.value);
  for (const attendu of ["_item", "_index", "_root"]) verifier(v.includes(attendu), `dans le do : ${attendu}`);
  choisir(sel, "_index");
  egal(etapeDe(m, 2).foreach.do.parameters.image, "${_index}", "la variable s'écrit dans le paramètre");
  verifier(options(selecteur(m, 0)).every((o) => o.value !== "_item"), "les autres étapes n'ont pas de variables de boucle");
}

{
  // La référence est écrite à l'endroit du curseur.
  const m = await monter({ detail: detailSimple() });
  const image = champ(carte(m.corps, 2), "image");
  saisir(image, "avant après");
  focus(image);
  image.selectionStart = 5;
  image.selectionEnd = 5;
  choisir(selecteur(m, 2), "input.sujet");
  egal(image.value, "avant${input.sujet} après", "au curseur");
}

bilan("compositeur-quand-references");
