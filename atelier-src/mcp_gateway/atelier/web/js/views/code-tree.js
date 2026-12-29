/** Vue Code — arbre projets / sessions. */

import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { agentDe, cleDeLAgent, rangerParAgent, resumeDeLAgent, titreSousLAgent } from "../ui/agents-du-projet.js";
import { ligneDAssistant, NOM_DE_LA_LIGNE, precisionDeLAssistant } from "../ui/assistant-du-projet.js";
import { showContextMenu } from "../ui/context-menu.js";
import { icone } from "../ui/icones.js";
import { openModal } from "../ui/modal.js";
import { creerSuivi } from "./suivi-atelier.js";

/**
 * Ce que l'arbre montre, réduit à une chaîne : deux rendus de même empreinte
 * donnent le même arbre, au détail près de la ligne active.
 *
 * L'arbre était reconstruit à chaque rendu — et un tour en cours en déclenche
 * des centaines, la veille de la liste un toutes les quinze secondes. Un clic
 * qui tombait entre l'appui et le relâchement d'une reconstruction était
 * perdu : le bouton pressé n'existait plus au relâchement. Le survol et le
 * focus clavier sautaient de même.
 */
export function empreinteDeLArbre(state, projets, orphelines, sessionsDe, assistantDe = () => null) {
  const lignes = [
    state.montrerArchives ? "A" : "",
    state.editingProjectSlug || "",
    state.editingSessionId || "",
    state.ficheProjet || "",
    [...state.expandedSlugs].sort().join(","),
  ];
  const session = (x) =>
    [x.session_id, x.title || "", x.state || "", x.turns ?? "", x.attend_une_decision ? 1 : 0, x.lance_par || ""].join("~");
  for (const p of projets) {
    lignes.push(["P", p.slug, p.title || "", p.archived ? 1 : 0, p.systeme ? 1 : 0, p.path || ""].join("~"));
    if (!state.expandedSlugs.has(p.slug)) continue;
    for (const a of state.agentsDeclares || []) {
      if (a.projet === p.slug) lignes.push(["A", a.id, a.nom, a.actif ? 1 : 0, a.horaire || ""].join("~"));
    }
    const assistant = assistantDe(p.slug);
    if (assistant) lignes.push("AP" + session(assistant));
    for (const x of sessionsDe(p.slug)) lignes.push(session(x));
  }
  for (const x of orphelines) lignes.push("O" + session(x));
  return lignes.join("|");
}

/** Ce qu'on peut faire de l'Assistant d'un projet, une fois ouvert. */
export function menuDeLAssistant(session, actions) {
  return [
    { label: "Nouvelle conversation (range l'actuelle)", action: () => actions.ouvrirAssistant(session.slug, { neuve: true }) },
    { label: "Copier l'id", action: () => actions.copySessionId(session.session_id) },
    { label: "Ranger", action: () => actions.archiveSession(session.session_id) },
  ];
}

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {() => void} ctx.writeQuery
 * @param {object} ctx.actions — handlers sessions/projets
 */
