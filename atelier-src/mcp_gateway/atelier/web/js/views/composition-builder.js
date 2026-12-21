/**
 * Le compositeur : l'écran où l'on fabrique une composition.
 *
 * Une variante fige les paramètres d'un seul outil ; une composition en
 * enchaîne plusieurs, et c'est là que la valeur apparaît — le résultat d'un
 * appel devient l'argument du suivant. Cela demande de désigner ces valeurs,
 * donc de les nommer : un sélecteur propose les entrées, les étapes
 * antérieures (par leur identifiant) et leurs champs, au lieu de les faire
 * taper.
 *
 * Deux principes tiennent tout l'écran :
 *   - AUCUNE PERTE : chaque étape est l'objet que le moteur lit ; le formulaire
 *     n'écrit que les clés qu'il édite (voir `ui/compositeur/definition.js`) ;
 *   - une saisie ne redessine jamais le formulaire (le curseur se perdrait) :
 *     seuls les changements de structure (type, ajout, déplacement, choix
 *     d'outil) le font. Les verdicts du serveur, le résumé d'une étape et le
 *     panneau d'essai se mettent à jour en place.
 */

import { $ } from "../core/dom.js";
import { bouton, champTexte, champZone } from "../ui/compositeur/champs.js";
import { GENRES, genreDEtape } from "../ui/compositeur/definition.js";
import { FORMULAIRES, referencesDeLEtape, reglagesCommuns } from "../ui/compositeur/formulaires.js";
import { panneauEssai } from "../ui/compositeur/panneau-essai.js";
import { titreDuGenre, resumeDEtape } from "../ui/compositeur/resumes.js";
import { remplirEntrees } from "../ui/compositeur/section-entrees.js";
import { contexteDeSaisie, selecteurDeReferences } from "../ui/compositeur/selecteur-references.js";
import { libelleDuVerdict, messagesParEtape } from "../ui/compositeur/verification.js";

export { sansAccent, filtrerOutils } from "../ui/compositeur/outil.js";
export { etapeVierge } from "../ui/compositeur/definition.js";

// ── Ce qui se met à jour en place ──────────────────────────────────────────

/** Les éléments de l'écran courant que le contrôleur retouche sans tout redessiner. */
let vue = nouvelleVue();

function nouvelleVue() {
  return { etat: null, liste: null, etapes: new Map(), essais: new Map(), noms: new Map(), entrees: null, envoi: [], draft: null, actions: null };
}

/** Le verdict du serveur : le mot d'état, ses messages tels quels, et chaque étape nommée. */
export function majVerdict(state) {
  const verdict = state.compositionVerification;
  if (vue.etat) {
    vue.etat.textContent = libelleDuVerdict(verdict);
    vue.etat.className = `composition-verdict-etat composition-verdict-${verdict ? verdict.etat : "aucun"}`;
  }
  if (vue.liste) {
    vue.liste.innerHTML = "";
    for (const message of verdict ? verdict.errors || [] : []) {
      const li = document.createElement("li");
      li.textContent = message;
      vue.liste.appendChild(li);
    }
  }
  const draft = state.compositionDraft;
  const rangs = verdict && draft ? messagesParEtape(verdict.errors || [], draft.steps) : {};
  for (const [id, zone] of vue.etapes) {
    const messages = rangs[id] || [];
    zone.liste.innerHTML = "";
    for (const m of messages) {
      const li = document.createElement("li");
      li.textContent = m;
      zone.liste.appendChild(li);
    }
    zone.liste.hidden = !messages.length;
    zone.alerte.hidden = !messages.length;
    zone.alerte.textContent = messages.length ? (messages.length === 1 ? "1 problème" : `${messages.length} problèmes`) : "";
  }
}

/** Redessine le panneau d'essai d'une étape, et lui seul. */
export function rafraichirEssai(stepId) {
  const panneau = vue.essais.get(stepId);
  if (panneau) panneau.rafraichir();
}

/** Redessine la section des entrées, et elle seule. */
export function rafraichirEntrees() {
  if (vue.entrees && vue.draft) remplirEntrees(vue.entrees, { draft: vue.draft, actions: vue.actions });
}

/** Le résumé d'une étape repliée suit la saisie. */
export function rafraichirResume(etape) {
  const zone = vue.etapes.get(etape.step_id);
  if (zone) zone.resume.textContent = resumeDEtape(etape);
}

/** Les boutons d'enregistrement ne dépendent que du nom et de la présence d'une étape. */
export function majBoutonEnvoi(draft) {
  const inutilisable = !String(draft.name || "").trim() || !(draft.steps || []).length;
  for (const b of vue.envoi) b.disabled = inutilisable;
}

// ── Une étape ──────────────────────────────────────────────────────────────

function ouverte(draft, etape) {
  const memo = draft.ui.ouvertes[etape.step_id];
  return memo === undefined ? draft.steps.length <= 3 : memo;
}

