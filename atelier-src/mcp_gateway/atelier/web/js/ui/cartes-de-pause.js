/**
 * Une carte par type de pause d'une exécution.
 *
 * Une exécution suspendue attend toujours quelque chose, mais pas de la même
 * main : une réponse de la personne (question, approbation), une décision sur
 * un pod, ou rien du tout — un job, un agent, une composition fille, qui
 * rendent la main seuls. La carte dit laquelle des deux, et ne propose de
 * répondre que lorsque la réponse appartient à la personne.
 *
 * Ce module ne fait aucun appel : il construit la carte et annonce ce que la
 * personne choisit (`actions`). La saisie non envoyée est notée au fil de la
 * frappe pour survivre à un redessin de l'écran.
 */

import { depuisLisible, panneauDuGpu } from "./file-du-gpu.js";
import { dureeLisible, tempsEcoule } from "./executions.js";

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte !== undefined) n.textContent = texte;
  return n;
}

/** « 45 s », « 1 min 30 s », « 1 h », « 1 h 05 min » : un délai déclaré, dit simplement. */
export function delaiLisible(secondes) {
  const s = Math.round(Number(secondes));
  if (!Number.isFinite(s) || s < 0) return "";
  if (s < 60) return `${s} s`;
  if (s < 3600) return dureeLisible(s * 1000);
  const heures = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  return minutes ? `${heures} h ${String(minutes).padStart(2, "0")} min` : `${heures} h`;
}

/** « dans 12 s » ; « imminente » quand l'échéance est passée ; rien si la date est illisible. */
export function compteARebours(echeance, maintenant = Date.now()) {
  const fin = Date.parse(String(echeance || ""));
  if (Number.isNaN(fin)) return "";
  const s = Math.ceil((fin - maintenant) / 1000);
  if (s <= 0) return "imminente";
  return `dans ${s < 60 ? s + " s" : dureeLisible(s * 1000)}`;
}

/** Une date de la chronologie (« AAAA-MM-JJ HH:MM:SS », en UTC) au format ISO. */
function enIso(at) {
  return at ? String(at).replace(" ", "T") + (/[zZ]|[+-]\d\d:?\d\d$/.test(String(at)) ? "" : "Z") : "";
}

