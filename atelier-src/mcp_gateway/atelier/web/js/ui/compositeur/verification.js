/**
 * La validation en direct d'un brouillon.
 *
 * Pendant la saisie, le serveur dit ce qui ne va pas — avec ses propres mots,
 * jamais reformulés : ce qu'il dirait à l'enregistrement. Trois règles :
 *
 *   - un délai anti-rebond (600 ms) : une frappe ne part pas seule ;
 *   - une réponse périmée (une vérification plus récente a été demandée) est
 *     ignorée ;
 *   - un serveur qui ne répond pas ne s'arrête JAMAIS en silence : l'état
 *     « muet » le dit, et la modification suivante relance.
 *
 * La minuterie est injectable (`{planifier, annuler}`), comme celle de
 * `services/version-interface.js`, pour que les tests n'attendent rien.
 */

export const DELAI_DE_VERIFICATION_MS = 600;

export const MOTS = Object.freeze({
  verification: "Vérification…",
  ok: "Aucune erreur trouvée",
  muet: "Le serveur n’a pas répondu — nouvel essai à la prochaine modification",
});

const MINUTERIE_REELLE = {
  planifier: (fn, ms) => setTimeout(fn, ms),
  annuler: (id) => clearTimeout(id),
};

/** Le mot qui dit où en est la vérification. */
export function libelleDuVerdict(verdict) {
  if (!verdict) return "";
  if (verdict.etat === "verification") return MOTS.verification;
  if (verdict.etat === "muet") return MOTS.muet;
  if (verdict.etat === "ok") return MOTS.ok;
  const n = (verdict.errors || []).length;
  return n === 1 ? "1 problème à corriger" : `${n} problèmes à corriger`;
}

/**
 * @param {object} p
 * @param {() => ({name: string, description: string, definition: object} | null)} p.lire
 *   le corps à vérifier ; `null` quand il n'y a plus de brouillon
 * @param {(corps: object) => Promise<{ok: boolean, errors: string[]}>} p.verifier
 * @param {(verdict: object) => void} p.poser  range le verdict dans l'état
 * @param {(verdict: object) => void} [p.surMaj]  prévient l'écran, sans le redessiner
 * @param {() => void} [p.surNonAutorise]  la clé est refusée (401)
 * @param {{planifier: Function, annuler: Function}} [p.minuterie]
 * @param {number} [p.delaiMs]
 */
export function creerVerificateur({
  lire,
  verifier,
  poser,
  surMaj = () => {},
  surNonAutorise = () => {},
  minuterie = MINUTERIE_REELLE,
  delaiMs = DELAI_DE_VERIFICATION_MS,
}) {
  let echeance = null;
  let rang = 0;
  let dernier = null;

  const dire = (verdict) => {
    dernier = verdict;
    poser(verdict);
    surMaj(verdict);
  };

  async function passer() {
    echeance = null;
    const corps = lire();
    if (!corps) return;
    rang += 1;
    const monRang = rang;
    try {
      const reponse = await verifier(corps);
      if (monRang !== rang) return;
      const errors = Array.isArray(reponse?.errors) ? reponse.errors.map(String) : [];
      const ok = reponse?.ok !== false && errors.length === 0;
      dire({ etat: ok ? "ok" : "erreurs", ok, errors });
    } catch (err) {
      if (monRang !== rang) return;
      if (err && err.status === 401) return surNonAutorise();
      dire({ etat: "muet", ok: false, errors: dernier?.errors || [] });
    }
  }

  return {
    /** Une modification vient d'avoir lieu : vérifier, mais pas avant la fin de la rafale. */
    demander() {
      if (echeance !== null) minuterie.annuler(echeance);
      dire({ etat: "verification", ok: false, errors: dernier?.errors || [] });
      echeance = minuterie.planifier(passer, delaiMs);
    },
    /** Vérifier tout de suite (ouverture de l'écran, avant d'enregistrer). */
    maintenant() {
      if (echeance !== null) minuterie.annuler(echeance);
      echeance = null;
      return passer();
    },
    /** L'écran se ferme : plus rien à vérifier, plus rien à afficher. */
    annuler() {
      if (echeance !== null) minuterie.annuler(echeance);
      echeance = null;
      rang += 1;
      dernier = null;
    },
  };
}

const proteger = (t) => String(t).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Les messages du serveur, rangés par l'étape qu'ils nomment : `« x »` ou
 * `step x`, où x est l'identifiant ou le libellé de l'étape. Un message qui
 * nomme plusieurs étapes se range chez chacune ; un message qui n'en nomme
 * aucune reste dans la liste générale.
 *
 * @returns {Record<string, string[]>} par `step_id`
 */
export function messagesParEtape(erreurs, etapes) {
  const rangs = {};
  for (const etape of etapes || []) {
    const noms = [etape.step_id, etape.label].filter((n) => typeof n === "string" && n.trim());
    if (!noms.length) continue;
    const motif = new RegExp(
      noms.map((n) => `«\\s*${proteger(n.trim())}\\s*»|\\bstep ${proteger(n.trim())}(?![\\w-])`).join("|")
    );
    for (const message of erreurs || []) {
      if (motif.test(String(message))) (rangs[etape.step_id] ||= []).push(String(message));
    }
  }
  return rangs;
}
