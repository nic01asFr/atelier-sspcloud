/**
 * La gestion des profils d'outils, dans Connecteurs.
 *
 * Un profil choisit les connecteurs que la passerelle de l'Atelier propose à ses
 * clients ; un seul est actif à la fois. Ceux de l'organisation se lisent et
 * s'activent ; les siens se créent, se modifient, se suppriment.
 *
 * Ce module ne fait que dessiner : il reçoit des données lues et des gestes
 * (`actions`), n'appelle aucun réseau, et pose tout texte venu des données en
 * `textContent`. La limite d'outils (`tool_allowlist`) se règle ici par service,
 * par outil et par composition ; la logique est dans `profils-limite.js`.
 */

import { selectDAutorisation } from "./autorisations.js";
import { nomDuProfil } from "./profils.js";
import { compositionsPromues, libelleDeLOutil, outilsDuService, resumeDeLaLimite } from "./profils-limite.js";

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

function bouton(doc, libelle, classe, onClick, { desactive = false, titre = "" } = {}) {
  const b = el(doc, "button", classe, libelle);
  b.type = "button";
  if (titre) b.title = titre;
  if (desactive) b.disabled = true;
  b.addEventListener("click", () => {
    if (!b.disabled) onClick();
  });
  return b;
}

/** La clé d'un profil dans la sélection de la page : « profil:org:tout ». */
export const cleDeProfil = (kind, id) => `profil:${kind}:${id}`;
export const CLE_NOUVEAU_PROFIL = "profil:nouveau";

/** Les connecteurs qu'un profil peut retenir : ceux de l'organisation, puis les siens. */
export function connecteursDisponibles(catalog) {
  const out = [];
  for (const e of catalog?.org || []) out.push({ id: e.id, nom: e.name || e.id, portee: "org" });
  for (const e of catalog?.personal || []) out.push({ id: e.id, nom: e.name || e.id, portee: "registry" });
  return out;
}

/** Les noms des connecteurs d'un profil, dans l'ordre : ceux de l'organisation, puis les siens. */
export function connecteursDuProfil(profil, disponibles) {
  const nom = (id, portee) => disponibles.find((d) => d.id === id && d.portee === portee)?.nom || id;
  return [
    ...(profil.org_servers || []).map((id) => nom(id, "org")),
    ...(profil.registry_servers || []).map((id) => nom(id, "registry")),
  ];
}

/** Une ligne de la liste de gauche. */
export function ligneDeProfil({ profil, actif, selectionne, onSelect, doc = document }) {
  const li = el(doc, "li", "agent-card" + (selectionne ? " agent-card-selected" : ""));
  li.setAttribute("role", "button");
  li.tabIndex = 0;
  const choisir = () => onSelect();
  li.addEventListener("click", choisir);
  li.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    choisir();
  });
  if (selectionne) li.setAttribute("aria-current", "true");
  const tete = el(doc, "div", "agent-card-head");
  tete.appendChild(el(doc, "strong", "agent-card-name", nomDuProfil(profil)));
  if (actif) tete.appendChild(el(doc, "span", "mcp-badge mcp-badge-ok", "actif"));
  li.appendChild(tete);
  li.appendChild(el(doc, "div", "agent-card-meta", profil.kind === "org" ? "de l'organisation" : "le vôtre"));
  return li;
}

/** La ligne qui crée un profil. */
export function ligneNouveauProfil({ selectionne, onSelect, doc = document }) {
  const li = el(doc, "li", "agent-card" + (selectionne ? " agent-card-selected" : ""));
  li.setAttribute("role", "button");
  li.tabIndex = 0;
  li.addEventListener("click", onSelect);
  li.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    onSelect();
  });
  const tete = el(doc, "div", "agent-card-head");
  tete.appendChild(el(doc, "strong", "agent-card-name", "Nouveau profil"));
  li.appendChild(tete);
  li.appendChild(el(doc, "div", "agent-card-meta", "choisir les connecteurs proposés"));
  return li;
}

function message(doc, erreur, travail) {
  const zone = el(doc, "div", "reglages-etat");
  zone.setAttribute("aria-live", "polite");
  if (travail) zone.appendChild(el(doc, "p", "mcp-pool-travail", travail));
  if (erreur) zone.appendChild(el(doc, "p", "agent-form-error", erreur));
  return zone;
}

