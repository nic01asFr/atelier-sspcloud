/**
 * L'écran « À traiter » : tout ce qui attend la personne, en trois onglets.
 *
 *   - « À valider » : les propositions (la file existante, inchangée) ;
 *   - « Réponses attendues » : les compositions suspendues sur une question ou une approbation, avec leur
 *     carte de pause, pour répondre sans quitter l'écran ;
 *   - « Agents en attente » : les agents lancés par l'Atelier qui attendent la personne.
 *
 * Les autorisations d'un fil restent dans leur conversation : on les lit avec ce qui les a provoquées.
 *
 * Le rendu général repasse toutes les quinze secondes : sans changement de contenu, rien n'est reconstruit,
 * pour qu'un champ en cours de frappe garde son focus. Ce que la personne a saisi dans une carte de pause
 * est tenu par l'état, pas par l'empreinte.
 */

import { carteDePause } from "../ui/cartes-de-pause.js";
import { comptesATraiter, ONGLET_PAR_DEFAUT, ONGLETS } from "../ui/a-traiter.js";
import { dateHumaine } from "./gardiens.js";
import { listeLancements } from "./lancements.js";
import { rendreAValider } from "./a-valider.js";

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte !== undefined) n.textContent = texte;
  return n;
}

function bouton(texte, classe, action) {
  const b = el("button", classe, texte);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}

function erreurDeLecture(message, actions) {
  const p = el("p", "agent-form-error", message);
  p.setAttribute("role", "alert");
  const rangee = el("div", "a-traiter-erreur");
  rangee.append(p, bouton("Réessayer", "ghost btn-sm", () => actions.rafraichir?.()));
  return rangee;
}

function ligneDeReponse(run, state, actions, maintenant) {
  const li = el("li", "a-traiter-ligne");
  li.dataset.run = run.id;
  const tete = el("div", "a-traiter-ligne-tete");
  const bloc = el("div", "a-traiter-ligne-titre");
  bloc.appendChild(el("h3", "a-traiter-nom", run.composition_name || run.composition_id || run.id));
  if (run.created_at) bloc.appendChild(el("span", "agent-queue-sub", `Lancée ${dateHumaine(run.created_at, maintenant)}`));
  tete.appendChild(bloc);
  tete.appendChild(bouton("Ouvrir la composition", "ghost btn-sm", () => actions.ouvrirLaComposition?.(run)));
  li.appendChild(tete);
  const carte = carteDePause(run, {
    actions: actions.executions || {},
    saisies: state.pauseSaisies?.[run.id] || {},
    erreur: state.pauseErreurs?.[run.id] || "",
    envoi: !!state.pauseEnvoi?.[run.id],
    acquittee: !!state.pauseAcquittees?.[run.id],
    fileDuGpu: state.fileDuGpu || null,
    maintenant,
  });
  if (carte) li.appendChild(carte);
  return li;
}

function panneauDesReponses(panneau, state, actions, maintenant) {
  const at = state.aTraiter || {};
  const erreur = at.erreurs?.reponses;
  if (erreur) panneau.appendChild(erreurDeLecture(erreur, actions));
  if (at.reponses === null || at.reponses === undefined) {
    if (!erreur) panneau.appendChild(el("p", "empty-hint", "Lecture des exécutions…"));
    return;
  }
  const attente = at.reponses.filter((r) => !state.pauseAcquittees?.[r.id]);
  if (!attente.length) {
    panneau.appendChild(el("p", "empty-hint", "Aucune composition n’attend votre réponse."));
    return;
  }
  const ul = el("ul", "a-traiter-liste");
  for (const run of attente) ul.appendChild(ligneDeReponse(run, state, actions, maintenant));
  panneau.appendChild(ul);
}

