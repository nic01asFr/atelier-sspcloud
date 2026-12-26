/**
 * Les agents d'un projet : ceux qu'on y a déclarés, et leurs conversations.
 *
 * Un agent déclaré (vue Agents) travaille dans son projet, avec le contexte du projet et sa propre
 * consigne. Chaque conversation qu'il mène porte son nom (`lance_par` = « agent:<id> ») : c'est ce qui
 * la range sous lui, dans la liste comme sur la fiche. Un agent retiré depuis garde sa ligne tant
 * qu'il lui reste des conversations. Fonctions pures.
 */

import { cronHuman } from "./horaire.js";

const PREFIXE = "agent:";

/** L'agent déclaré qui mène cette conversation, ou « ». */
export function agentDe(session) {
  const origine = String(session?.lance_par || "");
  return origine.startsWith(PREFIXE) ? origine.slice(PREFIXE.length) : "";
}

/** La clé qui retient si l'agent est déplié, à côté des projets (un nom de projet n'a pas de « / »). */
export function cleDeLAgent(projet, ident) {
  return `${projet}/${PREFIXE}${ident}`;
}

/**
 * Les agents d'un projet avec leurs conversations, et les conversations qui restent au projet.
 *
 * @param {object[] | null} declares ce que rend `/v1/agent/declares` ; `null` si l'on n'a pas pu lire
 * @param {object[]} sessions celles du projet, dans l'ordre de la liste (la plus récente d'abord)
 * @param {string} projet
 */
export function rangerParAgent(declares, sessions, projet) {
  const agents = new Map();
  for (const a of declares || []) {
    if (a.projet === projet) agents.set(a.id, { ...a, nom: a.nom || a.id, declare: true, sessions: [] });
  }
  const duProjet = [];
  for (const s of sessions) {
    const ident = agentDe(s);
    if (!ident) {
      duProjet.push(s);
      continue;
    }
    if (!agents.has(ident)) agents.set(ident, { id: ident, nom: ident, declare: false, sessions: [] });
    agents.get(ident).sessions.push(s);
  }
  return { agents: [...agents.values()], conversations: duProjet };
}

/** Le titre d'une conversation sous son agent : sans demande, elle ne portait que le nom de l'agent, déjà écrit au-dessus. */
export function titreSousLAgent(session, agent) {
  const titre = String(session?.title || "").trim();
  if (titre && titre !== agent.id && titre !== agent.nom) return titre;
  const quand = new Date(session?.created_at || "");
  if (Number.isNaN(quand.getTime())) return titre || "Mission habituelle";
  const jour = quand.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
  const heure = quand.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  return `Mission du ${jour}, ${heure}`;
}

/** Le nom de l'agent qui mène cette conversation, tel qu'on l'a déclaré ; « » s'il n'y en a pas. */
export function nomDeLAgent(declares, session) {
  const ident = agentDe(session);
  return (declares || []).find((a) => a.id === ident)?.nom || ident;
}

/** « 3 conversations · tous les jours à 08:00 · désactivé » : ce qu'on sait de lui, en une ligne. */
export function resumeDeLAgent(agent) {
  const n = agent.sessions.length;
  return [
    n ? `${n} conversation${n > 1 ? "s" : ""}` : "aucune conversation",
    agent.declare ? (agent.horaire ? cronHuman(agent.horaire).toLowerCase() || agent.horaire : "à la demande") : "retiré depuis",
    agent.declare && agent.horaire && !agent.actif ? "désactivé" : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

const CHAMPS = Object.freeze({ integer: "number", number: "number" });

/**
 * Les champs de « Nouvelle conversation avec … » : ce qu'on lui demande, puis ses paramètres.
 * Un paramètre se nomme `p_<nom>` : il ne peut pas prendre la place de la demande.
 */
export function champsDeLaDemande(agent) {
  const champs = [
    {
      name: "demande",
      label: "Votre demande",
      type: "textarea",
      rows: 4,
      full: true,
      maxlength: 8000,
      placeholder: "Par exemple : regarde seulement la page d'accueil.",
      hint: "Il connaît déjà son rôle et le projet. Laissez vide pour sa mission habituelle.",
    },
  ];
  const schema = agent.parametres || {};
  const requis = new Set(schema.required || []);
  for (const [nom, regle] of Object.entries(schema.properties || {})) {
    const defaut = regle.default == null ? "" : String(regle.default);
    const obligatoire = requis.has(nom) && !defaut;
    const champ = { name: `p_${nom}`, label: nom, hint: regle.description || "", required: obligatoire, value: defaut };
    if (Array.isArray(regle.enum) || regle.type === "boolean") {
      const choix = regle.enum ? regle.enum.map((v) => [String(v), String(v)]) : [["true", "Oui"], ["false", "Non"]];
      champ.type = "select";
      champ.options = choix.map(([value, label]) => ({ value, label }));
      if (!defaut) champ.options.unshift({ value: "", label: "À choisir" });
    } else if (regle.libre) {
      champ.type = "textarea";
      champ.full = true;
    } else {
      champ.type = regle.format === "date" ? "date" : CHAMPS[regle.type] || "text";
      if (regle.maxLength) champ.maxlength = regle.maxLength;
    }
    champs.push(champ);
  }
  return champs;
}

/** Les valeurs saisies des paramètres, sans leur préfixe. */
export function saisiesDesParametres(donnees) {
  return Object.fromEntries(
    Object.entries(donnees || {})
      .filter(([cle]) => cle.startsWith("p_"))
      .map(([cle, valeur]) => [cle.slice(2), valeur]),
  );
}

/** L'aperçu du service, en phrases à lire avant le départ. */
export function lignesDeLApercu(apercu, projet) {
  const duree = Number(apercu?.duree_s);
  return [
    `Projet : ${projet}. Il travaille directement dans ses fichiers.`,
    duree > 0 ? `Durée : ${Math.round(duree / 60)} min au plus.` : "",
    "Ses demandes d'autorisation vous reviennent.",
    apercu?.avertissement ? `À savoir : ${apercu.avertissement}` : "",
    `Ce qu'il reçoit : ${apercu?.consigne || ""}`,
  ].filter(Boolean);
}