/**
 * La fiche d'un profil.
 * @param {object} p
 * @param {object} p.profil
 * @param {boolean} p.actif
 * @param {{ id: string, nom: string, portee: string }[]} p.disponibles
 * @param {{ activer: () => void, modifier: () => void, supprimer: () => void }} p.actions
 * @param {object[] | null} [p.outils] les outils par service (`GET /v1/mcp/tools`), pour dire ce que la limite laisse
 */
export function ficheDeProfil({ profil, actif, disponibles, actions, outils = null, erreur = "", travail = "", doc = document }) {
  const racine = el(doc, "div", "profil-fiche");
  const tete = el(doc, "header", "agent-detail-head");
  tete.appendChild(el(doc, "h2", "connectors-title", nomDuProfil(profil)));
  const marques = [profil.kind === "org" ? "Profil de l'organisation" : "Votre profil"];
  if (actif) marques.push("actif");
  tete.appendChild(el(doc, "p", "connectors-lead", marques.join(" · ")));
  if (profil.description) tete.appendChild(el(doc, "p", "connectors-lead", profil.description));
  racine.appendChild(tete);
  racine.appendChild(message(doc, erreur, travail));

  const sec = el(doc, "section", "agent-section");
  sec.appendChild(el(doc, "h3", "connectors-sub", "Connecteurs proposés"));
  const noms = connecteursDuProfil(profil, disponibles);
  if (!noms.length) {
    sec.appendChild(el(doc, "p", "empty-hint", "Aucun connecteur : ce profil ne propose que l'accès aux outils."));
  } else {
    const ul = el(doc, "ul", "profil-connecteurs");
    for (const n of noms) ul.appendChild(el(doc, "li", "", n));
    sec.appendChild(ul);
  }
  const limite = (profil.tool_allowlist || []).length;
  const resume = Array.isArray(outils) && outils.length ? resumeDeLaLimite(profil, disponibles, outils) : null;
  if (limite && resume) {
    sec.appendChild(el(doc, "p", "reglages-aide", "Limite d'outils : seuls les outils cochés sont proposés."));
    const ul = el(doc, "ul", "profil-resume");
    for (const s of resume.services) ul.appendChild(el(doc, "li", "", `${s.nom} : ${s.propose} sur ${s.total}`));
    if (resume.compositions.total) ul.appendChild(el(doc, "li", "", `Compositions : ${resume.compositions.propose} sur ${resume.compositions.total}`));
    sec.appendChild(ul);
  } else if (limite) {
    sec.appendChild(el(doc, "p", "reglages-aide", `Limité à ${limite} outil${limite > 1 ? "s" : ""} précis parmi ces connecteurs.`));
  } else if (Array.isArray(outils) && outils.length) {
    sec.appendChild(el(doc, "p", "reglages-aide", "Tous les outils de ces connecteurs et toutes les compositions sont proposés."));
  }
  const reglees = Object.values(profil.autorisations || {});
  if (reglees.length) {
    const libres = reglees.filter((v) => v === "libre").length;
    sec.appendChild(el(doc, "p", "reglages-aide", `Sans demander : ${libres} réglage(s). À demander : ${reglees.length - libres}.`));
  }
  racine.appendChild(sec);

  const gestes = el(doc, "div", "profil-gestes");
  gestes.appendChild(
    bouton(doc, actif ? "Profil actif" : "Activer ce profil", "primary", actions.activer, {
      desactive: actif || !!travail,
      titre: actif ? "C'est le profil que la passerelle applique" : "La passerelle propose alors ces connecteurs à ses clients",
    }),
  );
  if (profil.kind === "custom") {
    gestes.appendChild(bouton(doc, "Modifier", "ghost", actions.modifier, { desactive: !!travail }));
    gestes.appendChild(bouton(doc, "Supprimer", "ghost ctx-danger", actions.supprimer, { desactive: !!travail }));
  }
  racine.appendChild(gestes);
  racine.appendChild(
    el(
      doc,
      "p",
      "reglages-aide",
      "« Activer » règle le profil de l'interface, pas celui des clients distants. Un agent reçoit ce profil " +
        "par sa définition (profils).",
    ),
  );
  return racine;
}