function renderEtape(etape, i, draft, state, actions) {
  const genre = genreDEtape(etape);
  const bloc = document.createElement("details");
  bloc.className = "composition-step";
  bloc.open = ouverte(draft, etape);
  // Une étape à la fois : au-delà de trois, tout déplier rend la page illisible.
  bloc.addEventListener("toggle", () => {
    draft.ui.ouvertes[etape.step_id] = bloc.open;
  });

  const entete = document.createElement("summary");
  entete.className = "composition-step-head";
  const identite = document.createElement("span");
  identite.className = "composition-step-identite";
  const rang = document.createElement("strong");
  rang.textContent = `${i + 1} · ${titreDuGenre(etape)}`;
  const quoi = document.createElement("span");
  quoi.className = "composition-step-resume";
  quoi.textContent = resumeDEtape(etape);
  const alerte = document.createElement("span");
  alerte.className = "composition-step-alerte";
  alerte.hidden = true;
  identite.append(rang, quoi, alerte);

  const barre = document.createElement("div");
  barre.className = "composition-step-actions";
  barre.addEventListener("click", (e) => e.preventDefault());
  const total = draft.steps.length;
  const nom = `l’étape ${i + 1}`;
  barre.append(
    bouton({ libelle: `Monter ${nom}`, titre: "Exécuter plus tôt", icone: "fleche-haut", iconeSeule: true, actif: i > 0, surClic: () => actions.deplacerEtape(i, -1) }),
    bouton({ libelle: `Descendre ${nom}`, titre: "Exécuter plus tard", icone: "fleche-bas", iconeSeule: true, actif: i < total - 1, surClic: () => actions.deplacerEtape(i, 1) }),
    bouton({ libelle: `Dupliquer ${nom}`, titre: "Dupliquer cette étape, sous un nouvel identifiant", icone: "copier", iconeSeule: true, surClic: () => actions.dupliquerEtape(i) }),
    bouton({ libelle: `Retirer ${nom}`, titre: "Supprimer cette étape", icone: "croix", iconeSeule: true, actif: total > 1, surClic: () => actions.retirerEtape(i) })
  );
  entete.append(identite, barre);
  bloc.appendChild(entete);

  const corps = document.createElement("div");
  corps.className = "composition-step-corps";
  bloc.appendChild(corps);

  const contexte = contexteDeSaisie();
  const ctx = {
    etape,
    i,
    draft,
    state,
    contexte,
    poser: (chemin, valeur, redessiner = false, options = {}) => actions.poser(i, chemin, valeur, redessiner, options),
    renommer: (chemin, ancien, nouveau) => actions.renommerCle(i, chemin, ancien, nouveau),
    redessiner: () => actions.redessiner(),
  };

  const outil = String(etape.tool || "").split("__").pop();
  const champNom = champTexte({
      libelle: "Nom de l’étape",
      valeur: etape.label,
      placeholder: outil || "sert à reconnaître l’étape",
      aide: "Pour vous repérer. Les références utilisent l’identifiant, qui ne change jamais.",
      surSaisie: (v) => actions.poser(i, ["label"], v.trim() === "" ? undefined : v),
    });
  corps.appendChild(champNom);
  vue.noms.set(etape.step_id, champNom.saisie);
  const ident = document.createElement("p");
  ident.className = "composition-identifiant";
  ident.append("Identifiant : ");
  const code = document.createElement("code");
  code.textContent = etape.step_id;
  ident.appendChild(code);
  ident.append(" — les étapes suivantes le citent ; il ne change pas quand vous renommez l’étape.");
  corps.appendChild(ident);

  corps.appendChild((FORMULAIRES[genre] || FORMULAIRES.inconnu)(ctx));

  if (genre !== "wait_until" && genre !== "inconnu") {
    corps.appendChild(
      selecteurDeReferences({
        contexte,
        calculer: (dansBoucle) => referencesDeLEtape(ctx, dansBoucle),
      })
    );
  }
  corps.appendChild(reglagesCommuns(ctx));

  if (genre === "tool") {
    const essai = panneauEssai({
      etape,
      i,
      draft,
      state,
      lancer: (confirmer) => actions.essayerEtape(i, confirmer),
    });
    vue.essais.set(etape.step_id, essai);
    corps.appendChild(essai);
  }

  const erreurs = document.createElement("ul");
  erreurs.className = "composition-step-erreurs";
  erreurs.setAttribute("aria-label", `Problèmes signalés pour l’étape ${i + 1}`);
  erreurs.hidden = true;
  corps.appendChild(erreurs);
  vue.etapes.set(etape.step_id, { liste: erreurs, alerte, resume: quoi });
  return bloc;
}

// ── L'écran ────────────────────────────────────────────────────────────────

function groupeDAjout(titre, nomGroupe, genres, actions) {
  const zone = document.createElement("div");
  zone.className = "composition-ajouts-groupe";
  const t = document.createElement("p");
  t.className = "composition-sous-titre";
  t.textContent = titre;
  const liste = document.createElement("div");
  liste.className = "composition-ajouts";
  liste.setAttribute("role", "group");
  liste.setAttribute("aria-label", nomGroupe);
  for (const genre of genres) {
    const b = bouton({ libelle: GENRES[genre].titre, titre: GENRES[genre].aide, icone: "plus", surClic: () => actions.ajouterEtape(genre) });
    liste.appendChild(b);
  }
  zone.append(t, liste);
  return zone;
}