/** Une date ISO (avec fuseau), dans le fuseau de la personne. */
function dateLisible(iso) {
  const d = new Date(String(iso));
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

// ── Le formulaire d'une question ──────────────────────────────────────────

/** Les champs d'un schéma JSON : texte, nombre, oui/non, liste fermée ; le reste se saisit en JSON. */
export function formulaireDepuisSchema(schema) {
  const proprietes = schema && typeof schema === "object" ? schema.properties || {} : {};
  const requis = new Set(Array.isArray(schema?.required) ? schema.required : []);
  return Object.entries(proprietes).map(([nom, def]) => {
    const d = def && typeof def === "object" ? def : {};
    let type = "texte";
    let options;
    if (Array.isArray(d.enum) && d.enum.length) {
      type = "liste";
      options = d.enum;
    } else if (d.type === "integer") type = "entier";
    else if (d.type === "number") type = "nombre";
    else if (d.type === "boolean") type = "booleen";
    else if (d.type === "array" || d.type === "object") type = "json";
    return { nom, type, label: d.title || nom, hint: d.description || "", requis: requis.has(nom), options, defaut: d.default };
  });
}

/**
 * Les valeurs saisies, typées ; ou la première raison de refuser avant d'envoyer.
 *
 * @param {object[]} champs  `formulaireDepuisSchema`
 * @param {(nom: string) => string|boolean|undefined} lire  la valeur brute d'un champ
 */
export function valeursDuFormulaire(champs, lire) {
  const valeurs = {};
  for (const c of champs) {
    const brut = lire(c.nom);
    if (c.type === "booleen") {
      valeurs[c.nom] = !!brut;
      continue;
    }
    const texte = String(brut ?? "").trim();
    if (!texte) {
      if (c.requis) return { erreur: `« ${c.nom} » est nécessaire.` };
      continue;
    }
    if (c.type === "texte") valeurs[c.nom] = texte;
    else if (c.type === "nombre" || c.type === "entier") {
      const n = Number(texte.replace(",", "."));
      if (!Number.isFinite(n)) return { erreur: `« ${c.nom} » doit être un nombre.` };
      if (c.type === "entier" && !Number.isInteger(n)) return { erreur: `« ${c.nom} » doit être un nombre entier.` };
      valeurs[c.nom] = n;
    } else if (c.type === "liste") {
      const choix = c.options.find((o) => String(o) === texte);
      if (choix === undefined) return { erreur: `« ${c.nom} » doit être l'une des valeurs proposées.` };
      valeurs[c.nom] = choix;
    } else {
      try {
        valeurs[c.nom] = JSON.parse(texte);
      } catch {
        return { erreur: `« ${c.nom} » n'est pas du JSON valide.` };
      }
    }
  }
  return { valeurs };
}

function champDuFormulaire(run, c, saisies, actions, controles) {
  const id = `pause-${run.id}-${c.nom}`;
  const bloc = el("div", "field pause-champ");
  const etiquette = el("label", "pause-label", c.label + (c.requis ? " *" : ""));
  etiquette.setAttribute("for", id);
  bloc.appendChild(etiquette);
  if (c.hint) bloc.appendChild(el("span", "modal-hint", c.hint));
  const initial = saisies[c.nom] !== undefined ? saisies[c.nom] : c.defaut;
  let controle;
  if (c.type === "booleen") {
    controle = el("input", "pause-champ-saisie");
    controle.type = "checkbox";
    controle.checked = !!initial;
  } else if (c.type === "liste") {
    controle = el("select", "pause-champ-saisie");
    const vide = el("option", "", "Choisir…");
    vide.value = "";
    controle.appendChild(vide);
    for (const o of c.options) {
      const opt = el("option", "", String(o));
      opt.value = String(o);
      controle.appendChild(opt);
    }
    controle.value = initial === undefined || initial === null ? "" : String(initial);
  } else if (c.type === "json") {
    controle = el("textarea", "pause-champ-saisie");
    controle.rows = 3;
    controle.value = initial === undefined ? "" : typeof initial === "string" ? initial : JSON.stringify(initial);
  } else {
    controle = el("input", "pause-champ-saisie");
    controle.type = c.type === "texte" ? "text" : "number";
    if (c.type !== "texte") {
      controle.setAttribute("step", c.type === "entier" ? "1" : "any");
      controle.setAttribute("inputmode", "decimal");
    }
    controle.value = initial === undefined || initial === null ? "" : String(initial);
  }
  controle.id = id;
  controle.name = c.nom;
  controle.dataset.cle = `${run.id}:${c.nom}`;
  if (c.requis) controle.required = true;
  const noter = () => actions.noterSaisie?.(run.id, c.nom, c.type === "booleen" ? controle.checked : controle.value);
  controle.addEventListener("input", noter);
  controle.addEventListener("change", noter);
  controles.set(c.nom, controle);
  bloc.appendChild(controle);
  return bloc;
}

// ── Les cartes ────────────────────────────────────────────────────────────

function ligne(cle, valeur) {
  const li = el("li", "");
  li.appendChild(el("span", "agent-kv-k", cle));
  const v = el("span", "agent-kv-v");
  if (valeur && typeof valeur === "object") v.appendChild(valeur);
  else v.textContent = valeur;
  li.appendChild(v);
  return li;
}

function decompte(echeance, maintenant) {
  const s = el("span", "compte-a-rebours", compteARebours(echeance, maintenant));
  s.dataset.echeance = String(echeance || "");
  return s;
}

function bouton(texte, classe, action, options = {}) {
  const b = el("button", classe, texte);
  b.type = options.submit ? "submit" : "button";
  if (options.titre) b.title = options.titre;
  if (options.desactive) b.disabled = true;
  if (action) b.addEventListener("click", action);
  return b;
}

function erreurDe(texte) {
  const p = el("p", "pause-erreur", texte || "");
  p.setAttribute("role", "alert");
  p.hidden = !texte;
  return p;
}

function carteQuestion(run, s, ctx) {
  const { actions, saisies, envoi } = ctx;
  const champs = formulaireDepuisSchema(s.schema);
  const form = el("form", "pause-formulaire");
  form.setAttribute("novalidate", "");
  const controles = new Map();
  for (const c of champs) form.appendChild(champDuFormulaire(run, c, saisies, actions, controles));
  const erreur = erreurDe(ctx.erreur);
  form.appendChild(erreur);
  const rangee = el("div", "pause-actions");
  rangee.appendChild(bouton("Répondre", "primary btn-sm", null, { submit: true, desactive: envoi }));
  form.appendChild(rangee);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const lecture = valeursDuFormulaire(champs, (nom) => {
      const c = controles.get(nom);
      return c.type === "checkbox" ? c.checked : c.value;
    });
    if (lecture.erreur) {
      erreur.textContent = lecture.erreur;
      erreur.hidden = false;
      return;
    }
    erreur.hidden = true;
    actions.repondre(run, lecture.valeurs);
  });
  return { titre: "Une question attend votre réponse", corps: [el("p", "pause-message", s.message || ""), form] };
}

