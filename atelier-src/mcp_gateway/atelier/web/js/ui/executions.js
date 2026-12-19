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

/** Une date de la base (« AAAA-MM-JJ HH:MM:SS », en UTC) au format ISO ; vide si elle manque. */
export function enIsoUtc(at) {
  return at ? String(at).replace(" ", "T") + (/[zZ]|[+-]\d\d:?\d\d$/.test(String(at)) ? "" : "Z") : "";
}

/**
 * Le temps écoulé d'une exécution, en un nœud que le battement d'une seconde
 * fait avancer en place. Une exécution terminée garde la durée qu'elle a mise.
 */
export function tempsEcoule(run, ecouleS) {
  const n = el("span", "compte-ecoule", dureeLisible(ecouleS * 1000));
  const enCours = run?.status === "running" || run?.status === "suspended";
  const depuis = enIsoUtc(run?.created_at);
  if (enCours && depuis && !Number.isNaN(Date.parse(depuis))) n.dataset.depuis = depuis;
  return n;
}

/** Ce qu'on peut faire d'une exécution : elle seule le dit, pas le bouton. */
export function actionsPossibles(run) {
  const statut = run?.status;
  return {
    annuler: statut === "running" || statut === "suspended",
    relancer: statut === "failed" || statut === "interrupted",
  };
}

/** Ce qu'une étape suspendue attend, dit après « en attente ». */
const ATTENTES = {
  elicit: "d'une réponse",
  approval: "d'une approbation",
  poll: "de la fin d'un job",
  wait_until: "d'une échéance",
  ressource: "d'un pod",
  agent: "d'un agent",
  subcomposition: "d'une sous-composition",
};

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
      return `${etape} : en attente${ATTENTES[detail.raison] ? " " + ATTENTES[detail.raison] : ""}`;
    case "step_resumed":
      return `${etape} : reprise`;
    case "step_skipped":
      return `${etape} : ignorée`;
    case "item_succeeded":
      return avecDuree(`${etape} : élément ${Number(detail.index) + 1} réussi`);
    case "item_failed":
      return avecDuree(`${etape} : élément ${Number(detail.index) + 1} échoué${detail.erreur ? " — " + detail.erreur : ""}`);
    case "items_reussis":
      return `${etape} : ${detail.nombre} éléments réussis`;
    case "sous_composition": {
      const etat = detail.status ? `, ${libelleStatut(detail.status)}` : "";
      return `${etape} : sous-composition « ${detail.composition || "?"} » lancée${etat}`;
    }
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
      return "Mise en attente";
    case "run_completed":
      return "Terminée";
    case "run_failed":
      return `Échouée${detail.erreur ? " — " + detail.erreur : ""}${detail.expiree ? " (délai dépassé)" : ""}`;
    case "run_abandoned":
      return `Annulée${detail.raison ? " — " + detail.raison : ""}`;
    case "run_interrupted": {
      const reprise = detail.reprise_auto ? ", reprise automatique" : "";
      return detail.etape_incertaine
        ? `Interrompue pendant l'étape « ${detail.etape_incertaine} » : elle a peut-être eu lieu`
        : `Interrompue par un redémarrage${reprise}`;
    }
    case "run_retried":
      return "Relancée";
    default:
      return e.kind;
  }
}

const APERCU_MAX = 160;

function borner(texte) {
  const plat = String(texte).replace(/\s+/g, " ").trim();
  return plat.length > APERCU_MAX ? plat.slice(0, APERCU_MAX) + "…" : plat;
}

/**
 * Ce qu'une étape a rendu, en une ligne.
 *
 * On ne lit que le résumé que le serveur a écrit dans la chronologie : ses
 * champs au nom de secret y sont déjà masqués, ce que l'état brut du run ne
 * garantit pas.
 */
export function apercuDuResultat(resultat) {
  if (!resultat || typeof resultat !== "object") return "";
  if (Number.isFinite(resultat.count) && Number.isFinite(resultat.total)) {
    const echecs = Number(resultat.erreurs) || 0;
    const reussis = `${resultat.count} réussi${resultat.count > 1 ? "s" : ""} sur ${resultat.total}`;
    return echecs ? `${reussis}, ${echecs} échec${echecs > 1 ? "s" : ""}` : reussis;
  }
  if (resultat.tronque) return `${String(resultat.apercu || "").trim()} […]`;
  if (resultat.structured !== undefined && resultat.structured !== null) {
    try {
      return borner(JSON.stringify(resultat.structured));
    } catch {
      return "";
    }
  }
  if (typeof resultat.text === "string" && resultat.text.trim()) return borner(resultat.text);
  if (resultat.image) return "une image";
  return "";
}

