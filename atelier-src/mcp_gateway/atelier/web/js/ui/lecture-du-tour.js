/**
 * Ce que le fil dit du tour : ses étapes, son plan, les fichiers écrits.
 *
 * Tout se lit dans `state.messages`, que le fil affiche déjà, en direct comme
 * relu du journal. Rien n'est demandé au service, et rien n'est dessiné ici.
 */

import { nomDeFichier } from "./etapes.js";

const ECRITURES = new Set(["Write", "Edit", "MultiEdit", "NotebookEdit"]);
// Les mots du fil quand la personne a arrêté l'agent.
const ARRET = "Réponse arrêtée.";
const CREATION = /(?:^|\/)artifacts\/([a-z0-9][a-z0-9-]{0,39})\//;

/**
 * Le dernier tour : du dernier mot de la personne à la fin du fil.
 *
 * `debut` est le rang de ce mot, -1 si l'agent a parlé le premier. Un message
 * lu en plein travail (`pendantLeTour`) n'ouvre pas de tour : ce que l'agent a
 * déjà fait reste de celui-ci.
 */
export function dernierTour(messages) {
  const liste = messages || [];
  let debut = -1;
  for (let i = liste.length - 1; i >= 0 && debut < 0; i--) if (liste[i].role === "user" && !liste[i].pendantLeTour) debut = i;
  const suite = liste.slice(debut + 1);
  const reponses = suite.filter((m) => m.role === "assistant");
  const derniere = reponses.at(-1);
  const fin = suite.at(-1);
  const dernierBloc = derniere?.blocks?.at(-1);
  return {
    debut,
    blocs: reponses.flatMap((m) => m.blocks || []),
    phase: (derniere?.streaming && derniere.phase) || "",
    commence: liste[debut]?.horodatage || "",
    fini: derniere?.horodatage || "",
    erreur: fin?.role === "error" ? fin.text || "" : dernierBloc?.type === "systeme" && dernierBloc.text === ARRET ? ARRET : "",
  };
}

/**
 * Le plan de l'agent : `[{ content, activeForm, status }]`.
 *
 * Claude Code l'écrit d'un bloc (`TodoWrite`) ou tâche par tâche (`TaskCreate`,
 * qui rend le numéro, puis `TaskUpdate`). Un plan inachevé passe d'un tour à
 * l'autre ; achevé avant le dernier tour, il n'a plus rien à dire.
 */
export function planDuFil(messages) {
  let taches = [];
  let change = -1;
  const acheve = () => taches.length > 0 && taches.every((t) => t.status === "completed");
  (messages || []).forEach((m, rang) => {
    for (const b of m.blocks || []) {
      const e = b.input;
      if (b.type !== "tool" || !e || typeof e !== "object") continue;
      if (b.status === "denied" || b.status === "error") continue;
      if (b.name === "TodoWrite" && Array.isArray(e.todos)) {
        taches = e.todos.map((t) => ({ ...t }));
      } else if (b.name === "TaskCreate") {
        const id = /Task #(\S+)/.exec(b.output || "")?.[1];
        if (!id) continue;
        if (acheve()) taches = [];
        taches.push({ id, content: e.subject || "", activeForm: e.activeForm || "", status: "pending" });
      } else if (b.name === "TaskUpdate") {
        const tache = taches.find((t) => t.id === String(e.taskId));
        if (!tache) continue;
        if (e.status === "deleted") taches = taches.filter((t) => t !== tache);
        else {
          tache.status = e.status || tache.status;
          tache.content = e.subject || tache.content;
          tache.activeForm = e.activeForm || tache.activeForm;
        }
      } else continue;
      change = rang;
    }
  });
  return acheve() && change < dernierTour(messages).debut ? [] : taches;
}

/**
 * Les fichiers que des outils d'écriture ont écrits, une fois chacun :
 * `[{ chemin, nom, dossier, creation }]`. `creation` nomme la création du
 * projet à montrer, sur son premier fichier seulement. Ce qu'une commande du
 * terminal écrit ne se voit pas ici.
 */
export function fichiersEcrits(blocs, projet) {
  const vus = new Map();
  const creations = new Set();
  const racine = `/projects/${projet}/`;
  for (const b of blocs || []) {
    if (b.type !== "tool" || !ECRITURES.has(b.name) || b.status !== "done") continue;
    const chemin = String(b.input?.file_path || b.input?.notebook_path || "").replaceAll("\\", "/");
    if (!chemin || vus.has(chemin)) continue;
    const ici = projet ? chemin.indexOf(racine) : -1;
    const relatif = ici >= 0 ? chemin.slice(ici + racine.length) : chemin;
    const duProjet = ici >= 0 || !/^(\/|[A-Za-z]:)/.test(chemin);
    let creation = (duProjet && CREATION.exec(relatif)?.[1]) || "";
    if (creations.has(creation)) creation = "";
    if (creation) creations.add(creation);
    vus.set(chemin, { chemin, nom: nomDeFichier(chemin), dossier: relatif.split("/").slice(0, -1).join("/"), creation });
  }
  return [...vus.values()];
}
