// Le suivi de l'Atelier sous son projet : lu à l'ouverture seulement, dit en clair, geste = brouillon.
import { berceau, cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, porte, nePorte, verifier } from "./verifier.mjs";
import { creerSuivi } from "../../mcp_gateway/atelier/web/js/views/suivi-atelier.js";

const RESULTAT = {
  projet: "atelier",
  a_valider: [{ id: "av-1", titre: "Changement proposé" }],
  branches_a_proposer: [{ branche: "agent/x", commits: 2 }],
  lancements: { par_etat: { fini: 3 } },
  mesures: { lancements_avec_fin: 2, sur: 3, par_fin: { success: 2 }, duree_moyenne_s: 6 },
  defauts: {
    sans_correction_annoncee: 1,
    liste: [
      { id: "D-06", gravite: "C", titre: "Des agents cherchent des secrets", corrige_annonce: false,
        gestes: [{ geste: "corriger", libelle: "Lancer un correctif pour D-06", arguments: { message: "Corrige D-06." } }] },
      { id: "D-01", gravite: "G", titre: "Permission sans réponse", corrige_annonce: true,
        gestes: [{ geste: "rouvrir", libelle: "Vérifier D-01", arguments: { message: "Vérifie D-01." } }] },
    ],
  },
};

let appels = 0;
globalThis.fetch = async (url) => {
  appels += 1;
  const corps = { statut: "fait", resultat: RESULTAT };
  return { status: 200, ok: true, clone() { return { json: async () => corps }; }, json: async () => corps };
};

let brouillons = [];
let rendus = 0;
const suivi = creerSuivi({
  actions: { newSessionWithDraft: (slug, message) => brouillons.push([slug, message]) },
  rerender: () => { rendus += 1; },
});
const projet = { slug: "atelier", systeme: true };

// Replié : rien n'est lu.
let bloc = suivi.bloc(projet);
egal(appels, 0, "replié, le suivi ne lit rien");
nePorte(texte(bloc), "à valider", "rien du suivi tant qu'il est replié");

// Ouvert : une lecture, puis le contenu.
cliquer(bloc.children[0]);
await new Promise((r) => setTimeout(r, 20));
egal(appels, 1, "l'ouverture lit le suivi une fois");
verifier(rendus >= 1, "l'arbre est redessiné quand la lecture arrive");
bloc = suivi.bloc(projet);
porte(texte(bloc), "1 à valider", "ce qui attend la personne");
porte(texte(bloc), "1 branche prête à proposer", "les branches prêtes");
porte(texte(bloc), "3 fini", "les agents lancés par état");
porte(texte(bloc), "Fins enregistrées : 2 sur 3 (2 success, 6 s en moyenne)", "les mesures de fin de lancement");
porte(texte(bloc), "D-06 · Des agents cherchent des secrets", "un défaut avec son identifiant");
porte(texte(bloc), "Lecture indicative", "le suivi dit ce qu'il ne sait pas");

// Un geste ouvre un brouillon ; il n'envoie rien.
const boutons = [];
(function chercher(n) { if (n.className && String(n.className).includes("suivi-geste")) boutons.push(n); (n.children || []).forEach(chercher); })(bloc);
egal(boutons.map((b) => texte(b)), ["Corriger", "Vérifier"], "corriger ce qui ne l'est pas, vérifier ce qui est annoncé corrigé");
cliquer(boutons[0]);
egal(brouillons, [["atelier", "Corrige D-06."]], "le geste prépare la mission dans une conversation du projet");
egal(appels, 1, "et ne relit rien");

bilan("suivi-atelier");