/** Le lanceur d'une exécution, dit pour une personne. */
export function lanceurLisible(lanceur) {
  const brut = String(lanceur || "");
  if (brut.startsWith("sous-composition:")) {
    return `une composition mère (exécution ${brut.slice("sous-composition:".length)})`;
  }
  return brut;
}

/**
 * Les éléments d'une boucle qui ont réussi se résument en une ligne par
 * étape : cent éléments noieraient la chronologie. Ceux qui échouent gardent
 * la leur, avec leur erreur.
 */
export function regrouperLesEvenements(evenements) {
  const sortie = [];
  let groupe = null;
  for (const e of evenements || []) {
    if (e.kind === "item_succeeded") {
      if (groupe && groupe.step_id === e.step_id) {
        groupe.detail.nombre += 1;
        groupe.duration_ms += e.duration_ms || 0;
      } else {
        groupe = { ...e, kind: "items_reussis", detail: { nombre: 1 }, duration_ms: e.duration_ms || 0, premier: e };
        sortie.push(groupe);
      }
      continue;
    }
    // Un élément en échec ne coupe pas la série : les réussis qui le suivent s'ajoutent au même résumé.
    if (e.kind !== "item_failed") groupe = null;
    sortie.push(e);
  }
  // Un groupe d'un seul élément reste cet élément : sa phrase est la sienne.
  return sortie.map((e) => (e.kind === "items_reussis" && e.detail.nombre === 1 ? e.premier : e));
}

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte !== undefined) n.textContent = texte;
  return n;
}

function bouton(texte, classe, action, titre, nomAccessible) {
  const b = el("button", classe, texte);
  b.type = "button";
  if (titre) b.title = titre;
  // Dix lignes portent le même mot « Annuler » : un lecteur d'écran doit savoir laquelle.
  if (nomAccessible) b.setAttribute("aria-label", nomAccessible);
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    action();
  });
  return b;
}

/**
 * Une exécution qui attend la personne : une question, une approbation, ou un
 * pod qui demande une décision. Les autres attentes (job, agent, fille) se
 * règlent seules.
 */
export function attendLaPersonne(run) {
  if (run?.status !== "suspended") return false;
  const s = run.state?.suspension;
  if (!s) return false;
  if (s.reason === "elicit" || s.reason === "approval") return true;
  if (s.reason === "ressource") return !!s.demande_personne || (s.genre === "gpu" && !!s.alerte_envoyee);
  return false;
}

/** Ce que l'exécution attend, en quelques mots pour une ligne de liste. */
export function resumeDeLaPause(suspension) {
  if (!suspension || typeof suspension !== "object") return "";
  const etape = suspension.step_id ? `Étape « ${suspension.step_id} » : ` : "";
  switch (suspension.reason) {
    case "elicit":
      return `${etape}une question attend votre réponse${suspension.message ? " — " + suspension.message : ""}`;
    case "approval":
      return `${etape}une approbation attend votre réponse${suspension.message ? " — " + suspension.message : ""}`;
    case "poll":
      return `${etape}interroge un job toutes les ${Math.round(suspension.every_seconds || 0)} s`;
    case "wait_until":
      return `${etape}attend une échéance`;
    case "ressource":
      if (suspension.genre === "gpu") {
        const rang = suspension.position ? `, rang ${suspension.position} dans la file` : "";
        return `${etape}attend le GPU${suspension.detenteur ? ", tenu par « " + suspension.detenteur + " »" : ""}${rang}`;
      }
      return suspension.etat === "non_deploye"
        ? `${etape}le service « ${suspension.reference} » n'est pas déployé : à vous de décider`
        : `${etape}attend le service « ${suspension.reference} »`;
    case "agent":
      return `${etape}un agent travaille${suspension.agent ? " (« " + suspension.agent + " »)" : ""}`;
    case "subcomposition":
      return `${etape}la sous-composition « ${suspension.composition || "?"} » travaille`;
    default:
      return "";
  }
}

/** « Veille du port, 19/12/2026 14:00:00 » : de quelle exécution il s'agit, pour un nom de bouton. */
function descriptionDuRun(run) {
  return [run.composition_name, heureLisible(run.created_at) || run.id].filter(Boolean).join(", ");
}