function panneauDesAgents(panneau, state, actions, maintenant) {
  const at = state.aTraiter || {};
  const erreur = at.erreurs?.agents;
  if (erreur) panneau.appendChild(erreurDeLecture(erreur, actions));
  if (at.agents === null || at.agents === undefined) {
    if (!erreur) panneau.appendChild(el("p", "empty-hint", "Lecture des agents lancés…"));
    return;
  }
  if (!at.agents.length) {
    panneau.appendChild(el("p", "empty-hint", "Aucun agent n’attend votre réponse."));
    return;
  }
  const conteneur = el("div", "a-traiter-agents");
  listeLancements(conteneur, { lancements: at.agents }, { actions: actions.agents || {}, maintenant });
  panneau.appendChild(conteneur);
}

/**
 * @param {HTMLElement} corps
 * @param {object} state
 * @param {{propositions: object, choisirOnglet: Function, rafraichir: Function, executions: object,
 *          ouvrirLaComposition: Function, agents: object}} actions
 */
export function rendreATraiter(corps, state, actions, { maintenant } = {}) {
  const at = state.aTraiter || {};
  const onglet = ONGLETS.some((o) => o.id === at.onglet) ? at.onglet : ONGLET_PAR_DEFAUT;
  const comptes = comptesATraiter(state);

  // L'en-tête et les onglets : rebâtis seulement quand l'onglet ou un nombre change.
  const empreinteEntete = JSON.stringify([onglet, comptes]);
  const enfants = [...corps.children];
  let entete = enfants.find((n) => n.dataset?.zone === "entete");
  let panneau = enfants.find((n) => n.dataset?.zone === "panneau");
  if (!entete || !panneau) {
    corps.innerHTML = "";
    entete = el("div", "a-traiter-entete");
    entete.dataset.zone = "entete";
    panneau = el("div", "a-traiter-panneau");
    panneau.dataset.zone = "panneau";
    corps.append(entete, panneau);
  }
  if (entete.dataset.empreinte !== empreinteEntete) {
    entete.dataset.empreinte = empreinteEntete;
    entete.innerHTML = "";
    const tete = el("header", "agent-detail-head");
    tete.appendChild(el("h2", "connectors-title", "À traiter"));
    tete.appendChild(
      el(
        "p",
        "connectors-lead",
        "Tout ce qui attend de vous : propositions à accepter, réponses que demandent vos compositions, agents qui vous attendent. Les autorisations se donnent dans la conversation qui les demande."
      )
    );
    entete.appendChild(tete);
    const nav = el("nav", "agent-tabs");
    nav.setAttribute("aria-label", "Ce qui attend");
    for (const o of ONGLETS) {
      const b = el("button", "agent-tab" + (o.id === onglet ? " active" : ""), o.texte);
      b.type = "button";
      if (o.id === onglet) b.setAttribute("aria-current", "true");
      const n = comptes[o.id];
      if (n) b.appendChild(el("span", "agent-tab-badge", String(n)));
      b.addEventListener("click", () => actions.choisirOnglet?.(o.id));
      nav.appendChild(b);
    }
    entete.appendChild(nav);
  }

  // Le panneau : changer d'onglet le vide ; le même onglet ne se reconstruit que si son contenu change.
  if (panneau.dataset.onglet !== onglet) {
    panneau.dataset.onglet = onglet;
    delete panneau.dataset.empreinte;
    panneau.innerHTML = "";
  }
  if (onglet === "propositions") {
    rendreAValider(panneau, state, actions.propositions || {}, { maintenant, sansEnTete: true });
    return corps;
  }
  const reponses = onglet === "reponses";
  const empreinte = JSON.stringify([
    onglet,
    reponses ? at.reponses : at.agents,
    at.erreurs,
    reponses ? [state.pauseErreurs, state.pauseEnvoi, state.pauseAcquittees] : null,
    Math.floor((maintenant ?? Date.now()) / 60000),
  ]);
  if (panneau.dataset.empreinte === empreinte) return corps;
  panneau.dataset.empreinte = empreinte;
  panneau.innerHTML = "";
  const instant = maintenant ?? Date.now();
  if (reponses) panneauDesReponses(panneau, state, actions, instant);
  else panneauDesAgents(panneau, state, actions, instant);
  return corps;
}
