// L'accueil d'une conversation : où elle ira, et les départs qui remplissent le champ.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { DEPARTS, construireAccueil } from "../../mcp_gateway/atelier/web/js/ui/accueil.js";

const doc = installerDom();

{
  const remplis = [];
  const a = construireAccueil({ projets: [{ slug: "a", title: "Atlas" }], valeur: "a", remplir: (t) => remplis.push(t), doc });
  verifier(a.textContent.includes("Par où commencer ?"), "l'accueil pose la question");
  const departs = a.querySelectorAll("button");
  egal(departs.length, DEPARTS.length, "un bouton par départ");
  departs[1].click();
  egal(remplis, [DEPARTS[1]], "un départ remplit le champ, sans envoyer");
  verifier(departs.every((b) => b.type === "button"), "aucun départ n'envoie le formulaire");
  verifier(!departs[1].textContent.endsWith(":") && !departs[1].textContent.endsWith(" "), "le libellé du bouton est net, sans « : » ni espace final");
}
{
  const choisis = [];
  const projets = [{ slug: "a", title: "Atlas" }, { slug: "b", title: "Bati" }];
  const a = construireAccueil({ projets, valeur: "b", choisir: (s) => choisis.push(s), remplir: () => {}, doc });
  verifier(a.textContent.includes("« Bati »"), "avec un projet choisi, l'accueil le nomme");
  verifier(!a.textContent.includes("Un projet sera créé avec"), "et ne dit plus qu'un projet sera créé");
  const choix = a.querySelector("select");
  egal(choix.id, "accueil-projet", "le choix du projet a un identifiant");
  egal(choix.value, "b", "le projet choisi est sélectionné");
  egal(choix.children.map((o) => o.value), ["", "a", "b"], "le défaut est un projet à créer, puis les projets");
  verifier(choix.children[0].textContent.startsWith("Nouveau projet"), "le défaut se dit en clair");
  verifier(a.querySelector("label").getAttribute("for") === "accueil-projet", "le choix a son libellé");
  choix.value = "a";
  choix.dispatchEvent(new Event("change", { bubbles: true }));
  egal(choisis, ["a"], "changer le projet le dit");
}
{
  const a = construireAccueil({ projets: [], valeur: "", remplir: () => {}, doc });
  verifier(a.querySelector("select") === null, "sans projet, il n'y a rien à choisir");
  verifier(a.textContent.includes("Un projet sera créé avec votre premier message."), "sans projet, il dit qu'un projet sera créé");
  egal(a.querySelectorAll("button").length, 0, "sans structure ni dépôt, l'accueil ne propose pas de départ générique");
}

bilan("accueil");