function ligneDExecution(run, ouverte, actions, options) {
  const li = el("li", "agent-queue-item composition-execution");
  const quelle = descriptionDuRun(run);
  const main = el("div", "agent-queue-main");
  const titre = el("strong", "", heureLisible(run.created_at) || run.id);
  main.appendChild(titre);
  const qui = [];
  if (options.avecComposition && run.composition_name) qui.push(run.composition_name);
  if (run.launched_by) qui.push(`lancée par ${lanceurLisible(run.launched_by)}`);
  if (qui.length) main.appendChild(el("span", "agent-section-hint", qui.join(" · ")));
  const attente = resumeDeLaPause(run.state?.suspension);
  if (attente && run.status === "suspended") main.appendChild(el("span", "execution-attente", attente));
  li.appendChild(main);

  const badge = el("span", `mcp-badge ${classeDuStatut(run.status)}`, libelleStatut(run.status));
  li.appendChild(badge);

  const rangee = el("div", "execution-actions");
  if (attendLaPersonne(run) && actions.ouvrirExecution) {
    rangee.appendChild(
      bouton("Répondre", "primary btn-sm", () => actions.ouvrirExecution(run.id, { basculer: false }), "Ouvrir la demande de cette exécution.", `Répondre à l'exécution ${quelle}`)
    );
  }
  const permis = actionsPossibles(run);
  if (permis.annuler) rangee.appendChild(bouton("Annuler", "ghost btn-sm", () => actions.annulerExecution(run), undefined, `Annuler l'exécution ${quelle}`));
  if (permis.relancer) rangee.appendChild(bouton("Relancer", "ghost btn-sm", () => actions.relancerExecution(run), undefined, `Relancer l'exécution ${quelle}`));
  const bascule = bouton(
    ouverte ? "Masquer" : "Chronologie",
    "ghost btn-sm",
    () => actions.ouvrirExecution(run.id),
    undefined,
    `${ouverte ? "Masquer" : "Ouvrir"} la chronologie de l'exécution ${quelle}`
  );
  bascule.setAttribute("aria-expanded", ouverte ? "true" : "false");
  rangee.appendChild(bascule);
  li.appendChild(rangee);
  return li;
}

/** La chronologie d'une exécution ouverte : un événement par ligne, dans l'ordre. */
export function chronologie(run, actions) {
  const bloc = el("div", "execution-chrono");
  const mere = String(run.launched_by || "").startsWith("sous-composition:")
    ? run.parent_run_id || String(run.launched_by).slice("sous-composition:".length)
    : "";
  if (mere && actions?.ouvrirExecution) {
    bloc.appendChild(
      bouton("Ouvrir l'exécution mère", "ghost btn-sm", () => actions.ouvrirExecution(mere, { basculer: false }))
    );
  }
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
  const resultats = run.state?.step_results || {};
  for (const e of regrouperLesEvenements(run.events)) {
    const li = el("li", "");
    li.appendChild(el("span", "execution-chrono-heure", heureLisible(e.at)));
    const corps = el("span", "execution-chrono-texte");
    corps.appendChild(el("span", "", libelleEvenement(e)));
    let apercu = e.kind === "step_succeeded" ? apercuDuResultat(e.detail?.resultat) : "";
    if (e.kind === "step_failed") {
      // Une boucle qui échoue n'écrit pas d'événement de fin : son décompte est dans l'état (nombres seulement).
      const r = resultats[e.step_id];
      if (r && Number.isFinite(r.count) && Number.isFinite(r.total)) {
        apercu = apercuDuResultat({ count: r.count, total: r.total, erreurs: (r.errors || []).length });
      }
    }
    if (apercu) corps.appendChild(el("span", "execution-chrono-apercu", apercu));
    li.appendChild(corps);
    ol.appendChild(li);
  }
  if (!(run.events || []).length) ol.appendChild(el("li", "mcp-empty", "Aucun événement enregistré."));
  bloc.appendChild(ol);
  return bloc;
}

