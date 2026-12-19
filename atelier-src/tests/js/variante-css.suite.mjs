// La feuille des variantes est branchée comme les autres, et tient sur un écran étroit.

import { readFile } from "node:fs/promises";

import { bilan, egal, porte, verifier } from "./verifier.mjs";

const WEB = "mcp_gateway/atelier/web";
const page = await readFile(`${WEB}/index.html`, "utf-8");
const css = await readFile(`${WEB}/css/variantes.css`, "utf-8");

const version = (feuille) => page.match(new RegExp(`href="/css/${feuille}\\.css\\?v=([^"]+)"`))?.[1];
verifier(!!version("variantes"), "index.html référence css/variantes.css");
egal(version("variantes"), version("executions"), "avec le même suffixe de version que les autres feuilles");
verifier(page.indexOf("variantes.css") > page.indexOf("app.css"), "après la feuille de base, pour pouvoir la préciser");

porte(css, "@media (max-width", "elle prévoit l'écran étroit");
porte(css, "attr(data-label)", "le tableau se replie en fiches qui gardent leurs étiquettes");
porte(css, "overflow-wrap: anywhere", "un nom très long ne fait pas déborder");
verifier(!css.split("\n").some((l) => !l.includes("@media") && /\bwidth:\s*\d{3,}px/.test(l)), "aucune largeur fixe en pixels qui ferait déborder à 320 px");
verifier(/var\(--attention-fond\)/.test(css) && /var\(--erreur-fond\)/.test(css), "les couleurs viennent des jetons");

bilan("variante-css");
