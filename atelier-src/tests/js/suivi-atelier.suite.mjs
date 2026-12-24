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

// ── Les signalements : lus, écartés avec un motif, ajoutés par la personne ──
const envois = [];
let reponseDuSuivi = { ...RESULTAT, signalements: { nouvelles: 2, liste: [
  { id: "sg-1", genre: "bug", resume: "Le panneau reste vide", outil: "atelier_montrer", bloquant: true, total: 3 },
  { id: "sg-2", genre: "evolution", resume: "Trier par date", outil: "", bloquant: false, total: 1 },
] } };
let refuser = "";
const REPONSES = { atelier_signalements: { signalement: {
  id: "sg-1", genre: "bug", resume: "Le panneau reste vide", attendu: "la création s'affiche", obtenu: "Erreur 502", contexte: "",
  outil: "atelier_montrer", total: 3, occurrences: [{ projet: "carte" }, { projet: "" }, { projet: "carte" }, { projet: "bati" }],
} } };
globalThis.fetch = async (url, options) => {
  const nom = String(url).split("/").pop();
  envois.push([nom, JSON.parse(options.body).arguments]);
  const refuse = refuser === nom;
  const corps = refuse ? { statut: "refus", resultat: { erreur: "refusé" } }
    : { statut: "fait", resultat: REPONSES[nom] || (nom === "atelier_suivi_atelier" ? reponseDuSuivi : {}) };
  return { status: refuse ? 403 : 200, ok: !refuse, clone() { return { json: async () => corps }; }, json: async () => corps };
};
const attendre = () => new Promise((r) => setTimeout(r, 20));
const fenetres = [];
const avec = creerSuivi({ actions: {}, rerender: () => {}, ouvrirFenetre: (f) => fenetres.push(f) });
const trouver = (n, libelle, vus = []) => {
  if (n.tagName === "button" && texte(n) === libelle) vus.push(n);
  (n.children || []).forEach((c) => trouver(c, libelle, vus));
  return vus;
};
cliquer(avec.bloc(projet).children[0]);
await attendre();
bloc = avec.bloc(projet);
const lu = texte(bloc);
porte(lu, "Signalements (2)", "le nombre de signalements nouveaux");
porte(lu, "Le panneau reste vide", "le résumé d'un signalement");
porte(lu, "défaut bloquant", "bloquant est écrit, pas seulement coloré");
porte(lu, "vu 3 fois", "un problème qui revient se voit");
porte(lu, "évolution", "une évolution se distingue d'un défaut par un mot");
nePorte(lu, "vu 1 fois", "une seule fois ne se dit pas");
verifier(lu.indexOf("Signalements") < lu.indexOf("Défauts du registre"), "les signalements passent avant le registre");

const examiner = trouver(bloc, "Examiner");
egal(examiner.length, 2, "chaque signalement s'examine");
verifier(examiner[0].getAttribute("aria-label").includes("Le panneau reste vide"), "le bouton dit lequel à un lecteur d'écran");
envois.length = 0;
cliquer(examiner[0]);
await attendre();
egal(envois, [["atelier_signalements", { id: "sg-1" }]], "examiner lit la fiche, et n'écarte rien");
const examen = fenetres.pop();
const notes = examen.fields.filter((f) => f.type === "note").map((f) => f.label).join(" / ");
porte(notes, "la création s'affiche", "ce qui était attendu");
porte(notes, "Erreur 502", "ce qui s'est passé");
porte(notes, "carte, bati", "les projets où c'est arrivé, une fois chacun");
nePorte(notes, "Contexte", "un champ vide ne se montre pas");
envois.length = 0;
await examen.onSubmit({ motif: "déjà réglé" });
await attendre();
egal(envois[0], ["atelier_signalement_ecarter", { id: "sg-1", motif: "déjà réglé" }], "écarter part avec le motif");
egal(envois[1]?.[0], "atelier_suivi_atelier", "puis le suivi se relit");

envois.length = 0;
cliquer(trouver(avec.bloc(projet), "Signaler un problème")[0]);
const fenetre = fenetres.pop();
let refus = "";
await fenetre.onSubmit({ genre: "bug", resume: "" }).catch((e) => { refus = e.message; });
verifier(refus && !envois.length, "une fenêtre incomplète n'envoie rien et dit quoi");
await fenetre.onSubmit({ genre: "bug", resume: "R", attendu: "A", obtenu: "O", bloquant: "non" });
await attendre();
egal(envois[0], ["atelier_signaler", { genre: "bug", resume: "R", attendu: "A", obtenu: "O" }], "la personne signale par la même commande");
egal(envois[1]?.[0], "atelier_suivi_atelier", "et voit son signalement");

refuser = "atelier_signaler";
refus = "";
envois.length = 0;
await fenetre.onSubmit({ genre: "bug", resume: "R", attendu: "A", obtenu: "O" }).catch((e) => { refus = e.message; });
egal([refus, envois.length], ["refusé", 1], "un refus se lit dans la fenêtre, sans relire le suivi");

// Le suivi illisible : c'est justement là qu'on veut pouvoir signaler.
refuser = "atelier_suivi_atelier";
const casse = creerSuivi({ actions: {}, rerender: () => {}, ouvrirFenetre: () => {} });
cliquer(casse.bloc(projet).children[0]);
await attendre();
porte(texte(casse.bloc(projet)), "n'a pas pu être lu", "l'échec est dit");
egal(trouver(casse.bloc(projet), "Signaler un problème").length, 1, "et l'on peut encore signaler");

reponseDuSuivi = { ...RESULTAT, signalements: { nouvelles: 0, liste: [] } };
refuser = "";
const vide = creerSuivi({ actions: {}, rerender: () => {}, ouvrirFenetre: () => {} });
cliquer(vide.bloc(projet).children[0]);
await attendre();
porte(texte(vide.bloc(projet)), "Aucun signalement", "rien à traiter se dit");

bilan("suivi-atelier");
