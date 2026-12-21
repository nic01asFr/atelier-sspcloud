/**
 * « Lancer un agent » : donner une mission à un agent de code, dans un projet, depuis la vue Agents.
 *
 * C'est la porte de la personne vers la commande `atelier_lancer_agent`, la même que l'Assistant
 * emploie : elle est engageante (l'agent travaille dans le projet), donc le geste a deux temps.
 * Le formulaire recueille la mission et les réglages ; l'Atelier répond par un aperçu (le mode retenu,
 * la durée, la branche, les avertissements) ; rien ne part avant « Lancer l'agent ».
 *
 * Fonctions pures : le DOM et le service sont donnés.
 */

import { libelleMode } from "./mode-processus.js";

/** Les durées proposées, en minutes ; le service plafonne à 30. */
export const DUREES = Object.freeze([5, 15, 30]);
export const DUREE_PAR_DEFAUT = 15;

/** Les modes qu'un agent lancé peut recevoir. `bypassPermissions` n'est jamais demandé ici : le service le refuse. */
export const MODES_DU_LANCEMENT = Object.freeze(["plan", "default", "acceptEdits"]);

const AIDES_DES_MODES = {
  plan: "il lit et propose, il ne modifie rien",
  default: "ses gestes sont soumis à autorisation",
  acceptEdits: "il modifie les fichiers seul, demande pour le reste",
};

/** « agent/refaire-la-page-d-accueil » : le sujet de la mission en nom de branche (3 à 120 caractères permis). */
export function brancheDeLaMission(message) {
  const sujet = String(message || "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .split("-")
    .filter(Boolean)
    .slice(0, 5)
    .join("-")
    .slice(0, 40)
    .replace(/-+$/, "");
  return `agent/${sujet || "mission"}`;
}

/**
 * Les champs de la fenêtre.
 *
 * @param {{ slug: string, title?: string }[]} projets
 * @param {string} [projetCourant] le projet qu'on regarde, proposé d'abord
 * @param {{ modeDuProjet?: string }} [options]
 */
export function champsDuLancement(projets, projetCourant = "", { modeDuProjet = "" } = {}) {
  const liste = Array.isArray(projets) ? projets : [];
  return [
    {
      name: "projet",
      label: "Projet",
      type: "select",
      required: true,
      full: true,
      value: liste.some((p) => p.slug === projetCourant) ? projetCourant : liste[0]?.slug || "",
      options: liste.map((p) => ({ value: p.slug, label: p.title || p.slug })),
    },
    {
      name: "message",
      label: "Sa mission",
      type: "textarea",
      rows: 4,
      required: true,
      full: true,
      placeholder: "Par exemple : lis le code de l'accueil, trouve pourquoi la liste des dépôts est lente et propose un correctif.",
      hint: "Dites-lui tout ce qu'il doit savoir : il ne voit que le projet, pas cette conversation.",
    },
    {
      name: "mode",
      label: "Ce qu'il a le droit de faire",
      type: "select",
      full: true,
      value: "",
      options: [
        { value: "", label: `Comme le projet${modeDuProjet ? ` : ${libelleMode(modeDuProjet)}` : ""}` },
        ...MODES_DU_LANCEMENT.map((m) => ({ value: m, label: `${libelleMode(m)} : ${AIDES_DES_MODES[m]}` })),
      ],
    },
    {
      name: "travail",
      label: "Où il travaille",
      type: "select",
      full: true,
      value: "copie",
      options: [
        { value: "copie", label: "Dans une copie : il propose une branche à relire" },
        { value: "direct", label: "Directement dans le projet" },
      ],
    },
    {
      name: "duree",
      label: "Durée au plus",
      type: "select",
      value: String(DUREE_PAR_DEFAUT),
      options: DUREES.map((m) => ({ value: String(m), label: `${m} minutes` })),
    },
    {
      name: "supervision",
      label: "Ses demandes d'autorisation",
      type: "select",
      value: "oui",
      options: [
        { value: "oui", label: "Me reviennent, dans « À traiter »" },
        { value: "non", label: "Sont refusées : il fait sans" },
      ],
    },
  ];
}

/**
 * Ce que la fenêtre envoie à `atelier_lancer_agent`, ou le mot qui dit ce qui manque.
 *
 * @param {Record<string, string>} data les champs du formulaire
 * @returns {{ args: object } | { refus: string }}
 */
export function demandeDepuis(data) {
  const projet = String(data?.projet || "").trim();
  const message = String(data?.message || "").trim();
  if (!projet) return { refus: "Choisissez le projet où l'agent travaille." };
  if (!message) return { refus: "Écrivez sa mission : sans elle, l'agent ne saurait pas quoi faire." };
  const mode = String(data?.mode || "").trim();
  const args = { projet, message, supervise: String(data?.supervision || "oui") !== "non" };
  if (mode) args.mode = mode;
  // En mode plan l'agent ne modifie rien : une copie ne servirait à rien.
  if (String(data?.travail || "copie") !== "direct" && mode !== "plan") args.branche = brancheDeLaMission(message);
  const duree = Number.parseInt(String(data?.duree || ""), 10);
  if (Number.isFinite(duree) && duree > 0) args.duree_min = duree;
  return { args };
}

function minutes(secondes) {
  const s = Number(secondes);
  if (!Number.isFinite(s) || s <= 0) return "";
  return s < 60 ? `${s} s` : `${Math.round(s / 60)} min`;
}

/**
 * L'aperçu du service, en lignes lisibles pour la seconde fenêtre.
 *
 * @param {object} apercu ce que `atelier_lancer_agent` répond avant le « Oui »
 * @returns {{ lignes: string[], avertissements: string[], refus: string }}
 */
export function resumeDeLApercu(apercu) {
  const a = apercu?.apercu || apercu || {};
  if (a.refus) return { lignes: [], avertissements: [], refus: String(a.refus) };
  const lignes = [`Projet : ${a.projet || "—"}`];
  if (a.mode) lignes.push(`Droits : ${libelleMode(a.mode)}`);
  lignes.push(
    a.branche
      ? `Travail : dans une copie du projet, sur la branche ${a.branche}. Rien n'est poussé.`
      : "Travail : directement dans le projet.",
  );
  const duree = minutes(a.duree_s);
  if (duree) lignes.push(`Durée : ${duree} au plus`);
  lignes.push(
    a.supervise
      ? "Ses demandes d'autorisation vous reviennent, dans « À traiter »."
      : "Ses demandes d'autorisation sont refusées.",
  );
  if (a.message) lignes.push(`Mission : ${a.message}`);
  const avertissements = (Array.isArray(a.avertissements) ? a.avertissements : []).map(String).filter(Boolean);
  return { lignes, avertissements, refus: "" };
}

/** Les champs de la seconde fenêtre : des phrases à lire, rien à saisir. */
export function champsDeConfirmation(resume) {
  return [
    ...resume.lignes.map((label) => ({ type: "note", label })),
    ...resume.avertissements.map((label) => ({ type: "note", label: `À savoir : ${label}` })),
  ];
}