function carteApprobation(run, s, ctx) {
  const { actions, saisies, envoi } = ctx;
  const corps = [el("p", "pause-message", s.message || "")];
  corps.push(
    el(
      "p",
      "agent-section-hint",
      s.reponse_par === "personne_ou_agent"
        ? "Un agent peut aussi répondre à cette approbation."
        : "Seule une personne peut répondre à cette approbation : un agent ne le peut pas."
    )
  );
  if (s.expire_at) corps.push(el("p", "agent-section-hint", `Expire le ${dateLisible(s.expire_at)}.`));
  const bloc = el("div", "field pause-champ");
  const id = `pause-${run.id}-motif`;
  const etiquette = el("label", "pause-label", "Motif du refus (facultatif)");
  etiquette.setAttribute("for", id);
  const motif = el("textarea", "pause-champ-saisie");
  motif.rows = 2;
  motif.id = id;
  motif.name = "motif";
  motif.dataset.cle = `${run.id}:motif`;
  motif.value = saisies.motif || "";
  const noter = () => actions.noterSaisie?.(run.id, "motif", motif.value);
  motif.addEventListener("input", noter);
  motif.addEventListener("change", noter);
  bloc.append(etiquette, motif);
  corps.push(bloc);
  corps.push(erreurDe(ctx.erreur));
  corps.push(el("p", "agent-section-hint", "Refuser arrête l'exécution : elle sera marquée échouée (sauf si cette étape est facultative)."));
  const rangee = el("div", "pause-actions");
  rangee.appendChild(bouton("Accepter", "primary btn-sm", () => actions.repondre(run, { approved: true }), { desactive: envoi }));
  rangee.appendChild(
    bouton(
      "Refuser",
      "ghost btn-sm danger",
      () => {
        const raison = motif.value.trim();
        actions.repondre(run, raison ? { approved: false, reason: raison } : { approved: false });
      },
      { desactive: envoi }
    )
  );
  corps.push(rangee);
  return { titre: "Une approbation attend votre réponse", corps };
}

function carteAttente(run, s, ctx) {
  const p = run.progression || {};
  const liste = el("ul", "agent-kv");
  const ecoule = Number.isFinite(p.ecoule_s)
    ? p.ecoule_s * 1000
    : s.started_at && Number.isFinite(Date.parse(s.started_at))
      ? Math.max(0, ctx.maintenant - Date.parse(s.started_at))
      : null;
  if (ecoule !== null) liste.appendChild(ligne("Temps écoulé", tempsEcoule(run, ecoule / 1000)));
  if (s.reason === "poll") {
    liste.appendChild(ligne("Dernier statut lu", p.dernier_statut_lu || "pas encore lu"));
    liste.appendChild(ligne("Prochaine vérification", decompte(s.next_poll_at || p.prochain_controle, ctx.maintenant)));
    const faites = Number(s.polls) || 0;
    const erreurs = Number(s.errors) || 0;
    liste.appendChild(
      ligne("Interrogations faites", `${faites}${erreurs ? `, dont ${erreurs} en erreur de suite (arrêt à ${s.max_errors})` : ""}`)
    );
    liste.appendChild(ligne("Cadence", `toutes les ${delaiLisible(s.every_seconds)}`));
    liste.appendChild(ligne("Délai maximal", delaiLisible(s.max_seconds)));
    return {
      titre: "L'exécution attend la fin d'un job",
      corps: [
        el("p", "agent-section-hint", "L'exécution reprend seule dès que le job a fini ou a échoué. Il n'y a rien à répondre."),
        liste,
      ],
    };
  }
  liste.appendChild(ligne("Reprise prévue", decompte(s.resume_at || p.prochain_controle, ctx.maintenant)));
  return {
    titre: "L'exécution attend une échéance",
    corps: [el("p", "agent-section-hint", "L'exécution reprend seule à l'échéance. Il n'y a rien à répondre."), liste],
  };
}

