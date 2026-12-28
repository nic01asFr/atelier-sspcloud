/**
 * La fiche d'un connecteur du registre, rangée en quatre onglets.
 *
 * Elle empilait quatre rangées de boutons, un tableau, la déclaration du panneau et les outils sur une même
 * page. Chaque onglet répond maintenant à une question :
 *   - Aperçu : est-il en marche, que fournit-il ? (infos, outils)
 *   - Accès : quels secrets a-t-il reçus, et comment en donner ou en renouveler ?
 *   - Panneau : que montre-t-il à côté de la conversation ? (bureaux, pages, échange de fichiers)
 *   - Réglages : changer son adresse, le supprimer.
 *
 * Aucune valeur de secret ne passe par ici : on ne montre que les noms des champs où un secret est rangé.
 */

import { estReserve } from "../ui/connecteur-reserve.js";

export const ONGLETS_CONNECTEUR = Object.freeze([
  { id: "apercu", libelle: "Aperçu" },
  { id: "acces", libelle: "Accès" },
  { id: "panneau", libelle: "Panneau" },
  { id: "reglages", libelle: "Réglages" },
]);

/** L'onglet ouvert pour ce connecteur ; un autre connecteur repart sur « Aperçu ». */
export function ongletConnecteur(state, idDuConnecteur) {
  const choix = state?.connecteurOnglet;
  if (!choix || choix.de !== idDuConnecteur) return "apercu";
  return ONGLETS_CONNECTEUR.some((o) => o.id === choix.onglet) ? choix.onglet : "apercu";
}

/**
 * Les champs où ce connecteur a reçu quelque chose : leurs noms seulement, jamais une valeur.
 *
 * @returns {{ bloc: "env" | "headers", noms: string[] }}
 */
export function champsAccordes(entry) {
  const cfg = entry?.config || {};
  const local = Boolean(cfg.command) || entry?.runtime === "stdio";
  const bloc = local ? "env" : "headers";
  const source = cfg[bloc];
  const noms = source && typeof source === "object" ? Object.keys(source).sort() : [];
  return { bloc, noms };
}

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function bouton(doc, libelle, classe, action, titre) {
  const b = el(doc, "button", classe, libelle);
  b.type = "button";
  if (titre) b.title = titre;
  b.addEventListener("click", action);
  return b;
}

/** L'onglet « Accès ». */
export function construireAcces({ entry, actions, doc = document }) {
  const s = el(doc, "section", "agent-section fiche-connecteur-acces");
  s.setAttribute("aria-labelledby", "fiche-acces-titre");
  const t = el(doc, "h3", "connectors-sub", "Secrets accordés");
  t.id = "fiche-acces-titre";
  s.appendChild(t);
  s.appendChild(
    el(
      doc,
      "p",
      "agent-note",
      "Un secret se donne par son nom : le connecteur en reçoit la valeur, les projets n'en voient qu'une référence, et ni le journal ni l'écran ne la montrent.",
    ),
  );
  const { bloc, noms } = champsAccordes(entry);
  const quoi = bloc === "env" ? "Variables" : "En-têtes";
  const aucun = bloc === "env" ? "aucune variable" : "aucun en-tête";
  if (noms.length) {
    const ul = el(doc, "ul", "fiche-acces-noms");
    for (const n of noms) {
      const li = el(doc, "li", "fiche-acces-nom");
      li.appendChild(el(doc, "code", "", n));
      li.appendChild(el(doc, "span", "agent-note", " valeur non affichée"));
      ul.appendChild(li);
    }
    s.appendChild(el(doc, "p", "fiche-acces-quoi", `${quoi} renseignés :`));
    s.appendChild(ul);
  } else {
    s.appendChild(el(doc, "p", "empty-hint", `Aucun secret accordé : ce connecteur n'a reçu ${aucun}.`));
  }
  const g = el(doc, "div", "agent-head-actions");
  g.appendChild(bouton(doc, "Accorder un secret", "primary btn-sm", () => actions.accorderSecret?.(entry)));
  g.appendChild(
    bouton(
      doc,
      "Renouveler le secret",
      "ghost btn-sm",
      () => actions.renouvelerSecret?.(entry),
      "Relit le fichier du secret déjà accordé et met la nouvelle valeur dans le connecteur.",
    ),
  );
  s.appendChild(g);
  s.appendChild(
    el(doc, "p", "agent-note", "Après un jeton renouvelé dans son fichier, « Renouveler le secret » met la copie du connecteur à jour."),
  );
  return s;
}

/** Qui reçoit ce connecteur : les agents des projets, ou les sessions Assistant et elles seules. */
function construireQuiSEnSert({ entry, actions, doc }) {
  const reserve = estReserve(entry);
  const s = el(doc, "div", "fiche-connecteur-qui");
  s.appendChild(el(doc, "h3", "connectors-sub", "Qui s'en sert"));
  s.appendChild(
    el(
      doc,
      "p",
      "agent-note",
      reserve
        ? "Réservé aux sessions Assistant, chacune leur tour : la main se libère dès qu'une session a fini de répondre, ou après deux minutes sans action. Aucun projet ne le reçoit, son secret reste dans la passerelle."
        : "Les agents des projets qui l'ont choisi ou qui héritent du pool, et l'Assistant.",
    ),
  );
  s.appendChild(
    bouton(doc, reserve ? "Ouvrir aux agents des projets" : "Réserver aux sessions Assistant", "ghost btn-sm", () =>
      actions.reserverConnecteur?.(entry, !reserve),
    ),
  );
  return s;
}

/** L'onglet « Réglages » : changer le connecteur sans le perdre, et la zone sensible. */
export function construireReglages({ entry, actions, avantSupprimer = null, doc = document }) {
  const s = el(doc, "section", "agent-section fiche-connecteur-reglages");
  s.setAttribute("aria-labelledby", "fiche-reglages-titre");
  const t = el(doc, "h3", "connectors-sub", "Adresse et déclaration");
  t.id = "fiche-reglages-titre";
  s.appendChild(t);
  s.appendChild(
    el(
      doc,
      "p",
      "agent-note",
      "Change l'adresse ou le transport d'un service distant sans supprimer le connecteur : ses secrets accordés et son état restent. Un secret accordé est envoyé à la nouvelle adresse : ne la changez que pour un hôte de confiance.",
    ),
  );
  s.appendChild(bouton(doc, "Modifier l'adresse ou la déclaration", "ghost btn-sm", () => actions.modifierConnecteur?.(entry)));

  s.appendChild(construireQuiSEnSert({ entry, actions, doc }));

  if (avantSupprimer) s.appendChild(avantSupprimer);

  const sensible = el(doc, "div", "fiche-zone-sensible");
  sensible.appendChild(el(doc, "h3", "connectors-sub", "Supprimer"));
  sensible.appendChild(
    el(doc, "p", "agent-note", "Retire le connecteur du pool : les projets qui l'héritaient ne le reçoivent plus. Désactiver suffit pour le mettre de côté."),
  );
  sensible.appendChild(bouton(doc, "Supprimer ce connecteur", "ghost btn-sm agent-profile-del", () => actions.supprimerConnecteur?.(entry)));
  s.appendChild(sensible);
  return s;
}
