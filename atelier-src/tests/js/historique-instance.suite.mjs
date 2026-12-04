// L'historique de la configuration (Réglages) : on lit, on voit la différence, rien ne change avant le « Oui ».
import { cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";
import { creerHistorique } from "../../mcp_gateway/atelier/web/js/views/historique-instance.js";

const appels = [];
const COMMITS = [
  { commit: "b2", date: "2026-12-04T10:00:00+00:00", motif: "PUT /v1/meta", acteur: "personne", fichiers: ["reglages/ui.json"] },
  { commit: "a1", date: "2026-12-04T09:00:00+00:00", motif: "Démarrage de l'Atelier", acteur: "", fichiers: ["projets/index.json", "connecteurs/pool.json"] },
];
globalThis.fetch = async (url, opts) => {
  const corps = opts?.body ? JSON.parse(opts.body) : {};
  appels.push([String(url), corps]);
  let rendu;
  if (String(url).endsWith("atelier_instance_historique")) rendu = { statut: "fait", resultat: { actif: true, commits: COMMITS } };
  else if (String(url).endsWith("atelier_instance_restaurer"))
    rendu = { statut: "apercu", resultat: { apercu: { difference: "Fichier : reglages/ui.json\n+  \"theme\": \"sombre\"", ne_remet_pas: "connecteurs et fournisseurs : à rejouer" }, confirmation: "jeton-1" } };
  else rendu = { statut: "fait", resultat: {} };
  return { status: 200, ok: true, clone() { return { json: async () => rendu }; }, json: async () => rendu };
};

let rendus = 0;
const h = creerHistorique({ rerender: () => { rendus += 1; } });
const cherche = (n, classe, sortie = []) => { if (String(n.className || "").includes(classe)) sortie.push(n); (n.children || []).forEach((c) => cherche(c, classe, sortie)); return sortie; };

await h.charger();
let s = h.section();
porte(texte(s), "Historique de ma configuration", "la section est titrée");
porte(texte(s), "PUT /v1/meta · affichage", "un état dit ce qui l'a fait et ce qu'il touche");
porte(texte(s), "projets, connecteurs", "plusieurs fichiers se disent en clair");
nePorte(texte(s), "reglages/ui.json", "le chemin technique n'est pas montré");

// Revenir : un aperçu d'abord, rien n'est confirmé.
cliquer(cherche(s, "historique-retour")[0]);
await new Promise((r) => setTimeout(r, 10));
s = h.section();
porte(texte(s), "Revenir à cet état change ceci", "la différence est montrée");
porte(texte(s), "à rejouer", "ce qui ne revient pas est dit");
egal(appels.filter(([u]) => u.endsWith("confirmer")).length, 0, "pas de confirmation avant le « Oui »");

// Le « Oui » confirme avec le jeton de l'aperçu.
const oui = cherche(s, "primary")[0];
cliquer(oui);
await new Promise((r) => setTimeout(r, 20));
const conf = appels.filter(([u]) => u.endsWith("confirmer"));
egal(conf.length, 1, "une seule confirmation");
egal(conf[0][1], { jeton: "jeton-1" }, "avec le jeton de l'aperçu");
s = h.section();
porte(texte(s), "L'état d'avant est gardé", "la personne sait qu'elle peut revenir sur son retour");
verifier(rendus > 0, "l'écran est redessiné");

bilan("historique-instance");