function carteRessource(run, s, ctx) {
  const { actions, acquittee, fileDuGpu } = ctx;
  const corps = [];
  const rangee = el("div", "pause-actions");
  const attendre = () => actions.continuerAAttendre?.(run);
  const liste = el("ul", "agent-kv");
  const quand = depuisLisible(s.en_file_depuis, ctx.maintenant);
  if (s.genre === "gpu") {
    liste.appendChild(ligne("Tenu par", s.detenteur ? `« ${s.detenteur} »` : "personne : il vient de se libérer"));
    if (s.position) liste.appendChild(ligne("Position", `En file : rang ${s.position}`));
    if (quand) liste.appendChild(ligne("Attente", `L'exécution attend ${quand}`));
    if (s.attente_max_s) liste.appendChild(ligne("Abandon", `après ${delaiLisible(s.attente_max_s)} d'attente`));
    corps.push(
      el("p", "agent-section-hint", "L'exécution reprend seule dès que le GPU est libre. Libérer le détenteur est votre décision : il perd le GPU.")
    );
    corps.push(liste);
    if (s.externe) {
      corps.push(el("p", "agent-section-hint", `« ${s.detenteur} » est hors de l'Atelier : il ne se libère pas d'ici.`));
    }
    if (s.service) {
      corps.push(
        el("p", "agent-section-hint", `« ${s.detenteur} » est un service interactif : le suspendre arrête sa session, son volume est conservé.`)
      );
    }
    if (acquittee) corps.push(el("p", "agent-section-hint", "Vous avez choisi d'attendre : l'exécution reprendra seule."));
    corps.push(panneauDuGpu(fileDuGpu || null, null, { maintenant: ctx.maintenant, surligner: run.id }));
    if (!acquittee) rangee.appendChild(bouton("Continuer d'attendre", "ghost btn-sm", attendre));
    if (s.detenteur && !s.externe) {
      rangee.appendChild(
        bouton(
          s.service ? "Suspendre le service" : "Libérer le détenteur",
          "ghost btn-sm danger",
          () => actions.libererLeDetenteur?.(run, s.detenteur, s.service ? { service: true } : undefined),
          {
            titre: s.service
              ? `« ${s.detenteur} » est suspendu, son volume reste : c'est votre décision.`
              : `« ${s.detenteur} » perd le GPU : c'est votre décision.`,
          }
        )
      );
    }
    corps.push(erreurDe(ctx.erreur));
    corps.push(rangee);
    return { titre: "L'exécution attend le GPU", corps, avecAnnuler: rangee };
  }
  if (s.etat === "non_deploye") {
    corps.push(
      el(
        "p",
        "pause-message",
        `Le service « ${s.reference} » n'est pas déployé. Le déployer engage le quota : c'est votre décision. L'exécution reprendra seule dès qu'il répondra.`
      )
    );
    if (acquittee) corps.push(el("p", "agent-section-hint", "Vous avez choisi d'attendre."));
    else rangee.appendChild(bouton("Continuer d'attendre", "ghost btn-sm", attendre));
  } else {
    corps.push(
      el("p", "pause-message", `Le service « ${s.reference} » se réveille : l'exécution reprendra seule dès qu'il répondra.`)
    );
  }
  if (quand) liste.appendChild(ligne("Attente", `L'exécution attend ${quand}`));
  if (s.attente_max_s) liste.appendChild(ligne("Abandon", `après ${delaiLisible(s.attente_max_s)} d'attente`));
  corps.push(liste);
  corps.push(erreurDe(ctx.erreur));
  corps.push(rangee);
  return { titre: "L'exécution attend un service", corps, avecAnnuler: rangee };
}

