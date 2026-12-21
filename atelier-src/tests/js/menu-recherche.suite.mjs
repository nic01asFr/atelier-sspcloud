// La fenêtre de choix d'une pastille, avec un champ de recherche quand la liste est longue (≥ 8 options).
//
// Ce qu'elle doit tenir :
//   - pas de champ pour une liste courte (le mode de travail n'en a pas besoin) ;
//   - le champ filtre en tapant, sans tenir compte de la casse ni des accents, sur le titre, l'aide et le
//     fournisseur ; un groupe sans correspondance disparaît ; sans résultat, la fenêtre le dit ;
//   - au clavier : Entrée choisit la première option visible ; ↓ ↑ passent du champ aux options visibles
//     seulement ; Début et Fin restent au champ (curseur) ;
//   - ce qui est filtré ne reste pas dans l'ordre des flèches.

import { EvenementSimule, cliquer, frapper, installerDom, saisir } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { correspondALaRecherche, rendreMenuDeChoix } from "../../mcp_gateway/atelier/web/js/ui/menu-de-choix.js";
import { createMenuDeroulant } from "../../mcp_gateway/atelier/web/js/ui/menu-deroulant.js";

const doc = installerDom();

const opt = (valeur, titre, aide = "") => ({ valeur, titre, aide });
const GROUPES = [
  { titre: "Fournisseur de l'Atelier", options: [opt("a", "qwen3-6-35b · recommandé"), opt("b", "gpt-oss-120b · plus capable"), opt("c", "Équilibré", "Le juste milieu")] },
  { titre: "Albert API", options: [opt("d", "llama-4-maverick"), opt("e", "mistral-small"), opt("f", "gemma-3")] },
  { titre: "Mistral AI", options: [opt("g", "mistral-large-latest"), opt("h", "codestral")] },
];
const RECHERCHE = { etiquette: "Chercher un modèle", vide: "Aucun modèle ne correspond." };

function monter(groupes, recherche = RECHERCHE) {
  doc.body.children.length = 0;
  const menu = doc.createElement("div");
  menu.id = "menu";
  doc.body.appendChild(menu);
  const choix = [];
  rendreMenuDeChoix(menu, { titre: "Modèle", groupes, valeur: "a", choisir: (v) => choix.push(v), recherche, doc });
  const champ = menu.querySelector(".choix-recherche");
  const radios = () => menu.querySelectorAll("button").filter((b) => b.getAttribute("role") === "menuitemradio");
  const visibles = () => radios().filter((b) => !b.hidden).map((b) => b.dataset.valeur);
  return { menu, champ, choix, radios, visibles };
}

// ── La règle de correspondance ───────────────────────────────────────────
verifier(correspondALaRecherche("EQUILIBRE", ["Équilibré"]), "sans casse ni accents");
verifier(correspondALaRecherche("llama", ["llama-4-maverick", "", "Albert API"]), "sur le titre");
verifier(correspondALaRecherche("albert", ["gemma-3", "", "Albert API"]), "sur le fournisseur");
verifier(correspondALaRecherche("milieu", ["Équilibré", "Le juste milieu"]), "sur l'aide");
verifier(correspondALaRecherche("", ["x"]), "une recherche vide garde tout");
verifier(correspondALaRecherche("  ", ["x"]), "des blancs aussi");
verifier(!correspondALaRecherche("zzz", ["Équilibré", "Le juste milieu"]), "sans correspondance");
verifier(correspondALaRecherche("llama albert", ["llama-4", "", "Albert API"]), "plusieurs mots : tous se retrouvent, dans n'importe quel texte");
verifier(!correspondALaRecherche("llama mistral", ["llama-4", "", "Albert API"]), "plusieurs mots : un seul absent écarte l'option");
verifier(correspondALaRecherche("large mistral", ["mistral-large-latest"]), "plusieurs mots : chacun doit se trouver, dans n'importe quel ordre");

// ── Le champ n'apparaît que pour une longue liste ────────────────────────
{
  const court = monter(GROUPES.slice(1, 2));
  verifier(!court.champ, "3 options : pas de champ");
  const sans = monter(GROUPES, null);
  verifier(!sans.champ, "sans réglage de recherche : pas de champ, même pour une longue liste");
  const long = monter(GROUPES);
  verifier(!!long.champ, "8 options : un champ de recherche");
  egal(long.champ.type, "search", "c'est un champ de recherche");
  egal(long.champ.getAttribute("aria-label"), "Chercher un modèle", "il a son nom pour le lecteur d'écran");
  egal(long.champ.placeholder, "Chercher un modèle", "et son indication");
  const huit = [{ titre: "", options: GROUPES.flatMap((g) => g.options).slice(0, 7) }];
  verifier(!monter(huit).champ, "7 options : pas encore");
}

