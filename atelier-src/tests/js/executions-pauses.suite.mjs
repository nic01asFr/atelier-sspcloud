// Une carte par type de pause : ce qu'elle dit, ce qu'elle envoie, ce qu'elle refuse de faire.

import { cliquer, saisir, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const {
  carteDePause,
  compteARebours,
  formulaireDepuisSchema,
  valeursDuFormulaire,
} = await import("../../mcp_gateway/atelier/web/js/ui/cartes-de-pause.js");

const MAINTENANT = Date.parse("2026-12-19T14:10:00+00:00");

function espion() {
  const appels = [];
  const note = (nom) => (...args) => appels.push([nom, ...args.map((a) => (a && typeof a === "object" && "id" in a ? a.id : a))]);
  return {
    appels,
    repondre: note("repondre"),
    annulerExecution: note("annuler"),
    noterSaisie: note("saisie"),
    continuerAAttendre: note("continuer"),
    libererLeDetenteur: note("liberer"),
    ouvrirExecution: note("ouvrir"),
    ouvrirConversation: note("conversation"),
  };
}

const boutons = (n) => n.querySelectorAll("button");
const bouton = (n, libelle) => boutons(n).find((b) => b.textContent === libelle);
const champ = (n, nom) => n.querySelectorAll("input").concat(n.querySelectorAll("select"), n.querySelectorAll("textarea")).find((c) => c.name === nom);
const envoyer = (n) => n.querySelector("form").dispatchEvent(new Event("submit", { bubbles: true }));

const suspendue = (suspension, extra = {}) => ({ id: "r1", status: "suspended", composition_name: "Veille", state: { suspension }, events: [], ...extra });

// ── Le schéma devient un formulaire ────────────────────────────────────────

{
  const champs = formulaireDepuisSchema({
    type: "object",
    properties: {
      ville: { type: "string", title: "Ville", description: "Où ?" },
      n: { type: "integer" },
      x: { type: "number" },
      ok: { type: "boolean" },
      mode: { type: "string", enum: ["a", "b"] },
      liste: { type: "array" },
    },
    required: ["ville"],
  });
  egal(champs.map((c) => [c.nom, c.type, c.requis]), [
    ["ville", "texte", true], ["n", "entier", false], ["x", "nombre", false], ["ok", "booleen", false], ["mode", "liste", false], ["liste", "json", false],
  ], "chaque type du schéma a son champ");
  egal(champs[0].label, "Ville", "le titre du schéma fait le libellé");
  egal(champs[0].hint, "Où ?", "sa description fait l'aide");
  egal(champs[1].label, "n", "sans titre, le nom");
  egal(formulaireDepuisSchema(null), [], "sans schéma, pas de champ");
  egal(formulaireDepuisSchema({ type: "object", properties: {} }), [], "un schéma vide n'a pas de champ");
}

{
  const champs = formulaireDepuisSchema({
    type: "object",
    properties: { ville: { type: "string" }, n: { type: "integer" }, x: { type: "number" }, ok: { type: "boolean" }, mode: { type: "string", enum: ["a", "b"] }, j: { type: "array" } },
    required: ["ville"],
  });
  const lire = (v) => (nom) => v[nom];
  egal(valeursDuFormulaire(champs, lire({ ville: " Paris ", n: "3", x: "2,5", ok: true, mode: "b", j: "[1,2]" })).valeurs,
    { ville: "Paris", n: 3, x: 2.5, ok: true, mode: "b", j: [1, 2] }, "les valeurs prennent leur type");
  egal(valeursDuFormulaire(champs, lire({ ville: "Paris" })).valeurs, { ville: "Paris", ok: false }, "un facultatif vide est omis, un booléen vaut non");
  egal(valeursDuFormulaire(champs, lire({ ville: "  " })).erreur, "« ville » est nécessaire.", "un requis vide est refusé avant l'envoi");
  egal(valeursDuFormulaire(champs, lire({ ville: "p", n: "3,5" })).erreur, "« n » doit être un nombre entier.", "un entier décimal est refusé");
  egal(valeursDuFormulaire(champs, lire({ ville: "p", x: "abc" })).erreur, "« x » doit être un nombre.", "un nombre illisible est refusé");
  egal(valeursDuFormulaire(champs, lire({ ville: "p", j: "[1" })).erreur, "« j » n'est pas du JSON valide.", "un JSON faux est refusé");
  egal(valeursDuFormulaire(champs, lire({ ville: "p", mode: "z" })).erreur, "« mode » doit être l'une des valeurs proposées.", "une valeur hors liste est refusée");
}

// ── Compte à rebours ───────────────────────────────────────────────────────

egal(compteARebours("2026-12-19T14:10:12+00:00", MAINTENANT), "dans 12 s", "quelques secondes");
egal(compteARebours("2026-12-19T14:11:05+00:00", MAINTENANT), "dans 1 min 05 s", "des minutes");
egal(compteARebours("2026-12-19T14:09:00+00:00", MAINTENANT), "imminente", "une échéance passée n'est pas négative");
egal(compteARebours("n'importe quoi", MAINTENANT), "", "une date illisible ne s'écrit pas");

// ── Question ───────────────────────────────────────────────────────────────

const schemaQuestion = {
  type: "object",
  properties: { ville: { type: "string", title: "Ville" }, n: { type: "integer", title: "Nombre" }, ok: { type: "boolean", title: "Confirmer" }, mode: { type: "string", enum: ["rapide", "complet"], title: "Mode" } },
  required: ["ville"],
};

{
  const a = espion();
  const run = suspendue({ reason: "elicit", step_id: "q", message: "Quelle ville ?", schema: schemaQuestion });
  const carte = carteDePause(run, { actions: a, maintenant: MAINTENANT });
  porte(texte(carte), "Quelle ville ?", "la question est posée");
  porte(texte(carte), "Ville", "le champ a son libellé");
  verifier(!!bouton(carte, "Répondre"), "un bouton « Répondre »");
  saisir(champ(carte, "ville"), "Paris");
  saisir(champ(carte, "n"), "3");
  champ(carte, "ok").checked = true;
  champ(carte, "ok").dispatchEvent(new Event("change", { bubbles: true }));
  champ(carte, "mode").value = "complet";
  champ(carte, "mode").dispatchEvent(new Event("change", { bubbles: true }));
  envoyer(carte);
  egal(a.appels.filter((x) => x[0] === "repondre").length, 1, "une réponse part");
  egal(a.appels.find((x) => x[0] === "repondre").slice(1), ["r1", { ville: "Paris", n: 3, ok: true, mode: "complet" }], "avec les bonnes valeurs, typées");
  verifier(a.appels.some((x) => x[0] === "saisie" && x[1] === "r1" && x[2] === "ville" && x[3] === "Paris"), "chaque saisie est notée pour survivre à un redessin");
}

{
  const a = espion();
  const carte = carteDePause(suspendue({ reason: "elicit", step_id: "q", message: "?", schema: schemaQuestion }), { actions: a, maintenant: MAINTENANT });
  envoyer(carte);
  egal(a.appels.filter((x) => x[0] === "repondre").length, 0, "un champ requis vide : rien n'est envoyé");
  porte(texte(carte), "« ville » est nécessaire.", "et la carte dit lequel");
}

{
  // La saisie non envoyée revient dans la carte redessinée ; l'erreur du serveur s'affiche, la carte reste.
  const a = espion();
  const carte = carteDePause(suspendue({ reason: "elicit", step_id: "q", message: "?", schema: schemaQuestion }), {
    actions: a,
    maintenant: MAINTENANT,
    saisies: { ville: "Lyon", ok: true, mode: "rapide" },
    erreur: "Champ requis manquant: ville",
  });
  egal(champ(carte, "ville").value, "Lyon", "la saisie est restituée");
  egal(champ(carte, "ok").checked, true, "la case cochée aussi");
  egal(champ(carte, "mode").value, "rapide", "et la liste");
  porte(texte(carte), "Champ requis manquant: ville", "la réponse refusée par le serveur est affichée");
  verifier(!!bouton(carte, "Répondre"), "sans fermer la carte");
}

{
  const carte = carteDePause(suspendue({ reason: "elicit", step_id: "q", message: "?", schema: schemaQuestion }), { actions: espion(), maintenant: MAINTENANT, envoi: true });
  egal(bouton(carte, "Répondre").disabled, true, "pendant l'envoi, le bouton est éteint (pas de double réponse)");
}

{
  const carte = carteDePause(suspendue({ reason: "elicit", step_id: "q", message: "Continuer ?", schema: { type: "object", properties: {} } }), { actions: espion(), maintenant: MAINTENANT });
  const a = espion();
  const c2 = carteDePause(suspendue({ reason: "elicit", step_id: "q", message: "Continuer ?", schema: { type: "object", properties: {} } }), { actions: a, maintenant: MAINTENANT });
  envoyer(c2);
  egal(a.appels.find((x) => x[0] === "repondre").slice(1), ["r1", {}], "une question sans champ se répond par un objet vide");
  verifier(!!carte, "elle s'affiche");
}

// ── Approbation ────────────────────────────────────────────────────────────

{
  const a = espion();
  const run = suspendue({ reason: "approval", step_id: "ok", message: "Publier la synthèse ?", reponse_par: "personne" });
  const carte = carteDePause(run, { actions: a, maintenant: MAINTENANT });
  const t = texte(carte);
  porte(t, "Publier la synthèse ?", "le message");
  porte(t, "échouée", "un refus fait échouer l'exécution, et la carte le rappelle");
  porte(t, "Seule une personne", "une approbation réservée le dit");
  cliquer(bouton(carte, "Accepter"));
  egal(a.appels.find((x) => x[0] === "repondre").slice(1), ["r1", { approved: true }], "Accepter envoie approved: true");
}

{
  const a = espion();
  const carte = carteDePause(suspendue({ reason: "approval", step_id: "ok", message: "?", reponse_par: "personne_ou_agent" }), { actions: a, maintenant: MAINTENANT });
  porte(texte(carte), "Un agent peut aussi répondre", "une approbation ouverte aux agents le dit");
  cliquer(bouton(carte, "Refuser"));
  egal(a.appels.find((x) => x[0] === "repondre").slice(1), ["r1", { approved: false }], "Refuser sans motif : approved: false seul");
}

{
  const a = espion();
  const carte = carteDePause(suspendue({ reason: "approval", step_id: "ok", message: "?" }), { actions: a, maintenant: MAINTENANT });
  saisir(champ(carte, "motif"), "trop tôt");
  cliquer(bouton(carte, "Refuser"));
  egal(a.appels.find((x) => x[0] === "repondre").slice(1), ["r1", { approved: false, reason: "trop tôt" }], "Refuser avec motif");
  verifier(a.appels.some((x) => x[0] === "saisie" && x[2] === "motif"), "le motif est noté en cours de frappe");
}

{
  const carte = carteDePause(suspendue({ reason: "approval", step_id: "ok", message: "?", expire_at: "2026-12-19T18:00:00+00:00" }), {
    actions: espion(), maintenant: MAINTENANT, erreur: "Réponse approval doit contenir approved (bool)",
  });
  porte(texte(carte), "Réponse approval doit contenir approved (bool)", "le refus du serveur est affiché");
  porte(texte(carte), "Expire", "l'échéance de la demande est dite");
}

// ── Attente d'un job ───────────────────────────────────────────────────────

{
  const a = espion();
  const run = suspendue(
    { reason: "poll", step_id: "rendu", started_at: "2026-12-19T14:00:00+00:00", next_poll_at: "2026-12-19T14:10:12+00:00", polls: 4, errors: 0, every_seconds: 30, max_seconds: 3600 },
    { progression: { etape_courante: "rendu", etapes_faites: 1, etapes_total: 3, ecoule_s: 600, dernier_statut_lu: '{"state": "running"}', prochain_controle: "2026-12-19T14:10:12+00:00" } }
  );
  const carte = carteDePause(run, { actions: a, maintenant: MAINTENANT });
  const t = texte(carte);
  porte(t, "10 min 00 s", "le temps écoulé");
  porte(t, '{"state": "running"}', "le dernier statut lu");
  porte(t, "dans 12 s", "le compte à rebours de la prochaine vérification");
  porte(t, "4", "le nombre d'interrogations");
  porte(t, "toutes les 30 s", "la cadence");
  porte(t, "1 h", "le délai maximal");
  verifier(!!carte.querySelector("span") && carte.querySelectorAll("span").some((s) => s.classList.contains("compte-a-rebours") && s.dataset.echeance === "2026-12-19T14:10:12+00:00"), "le décompte porte son échéance pour être rafraîchi chaque seconde");
  egal(boutons(carte).map((b) => b.textContent), ["Annuler l'exécution"], "aucun bouton de reprise : seulement annuler");
  cliquer(bouton(carte, "Annuler l'exécution"));
  egal(a.appels, [["annuler", "r1"]], "annuler agit sur l'exécution");
}

{
  const run = suspendue({ reason: "poll", step_id: "rendu", next_poll_at: "2026-12-19T14:10:12+00:00", polls: 0, every_seconds: 30, max_seconds: 90 }, { progression: { dernier_statut_lu: null } });
  const carte = carteDePause(run, { actions: espion(), maintenant: MAINTENANT });
  porte(texte(carte), "pas encore lu", "avant toute lecture, on le dit");
  porte(texte(carte), "1 min 30 s", "un délai maximal en minutes");
}

{
  const run = suspendue({ reason: "wait_until", step_id: "pause", resume_at: "2026-12-19T14:12:00+00:00" }, { progression: { prochain_controle: "2026-12-19T14:12:00+00:00", ecoule_s: 3 } });
  const carte = carteDePause(run, { actions: espion(), maintenant: MAINTENANT });
  porte(texte(carte), "dans 2 min 00 s", "une attente d'échéance dit quand elle reprend");
  egal(boutons(carte).map((b) => b.textContent), ["Annuler l'exécution"], "seulement annuler");
}

// ── Mobilisation d'un pod ──────────────────────────────────────────────────

const gpu = (extra = {}) => ({ reason: "ressource", step_id: "video", genre: "gpu", reference: "h3video", detenteur: "autre-projet", externe: false, position: 2, en_file_depuis: "2026-12-19T14:06:00+00:00", attente_max_s: 3600, ...extra });
const FILE = { file: [{ run_id: "r0", step_id: "x", projet: "p", position: 1, depuis: "2026-12-19T14:00:00+00:00", detenteur: "autre-projet", externe: false }, { run_id: "r1", step_id: "video", projet: "h3video", position: 2, depuis: "2026-12-19T14:06:00+00:00", detenteur: "autre-projet", externe: false }], ressources: [] };

{
  const a = espion();
  const carte = carteDePause(suspendue(gpu()), { actions: a, maintenant: MAINTENANT, fileDuGpu: FILE });
  const t = texte(carte);
  porte(t, "attend le GPU", "elle dit ce qu'elle attend");
  porte(t, "« autre-projet »", "qui tient le slot");
  porte(t, "rang 2", "sa position dans la file");
  porte(t, "depuis 4 min", "depuis quand");
  porte(t, "File du GPU", "la file est montrée dans la carte");
  egal(boutons(carte).filter((b) => ["Continuer d'attendre", "Annuler l'exécution"].includes(b.textContent)).map((b) => b.textContent), ["Continuer d'attendre", "Annuler l'exécution"], "continuer et annuler");
  const liberer = boutons(carte).filter((b) => b.textContent === "Libérer le détenteur");
  verifier(liberer.length >= 1, "libérer le détenteur est proposé");
  cliquer(bouton(carte, "Continuer d'attendre"));
  cliquer(bouton(carte, "Annuler l'exécution"));
  cliquer(liberer[liberer.length - 1]);
  verifier(a.appels.some((x) => x[0] === "continuer" && x[1] === "r1"), "continuer d'attendre");
  verifier(a.appels.some((x) => x[0] === "annuler" && x[1] === "r1"), "annuler l'exécution");
  verifier(a.appels.some((x) => x[0] === "liberer" && x[1] === "r1"), "libérer le détenteur de cette exécution");
}

{
  // Un service interactif tient le GPU : on peut le suspendre, sur décision de la personne.
  const a = espion();
  const carte = carteDePause(suspendue(gpu({ detenteur: "unreal", service: true })), { actions: a, maintenant: MAINTENANT, fileDuGpu: FILE });
  const t = texte(carte);
  porte(t, "« unreal »", "le service est nommé");
  porte(t, "service interactif", "et décrit comme tel");
  egal(boutons(carte).filter((b) => b.textContent === "Libérer le détenteur").length, 0, "pas de « libérer » pour un service");
  const suspendre = boutons(carte).filter((b) => b.textContent === "Suspendre le service");
  verifier(suspendre.length >= 1, "suspendre le service est proposé");
  cliquer(suspendre[suspendre.length - 1]);
  verifier(a.appels.some((x) => x[0] === "liberer" && x[1] === "r1"), "suspendre le service de cette exécution");
}

{
  // Le détenteur est hors de l'Atelier : pas de bouton qui échouerait.
  const carte = carteDePause(suspendue(gpu({ externe: true })), { actions: espion(), maintenant: MAINTENANT });
  egal(boutons(carte).filter((b) => b.textContent === "Libérer le détenteur").length, 0, "un détenteur externe ne se libère pas d'ici");
  porte(texte(carte), "hors de l'Atelier", "et la carte dit pourquoi");
}

{
  // Personne ne tient le GPU : rien à libérer.
  const carte = carteDePause(suspendue(gpu({ detenteur: null })), { actions: espion(), maintenant: MAINTENANT });
  egal(boutons(carte).filter((b) => b.textContent === "Libérer le détenteur").length, 0, "sans détenteur, rien à libérer");
}

{
  const carte = carteDePause(suspendue(gpu()), { actions: espion(), maintenant: MAINTENANT, acquittee: true });
  porte(texte(carte), "Vous avez choisi d'attendre", "le choix d'attendre est rappelé");
  egal(boutons(carte).filter((b) => b.textContent === "Continuer d'attendre").length, 0, "et ne se propose plus");
}

{
  const carte = carteDePause(suspendue({ reason: "ressource", step_id: "v", genre: "service", reference: "h3video", etat: "demarrage", demande_personne: false, en_file_depuis: "2026-12-19T14:09:00+00:00", attente_max_s: 600 }), { actions: espion(), maintenant: MAINTENANT });
  porte(texte(carte), "se réveille", "un service qui démarre");
  porte(texte(carte), "« h3video »", "nommé");
  egal(boutons(carte).filter((b) => b.textContent === "Libérer le détenteur").length, 0, "pas de détenteur à libérer pour un service");
  verifier(!!bouton(carte, "Annuler l'exécution"), "mais on peut annuler");
}

{
  const a = espion();
  const carte = carteDePause(suspendue({ reason: "ressource", step_id: "v", genre: "service", reference: "h3video", etat: "non_deploye", demande_personne: true, en_file_depuis: "2026-12-19T14:09:00+00:00", attente_max_s: 600 }), { actions: a, maintenant: MAINTENANT });
  const t = texte(carte);
  porte(t, "n'est pas déployé", "un service absent le dit");
  porte(t, "quota", "déployer engage le quota");
  porte(t, "votre décision", "et c'est la personne qui décide");
  porte(t, "reprendra seule", "l'exécution reprend dès qu'il répond");
  egal(boutons(carte).map((b) => b.textContent), ["Continuer d'attendre", "Annuler l'exécution"], "attendre ou annuler : le moteur ne déploie jamais seul");
}

// ── Attente d'un agent ─────────────────────────────────────────────────────

{
  const a = espion();
  const run = suspendue({ reason: "agent", step_id: "redige", agent: "redacteur", lancement: "L1", conversation: "sess-42" }, {
    events: [{ seq: 1, kind: "step_suspended", step_id: "redige", at: "2026-12-19 14:05:00", detail: { raison: "agent" } }],
  });
  const carte = carteDePause(run, { actions: a, maintenant: MAINTENANT });
  const t = texte(carte);
  porte(t, "« redacteur »", "quel agent");
  porte(t, "L1", "quel lancement");
  porte(t, "depuis", "depuis quand, d'après la chronologie");
  egal(boutons(carte).map((b) => b.textContent), ["Ouvrir la conversation", "Annuler l'exécution"], "un lien vers la conversation, annuler, pas de reprise");
  cliquer(bouton(carte, "Ouvrir la conversation"));
  egal(a.appels, [["conversation", "sess-42"]], "le lien ouvre la bonne conversation");
}

{
  const carte = carteDePause(suspendue({ reason: "agent", step_id: "r", agent: "redacteur", lancement: "L1", conversation: "" }), { actions: espion(), maintenant: MAINTENANT });
  egal(boutons(carte).map((b) => b.textContent), ["Annuler l'exécution"], "sans conversation connue, pas de lien");
}

// ── Attente d'une sous-composition ─────────────────────────────────────────

{
  const a = espion();
  const carte = carteDePause(suspendue({ reason: "subcomposition", step_id: "fille", composition: "Carte H3", run_id: "f77" }), { actions: a, maintenant: MAINTENANT });
  porte(texte(carte), "« Carte H3 »", "la composition fille est nommée");
  egal(boutons(carte).map((b) => b.textContent), ["Ouvrir l'exécution fille", "Annuler l'exécution"], "ouvrir la fille ou annuler");
  cliquer(bouton(carte, "Ouvrir l'exécution fille"));
  egal(a.appels, [["ouvrir", "f77", { basculer: false }]], "ouvre le run fils sans refermer");
}

// ── Les autres cas ─────────────────────────────────────────────────────────

egal(carteDePause({ id: "x", status: "completed", state: { suspension: { reason: "elicit" } } }, { actions: espion() }), null, "une exécution finie n'a pas de carte");
egal(carteDePause({ id: "x", status: "suspended", state: {} }, { actions: espion() }), null, "sans suspension, pas de carte");
{
  const carte = carteDePause(suspendue({ reason: "inconnue", step_id: "z" }), { actions: espion(), maintenant: MAINTENANT });
  porte(texte(carte), "attend à l'étape « z »", "une pause inconnue reste lisible");
  verifier(!!bouton(carte, "Annuler l'exécution"), "et peut s'annuler");
}
nePorte(texte(carteDePause(suspendue({ reason: "poll", step_id: "a", next_poll_at: "2026-12-19T14:10:12+00:00", every_seconds: 30, max_seconds: 60 }), { actions: espion(), maintenant: MAINTENANT })), "Répondre", "aucune carte d'attente ne propose de répondre");

bilan("executions-pauses");
