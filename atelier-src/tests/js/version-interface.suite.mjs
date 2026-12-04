// La page prévient d'une nouvelle version de l'interface ; elle ne recharge jamais seule.
import { bilan, egal, porte } from "./verifier.mjs";
import { surveillerLaVersion, afficherLaBanniere } from "../../mcp_gateway/atelier/web/js/services/version-interface.js";

let lue = "aaa";
let panne = false;
let avertis = 0;
let passage;
const veille = surveillerLaVersion({
  lire: async () => { if (panne) throw new Error("hors ligne"); return lue; },
  avertir: () => { avertis += 1; },
  minuterie: (f) => { passage = f; return 1; },
});
await veille.passer();
egal(avertis, 0, "le premier relevé ne prévient pas : c'est la version déjà affichée");
await veille.passer();
egal(avertis, 0, "même empreinte : rien à dire");
panne = true; lue = "bbb";
await veille.passer();
egal(avertis, 0, "une lecture qui échoue ne dit rien");
panne = false;
await veille.passer();
egal(avertis, 1, "une empreinte différente prévient");
await veille.passer(); await passage();
egal(avertis, 1, "on le dit une seule fois");

// La bannière : un bouton, pas de rechargement avant le clic, jamais deux.
const enfants = [];
const doc = {
  body: { prepend: (n) => enfants.push(n) },
  getElementById: (id) => enfants.find((n) => n.id === id) || null,
  createElement: (tag) => {
    const n = { tag, children: [], listeners: {}, setAttribute() {}, append(...c) { this.children.push(...c); }, addEventListener(e, f) { this.listeners[e] = f; } };
    return n;
  },
};
let recharge = 0;
afficherLaBanniere(doc, () => { recharge += 1; });
afficherLaBanniere(doc, () => { recharge += 1; });
egal(enfants.length, 1, "une seule bannière");
egal(recharge, 0, "pas de rechargement tant que la personne ne clique pas");
enfants[0].children[1].listeners.click();
egal(recharge, 1, "le bouton recharge");
porte(enfants[0].children[0].textContent, "nouvelle version", "le texte dit ce qui se passe");

bilan("version-interface");