// ── Le filtre ────────────────────────────────────────────────────────────
{
  const m = monter(GROUPES);
  egal(m.visibles(), ["a", "b", "c", "d", "e", "f", "g", "h"], "au départ, tout se voit");
  saisir(m.champ, "mistral");
  egal(m.visibles(), ["e", "g", "h"], "« mistral » : deux titres, et le groupe « Mistral AI » avec tout ce qu'il contient");
  const groupes = m.menu.querySelectorAll(".choix-groupe");
  egal(groupes.map((g) => !!g.hidden), [true, false, false], "le groupe sans correspondance disparaît");
  const vide = m.menu.querySelector(".choix-vide");
  verifier(vide && vide.hidden, "le message « aucun résultat » reste caché tant qu'il y a des résultats");
  saisir(m.champ, "zzz");
  egal(m.visibles(), [], "rien ne correspond");
  verifier(!vide.hidden && vide.textContent === "Aucun modèle ne correspond.", "la fenêtre le dit");
  egal(vide.getAttribute("role"), "status", "et l'annonce");
  saisir(m.champ, "albert");
  egal(m.visibles(), ["d", "e", "f"], "le nom du fournisseur compte");
  saisir(m.champ, "milieu");
  egal(m.visibles(), ["c"], "l'aide aussi");
  saisir(m.champ, "");
  egal(m.visibles(), ["a", "b", "c", "d", "e", "f", "g", "h"], "vider le champ rend tout");
  verifier(vide.hidden, "et cache le message");
}

// ── Entrée choisit la première option visible ───────────────────────────
{
  const m = monter(GROUPES);
  saisir(m.champ, "codestral");
  frapper(m.champ, "Enter");
  egal(m.choix, ["h"], "Entrée choisit l'unique résultat");
  saisir(m.champ, "mistral");
  frapper(m.champ, "Enter");
  egal(m.choix, ["h", "e"], "avec plusieurs résultats, le premier visible");
  saisir(m.champ, "zzz");
  frapper(m.champ, "Enter");
  egal(m.choix, ["h", "e"], "sans résultat, Entrée ne choisit rien");
}

// ── Les flèches ne passent que par ce qui se voit ───────────────────────
{
  const m = monter(GROUPES);
  const zone = doc.createElement("div");
  zone.id = "zone";
  const bouton = doc.createElement("button");
  bouton.id = "bouton";
  bouton.setAttribute("aria-expanded", "false");
  doc.body.children.length = 0;
  m.menu.hidden = true;
  zone.appendChild(bouton);
  zone.appendChild(m.menu);
  doc.body.appendChild(zone);
  const menu = createMenuDeroulant({ idBouton: "bouton", idMenu: "menu", idZone: "zone", doc });
  menu.bind();
  const touche = (noeud, key) => {
    const ev = new EvenementSimule("keydown", { bubbles: true, key });
    noeud.dispatchEvent(ev);
    return ev;
  };
  bouton.click();
  verifier(doc.actif === m.champ, "à l'ouverture d'une longue liste, le focus va au champ de recherche");
  touche(m.menu, "ArrowDown");
  verifier(doc.actif?.dataset?.valeur === "a", "↓ passe du champ à la première option");
  saisir(m.champ, "large");
  m.champ.focus();
  touche(m.menu, "ArrowDown");
  egal(doc.actif?.dataset?.valeur, "g", "filtré, ↓ va à la première option visible");
  touche(m.menu, "ArrowDown");
  verifier(doc.actif === m.champ, "↓ au bout de la liste revient au champ (les options cachées sont sautées)");
  touche(m.menu, "ArrowUp");
  egal(doc.actif?.dataset?.valeur, "g", "↑ depuis le champ va à la dernière option visible");
  m.champ.focus();
  const ev = touche(m.menu, "Home");
  verifier(!ev.defaultPrevented, "Début, dans le champ, déplace le curseur : le menu n'intercepte pas");
  const ev2 = touche(m.menu, "Escape");
  verifier(ev2.defaultPrevented && m.menu.hidden, "Échap referme");
}

bilan("menu-recherche");
