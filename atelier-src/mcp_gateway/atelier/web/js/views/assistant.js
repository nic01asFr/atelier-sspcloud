/**
 * Vue Assistant — la liste de ses conversations, à gauche du fil.
 *
 * L'Assistant parle dans le même écran que les projets : même fil, même
 * composeur, même panneau (`code-chat.js`, `panneau.js`). Ce module ne tient
 * que ce qui lui est propre :
 *
 * - la colonne de gauche : « Nouvelle conversation », la recherche d'un
 *   Assistant de projet, les Assistants de projet ouverts puis les
 *   conversations du général, et le réglage « Ouvrir l'Atelier sur l'Assistant »
 *   (désactivé par défaut pendant la transition, décision A-3) ;
 * - les libellés du fil et du composeur quand c'est lui qui parle.
 *
 * Lexique S2 : on ne dit à l'écran ni artefact, ni MCP, ni jeton.
 */

import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { ligneDAssistant, precisionDeLAssistant, resumeAMontrer } from "../ui/assistant-du-projet.js";
import { showContextMenu } from "../ui/context-menu.js";
import { icone } from "../ui/icones.js";
import { menuDeLAssistant } from "./code-tree.js";

/** Le temps de finir un mot avant d'interroger le répertoire. */
const PAUSE_DE_FRAPPE_MS = 300;

/** Ce que le fil dit quand c'est l'Assistant qui l'occupe. */
export const LIBELLES = {
  titre: "Assistant",
  nouvelle: "Nouvelle conversation",
  vide:
    "Dites ce qui vous occupe. L’Assistant connaît votre Atelier : il règle vos projets, " +
    "vos connecteurs et vos agents, et confie le travail dans vos projets à un agent.",
  videSansConversation: "Aucune conversation pour l’instant.",
  composeur: "Écrire à l’Assistant…",
  general: "Assistant général",
  deProjet: "Assistants de projet",
  recherche: "Chercher un Assistant de projet",
  rechercheAide: "Un nom, ou un sujet",
  rechercheEnCours: "Recherche…",
  reglage: "Ouvrir l’Atelier sur l’Assistant",
  reglageAide:
    "À l’ouverture, l’Atelier arrive sur ce fil plutôt que sur vos projets. Désactivé par défaut pendant la transition.",
};

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {object} ctx.actions — `selectSession`, `nouvelle`, `reglerAccueil`
 */