/** Où en est l'exécution ouverte : l'étape, le décompte, le temps écoulé. */
function progressionDe(run) {
  const p = run.progression;
  if (!p) return null;
  const bloc = el("div", "execution-progression");
  const morceaux = [];
  if (p.etape_courante) morceaux.push(`Étape « ${p.etape_courante} »`);
  if (Number.isFinite(p.etapes_total)) morceaux.push(`${p.etapes_faites || 0} sur ${p.etapes_total} faites`);
  const ligneDeProgression = el("p", "agent-section-hint", morceaux.join(" · "));
  if (Number.isFinite(p.ecoule_s)) {
    if (morceaux.length) ligneDeProgression.appendChild(el("span", "", " · "));
    ligneDeProgression.appendChild(el("span", "", "écoulé : "));
    ligneDeProgression.appendChild(tempsEcoule(run, p.ecoule_s));
  }
  if (morceaux.length || Number.isFinite(p.ecoule_s)) bloc.appendChild(ligneDeProgression);
  if (Number.isFinite(p.etapes_total) && p.etapes_total > 0) {
    const barre = el("progress", "execution-barre");
    barre.max = p.etapes_total;
    barre.value = Math.min(p.etapes_faites || 0, p.etapes_total);
    barre.setAttribute("aria-label", `${p.etapes_faites || 0} étapes faites sur ${p.etapes_total}`);
    bloc.appendChild(barre);
  }
  return bloc;
}

/** Une exécution ouverte : son avancement, la carte de ce qu'elle attend, sa chronologie. */
export function detailDExecution(run, actions, options = {}) {
  const bloc = el("div", "execution-detail");
  const avancement = progressionDe(run);
  if (avancement) bloc.appendChild(avancement);
  if (options.carte && run.status === "suspended") {
    const carte = options.carte(run);
    if (carte) bloc.appendChild(carte);
  }
  bloc.appendChild(chronologie(run, actions));
  return bloc;
}

/**
 * La liste des exécutions et, sous celle qui est ouverte, son détail.
 *
 * @param {{runs: object[]|null, ouvert: object|null, global?: boolean, carte?: Function}} etat
 * @param {{ouvrirExecution: Function, annulerExecution: Function, relancerExecution: Function}} actions
 */
export function renderExecutions(etat, actions) {
  const sec = el("section", "agent-section composition-executions");
  if (!etat.sansTitre) sec.appendChild(el("h3", "connectors-sub", "Exécutions"));
  const runs = etat.runs;
  if (runs === null || runs === undefined) {
    sec.appendChild(el("p", "mcp-empty", "Lecture des exécutions…"));
    return sec;
  }
  const options = { avecComposition: !!etat.global, carte: etat.carte };
  if (!runs.length) {
    sec.appendChild(el("p", "mcp-empty", etat.vide || "Aucune exécution pour l'instant."));
  }
  const ul = el("ul", "agent-queue");
  let ouvertAffiche = false;
  for (const run of runs) {
    const ouverte = !!(etat.ouvert && etat.ouvert.id === run.id);
    ul.appendChild(ligneDExecution(run, ouverte, actions, options));
    if (ouverte) {
      ouvertAffiche = true;
      const li = el("li", "composition-execution-detail");
      li.appendChild(detailDExecution(etat.ouvert, actions, options));
      ul.appendChild(li);
    }
  }
  if (runs.length) sec.appendChild(ul);
  if (etat.ouvert && !ouvertAffiche) {
    // Une exécution fille, ou une autre composition : elle n'est pas dans la liste affichée.
    const hors = el("div", "execution-hors-liste");
    const tete = el("div", "execution-hors-liste-tete");
    tete.appendChild(
      el(
        "strong",
        "",
        `${etat.ouvert.composition_name ? etat.ouvert.composition_name + " — " : ""}${heureLisible(etat.ouvert.created_at) || etat.ouvert.id}`
      )
    );
    tete.appendChild(el("span", `mcp-badge ${classeDuStatut(etat.ouvert.status)}`, libelleStatut(etat.ouvert.status)));
    const permis = actionsPossibles(etat.ouvert);
    if (permis.annuler) tete.appendChild(bouton("Annuler", "ghost btn-sm", () => actions.annulerExecution(etat.ouvert)));
    if (permis.relancer) tete.appendChild(bouton("Relancer", "ghost btn-sm", () => actions.relancerExecution(etat.ouvert)));
    tete.appendChild(bouton("Fermer", "ghost btn-sm", () => actions.ouvrirExecution(etat.ouvert.id)));
    hors.appendChild(tete);
    hors.appendChild(detailDExecution(etat.ouvert, actions, options));
    sec.appendChild(hors);
  }
  return sec;
}