export function renderCompositionBuilder(state, actions) {
  const body = $("connectors-detail-body");
  const draft = state.compositionDraft;
  if (!body || !draft) return;
  body.innerHTML = "";
  vue = nouvelleVue();
  vue.draft = draft;
  vue.actions = actions;
  const racine = document.createElement("div");
  racine.className = "compositeur";
  body.appendChild(racine);

  const head = document.createElement("header");
  head.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  h.textContent = draft.id ? "Modifier la composition" : "Nouvelle composition";
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  lead.textContent = draft.id
    ? "Les corrections prennent effet à la prochaine exécution."
    : "Choisissez les outils à enchaîner, dans l’ordre : le résultat d’une étape peut nourrir la suivante. "
      + "La composition part en brouillon ; vous l’activerez après l’avoir essayée.";
  head.append(h, lead);
  racine.appendChild(head);

  const ident = document.createElement("section");
  ident.className = "agent-section";
  ident.appendChild(
    champTexte({
      libelle: "Nom",
      valeur: draft.name,
      placeholder: "Ex. Relever puis résumer",
      surSaisie: (v) => actions.majBrouillon({ name: v }),
    })
  );
  ident.appendChild(
    champZone({
      libelle: "Description",
      valeur: draft.description,
      lignes: 2,
      prose: true,
      placeholder: "Ce que fait l’enchaînement, en une phrase",
      surSaisie: (v) => actions.majBrouillon({ description: v }),
    })
  );
  racine.appendChild(ident);

  const entrees = document.createElement("section");
  entrees.className = "agent-section composition-entrees-section";
  const he = document.createElement("h3");
  he.className = "connectors-sub";
  he.textContent = "Cette composition reçoit";
  const zoneEntrees = document.createElement("div");
  zoneEntrees.className = "composition-entrees-liste";
  entrees.append(he, zoneEntrees);
  racine.appendChild(entrees);
  vue.entrees = zoneEntrees;
  remplirEntrees(zoneEntrees, { draft, actions });

  const sec = document.createElement("section");
  sec.className = "agent-section";
  const h3 = document.createElement("h3");
  h3.className = "connectors-sub";
  h3.textContent = "Étapes";
  sec.appendChild(h3);
  const liste = document.createElement("div");
  liste.className = "composition-etapes";
  draft.steps.forEach((etape, i) => liste.appendChild(renderEtape(etape, i, draft, state, actions)));
  sec.appendChild(liste);
  const ajouts = document.createElement("div");
  ajouts.className = "composition-ajouts-zone";
  ajouts.append(
    groupeDAjout("Actions", "Ajouter une action", ["tool", "foreach", "subcomposition", "agent"], actions),
    groupeDAjout("Pauses", "Ajouter une pause", ["elicit", "approval", "wait_until", "wait_job"], actions)
  );
  sec.appendChild(ajouts);
  racine.appendChild(sec);

  // Le verdict du serveur : un mot d'état, ses messages tels quels.
  const verdict = document.createElement("section");
  verdict.className = "composition-verdict";
  verdict.setAttribute("role", "status");
  verdict.setAttribute("aria-live", "polite");
  const etat = document.createElement("p");
  etat.className = "composition-verdict-etat";
  const messages = document.createElement("ul");
  messages.className = "composition-verdict-liste";
  verdict.append(etat, messages);
  racine.appendChild(verdict);
  vue.etat = etat;
  vue.liste = messages;
  majVerdict(state);

  if (draft.erreur) {
    const err = document.createElement("p");
    err.className = "composition-step-erreur";
    err.setAttribute("role", "alert");
    err.textContent = draft.erreur;
    racine.appendChild(err);
  }

  const barre = document.createElement("div");
  barre.className = "agent-form-actions composition-envoi";
  const annuler = bouton({ libelle: "Annuler", surClic: () => actions.annulerComposition() });
  const valider = bouton({
    libelle: draft.id ? "Enregistrer les modifications" : "Enregistrer en brouillon",
    classe: "ghost btn-sm composition-enregistrer",
    surClic: () => actions.enregistrerComposition(),
  });
  const lancer = bouton({
    libelle: "Enregistrer et lancer",
    classe: "primary btn-sm",
    titre: "Enregistre la composition, puis la lance en entier (les engagements demandent votre confirmation).",
    surClic: async () => {
      const comp = await actions.enregistrerComposition();
      if (comp && typeof actions.runComposition === "function") actions.runComposition(comp);
    },
  });
  barre.append(annuler, valider, lancer);
  racine.appendChild(barre);
  vue.envoi = [valider, lancer];
  majBoutonEnvoi(draft);

  // Une étape qu'on vient d'ajouter prend le focus : on peut la nommer tout de suite.
  const aFocaliser = draft.ui.focus && vue.noms.get(draft.ui.focus);
  draft.ui.focus = null;
  if (aFocaliser) {
    aFocaliser.focus();
    if (typeof aFocaliser.scrollIntoView === "function") aFocaliser.scrollIntoView({ block: "nearest" });
  }
}