export function createAssistantView(ctx) {
  const { state, actions } = ctx;

  /** La pastille d'une conversation : ce qu'elle fait, en couleur et en mot. */
  function ton(s) {
    const dit = s.attend_une_decision ? "en attente de vous" : S.etatLisible(s.state) || "au repos";
    if (s.attend_une_decision) return ["warn", dit];
    if (s.state === "running") return ["busy", dit];
    if (s.state === "failed" || s.state === "timeout") return ["err", dit];
    if (s.state === "created") return ["off", dit];
    return ["ok", dit];
  }

  function ligne(s) {
    const li = document.createElement("li");
    li.className = "session-row";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "session-btn";
    btn.dataset.session = s.session_id;
    btn.title = `${S.sessionLabel(s)}
${S.sessionMetaLine(s)}`;
    btn.classList.toggle("active", s.session_id === state.sessionId);
    if (s.session_id === state.sessionId) btn.setAttribute("aria-current", "true");
    const titre = document.createElement("span");
    titre.className = "session-title-row";
    const point = document.createElement("span");
    point.className = `status-dot status-dot-${ton(s)[0]}`;
    const nom = document.createElement("span");
    nom.className = "session-title";
    nom.textContent = S.sessionLabel(s);
    titre.append(point, nom);
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent = S.sessionMetaLine(s);
    btn.append(titre, meta);
    btn.addEventListener("click", () => actions.selectSession(s.session_id));
    li.appendChild(btn);
    return li;
  }

  /** L'Assistant d'un projet, ouvert (son état) ou non (« à ouvrir »). */
  function ligneDuProjet(slug, { titre = "", nom = "", resume = "", attend = 0 } = {}) {
    const s = S.assistantDuProjet(state, slug);
    const demandes = attend ? `${attend} demande${attend > 1 ? "s vous attendent" : " vous attend"}` : "";
    return ligneDAssistant({
      // Sous « Assistants de projet », le titre du projet suffit : la colonne est étroite.
      nom: titre || S.codeProjects(state).find((p) => p.slug === slug)?.title || slug,
      nomEntier: nom || S.nomDeLAssistantDuProjet(state, slug),
      precision: [precisionDeLAssistant(s), demandes].filter(Boolean).join(" · "),
      ton: s ? ton(s) : null,
      sessionId: s?.session_id || "",
      resume,
      active: !!s && s.session_id === state.sessionId,
      ouvrir: () => actions.ouvrirAssistant(slug),
      menu: s
        ? {
            libelle: `Actions de ${S.nomDeLAssistantDuProjet(state, slug)}`,
            montrer: (x, y) => showContextMenu(state, x, y, menuDeLAssistant(s, actions)),
          }
        : undefined,
    });
  }

  function note(texte, classe = "tree-empty") {
    const p = document.createElement("p");
    p.className = classe;
    p.textContent = texte;
    return p;
  }

  function bloc(titre, lignes, vide = "") {
    const n = document.createElement("div");
    n.className = "project-block assistant-block";
    const tete = document.createElement("div");
    tete.className = "orphan-head";
    tete.textContent = titre;
    n.appendChild(tete);
    if (lignes.length) {
      const liste = document.createElement("ul");
      liste.className = "session-list";
      liste.setAttribute("aria-label", titre);
      liste.append(...lignes);
      n.appendChild(liste);
    }
    if (vide) n.appendChild(note(vide));
    return n;
  }

  /** Le champ de recherche. Il garde son nœud : redessiner la liste ne coupe pas la frappe. */
  function recherche() {
    const champ = document.createElement("input");
    champ.type = "search";
    champ.id = "assistant-recherche";
    champ.className = "assistant-recherche";
    champ.placeholder = LIBELLES.recherche;
    champ.title = LIBELLES.rechercheAide;
    champ.setAttribute("aria-label", LIBELLES.recherche);
    champ.value = state.repertoire?.texte || "";
    let minuterie = null;
    const partir = () => {
      clearTimeout(minuterie);
      actions.chercherAssistant?.(champ.value);
    };
    champ.addEventListener("input", () => {
      clearTimeout(minuterie);
      // Vidé, la liste revient tout de suite.
      if (!champ.value.trim()) partir();
      else minuterie = setTimeout(partir, PAUSE_DE_FRAPPE_MS);
    });
    champ.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        partir();
      } else if (e.key === "Escape" && champ.value) {
        e.preventDefault();
        champ.value = "";
        partir();
      }
    });
    return champ;
  }

  /** Ce que le répertoire a répondu, à la place des listes. */
  function reponses(r) {
    if (r.erreur) return [note(`La recherche a échoué : ${r.erreur}`)];
    // Le répertoire répond en une à quelques secondes : d'ici là, les projets dont le nom contient la frappe.
    const fiches = r.enCours ? S.projetsParLeNom(state, r.texte).map((p) => ({ projet: p.slug, titre: p.title })) : r.fiches || [];
    const suite = r.enCours ? LIBELLES.rechercheEnCours : "";
    const sortie = fiches.length
      ? [bloc(LIBELLES.deProjet, fiches.map((f) => ligneDuProjet(f.projet, { ...f, resume: resumeAMontrer(f) })), suite)]
      : [note(suite || `Aucun projet ne ressemble à « ${r.texte} ».`)];
    if (r.avertissement) sortie.push(note(`${r.avertissement[0].toUpperCase()}${r.avertissement.slice(1)}.`));
    return sortie;
  }

  /**
   * Les Assistants de projet ouverts et combien il en reste à ouvrir, puis le général : ses
   * conversations se comptent par dizaines, dessous personne ne les verrait.
   */
  function listes() {
    const conversations = S.assistantSessions(state);
    const ouverts = S.assistantsDeProjet(state);
    const autres = S.codeProjects(state).filter((p) => !p.archived && !ouverts.some((s) => s.slug === p.slug)).length;
    const pluriel = autres > 1 ? "s" : "";
    const reste = autres
      ? `${autres}${ouverts.length ? ` autre${pluriel}` : ""} projet${pluriel} sans Assistant ouvert : cherchez par nom ou par sujet.`
      : "";
    const general = bloc(LIBELLES.general, conversations.map(ligne), conversations.length ? "" : LIBELLES.videSansConversation);
    if (!ouverts.length && !reste) return [general];
    return [bloc(LIBELLES.deProjet, ouverts.map((s) => ligneDuProjet(s.slug)), reste), general];
  }

  function reglage() {
    const boite = document.createElement("label");
    boite.className = "assistant-reglage";
    boite.title = LIBELLES.reglageAide;
    const case_ = document.createElement("input");
    case_.type = "checkbox";
    case_.id = "assistant-accueil";
    case_.checked = state.meta?.ui?.accueil_assistant === true;
    case_.addEventListener("change", () => actions.reglerAccueil(case_.checked));
    const texte = document.createElement("span");
    texte.textContent = LIBELLES.reglage;
    boite.append(case_, texte);
    return boite;
  }

  let empreinteRendue = "";
  let corps = null;
  let case_ = null;

  /** Ce qui ne change pas : la barre, le champ de recherche, le réglage. Posé une fois. */
  function poserLeCadre(racine) {
    racine.dataset.arbre = "assistant";
    racine.innerHTML = "";
    racine.setAttribute("aria-label", "Conversations de l’Assistant");

    const barre = document.createElement("div");
    barre.className = "tree-toolbar";
    const nouvelle = document.createElement("button");
    nouvelle.type = "button";
    nouvelle.className = "ghost tree-add";
    nouvelle.id = "assistant-nouvelle";
    const ditNouvelle = document.createElement("span");
    ditNouvelle.textContent = LIBELLES.nouvelle;
    nouvelle.append(icone("plus"), ditNouvelle);
    nouvelle.addEventListener("click", () => actions.nouvelle());
    barre.appendChild(nouvelle);

    corps = document.createElement("div");
    corps.className = "assistant-listes";
    corps.setAttribute("aria-live", "polite");
    const boite = reglage();
    case_ = boite.querySelector("input");
    racine.append(barre, recherche(), corps, boite);
  }

  /** La colonne de gauche, à la place de l'arbre des projets. */
  function render() {
    const racine = $("project-tree");
    if (!racine) return;
    const neuf = racine.dataset.arbre !== "assistant" || !corps;
    if (neuf) poserLeCadre(racine);
    case_.checked = state.meta?.ui?.accueil_assistant === true;
    // Même règle que l'arbre des projets : on ne reconstruit que ce qui a
    // changé, sans quoi un clic tombé pendant un rendu se perdait.
    const vue = (x) => [x.session_id, x.slug, x.title || "", x.state || "", x.turns ?? "", x.attend_une_decision ? 1 : 0].join("~");
    const empreinte = JSON.stringify([
      S.assistantSessions(state).map(vue),
      S.assistantsDeProjet(state).map(vue),
      S.codeProjects(state).map((p) => [p.slug, p.title, !!p.archived]),
      state.repertoire,
    ]);
    if (neuf || empreinte !== empreinteRendue) {
      empreinteRendue = empreinte;
      corps.replaceChildren(...(state.repertoire?.texte ? reponses(state.repertoire) : listes()));
      return;
    }
    for (const b of corps.querySelectorAll(".session-btn")) {
      const active = !!b.dataset.session && b.dataset.session === state.sessionId;
      b.classList.toggle("active", active);
      if (active) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    }
  }

  /**
   * La navigation pendant la transition (A-3) : avec « Ouvrir l'Atelier sur
   * l'Assistant », l'Assistant passe en tête et « Code » devient « Projets ».
   */
  function renderNav(nav) {
    const accueil = state.meta?.ui?.accueil_assistant === true;
    const code = nav.querySelector('[data-view="code"]');
    const assistant = nav.querySelector('[data-view="assistant"]');
    // Le libellé est dans un `.nav-lib` quand le bouton porte une icône.
    const libelle = code?.querySelector?.(".nav-lib") || code;
    if (libelle) libelle.textContent = accueil ? "Projets" : "Code";
    if (typeof nav.insertBefore !== "function" || !assistant?.parentNode) return;
    if (accueil && assistant && nav.firstElementChild !== assistant) nav.insertBefore(assistant, nav.firstElementChild);
    if (!accueil && assistant && code && code.nextElementSibling !== assistant) code.after(assistant);
  }

  return { render, renderNav };
}

/**
 * Les gestes propres à l'Assistant : nouvelle conversation, réglage d'accueil.
 *
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {() => void} ctx.writeQuery
 * @param {object} ctx.api — `reglerAccueilAssistant`
 */
export function createAssistantActions(ctx) {
  const { state, render, writeQuery, api } = ctx;

  function nouvelle() {
    S.setError(state, "");
    S.setView(state, "assistant");
    S.setSessionId(state, null);
    S.setMessages(state, []);
    S.setPendingProjectSlug(state, null);
    writeQuery();
    render();
  }

  async function reglerAccueil(actif) {
    try {
      const etat = await api.reglerAccueilAssistant(actif);
      state.meta = { ...(state.meta || {}), ui: { ...(state.meta?.ui || {}), accueil_assistant: !!etat?.accueil_assistant } };
      S.setError(state, "");
    } catch (err) {
      S.setError(state, `Réglage non enregistré : ${err.message || err}`);
    }
    render();
  }

  return { nouvelle, reglerAccueil };
}
