/**
 * Ce qu'une étape fait, en une ligne, pour la reconnaître repliée.
 *
 * « pour chaque élément de lister.structured.images, appeler vignette », « si
 * input.nombre > 3 » : le résumé dit l'essentiel du type et, à la suite, la
 * condition `when` quand l'étape en a une.
 */

import { resumeCondition } from "./conditions.js";
import { GENRES, genreDEtape } from "./definition.js";

const court = (outil) => (outil ? String(outil).split("__").pop() : "");
const sansDollar = (t) => {
  const m = String(t).trim().match(/^\$\{(.*)\}$/s);
  return m ? m[1].trim() : String(t).trim();
};
const tronquer = (t, n = 60) => (String(t).length > n ? `${String(t).slice(0, n - 1)}…` : String(t));

/** Le titre du type d'étape, dans les mots de l'Atelier. */
export function titreDuGenre(etape) {
  const genre = genreDEtape(etape);
  return GENRES[genre] ? GENRES[genre].titre : String(etape && etape.type ? etape.type : "Étape");
}

export function resumeDEtape(etape) {
  const genre = genreDEtape(etape);
  let principal;
  switch (genre) {
    case "tool":
      principal = etape.tool ? court(etape.tool) : "outil à choisir";
      break;
    case "foreach": {
      const bloc = etape.foreach || {};
      const items = typeof bloc.items === "string" ? sansDollar(bloc.items) : bloc.items ? "une liste" : "";
      const outil = court((bloc.do || {}).tool);
      principal = `pour chaque élément de ${items || "…"}, appeler ${outil || "…"}`;
      break;
    }
    case "wait_job": {
      const outil = court(((etape.wait_until || {}).poll || {}).tool);
      principal = `attendre la fin de ${outil || "…"}`;
      break;
    }
    case "wait_until": {
      const b = etape.wait_until || {};
      principal = b.wait_seconds !== undefined ? `${b.wait_seconds} s` : b.until ? `jusqu’à ${b.until}` : b.resume_at ? `jusqu’au ${b.resume_at}` : "durée à saisir";
      break;
    }
    case "elicit":
      principal = tronquer((etape.elicit || {}).message || "message à écrire");
      break;
    case "approval":
      principal = tronquer((etape.approval || {}).message || "message à écrire");
      break;
    case "subcomposition": {
      const cible = (etape.subcomposition || {}).composition;
      principal = cible ? `lancer « ${cible} »` : "composition à choisir";
      break;
    }
    case "agent":
      principal = etape.agent ? `lancer l’agent ${etape.agent}` : "agent à choisir";
      break;
    default:
      principal = String(etape && etape.type ? etape.type : "type inconnu");
  }
  const quand = resumeCondition(etape && etape.when);
  return quand ? `${principal} — ${quand}` : principal;
}
