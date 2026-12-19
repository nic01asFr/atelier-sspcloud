/**
 * Les exécutions d'une composition : la liste, et la chronologie de chacune.
 *
 * On ne voyait jusqu'ici que la dernière exécution lancée depuis l'écran, et
 * seulement tant que la page restait ouverte. Un run en attente, interrompu par
 * un redémarrage ou lancé par un agent n'avait aucune trace lisible : on
 * ignorait où il en était, ce qu'il avait fait, ni quoi décider.
 */

export const STATUTS_EXECUTION = {
  running: "en cours",
  suspended: "en attente",
  completed: "terminée",
  failed: "échouée",
  abandoned: "annulée",
  interrupted: "interrompue",
};

export function libelleStatut(statut) {
  return STATUTS_EXECUTION[statut] || statut || "";
}

/** La famille de pastille : vert si terminée, rouge si échouée, neutre sinon. */
export function classeDuStatut(statut) {
  if (statut === "completed") return "mcp-badge-ok";
  if (statut === "failed" || statut === "interrupted") return "mcp-badge-err";
  if (statut === "running") return "mcp-badge-stdio";
  return "mcp-badge-warn";
}

/** « 850 ms », « 4,2 s », « 3 min 05 s » : la précision utile à la lecture. */
export function dureeLisible(ms) {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
  const minutes = Math.floor(ms / 60000);
  const secondes = Math.round((ms % 60000) / 1000);
  return `${minutes} min ${String(secondes).padStart(2, "0")} s`;
}

/** L'heure d'un événement, dans le fuseau de la personne (la base écrit en UTC). */
export function heureLisible(at) {
  if (!at) return "";
  const d = new Date(String(at).replace(" ", "T") + "Z");
  if (Number.isNaN(d.getTime())) return String(at);
  return d.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "medium" });
}

/** Ce qu'on peut faire d'une exécution : elle seule le dit, pas le bouton. */
export function actionsPossibles(run) {
  const statut = run?.status;
  return {
    annuler: statut === "running" || statut === "suspended",
    relancer: statut === "failed" || statut === "interrupted",
  };
}

/** Un événement de la chronologie, dit en une phrase. */
export function libelleEvenement(e) {
  const etape = e.step_id ? `Étape « ${e.step_id} »` : "";
  const duree = dureeLisible(e.duration_ms);
  const avecDuree = (texte) => (duree ? `${texte} (${duree})` : texte);
  const detail = e.detail || {};
  switch (e.kind) {
    case "run_started":
      return "Lancée";
    case "step_started":
      return `${etape} : démarrée`;
    case "step_succeeded":
      return avecDuree(`${etape} : réussie`);
    case "step_failed":
      return avecDuree(`${etape} : échouée${detail.erreur ? " — " + detail.erreur : ""}`);
    case "step_suspended":
      return `${etape} : en attente`;
    case "step_resumed":
      return `${etape} : reprise`;
    case "step_skipped":
      return `${etape} : ignorée`;
    case "poll": {
      const rang = `${etape} : interrogation ${detail.n}`;
      if (detail.issue === "fini") return `${rang}, le job est fini`;
      if (detail.issue === "echec") return `${rang}, le job a échoué${detail.statut ? " (" + detail.statut + ")" : ""}`;
      if (detail.issue === "erreur") return `${rang} en erreur${detail.erreur ? " — " + detail.erreur : ""}`;
      return `${rang}, le job tourne encore${detail.statut ? " (" + detail.statut + ")" : ""}`;
    }
    case "ressource_en_file": {
      if (detail.genre === "gpu") {
        return `${etape} : attend le GPU${detail.detenteur ? ", tenu par « " + detail.detenteur + " »" : ""}`;
      }
      if (detail.etat === "non_deploye") {
        return `${etape} : le service « ${detail.reference} » n'est pas déployé, en attente de votre décision`;
      }
      return `${etape} : attend le service « ${detail.reference} »`;
    }
    case "ressource_reveil":
      return `${etape} : service « ${detail.reference} » réveillé`;
    case "ressource_prise": {
      const nom = detail.genre === "gpu" ? "GPU" : "service";
      return detail.par_le_run
        ? `${etape} : ${nom} « ${detail.reference} » pris`
        : `${etape} : ${nom} « ${detail.reference} » déjà tenu, non rendu à la fin`;
    }
    case "ressource_rendue":
      return `${etape} : ${detail.genre === "gpu" ? "GPU" : "service"} « ${detail.reference} » ${detail.prise_par_le_run ? "rendu" : "laissé tel quel"}`;
    case "ressource_transmise":
      return `${etape} : ${detail.genre === "gpu" ? "GPU" : "service"} « ${detail.reference} » confié à une autre exécution du même projet`;
    case "ressource_alerte": {
      const quoi = detail.genre === "gpu" ? "le GPU" : `le service « ${detail.reference} »`;
      const minutes = Math.max(1, Math.floor((detail.attendu_s || 0) / 60));
      return `${etape} : attend ${quoi} depuis ${minutes} min${detail.detenteur ? " (tenu par « " + detail.detenteur + " »)" : ""}`;
    }
    case "ressource_detenteur_libere":
      return `${etape} : détenteur « ${detail.detenteur} » libéré par vos soins`;
    case "run_suspended":
      return "En attente d'une réponse";
    case "run_completed":
      return "Terminée";
    case "run_failed":
      return `Échouée${detail.erreur ? " — " + detail.erreur : ""}`;
    case "run_abandoned":
      return `Annulée${detail.raison ? " — " + detail.raison : ""}`;
    case "run_interrupted":
      return detail.etape_incertaine
        ? `Interrompue pendant l'étape « ${detail.etape_incertaine} » : elle a peut-être eu lieu`
        : "Interrompue par un redémarrage";
    case "run_retried":
      return "Relancée";
    default:
      return e.kind;
  }
}

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte !== undefined) n.textContent = texte;
  return n;
}

