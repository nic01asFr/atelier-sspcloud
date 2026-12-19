// Pas de méthode de tableau sur ce qu'un navigateur rend en liste de noeuds.
//
// `querySelectorAll` rend une `NodeList`, `children` une `HTMLCollection` : on
// les parcourt, on les compte, on les indexe, mais elles n'ont ni `find`, ni
// `map`, ni `filter`. Le faux DOM des suites rend des tableaux, et un `.find`
// y passe : l'écran des exécutions s'est ainsi cassé dans le navigateur sans
// qu'aucune suite ne le voie (`racine.querySelectorAll(...).find is not a
// function`). Cette suite relit le code de l'interface ; la forme sûre est
// `[...liste].find(...)` ou `Array.from(liste)`.

import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";

import { bilan, egal } from "./verifier.mjs";

const RACINE = "mcp_gateway/atelier/web/js";
const METHODES = "find|findLast|findIndex|map|filter|some|every|reduce|slice|flatMap|at|includes|indexOf|join|sort|concat";
const LISTE = /(querySelectorAll\([^)]*\)|\.children|\.childNodes|getElementsBy(?:ClassName|TagName)\([^)]*\))\s*\.(?:find|findLast|findIndex|map|filter|some|every|reduce|slice|flatMap|at|includes|indexOf|join|sort|concat)\s*\(/;

async function fichiers(dossier) {
  const out = [];
  for (const entree of await readdir(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) out.push(...(await fichiers(chemin)));
    else if (entree.name.endsWith(".js")) out.push(chemin);
  }
  return out;
}

const fautes = [];
for (const chemin of await fichiers(RACINE)) {
  const lignes = (await readFile(chemin, "utf-8")).split("\n");
  lignes.forEach((ligne, i) => {
    const code = ligne.trim();
    if (code.startsWith("//") || code.startsWith("*") || code.startsWith("/*")) return;
    if (LISTE.test(ligne)) fautes.push(`${chemin}:${i + 1}: ${code.slice(0, 100)}`);
  });
}

egal(fautes, [], `méthode de tableau sur une liste de noeuds (écrire [...liste].${METHODES.split("|")[0]}(…)) : ${fautes.join(" | ")}`);

// Le motif lui-même doit voir ce qu'il cherche, sinon la suite ne garde rien.
egal(LISTE.test("racine.querySelectorAll(\"p\").find((n) => n.id)"), true, "voit querySelectorAll(...).find");
egal(LISTE.test("zone.children.filter((c) => c.hidden)"), true, "voit children.filter");
egal(LISTE.test("[...racine.querySelectorAll(\"p\")].find((n) => n.id)"), false, "laisse passer la forme sûre");

bilan();