/**
 * Le formulaire de création ou de modification.
 * @param {object} p
 * @param {{ nom: string, description: string, choisis: Set<string>, outils?: Set<string> | null }} p.valeurs — choisis : « org:<id> » ou « registry:<id> » ; outils : les outils cochés (`null` = aucune limite)
 * @param {{ changer: (champ: string, valeur: string) => void, basculer: (cle: string) => void, basculerOutil?: (nom: string) => void, reglerService?: (noms: string[], coche: boolean) => void, enregistrer: () => void, annuler: () => void }} p.actions
 *   `basculer`, `basculerOutil` et `reglerService` règlent `valeurs` ; l'écran se relit ensuite dans `valeurs`
 * @param {object[] | null} [p.outils] les outils par service (`GET /v1/mcp/tools`) ; `null` = non lus, la limite actuelle est conservée
 */
export function formulaireDeProfil({ nouveau, valeurs, disponibles, actions, outils = null, erreur = "", travail = "", doc = document }) {
  const form = el(doc, "form", "profil-form");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    actions.enregistrer();
  });
  const tete = el(doc, "header", "agent-detail-head");
  tete.appendChild(el(doc, "h2", "connectors-title", nouveau ? "Nouveau profil" : "Modifier le profil"));
  tete.appendChild(
    el(doc, "p", "connectors-lead", "Un profil choisit les connecteurs que la passerelle propose à ses clients. Un seul est actif à la fois."),
  );
  form.appendChild(tete);
  form.appendChild(message(doc, erreur, travail));

  const champ = (id, libelle, controle) => {
    const ligne = el(doc, "div", "profil-champ");
    const e = el(doc, "label", "", libelle);
    e.setAttribute("for", id);
    controle.id = id;
    ligne.appendChild(e);
    ligne.appendChild(controle);
    return ligne;
  };
  const nom = el(doc, "input");
  nom.type = "text";
  nom.value = valeurs.nom;
  nom.required = true;
  nom.addEventListener("input", () => actions.changer("nom", nom.value));
  form.appendChild(champ("profil-nom", "Nom", nom));
  const desc = el(doc, "textarea");
  desc.value = valeurs.description;
  desc.rows = 2;
  desc.addEventListener("input", () => actions.changer("description", desc.value));
  form.appendChild(champ("profil-description", "À quoi il sert", desc));

  const lus = Array.isArray(outils) && outils.length > 0;
  const registre = []; // les cases d'outils : { entree, nom }
  const comptes = []; // les « n sur m » : { entree, noms }
  const blocs = []; // le bloc d'outils d'un connecteur : { entree, cle }
  const etat = el(doc, "p", "profil-limite-etat");
  etat.setAttribute("role", "status");
  const coche = (nom) => !valeurs.outils || valeurs.outils.has(nom);
  /** Relit `valeurs` : les cases, les comptes, les blocs visibles, l'état de la limite. */
  const rafraichir = () => {
    for (const r of registre) r.entree.checked = coche(r.nom);
    for (const c of comptes) c.entree.textContent = `${c.noms.filter(coche).length} sur ${c.noms.length}`;
    for (const b of blocs) b.entree.hidden = !valeurs.choisis.has(b.cle);
    etat.textContent = valeurs.outils
      ? "Limite active : seuls les outils cochés sont proposés. Un outil ajouté plus tard ne l'est qu'une fois coché."
      : "Aucune limite : tous les outils de ces connecteurs et toutes les compositions sont proposés. Décochez un outil pour en limiter la liste.";
  };
  /** « Demander ou exécuter » pour une clé : un service, ou un outil. */
  const autorisation = (cle, etiquette, defaut) =>
    selectDAutorisation({ valeur: valeurs.autorisations?.[cle] || "", defaut, etiquette, onChoix: (v) => actions.autoriser?.(cle, v), doc });
  /** Une case d'outil, liée à `actions.basculerOutil`. */
  const caseOutil = (t) => {
    const ligne = el(doc, "label", "profil-case profil-outil");
    const c = el(doc, "input");
    c.type = "checkbox";
    c.dataset.outil = t.name;
    c.addEventListener("change", () => {
      actions.basculerOutil?.(t.name);
      rafraichir();
    });
    registre.push({ entree: c, nom: t.name });
    ligne.appendChild(c);
    ligne.appendChild(el(doc, "span", "", libelleDeLOutil(t)));
    if (t.description) ligne.title = t.description;
    const rang = el(doc, "div", "autorisation-ligne");
    rang.appendChild(ligne);
    rang.appendChild(autorisation(t.name, libelleDeLOutil(t), "Comme le service"));
    return rang;
  };
  /** Les boutons « Tout cocher » / « Tout décocher » d'un ensemble d'outils. */
  const toutCocher = (noms) => {
    const gestes = el(doc, "div", "profil-outils-gestes");
    for (const [libelle, valeur] of [["Tout cocher", true], ["Tout décocher", false]]) {
      gestes.appendChild(
        bouton(doc, libelle, "ghost", () => {
          actions.reglerService?.(noms, valeur);
          rafraichir();
        }),
      );
    }
    return gestes;
  };

  const groupe = el(doc, "fieldset", "profil-choix");
  groupe.appendChild(el(doc, "legend", "connectors-sub", "Connecteurs proposés"));
  if (!disponibles.length) groupe.appendChild(el(doc, "p", "empty-hint", "Aucun connecteur branché pour l'instant."));
  for (const d of disponibles) {
    const cle = `${d.portee}:${d.id}`;
    const service = el(doc, "div", "profil-service");
    const ligne = el(doc, "label", "profil-case");
    const c = el(doc, "input");
    c.type = "checkbox";
    c.checked = valeurs.choisis.has(cle);
    c.addEventListener("change", () => {
      actions.basculer(cle);
      rafraichir();
    });
    ligne.appendChild(c);
    ligne.appendChild(el(doc, "span", "", d.nom));
    const rang = el(doc, "div", "autorisation-ligne");
    rang.appendChild(ligne);
    rang.appendChild(autorisation(d.id, d.nom, "Par défaut"));
    service.appendChild(rang);
    const fiches = lus ? outilsDuService(d, outils) : [];
    if (fiches.length) {
      const bloc = el(doc, "details", "profil-outils");
      bloc.dataset.service = cle;
      const resume = el(doc, "summary", "", "Outils : ");
      const compte = el(doc, "span", "profil-compte");
      resume.appendChild(compte);
      comptes.push({ entree: compte, noms: fiches.map((t) => t.name) });
      bloc.appendChild(resume);
      bloc.appendChild(toutCocher(fiches.map((t) => t.name)));
      for (const t of fiches) bloc.appendChild(caseOutil(t));
      blocs.push({ entree: bloc, cle });
      service.appendChild(bloc);
    }
    groupe.appendChild(service);
  }
  form.appendChild(groupe);

  if (lus) {
    const promues = compositionsPromues(outils);
    if (promues.length) {
      const compos = el(doc, "fieldset", "profil-choix");
      compos.appendChild(el(doc, "legend", "connectors-sub", "Compositions proposées"));
      const compte = el(doc, "p", "reglages-aide");
      compte.appendChild(el(doc, "span", "profil-compte"));
      comptes.push({ entree: compte.children[0], noms: promues.map((t) => t.name) });
      compos.appendChild(compte);
      compos.appendChild(toutCocher(promues.map((t) => t.name)));
      for (const t of promues) compos.appendChild(caseOutil(t));
      form.appendChild(compos);
    }
    form.appendChild(etat);
    rafraichir();
  } else if (!nouveau) {
    form.appendChild(el(doc, "p", "reglages-aide", "Les outils ne sont pas lus : la limite actuelle est conservée telle quelle."));
  }

  const gestes = el(doc, "div", "profil-gestes");
  const ok = el(doc, "button", "primary", nouveau ? "Créer le profil" : "Enregistrer");
  ok.type = "submit";
  ok.disabled = !!travail;
  gestes.appendChild(ok);
  gestes.appendChild(bouton(doc, "Annuler", "ghost", actions.annuler, { desactive: !!travail }));
  form.appendChild(gestes);
  return form;
}