function ligneDExecution(run, ouverte, actions) {
  const li = el("li", "agent-queue-item composition-execution");
  const main = el("div", "agent-queue-main");
  const titre = el("strong", "", heureLisible(run.created_at) || run.id);
  main.appendChild(titre);
  if (run.launched_by) main.appendChild(el("span", "agent-section-hint", ` · lancée par ${run.launched_by}`));
  li.appendChild(main);

  const badge = el("span", `mcp-badge ${classeDuStatut(run.status)}`, libelleStatut(run.status));
  li.appendChild(badge);

  const permis = actionsPossibles(run);
  if (permis.annuler) {
    const b = el("button", "ghost btn-sm", "Annuler");
    b.type = "button";
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      actions.annulerExecution(run);
    });
    li.appendChild(b);
  }
  if (permis.relancer) {
    const b = el("button", "ghost btn-sm", "Relancer");
    b.type = "button";
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      actions.relancerExecution(run);
    });
    li.appendChild(b);
  }

  const bascule = el("button", "ghost btn-sm", ouverte ? "Masquer" : "Chronologie");
  bascule.type = "button";
  bascule.addEventListener("click", (e) => {
    e.stopPropagation();
    actions.ouvrirExecution(run.id);
  });
  li.appendChild(bascule);
  return li;
}

/** La chronologie d'une exécution ouverte : un événement par ligne, dans l'ordre. */
export function chronologie(run) {
  const bloc = el("div", "execution-chrono");
  if (run.status === "interrupted" && run.etape_incertaine) {
    bloc.appendChild(
      el(
        "p",
        "agent-section-hint",
        `L'étape « ${run.etape_incertaine} » a peut-être déjà eu lieu : l'Atelier s'est arrêté pendant son appel. ` +
          "La relancer la rejoue ; vérifiez d'abord qu'elle n'a rien produit."
      )
    );
  }
  if (run.status === "failed" && run.state?.error) {
    bloc.appendChild(el("p", "agent-section-hint", run.state.error));
  }
  const ol = el("ol", "execution-chrono-liste");
  for (const e of run.events || []) {
    const li = el("li", "");
    li.appendChild(el("span", "execution-chrono-heure", heureLisible(e.at)));
    li.appendChild(el("span", "execution-chrono-texte", libelleEvenement(e)));
    ol.appendChild(li);
  }
  if (!(run.events || []).length) ol.appendChild(el("li", "mcp-empty", "Aucun événement enregistré."));
  bloc.appendChild(ol);
  return bloc;
}

/**
 * La section « Exécutions » du détail d'une composition.
 *
 * @param {{runs: object[]|null, ouvert: object|null}} etat
 * @param {{ouvrirExecution: Function, annulerExecution: Function, relancerExecution: Function}} actions
 */
export function renderExecutions(etat, actions) {
  const sec = el("section", "agent-section composition-executions");
  sec.appendChild(el("h3", "connectors-sub", "Exécutions"));
  const runs = etat.runs;
  if (runs === null || runs === undefined) {
    sec.appendChild(el("p", "mcp-empty", "Lecture des exécutions…"));
    return sec;
  }
  if (!runs.length) {
    sec.appendChild(el("p", "mcp-empty", "Aucune exécution pour l'instant."));
    return sec;
  }
  const ul = el("ul", "agent-queue");
  for (const run of runs) {
    const ouverte = etat.ouvert && etat.ouvert.id === run.id;
    ul.appendChild(ligneDExecution(run, ouverte, actions));
    if (ouverte) {
      const li = el("li", "composition-execution-detail");
      li.appendChild(chronologie(etat.ouvert));
      ul.appendChild(li);
    }
  }
  sec.appendChild(ul);
  return sec;
}
