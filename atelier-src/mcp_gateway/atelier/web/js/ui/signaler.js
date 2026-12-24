/**
 * « Signaler un problème » : la porte de la personne vers `atelier_signaler`, celle qu'emploient les agents.
 *
 * Fonctions pures : la fenêtre et le service sont donnés par la vue (`views/suivi-atelier.js`).
 */

/** Les champs de la fenêtre, dans l'ordre où l'on raconte un problème. */
export function champsDuSignalement() {
  return [
    {
      name: "genre",
      label: "C'est",
      type: "select",
      full: true,
      value: "bug",
      options: [
        { value: "bug", label: "Un défaut : quelque chose ne marche pas" },
        { value: "evolution", label: "Une évolution : quelque chose manque" },
      ],
    },
    {
      name: "resume",
      label: "En une phrase",
      required: true,
      full: true,
      maxlength: 200,
      placeholder: "Par exemple : le panneau reste vide après un redémarrage",
    },
    { name: "attendu", label: "Ce que vous attendiez", type: "textarea", rows: 2, required: true, full: true },
    {
      name: "obtenu",
      label: "Ce qui se passe aujourd'hui",
      type: "textarea",
      rows: 3,
      required: true,
      full: true,
      hint: "Si un message d'erreur s'affiche, collez-le.",
    },
    {
      name: "bloquant",
      label: "Cela vous empêche-t-il de travailler ?",
      type: "select",
      full: true,
      value: "non",
      options: [
        { value: "non", label: "Non" },
        { value: "oui", label: "Oui, c'est bloquant" },
      ],
    },
  ];
}

/**
 * Ce que la fenêtre envoie à `atelier_signaler`, ou le mot qui dit ce qui manque.
 *
 * @param {Record<string, string>} data les champs du formulaire
 * @returns {{ args: object } | { refus: string }}
 */
export function signalementDepuis(data) {
  const lu = (nom) => String(data?.[nom] || "").trim();
  const args = { genre: lu("genre") || "bug", resume: lu("resume"), attendu: lu("attendu"), obtenu: lu("obtenu") };
  if (!args.resume) return { refus: "Dites le problème en une phrase." };
  if (!args.attendu) return { refus: "Dites ce que vous attendiez." };
  if (!args.obtenu) return { refus: "Dites ce qui se passe aujourd'hui." };
  if (lu("bloquant") === "oui") args.bloquant = true;
  return { args };
}

/**
 * La fiche à lire, puis pourquoi l'écarter : l'auteur recevra ce motif s'il signale à nouveau.
 *
 * @param {object} fiche ce que rend `atelier_signalements` avec un `id`
 */
export function champsDeLExamen(fiche) {
  const projets = [...new Set((fiche.occurrences || []).map((o) => o.projet).filter(Boolean))];
  const autrement = [...new Set((fiche.occurrences || []).map((o) => o.resume))].filter((r) => r && r !== fiche.resume);
  const lignes = [
    ["Attendu", fiche.attendu],
    ["Ce qui se passe", fiche.obtenu],
    ["Contexte", fiche.contexte],
    ["Outil", fiche.outil],
    ["Vu dans", projets.join(", ")],
    ...autrement.map((resume) => ["Aussi signalé ainsi", resume]),
  ];
  return [
    ...lignes.filter(([, texte]) => texte).map(([nom, texte]) => ({ type: "note", label: `${nom} : ${texte}` })),
    {
      name: "motif",
      label: "Pourquoi l'écarter ?",
      required: true,
      full: true,
      maxlength: 200,
      placeholder: "Par exemple : déjà réglé, ou voulu",
      hint: "Un agent qui signale la même chose recevra cette réponse.",
    },
  ];
}
