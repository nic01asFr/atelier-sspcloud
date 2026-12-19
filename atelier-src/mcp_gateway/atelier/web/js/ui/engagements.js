/**
 * Les engagements d'une composition, à confirmer avant qu'elle ne parte.
 *
 * Lancer, activer ou relancer une composition qui prend le GPU engage le quota :
 * le serveur ne le fait pas sans l'accord de la personne. Il répond alors
 * `{status: "confirmation_requise", engagements, jeton, raison}` au lieu
 * d'agir. Cette réponse n'est pas une erreur : elle se montre, et la même
 * action est rappelée avec `confirmation` = le jeton (il vaut dix minutes, une fois).
 */

/** Vrai quand le serveur demande un accord au lieu d'agir. */
export function estConfirmationRequise(reponse) {
  return !!reponse && typeof reponse === "object" && reponse.status === "confirmation_requise";
}

/**
 * Les réglages de la fenêtre qui énumère les engagements.
 *
 * @param {object} reponse  la réponse `confirmation_requise`
 * @param {{onSubmit: Function}} options  `onSubmit` rappelle l'action avec le jeton ; fermer la fenêtre n'appelle rien
 */
export function fenetreDesEngagements(reponse, options) {
  const engagements = Array.isArray(reponse.engagements) ? reponse.engagements : [];
  const lead = [
    reponse.raison ? `${String(reponse.raison).replace(/\.$/, "")}.` : "",
    "Cette composition engage le quota : voici ce qu'elle fera.",
    "Rien n'est parti : l'action n'a lieu qu'après votre confirmation.",
  ]
    .filter(Boolean)
    .join(" ");
  return {
    title: "Confirmer les engagements",
    lead,
    size: "md",
    submitLabel: "Confirmer",
    fields: engagements.map((e) => ({
      type: "note",
      label: `Étape « ${e.etape} » — ${e.effet || `${e.genre} « ${e.reference} »`}`,
    })),
    onSubmit: options.onSubmit,
  };
}
