// Les exécutions d'une composition, lues à l'écran : la liste, la chronologie,
// et ce qu'on peut faire de chacune (annuler, relancer).

import { readFileSync } from "node:fs";
import { cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const {
  actionsPossibles,
  attendLaPersonne,
  detailDExecution,
  resumeDeLaPause,
  apercuDuResultat,
  chronologie,
  lanceurLisible,
  regrouperLesEvenements,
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

// ── Tous les genres que le moteur écrit sont traduits ──────────────────────

{
  // On relit le code Python du moteur : un genre ajouté demain sans phrase
  // ferait apparaître son nom brut dans la chronologie, sans que rien le dise.
  const dossier = "mcp_gateway/compositions/";
  const genres = new Set(["run_completed", "run_failed", "run_suspended"]); // écrits par `f"run_{status}"`
  const motif = /_noter\(\s*(?:[^,()"]+,\s*)?"([a-z_]+)"/g;
  for (const fichier of ["executor.py", "service.py", "ressources.py"]) {
    const source = readFileSync(dossier + fichier, "utf-8");
    for (const m of source.matchAll(motif)) genres.add(m[1]);
  }
  verifier(genres.size >= 20, `le relevé des genres du moteur n'est pas vide (${genres.size} trouvés)`);
  for (const genre of ["item_succeeded", "item_failed", "sous_composition", "step_resumed", "run_retried", "ressource_detenteur_libere"]) {
    verifier(genres.has(genre), `le relevé voit « ${genre} »`);
  }
  const bruts = [...genres].filter((g) => {
    const phrase = libelleEvenement({
      kind: g,
      step_id: "etape",
      detail: { n: 1, issue: "en_cours", genre: "gpu", reference: "ref", index: 0, composition: "fille", status: "completed", raison: "elicit" },
    });
    return phrase === g || phrase.includes(g);
  });
  egal(bruts, [], "aucun genre connu du moteur ne retombe sur son nom brut");
}

egal(
  libelleEvenement({ kind: "item_succeeded", step_id: "boucle", duration_ms: 1200, detail: { index: 0, tool: "x__y" } }),
  "Étape « boucle » : élément 1 réussi (1,2 s)",
  "un élément de boucle réussi, compté à partir de 1"
);
egal(
  libelleEvenement({ kind: "item_failed", step_id: "boucle", detail: { index: 2, tool: "x__y", erreur: "panne" } }),
  "Étape « boucle » : élément 3 échoué — panne",
  "un élément de boucle en échec dit pourquoi"
);
egal(
  libelleEvenement({ kind: "sous_composition", step_id: "s", detail: { run_id: "f1", composition: "Fille", status: "suspended" } }),
  "Étape « s » : sous-composition « Fille » lancée, en attente",
  "la sous-composition lancée dit où elle en est"
);
egal(
  libelleEvenement({ kind: "step_suspended", step_id: "q", detail: { raison: "approval" } }),
  "Étape « q » : en attente d'une approbation",
  "une étape suspendue dit ce qu'elle attend"
);
egal(
  libelleEvenement({ kind: "step_suspended", step_id: "q", detail: { raison: "poll" } }),
  "Étape « q » : en attente de la fin d'un job",
  "l'attente d'un job"
);
egal(
  libelleEvenement({ kind: "step_resumed", step_id: "q", detail: { type: "approval" } }),
  "Étape « q » : reprise",
  "une reprise"
);
egal(
  libelleEvenement({ kind: "run_interrupted", detail: { etape_incertaine: null, reprise_auto: true } }),
  "Interrompue par un redémarrage, reprise automatique",
  "une interruption reprise seule le dit"
);
egal(
  libelleEvenement({ kind: "run_failed", step_id: "q", detail: { erreur: "trop tard", expiree: true } }),
  "Échouée — trop tard (délai dépassé)",
  "une attente expirée le dit"
);
egal(
  libelleEvenement({ kind: "ressource_detenteur_libere", step_id: "v", detail: { detenteur: "autre" } }),
  "Étape « v » : détenteur « autre » libéré par vos soins",
  "le détenteur libéré"
);

// ── L'aperçu d'un résultat ─────────────────────────────────────────────────

egal(apercuDuResultat(null), "", "sans résultat, rien");
egal(apercuDuResultat({ count: 3, total: 4, erreurs: 1 }), "3 réussis sur 4, 1 échec", "le décompte d'une boucle");
egal(apercuDuResultat({ count: 4, total: 4, erreurs: 0 }), "4 réussis sur 4", "une boucle sans échec");
egal(apercuDuResultat({ count: 1, total: 1, erreurs: 0 }), "1 réussi sur 1", "le singulier");
egal(apercuDuResultat({ count: 0, total: 3, erreurs: 3 }), "0 réussi sur 3, 3 échecs", "tout en échec");
egal(apercuDuResultat({ image: false, structured: { a: 1, b: "x" } }), '{"a":1,"b":"x"}', "un résultat structuré en une ligne");
egal(apercuDuResultat({ image: false, text: "bonjour\n  le monde" }), "bonjour le monde", "un texte sur une ligne");
egal(apercuDuResultat({ image: true, text: "" }), "une image", "une image produite");
egal(apercuDuResultat({ tronque: true, apercu: "abcdef", image: false }), "abcdef […]", "un résultat tronqué par le serveur");
{
  const long = apercuDuResultat({ image: false, text: "x".repeat(500) });
  verifier(long.length <= 161 && long.endsWith("…"), "un texte long est borné");
}
egal(apercuDuResultat({ image: false, structured: { jeton: "***" } }), '{"jeton":"***"}', "un secret masqué par le serveur reste masqué");

// ── Le lanceur ─────────────────────────────────────────────────────────────

egal(lanceurLisible("Nicolas"), "Nicolas", "un lanceur ordinaire");
egal(lanceurLisible("sous-composition:abc123"), "une composition mère (exécution abc123)", "le lanceur d'une fille");
egal(lanceurLisible(null), "", "sans lanceur, rien");

// ── La chronologie : durée, aperçu, boucles ────────────────────────────────

{
  const run = {
    id: "rb",
    status: "completed",
    state: { step_results: {} },
    events: [
      { seq: 1, kind: "step_started", step_id: "b", at: "2026-12-18 10:00:01", detail: { type: "foreach" } },
      { seq: 2, kind: "item_succeeded", step_id: "b", at: "2026-12-18 10:00:02", duration_ms: 100, detail: { index: 0 } },
      { seq: 3, kind: "item_succeeded", step_id: "b", at: "2026-12-18 10:00:02", duration_ms: 100, detail: { index: 1 } },
      { seq: 4, kind: "item_failed", step_id: "b", at: "2026-12-18 10:00:03", duration_ms: 50, detail: { index: 2, erreur: "panne" } },
      { seq: 5, kind: "item_succeeded", step_id: "b", at: "2026-12-18 10:00:03", duration_ms: 100, detail: { index: 3 } },
      { seq: 6, kind: "step_succeeded", step_id: "b", at: "2026-12-18 10:00:04", duration_ms: 3000, detail: { type: "foreach", resultat: { count: 3, total: 4, erreurs: 1 } } },
      { seq: 7, kind: "step_succeeded", step_id: "c", at: "2026-12-18 10:00:05", duration_ms: 400, detail: { type: "tool", tool: "x__y", resultat: { image: false, structured: { n: 2 } } } },
    ],
  };
  const t = texte(chronologie(run));
  porte(t, "3 réussis sur 4, 1 échec", "une boucle dit son décompte");
  porte(t, "élément 3 échoué — panne", "un élément en échec garde sa ligne");
  porte(t, '{"n":2}', "un résultat d'étape a son aperçu");
  porte(t, "Étape « c » : réussie (400 ms)", "et sa durée");
  nePorte(t, "élément 1 réussi", "les éléments réussis ne noient pas la chronologie");
  porte(t, "3 éléments réussis", "ils sont résumés en une ligne");
  const regroupes = regrouperLesEvenements(run.events);
  egal(regroupes.filter((e) => e.kind === "item_succeeded").length, 0, "plus d'événement d'élément réussi isolé");
}

{
  // Une boucle échouée n'a pas d'événement de fin : son décompte vient de l'état.
  const run = {
    id: "rc",
    status: "failed",
    state: { error: "x", step_results: { b: { count: 2, total: 5, errors: [{ index: 2 }], results: [] } } },
    events: [{ seq: 1, kind: "step_failed", step_id: "b", at: "2026-12-18 10:00:04", duration_ms: 10, detail: { erreur: "l'élément 2 a échoué" } }],
  };
  porte(texte(chronologie(run)), "2 réussis sur 5, 1 échec", "une boucle échouée dit combien d'éléments sont passés");
}

{
  // Une exécution fille renvoie vers sa mère.
  const appels = [];
  const run = { id: "rd", status: "completed", launched_by: "sous-composition:mere1", parent_run_id: "mere1", events: [] };
  const sec = chronologie(run, { ouvrirExecution: (id, opts) => appels.push([id, opts]) });
  const lien = sec.querySelectorAll("button").find((b) => b.textContent === "Ouvrir l'exécution mère");
  verifier(!!lien, "une fille propose d'ouvrir sa mère");
  if (lien) {
    cliquer(lien);
    egal(appels, [["mere1", { basculer: false }]], "le lien ouvre la mère sans la refermer");
  }
  const seule = chronologie({ id: "x", status: "completed", launched_by: "Nicolas", events: [] }, { ouvrirExecution() {} });
  egal(seule.querySelectorAll("button").length, 0, "une exécution ordinaire n'a pas de lien vers une mère");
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


// ── La vue d'ensemble : le nom de la composition, ce qui attend la personne ──

{
  const susp = (reason, extra = {}) => ({ status: "suspended", state: { suspension: { reason, step_id: "e", ...extra } } });
  verifier(attendLaPersonne(susp("elicit")), "une question attend la personne");
  verifier(attendLaPersonne(susp("approval")), "une approbation aussi");
  verifier(!attendLaPersonne(susp("poll")), "un job qui se règle seul n'attend personne");
  verifier(!attendLaPersonne(susp("agent")), "un agent non plus");
  verifier(!attendLaPersonne(susp("subcomposition")), "ni une fille");
  verifier(attendLaPersonne(susp("ressource", { genre: "service", demande_personne: true })), "un service non déployé attend une décision");
  verifier(!attendLaPersonne(susp("ressource", { genre: "service", demande_personne: false })), "un service qui démarre non");
  verifier(!attendLaPersonne(susp("ressource", { genre: "gpu" })), "un GPU en file depuis peu non");
  verifier(attendLaPersonne(susp("ressource", { genre: "gpu", alerte_envoyee: true })), "un GPU en file depuis longtemps oui");
  verifier(!attendLaPersonne({ status: "completed", state: { suspension: { reason: "elicit" } } }), "une exécution finie n'attend plus");
  verifier(!attendLaPersonne({ status: "suspended" }), "sans suspension lue, on ne sait pas");

  porte(resumeDeLaPause({ reason: "approval", step_id: "ok", message: "Publier ?" }), "Publier ?", "l'approbation montre sa question");
  porte(resumeDeLaPause({ reason: "ressource", genre: "gpu", detenteur: "autre", position: 2 }), "rang 2", "le GPU dit son rang");
  porte(resumeDeLaPause({ reason: "ressource", genre: "service", reference: "s", etat: "non_deploye" }), "à vous de décider", "un service non déployé");
  egal(resumeDeLaPause(null), "", "sans suspension, rien");
}

{
  const actions = actionsEspionnes();
  const runs = [
    { id: "a", status: "suspended", composition_name: "Veille du port", created_at: "2026-12-18 10:00:00", launched_by: "sous-composition:m1",
      state: { suspension: { reason: "approval", step_id: "ok", message: "Publier la synthèse ?" } } },
    { id: "b", status: "completed", composition_name: "Carte H3", created_at: "2026-12-18 09:00:00" },
  ];
  const sec = renderExecutions({ runs, ouvert: null, global: true }, actions);
  const t = texte(sec);
  porte(t, "Veille du port", "la vue d'ensemble nomme la composition");
  porte(t, "Carte H3", "de chacune");
  porte(t, "Publier la synthèse ?", "une exécution en attente dit ce qu'elle demande");
  porte(t, "une composition mère (exécution m1)", "le lanceur d'une fille est lisible");
  const repondre = boutons(sec).filter((b) => b.textContent === "Répondre");
  egal(repondre.length, 1, "« Répondre » seulement sur ce qui attend la personne");
  cliquer(repondre[0]);
  egal(actions.appels, [["ouvrir", "a"]], "« Répondre » ouvre l'exécution");

  const sans = renderExecutions({ runs, ouvert: null }, actionsEspionnes());
  nePorte(texte(sans), "Veille du port", "dans la fiche d'une composition, son nom n'est pas répété");
}

{
  // Une exécution ouverte qui n'est pas dans la liste (une fille) s'affiche à part.
  const actions = actionsEspionnes();
  const runs = [{ id: "m", status: "suspended", created_at: "2026-12-18 10:00:00" }];
  const fille = { id: "f", status: "running", composition_name: "Fille", created_at: "2026-12-18 10:00:05", events: [{ seq: 1, kind: "run_started", at: "2026-12-18 10:00:05" }] };
  const sec = renderExecutions({ runs, ouvert: fille }, actions);
  porte(texte(sec), "Fille", "la fille ouverte est nommée");
  porte(texte(sec), "Lancée", "et sa chronologie est lue");
  cliquer(boutons(sec).find((b) => b.textContent === "Fermer"));
  egal(actions.appels, [["ouvrir", "f"]], "« Fermer » referme la fille");
}

{
  // La carte de pause se glisse sous l'exécution ouverte, tant qu'elle est suspendue.
  const run = { id: "p", status: "suspended", events: [], state: { suspension: { reason: "elicit" } }, progression: { etape_courante: "q", etapes_faites: 1, etapes_total: 3, ecoule_s: 125 } };
  const noeud = detailDExecution(run, actionsEspionnes(), { carte: () => { const d = document.createElement("div"); d.textContent = "LA CARTE"; return d; } });
  porte(texte(noeud), "LA CARTE", "la carte est montrée");
  porte(texte(noeud), "Étape « q » · 1 sur 3 faites · écoulé : 2 min 05 s", "l'avancement est lu");
  const fini = detailDExecution({ ...run, status: "completed" }, actionsEspionnes(), { carte: () => { throw new Error("pas de carte"); } });
  nePorte(texte(fini), "LA CARTE", "une exécution finie n'a plus de carte");
}

{
  // Dix lignes portent le même mot « Annuler » : chaque bouton dit à quelle exécution il se rapporte.
  const runs = [{ id: "a", status: "suspended", composition_name: "Veille du port", created_at: "2026-12-18 10:00:00" }];
  const sec = renderExecutions({ runs, ouvert: null, global: true }, actionsEspionnes());
  const annuler = boutons(sec).find((b) => b.textContent === "Annuler");
  porte(annuler.getAttribute("aria-label"), "Annuler l'exécution Veille du port", "le bouton nomme l'exécution");
  const chrono = boutons(sec).find((b) => b.textContent === "Chronologie");
  porte(chrono.getAttribute("aria-label"), "Ouvrir la chronologie", "la chronologie aussi");
  egal(chrono.getAttribute("aria-expanded"), "false", "et dit si elle est ouverte");
}

bilan("executions");
