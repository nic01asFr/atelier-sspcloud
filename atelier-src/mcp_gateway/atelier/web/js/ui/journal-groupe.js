/**
 * Le journal, regroupé pour se lire : par jour, et sans les redites.
 *
 * Une même chose refusée huit fois de suite n'est pas huit informations : c'est
 * une ligne « 8 fois, de 19:56 à 22:15 ». Chaque jour a son titre. Une action
 * qui a une inverse et n'a pas été défaite offre « Annuler » ; une action déjà
 * défaite le dit.
 *
 * Fonctions pures : la phrase d'un événement est fournie par l'appelant
 * (`phrase`), le temps aussi (`maintenant`).
 */

const pad = (n) => String(n).padStart(2, "0");

/** « 19:56 », ou chaîne vide si la date ne se lit pas. */
export function heureDe(iso) {
  const d = new Date(iso || "");
  return Number.isNaN(d.getTime()) ? "" : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function cleDeJour(d) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Le titre d'un jour : « Aujourd'hui », « Hier », sinon « samedi 19 décembre ». */
export function libelleDuJour(d, maintenant = Date.now()) {
  const ref = new Date(maintenant);
  if (cleDeJour(d) === cleDeJour(ref)) return "Aujourd’hui";
  const hier = new Date(ref.getFullYear(), ref.getMonth(), ref.getDate() - 1);
  if (cleDeJour(d) === cleDeJour(hier)) return "Hier";
  const t = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** L'action de cet événement a-t-elle une inverse qu'on peut appliquer ? */
export function estAnnulable(e) {
  return !!(
    e?.id &&
    e.source === "commande" &&
    e.resultat === "fait" &&
    e.action?.commande !== "atelier_annuler" &&
    e.action?.inverse &&
    e.action.inverse.commande
  );
}

/** Les identifiants des actions déjà défaites, tels que le journal les porte. */
export function actionsAnnulees(evenements) {
  const ids = new Set();
  for (const e of evenements || []) {
    if (e?.source === "commande" && e.action?.commande === "atelier_annuler" && e.resultat === "fait") {
      const cible = e.action?.arguments?.action;
      if (cible) ids.add(String(cible));
    }
  }
  return ids;
}

/**
 * @param {object[]} evenements — le plus récent d'abord
 * @param {object} o
 * @param {(e: object) => { texte: string, resultat: string, source: string }} o.phrase
 * @param {number} [o.maintenant]
 * @returns {{ cle: string, titre: string, lignes: object[] }[]}
 */
export function regrouperLeJournal(evenements, { phrase, maintenant = Date.now() }) {
  const annulees = actionsAnnulees(evenements);
  const jours = [];
  let jour = null;
  let courante = null;
  for (const e of evenements || []) {
    const d = new Date(e?.quand || "");
    const valide = !Number.isNaN(d.getTime());
    const cle = valide ? cleDeJour(d) : "sans-date";
    if (!jour || jour.cle !== cle) {
      jour = { cle, titre: valide ? libelleDuJour(d, maintenant) : "Sans date", lignes: [] };
      jours.push(jour);
      courante = null;
    }
    const p = phrase(e);
    const marquee = ["refus", "erreur", "alerte"].includes(e?.resultat);
    // La même chose, de suite, une seule ligne : on garde son premier et son dernier instant.
    if (courante && courante.texte === p.texte && courante.resultat === p.resultat && courante.source === p.source && courante.acteur === e?.acteur) {
      courante.nombre += 1;
      courante.depuis = e.quand;
      courante.annulable = null;
      continue;
    }
    courante = {
      texte: p.texte,
      resultat: p.resultat,
      source: p.source,
      acteur: e?.acteur,
      marquee,
      nombre: 1,
      jusqua: e?.quand,
      depuis: e?.quand,
      annulable: estAnnulable(e) && !annulees.has(String(e.id)) ? String(e.id) : null,
      annulee: !!e?.id && annulees.has(String(e.id)),
    };
    jour.lignes.push(courante);
  }
  return jours;
}

/** Le moment d'une ligne : « 22:15 », ou « 19:56 à 22:15 » pour une répétition. */
export function momentDeLaLigne(l) {
  const fin = heureDe(l.jusqua);
  if (l.nombre <= 1) return fin;
  const debut = heureDe(l.depuis);
  return debut && debut !== fin ? `${debut} à ${fin}` : fin;
}