function carteAgent(run, s, ctx) {
  const evenement = [...(run.events || [])].reverse().find((e) => e.kind === "step_suspended" && e.step_id === s.step_id);
  const quand = evenement ? depuisLisible(enIso(evenement.at), ctx.maintenant) : "";
  const rangee = el("div", "pause-actions");
  if (s.conversation) {
    rangee.appendChild(bouton("Ouvrir la conversation", "ghost btn-sm", () => ctx.actions.ouvrirConversation?.(s.conversation)));
  }
  return {
    titre: "Un agent travaille pour cette exécution",
    corps: [
      el(
        "p",
        "pause-message",
        `L'agent « ${s.agent || "?"} » travaille pour l'étape « ${s.step_id} »${quand ? ", " + quand : ""}${s.lancement ? " (lancement " + s.lancement + ")" : ""}.`
      ),
      el("p", "agent-section-hint", "L'exécution reprend seule à la fin de son lancement. Il n'y a rien à répondre."),
      rangee,
    ],
    avecAnnuler: rangee,
  };
}

function carteSousComposition(run, s, ctx) {
  const rangee = el("div", "pause-actions");
  if (s.run_id) {
    rangee.appendChild(
      bouton("Ouvrir l'exécution fille", "ghost btn-sm", () => ctx.actions.ouvrirExecution?.(s.run_id, { basculer: false }))
    );
  }
  return {
    titre: "Une sous-composition travaille pour cette exécution",
    corps: [
      el("p", "pause-message", `La composition « ${s.composition || "?"} » travaille pour l'étape « ${s.step_id} » (exécution ${s.run_id || "?"}).`),
      el("p", "agent-section-hint", "L'exécution reprend seule à sa fin. Il n'y a rien à répondre."),
      rangee,
    ],
    avecAnnuler: rangee,
  };
}

function carteInconnue(run, s) {
  const rangee = el("div", "pause-actions");
  return {
    titre: `L'exécution attend à l'étape « ${s.step_id || "?"} »`,
    corps: [el("p", "agent-section-hint", "L'exécution reprend seule."), rangee],
    avecAnnuler: rangee,
  };
}

/**
 * La carte de ce qu'une exécution suspendue attend ; `null` si elle n'attend rien.
 *
 * @param {object} run  l'exécution, avec `state.suspension` (et `progression`, `events` si elle est ouverte)
 * @param {{actions: object, saisies?: object, erreur?: string, envoi?: boolean, acquittee?: boolean,
 *          fileDuGpu?: object|null, maintenant?: number}} contexte
 */
export function carteDePause(run, contexte) {
  const s = run?.state?.suspension;
  if (run?.status !== "suspended" || !s || typeof s !== "object") return null;
  const ctx = { saisies: {}, erreur: "", envoi: false, acquittee: false, fileDuGpu: null, maintenant: Date.now(), ...contexte };
  let carte;
  switch (s.reason) {
    case "elicit":
      carte = carteQuestion(run, s, ctx);
      break;
    case "approval":
      carte = carteApprobation(run, s, ctx);
      break;
    case "poll":
    case "wait_until":
      carte = carteAttente(run, s, ctx);
      break;
    case "ressource":
      carte = carteRessource(run, s, ctx);
      break;
    case "agent":
      carte = carteAgent(run, s, ctx);
      break;
    case "subcomposition":
      carte = carteSousComposition(run, s, ctx);
      break;
    default:
      carte = carteInconnue(run, s);
  }
  const section = el("section", `pause-carte pause-${s.reason || "inconnue"}`);
  const idTitre = `pause-titre-${run.id}`;
  const titre = el("h4", "pause-titre", carte.titre);
  titre.id = idTitre;
  // Le focus peut y être posé quand on ouvre l'exécution depuis le bandeau : on arrive sur ce qu'on vient chercher.
  titre.tabIndex = -1;
  section.setAttribute("aria-labelledby", idTitre);
  section.appendChild(titre);
  for (const n of carte.corps) section.appendChild(n);
  // Annuler l'exécution : ce qui reste à la personne quand rien ne se répond.
  // Une question ou une approbation se répondent ; l'annulation est dans la liste, à côté.
  if (!["elicit", "approval"].includes(s.reason)) {
    let rangee = carte.avecAnnuler;
    if (!rangee) {
      rangee = el("div", "pause-actions");
      section.appendChild(rangee);
    }
    rangee.appendChild(bouton("Annuler l'exécution", "ghost btn-sm danger", () => ctx.actions.annulerExecution?.(run)));
  }
  return section;
}