export function createCodeTreeView(ctx) {
  const { state, render, writeQuery, actions } = ctx;
  // Le suivi de l'Atelier a son propre état (ouvert, lu) : il redessine l'arbre de force.
  const suivi = creerSuivi({
    actions,
    rerender: () => renderProjectTree({ forcer: true }),
    ouvrirFenetre: (fenetre) => openModal(state, fenetre),
  });

  // Contrat de pastilles commun : au repos / en reponse / en erreur. Le texte
  // vient de la même table que la ligne de dessous, pour qu'ils ne se
  // contredisent jamais.
  function sessionTone(session) {
    // Attendre une autorisation n'est pas répondre : l'agent est arrêté
    // jusqu'à ce qu'on vienne. Cela se voit d'abord, avant tout état.
    if (session?.attend_une_decision) {
      return ["warn", session?.en_attente_de ? "en attente de vous" : "autorisation demandée"];
    }
    const dit = S.etatLisible(session?.state) || "au repos";
    switch (session?.state) {
      case "running":
        return ["busy", dit];
      case "failed":
      case "timeout":
        return ["err", dit];
      case "interrupted":
        return ["warn", dit];
      case "archived":
      case "created":
        return ["off", dit];
      default:
        return ["ok", dit];
    }
  }

  function renderSessionRow(s, project, titre = S.sessionLabel(s)) {
    const li = document.createElement("li");
    li.className = "session-row";

    // Renommage inline : le champ remplace la ligne, comme pour un projet.
    if (state.editingSessionId === s.session_id) {
      const champ = document.createElement("input");
      champ.type = "text";
      champ.className = "project-title-edit session-title-edit";
      champ.value = S.sessionLabel(s);
      champ.setAttribute("aria-label", "Titre de la conversation");
      let clos = false;
      const valider = () => {
        if (clos) return;
        clos = true;
        actions.commitRenameSession(s, champ.value);
      };
      champ.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          valider();
        } else if (e.key === "Escape") {
          e.preventDefault();
          clos = true;
          actions.cancelRenameSession();
        }
      });
      champ.addEventListener("blur", valider);
      queueMicrotask(() => {
        champ.focus();
        champ.select();
      });
      li.appendChild(champ);
      return li;
    }

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "session-btn";
    btn.dataset.session = s.session_id;
    btn.classList.toggle("active", s.session_id === state.sessionId);
    if (s.session_id === state.sessionId) btn.setAttribute("aria-current", "true");

    const titleRow = document.createElement("span");
    titleRow.className = "session-title-row";
    const [tone, toneLabel] = sessionTone(s);
    const dot = document.createElement("span");
    dot.className = `status-dot status-dot-${tone}`;
    dot.title = toneLabel;
    dot.setAttribute("aria-label", toneLabel);
    const titleSpan = document.createElement("span");
    titleSpan.className = "session-title";
    titleSpan.textContent = titre;
    titleRow.appendChild(dot);
    titleRow.appendChild(titleSpan);

    const metaSpan = document.createElement("span");
    metaSpan.className = "meta";
    metaSpan.textContent = S.sessionMetaLine(s);

    btn.appendChild(titleRow);
    btn.appendChild(metaSpan);
    // Le titre complet au survol : la ligne le tronque.
    btn.title = `${titre}
${project?.title || s.slug} · ${S.sessionMetaLine(s)}`;
    btn.addEventListener("click", () => {
      S.setSlug(state, project?.slug || s.slug);
      actions.selectSession(s.session_id);
    });
    btn.addEventListener("dblclick", (e) => {
      e.preventDefault();
      actions.startRenameSession(s);
    });
    btn.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      openSessionMenu(e.clientX, e.clientY, s, project);
    });

    const menuBtn = document.createElement("button");
    menuBtn.type = "button";
    menuBtn.className = "ghost session-menu-btn icon-btn";
    menuBtn.appendChild(icone("points"));
    menuBtn.title = "Actions de la conversation";
    menuBtn.setAttribute("aria-label", `Actions de la conversation « ${titre} »`);
    menuBtn.setAttribute("aria-haspopup", "menu");
    menuBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const rect = menuBtn.getBoundingClientRect();
      openSessionMenu(rect.right, rect.bottom, s, project);
    });

    li.appendChild(btn);
    li.appendChild(menuBtn);
    return li;
  }

  /** Le bouton qui déplie un projet ou un agent ; `cle` est ce que retient `expandedSlugs`. */
  function boutonChevron(cle, nom) {
    const deplie = state.expandedSlugs.has(cle);
    const chevron = document.createElement("button");
    chevron.type = "button";
    chevron.className = "chevron icon-btn";
    chevron.dataset.cle = cle;
    chevron.appendChild(icone("chevron-droite"));
    chevron.setAttribute("aria-expanded", deplie ? "true" : "false");
    chevron.setAttribute("aria-label", `${deplie ? "Replier" : "Déplier"} ${nom}`);
    chevron.addEventListener("click", (e) => {
      S.toggleExpanded(state, cle);
      renderProjectTree();
      // Le bouton a été reconstruit : au clavier (un clic sans pointeur a
      // `detail` à 0), le focus le suit ; à la souris, on ne l'impose pas.
      if (e.detail !== 0) return;
      for (const b of $("project-tree")?.querySelectorAll(".chevron") || []) {
        if (b.dataset.cle === cle) b.focus();
      }
    });
    return chevron;
  }

  /** Un agent déclaré sous son projet : son icône, son nom, et ses conversations quand on le déplie. */
  function renderAgentBlock(agent, project) {
    const cle = cleDeLAgent(project.slug, agent.id);
    const bloc = document.createElement("div");
    bloc.className = "agent-block";

    const tete = document.createElement("div");
    tete.className = "agent-head";
    const titre = document.createElement("button");
    titre.type = "button";
    titre.className = "project-title agent-title";
    const nom = document.createElement("span");
    nom.className = "project-title-texte";
    nom.textContent = agent.nom;
    titre.append(icone("agent", "project-icone"), nom);
    const resume = resumeDeLAgent(agent);
    titre.title = [`Agent ${agent.nom}`, agent.description, resume].filter(Boolean).join("\n");
    titre.setAttribute("aria-label", `Agent ${agent.nom}, ${resume}`);
    titre.addEventListener("click", () => {
      if (agent.declare) actions.ouvrirAgent(agent.id);
      else {
        S.toggleExpanded(state, cle);
        renderProjectTree();
      }
    });
    // Replié, il dit quand même qu'une de ses conversations attend ou travaille.
    const parlante = agent.sessions.find((s) => s.attend_une_decision) || agent.sessions.find((s) => s.state === "running");
    if (parlante && !state.expandedSlugs.has(cle)) {
      const [ton, libelle] = sessionTone(parlante);
      const point = document.createElement("span");
      point.className = `status-dot status-dot-${ton}`;
      titre.appendChild(point);
      titre.title += `\n${libelle}`;
      titre.setAttribute("aria-label", `Agent ${agent.nom}, ${libelle}, ${resume}`);
    }
    tete.append(boutonChevron(cle, `l'agent ${agent.nom}`), titre);
    if (agent.declare) {
      const plus = document.createElement("button");
      plus.type = "button";
      plus.className = "ghost project-new icon-btn";
      plus.appendChild(icone("plus"));
      plus.title = `Nouvelle conversation avec ${agent.nom}`;
      plus.setAttribute("aria-label", plus.title);
      plus.addEventListener("click", () => actions.solliciterAgent(agent));
      tete.appendChild(plus);
    }
    bloc.appendChild(tete);

    if (state.expandedSlugs.has(cle)) {
      const ul = document.createElement("ul");
      ul.className = "session-list";
      ul.setAttribute("aria-label", `Conversations de l'agent ${agent.nom}`);
      for (const s of agent.sessions) ul.appendChild(renderSessionRow(s, project, titreSousLAgent(s, agent)));
      if (!agent.sessions.length) ul.appendChild(ligneVide());
      bloc.appendChild(ul);
    }
    return bloc;
  }

  function ligneVide() {
    const li = document.createElement("li");
    li.className = "session-empty";
    li.textContent = "Aucune conversation";
    return li;
  }

  /** La première ligne du projet : son Assistant, à ouvrir ou à reprendre. */
  function renderAssistantDuProjet(project) {
    const s = S.assistantDuProjet(state, project.slug);
    const ul = document.createElement("ul");
    ul.className = "session-list liste-assistant";
    ul.setAttribute("aria-label", `Assistant du projet ${project.title || project.slug}`);
    ul.appendChild(
      ligneDAssistant({
        nom: NOM_DE_LA_LIGNE,
        precision: precisionDeLAssistant(s),
        ton: s ? sessionTone(s) : null,
        sessionId: s?.session_id || "",
        active: !!s && s.session_id === state.sessionId,
        ouvrir: () => actions.ouvrirAssistant(project.slug),
        menu: s
          ? {
              libelle: `Actions de l'Assistant du projet ${project.title || project.slug}`,
              montrer: (x, y) => showContextMenu(state, x, y, menuDeLAssistant(s, actions)),
            }
          : undefined,
      }),
    );
    return ul;
  }

  function renderProjectBlock(project) {
    const block = document.createElement("div");
    block.className = "project-block";
    block.dataset.slug = project.slug;

    const head = document.createElement("div");
    head.className = "project-head";
    const expanded = state.expandedSlugs.has(project.slug);

    const chevron = boutonChevron(project.slug, project.title || project.slug);

    // Renommage inline : un seul geste, a la creation comme plus tard.
    const enEdition = state.editingProjectSlug === project.slug;
    let titleBtn;
    if (enEdition) {
      titleBtn = document.createElement("input");
      titleBtn.type = "text";
      titleBtn.className = "project-title-edit";
      titleBtn.value = project.title || project.slug;
      titleBtn.setAttribute("aria-label", "Nom du projet");
      let clos = false;
      const valider = () => {
        if (clos) return;
        clos = true;
        actions.commitRenameProject(project, titleBtn.value);
      };
      titleBtn.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          valider();
        } else if (e.key === "Escape") {
          e.preventDefault();
          clos = true;
          actions.cancelRenameProject();
        }
      });
      titleBtn.addEventListener("blur", valider);
      titleBtn.addEventListener("click", (e) => e.stopPropagation());
      queueMicrotask(() => {
        titleBtn.focus();
        titleBtn.select();
      });
    } else {
      titleBtn = document.createElement("button");
      titleBtn.type = "button";
      titleBtn.className = "project-title";
      const range = project.archived ? " · rangé" : project.systeme ? " · Atelier" : "";
      // Le nom passe en texte, jamais en HTML : un projet nommé « <img …> »
      // s'interprétait dans la barre latérale.
      const nom = document.createElement("span");
      nom.className = "project-title-texte";
      nom.textContent = `${project.title || project.slug}${range}`;
      titleBtn.append(icone("dossier", "project-icone"), nom);
      titleBtn.title = `${project.title || project.slug}
${project.path} (${project.slug})`;
      titleBtn.classList.toggle("project-archived", !!project.archived);
      titleBtn.classList.toggle("project-systeme", !!project.systeme);
      // La fiche ouverte marque son projet : où l'on est se voit dans l'arbre.
      const surLaFiche = state.ficheProjet === project.slug && !state.sessionId;
      titleBtn.classList.toggle("active", surLaFiche);
      if (surLaFiche) titleBtn.setAttribute("aria-current", "page");
      // Un clic sur le nom d'un projet ouvre sa fiche : le projet est l'objet central.
      titleBtn.addEventListener("click", () => actions.ouvrirFiche(project.slug));
      titleBtn.addEventListener("dblclick", (e) => {
        e.preventDefault();
        actions.startRenameProject(project);
      });
      titleBtn.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        openProjectMenu(e.clientX, e.clientY, project);
      });
    }

    const newSession = document.createElement("button");
    newSession.type = "button";
    newSession.className = "ghost project-new icon-btn";
    newSession.appendChild(icone("plus"));
    newSession.title = "Nouvelle conversation";
    newSession.setAttribute("aria-label", `Nouvelle conversation dans ${project.title || project.slug}`);
    newSession.addEventListener("click", () => actions.newSessionForSlug(project.slug));

    // Le menu du projet, au clavier et au toucher : le clic droit n'est pas le seul chemin.
    const plus = document.createElement("button");
    plus.type = "button";
    plus.className = "ghost project-menu-btn icon-btn";
    plus.appendChild(icone("points"));
    plus.title = "Plus d'actions";
    plus.setAttribute("aria-label", `Plus d'actions pour ${project.title || project.slug}`);
    plus.setAttribute("aria-haspopup", "menu");
    plus.addEventListener("click", () => {
      const r = plus.getBoundingClientRect();
      openProjectMenu(r.left, r.bottom, project);
    });

    head.appendChild(chevron);
    head.appendChild(titleBtn);
    head.appendChild(newSession);
    head.appendChild(plus);
    block.appendChild(head);

    if (expanded && !project.archived) block.appendChild(renderAssistantDuProjet(project));
    if (expanded && project.systeme) block.appendChild(suivi.bloc(project));

    if (expanded) {
      const { agents, conversations } = rangerParAgent(
        state.agentsDeclares,
        S.sessionsForSlug(state, project.slug),
        project.slug,
      );
      for (const agent of agents) block.appendChild(renderAgentBlock(agent, project));
      if (conversations.length || !agents.length) {
        const ul = document.createElement("ul");
        ul.className = "session-list";
        for (const s of conversations) ul.appendChild(renderSessionRow(s, project));
        if (!conversations.length) ul.appendChild(ligneVide());
        block.appendChild(ul);
      }
    }
    return block;
  }

  function openSessionMenu(x, y, session, project) {
    const slug = project?.slug || session.slug;
    showContextMenu(state, x, y, [
      {
        label: "Ouvrir dans VS Code",
        action: () => actions.openVscode(slug, session.session_id),
      },
      { label: "Renommer", action: () => actions.startRenameSession(session) },
      {
        label: "Copier l'id",
        action: () => actions.copySessionId(session.session_id),
      },
      { label: "Archiver", action: () => actions.archiveSession(session.session_id) },
      {
        label: "Supprimer",
        danger: true,
        action: () => actions.deleteSession(session.session_id),
      },
    ]);
  }

  function openProjectMenu(x, y, project) {
    showContextMenu(state, x, y, [
      { label: "Ouvrir la fiche du projet", action: () => actions.ouvrirFiche(project.slug) },
      {
        label: "Nouvelle conversation",
        action: () => actions.newSessionForSlug(project.slug),
      },
      {
        label: "Ouvrir VS Code (dossier)",
        action: () => actions.openVscode(project.slug, null),
      },
      { label: "Renommer le projet", action: () => actions.startRenameProject(project) },
      project.systeme
        ? { label: "Ne plus traiter comme l'Atelier", action: () => actions.designerSysteme(project, false) }
        : { label: "C'est le projet de l'Atelier", action: () => actions.designerSysteme(project, true) },
      project.archived
        ? { label: "Ressortir le projet", action: () => actions.archiveProject(project, false) }
        : { label: "Ranger le projet", action: () => actions.archiveProject(project, true) },
      {
        label: "Supprimer le projet",
        danger: true,
        action: () => actions.deleteProject(project),
      },
    ]);
  }

  let empreinteRendue = "";
  let derniereOuverte = null;

  /** Ouvrir la conversation d'un agent déplie cet agent, une fois : on peut le replier ensuite. */
  function deplierLAgentOuvert() {
    if (state.sessionId === derniereOuverte) return;
    const ouverte = (state.sessions || []).find((s) => s.session_id === state.sessionId);
    if (state.sessionId && !ouverte) return; // pas encore dans la liste
    derniereOuverte = state.sessionId;
    const ident = agentDe(ouverte);
    if (ident) S.ensureExpanded(state, cleDeLAgent(ouverte.slug, ident));
  }

  /** Ne touche que la ligne active : le reste de l'arbre n'a pas bougé. */
  function marquerActive(root) {
    for (const b of root.querySelectorAll(".session-btn")) {
      const active = b.dataset.session === state.sessionId;
      b.classList.toggle("active", active);
      if (active) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    }
  }

  function renderProjectTree({ forcer = false } = {}) {
    const root = $("project-tree");
    if (!root) return;
    deplierLAgentOuvert();
    const projetsVus = S.codeProjects(state);
    const orphelinesVues = S.orphanCodeSessions(state);
    const empreinte = empreinteDeLArbre(state, projetsVus, orphelinesVues, (slug) =>
      S.sessionsForSlug(state, slug),
      (slug) => S.assistantDuProjet(state, slug),
    );
    if (!forcer && empreinte === empreinteRendue && root.dataset.arbre === "code") {
      marquerActive(root);
      return;
    }
    empreinteRendue = empreinte;
    root.dataset.arbre = "code";
    root.innerHTML = "";
    // La colonne est la même que celle de l'Assistant, qui la renomme : sans
    // ceci, elle gardait « Conversations de l'Assistant » en revenant en Code.
    root.setAttribute("aria-label", "Projets et conversations");

    const headerRow = document.createElement("div");
    headerRow.className = "tree-toolbar";
    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "ghost tree-add";
    const ajout = document.createElement("span");
    ajout.textContent = "Nouveau projet";
    addBtn.append(icone("plus"), ajout);
    addBtn.title = "Créer un projet code";
    addBtn.addEventListener("click", () => actions.newProject());
    headerRow.appendChild(addBtn);

    // Ranger ne doit pas vouloir dire perdre : sans ce bouton, un projet rangé
    // — et toutes ses conversations avec lui — disparaissait de l'écran sans
    // aucun moyen de le revoir. Douze projets et cinq conversations étaient
    // dans ce cas.
    const archives = document.createElement("button");
    archives.type = "button";
    archives.className = "ghost tree-archives";
    archives.textContent = state.montrerArchives ? "Masquer les rangés" : "Rangés";
    archives.title = state.montrerArchives
      ? "Ne plus afficher les projets et conversations rangés"
      : "Afficher aussi les projets et conversations rangés";
    archives.setAttribute("aria-pressed", state.montrerArchives ? "true" : "false");
    archives.addEventListener("click", () => actions.basculerArchives());
    headerRow.appendChild(archives);
    root.appendChild(headerRow);

    const projects = S.codeProjects(state);
    for (const project of projects) {
      root.appendChild(renderProjectBlock(project));
    }

    const orphans = S.orphanCodeSessions(state);
    if (orphans.length) {
      const orphanBlock = document.createElement("div");
      orphanBlock.className = "project-block orphan-block";
      const orphanHead = document.createElement("div");
      orphanHead.className = "orphan-head";
      orphanHead.textContent = "Conversations sans projet";
      orphanBlock.appendChild(orphanHead);
      const ul = document.createElement("ul");
      ul.className = "session-list";
      for (const s of orphans) {
        ul.appendChild(renderSessionRow(s, null));
      }
      orphanBlock.appendChild(ul);
      root.appendChild(orphanBlock);
    }

    if (!projects.length && !orphans.length) {
      const empty = document.createElement("p");
      empty.className = "tree-empty";
      empty.textContent = state.montrerArchives
        ? "Aucun projet, même rangé."
        : "Aucun projet — créez le premier.";
      root.appendChild(empty);
    }
  }

  return { renderProjectTree };
}
