// Les exécutions d'une composition, lues à l'écran : la liste, la chronologie,
// et ce qu'on peut faire de chacune (annuler, relancer).

import { cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const {
  actionsPossibles,
  chronologie,
  dureeLisible,
  libelleEvenement,
  libelleStatut,
  renderExecutions,
} = await import("../../mcp_gateway/atelier/web/js/ui/executions.js");

// ── Les mots ───────────────────────────────────────────────────────────────

egal(libelleStatut("suspended"), "en attente", "un run suspendu se dit « en attente »");
egal(libelleStatut("abandoned"), "annulée", "un run abandonné se dit « annulée »");
egal(libelleStatut("interrupted"), "interrompue", "l'état nouveau a son mot");
egal(libelleStatut("inconnu"), "inconnu", "un état inconnu n'est pas masqué");

egal(dureeLisible(850), "850 ms", "moins d'une seconde");
egal(dureeLisible(4200), "4,2 s", "quelques secondes, virgule française");
egal(dureeLisible(185000), "3 min 05 s", "des minutes");
egal(dureeLisible(null), "", "sans durée, rien");
egal(dureeLisible(-1), "", "une durée négative n'est pas affichée");

// ── Ce qu'on peut faire ────────────────────────────────────────────────────

egal(actionsPossibles({ status: "suspended" }), { annuler: true, relancer: false }, "en attente : annuler");
egal(actionsPossibles({ status: "running" }), { annuler: true, relancer: false }, "en cours : annuler");
egal(actionsPossibles({ status: "failed" }), { annuler: false, relancer: true }, "échouée : relancer");
egal(actionsPossibles({ status: "interrupted" }), { annuler: false, relancer: true }, "interrompue : relancer");
egal(actionsPossibles({ status: "completed" }), { annuler: false, relancer: false }, "terminée : rien");
egal(actionsPossibles({ status: "abandoned" }), { annuler: false, relancer: false }, "annulée : rien");
egal(actionsPossibles(null), { annuler: false, relancer: false }, "sans run, rien");

// ── La chronologie, en phrases ─────────────────────────────────────────────

egal(libelleEvenement({ kind: "run_started" }), "Lancée", "début");
egal(
  libelleEvenement({ kind: "step_succeeded", step_id: "a", duration_ms: 4200 }),
  "Étape « a » : réussie (4,2 s)",
  "une étape réussie dit sa durée"
);
egal(
  libelleEvenement({ kind: "step_failed", step_id: "b", detail: { erreur: "panne" } }),
  "Étape « b » : échouée — panne",
  "une étape en échec dit pourquoi"
);
egal(
  libelleEvenement({ kind: "poll", step_id: "rendu", detail: { n: 3, issue: "en_cours", statut: '{"state": "running"}' } }),
  'Étape « rendu » : interrogation 3, le job tourne encore ({"state": "running"})',
  "une interrogation dit où en est le job"
);
egal(
  libelleEvenement({ kind: "poll", step_id: "rendu", detail: { n: 4, issue: "fini" } }),
  "Étape « rendu » : interrogation 4, le job est fini",
  "une interrogation qui conclut le dit"
);
egal(
  libelleEvenement({ kind: "poll", step_id: "rendu", detail: { n: 1, issue: "erreur", erreur: "réseau" } }),
  "Étape « rendu » : interrogation 1 en erreur — réseau",
  "une interrogation en erreur dit pourquoi"
);
egal(
  libelleEvenement({ kind: "ressource_en_file", step_id: "v", detail: { genre: "gpu", reference: "h3video", detenteur: "autre", externe: false } }),
  "Étape « v » : attend le GPU, tenu par « autre »",
  "la file d'attente du GPU nomme le détenteur"
);
egal(
  libelleEvenement({ kind: "ressource_en_file", step_id: "v", detail: { genre: "service", reference: "h3video.service.yml", etat: "non_deploye" } }),
  "Étape « v » : le service « h3video.service.yml » n'est pas déployé, en attente de votre décision",
  "un service non déployé demande la personne"
);
egal(
  libelleEvenement({ kind: "ressource_en_file", step_id: "v", detail: { genre: "service", reference: "s", etat: "demarrage" } }),
  "Étape « v » : attend le service « s »",
  "un service qui démarre"
);
egal(
  libelleEvenement({ kind: "ressource_reveil", step_id: "v", detail: { genre: "service", reference: "s" } }),
  "Étape « v » : service « s » réveillé",
  "le réveil est dit"
);
egal(
  libelleEvenement({ kind: "ressource_prise", step_id: "v", detail: { genre: "gpu", reference: "h3video", par_le_run: true } }),
  "Étape « v » : GPU « h3video » pris",
  "ce que le run prend"
);
egal(
  libelleEvenement({ kind: "ressource_prise", step_id: "v", detail: { genre: "gpu", reference: "h3video", par_le_run: false } }),
  "Étape « v » : GPU « h3video » déjà tenu, non rendu à la fin",
  "ce que le run trouve"
);
egal(
  libelleEvenement({ kind: "ressource_rendue", step_id: "v", detail: { genre: "gpu", reference: "h3video", prise_par_le_run: true } }),
  "Étape « v » : GPU « h3video » rendu",
  "ce que le run rend"
);
egal(
  libelleEvenement({ kind: "ressource_alerte", step_id: "v", detail: { genre: "gpu", reference: "h3video", detenteur: "autre", attendu_s: 700 } }),
  "Étape « v » : attend le GPU depuis 11 min (tenu par « autre »)",
  "l'alerte dit depuis combien de temps"
);
egal(
  libelleEvenement({ kind: "run_interrupted", detail: { etape_incertaine: "lent" } }),
  "Interrompue pendant l'étape « lent » : elle a peut-être eu lieu",
  "l'étape incertaine est nommée"
);
egal(
  libelleEvenement({ kind: "run_interrupted", detail: { etape_incertaine: null } }),
  "Interrompue par un redémarrage",
  "interruption entre deux étapes"
);
egal(libelleEvenement({ kind: "run_abandoned", detail: { raison: "plus utile" } }), "Annulée — plus utile", "raison d'annulation");
egal(libelleEvenement({ kind: "genre_futur" }), "genre_futur", "un genre inconnu reste lisible");

// ── La chronologie à l'écran ───────────────────────────────────────────────

{
  const run = {
    id: "r1",
    status: "completed",
    events: [
      { seq: 1, kind: "run_started", at: "2026-12-18 10:00:00" },
      { seq: 2, kind: "step_started", step_id: "a", at: "2026-12-18 10:00:01" },
      { seq: 3, kind: "step_succeeded", step_id: "a", at: "2026-12-18 10:00:05", duration_ms: 4200 },
    ],
  };
  const t = texte(chronologie(run));
  porte(t, "Lancée", "le début est dit");
  porte(t, "Étape « a » : réussie (4,2 s)", "la durée de l'étape est dite");
  verifier(t.indexOf("Lancée") < t.indexOf("réussie"), "dans l'ordre des événements");
}

{
  const run = { id: "r2", status: "interrupted", etape_incertaine: "lent", events: [] };
  const t = texte(chronologie(run));
  porte(t, "a peut-être déjà eu lieu", "une étape incertaine prévient avant la relance");
  porte(t, "Aucun événement enregistré", "une chronologie vide le dit");
}

{
  const run = { id: "r3", status: "failed", state: { error: "Étape « b » (x__b) : panne" }, events: [] };
  porte(texte(chronologie(run)), "panne", "un run échoué montre son erreur");
}

// ── La liste ───────────────────────────────────────────────────────────────

function actionsEspionnes() {
  const appels = [];
  return {
    appels,
    ouvrirExecution: (id) => appels.push(["ouvrir", id]),
    annulerExecution: (run) => appels.push(["annuler", run.id]),
    relancerExecution: (run) => appels.push(["relancer", run.id]),
  };
}

function boutons(noeud) {
  return noeud.querySelectorAll("button");
}

{
  const sec = renderExecutions({ runs: null, ouvert: null }, actionsEspionnes());
  porte(texte(sec), "Lecture des exécutions", "avant la réponse, on dit qu'on lit");
}

{
  const sec = renderExecutions({ runs: [], ouvert: null }, actionsEspionnes());
  porte(texte(sec), "Aucune exécution", "une liste vide le dit");
}

{
  const actions = actionsEspionnes();
  const runs = [
    { id: "a", status: "suspended", created_at: "2026-12-18 10:00:00", launched_by: "Nicolas" },
    { id: "b", status: "failed", created_at: "2026-12-18 09:00:00", launched_by: null },
    { id: "c", status: "completed", created_at: "2026-12-18 08:00:00" },
  ];
  const sec = renderExecutions({ runs, ouvert: null }, actions);
  const t = texte(sec);
  porte(t, "en attente", "le statut d'un run en attente");
  porte(t, "échouée", "le statut d'un run échoué");
  porte(t, "lancée par Nicolas", "qui l'a lancée");
  nePorte(t, "lancée par null", "un lanceur inconnu n'est pas écrit");

  const libelles = boutons(sec).map((b) => b.textContent);
  egal(libelles.filter((l) => l === "Annuler").length, 1, "Annuler seulement sur le run qui attend");
  egal(libelles.filter((l) => l === "Relancer").length, 1, "Relancer seulement sur le run en échec");
  egal(libelles.filter((l) => l === "Chronologie").length, 3, "Chronologie sur chacun");

  cliquer(boutons(sec).find((b) => b.textContent === "Annuler"));
  cliquer(boutons(sec).find((b) => b.textContent === "Relancer"));
  cliquer(boutons(sec).filter((b) => b.textContent === "Chronologie")[2]);
  egal(actions.appels, [["annuler", "a"], ["relancer", "b"], ["ouvrir", "c"]], "chaque bouton agit sur son run");
}

{
  const runs = [{ id: "a", status: "completed", created_at: "2026-12-18 10:00:00" }];
  const ouvert = {
    id: "a",
    status: "completed",
    events: [{ seq: 1, kind: "run_started", at: "2026-12-18 10:00:00" }],
  };
  const sec = renderExecutions({ runs, ouvert }, actionsEspionnes());
  porte(texte(sec), "Lancée", "le run ouvert montre sa chronologie");
  porte(texte(sec), "Masquer", "et propose de la refermer");
}

bilan("executions");
