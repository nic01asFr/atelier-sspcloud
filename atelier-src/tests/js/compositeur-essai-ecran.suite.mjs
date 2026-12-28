// « Essayer cette étape » : le panneau, ses trois réponses, et le refus du GPU.

import { texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";
import { definitionRiche, detailDe } from "./compositeur-fixtures.mjs";
import { aUnBouton, aUneEtiquette, attendre, boutonExact, carte, champ, monter, saisir, tous } from "./compositeur-banc.mjs";

const detail = () =>
  detailDe({
    name: "essai",
    description: "",
    input_schema: { type: "object", properties: { sujet: { type: "string" }, nombre: { type: "number" } }, required: ["sujet"] },
    steps: [
      { step_id: "lister", type: "tool", tool: "genimg__list", parameters: { query: "${input.sujet}", limite: "${input.nombre}" } },
      { step_id: "rendu", type: "tool", tool: "genimg__vignette", parameters: { image: "${lister.structured.images[0]}" } },
      { step_id: "gros", type: "tool", tool: "genimg__vignette", parameters: {}, gpu: { projet: "genimg" } },
      { step_id: "pause", type: "wait_until", wait_until: { wait_seconds: 5 } },
    ],
  });

const panneau = (m, i) => tous(carte(m.corps, i)).find((n) => n.classList.contains("composition-essai"));

// ── Où le bouton est, et où il n'est pas ───────────────────────────────────

{
  const m = await monter({ detail: detail() });
  verifier(aUnBouton(panneau(m, 0), "Essayer cette étape"), "une étape outil s'essaie");
  verifier(!aUnBouton(panneau(m, 2), "Essayer cette étape"), "une étape qui prend le GPU n'a pas de bouton");
  porte(texte(panneau(m, 2)), "Enregistrer et lancer", "elle renvoie vers « Enregistrer et lancer »");
  egal(tous(carte(m.corps, 3)).find((n) => n.classList.contains("composition-essai")), undefined, "une pause ne s'essaie pas seule");
}

// ── Un champ par entrée citée, et ce qui manque ────────────────────────────

{
  const m = await monter({ detail: detail() });
  verifier(!aUneEtiquette(panneau(m, 0), "Valeur de sujet"), "le panneau est fermé tant qu'on ne l'ouvre pas");
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  verifier(aUneEtiquette(panneau(m, 0), "Valeur de sujet"), "un champ par entrée citée");
  verifier(aUneEtiquette(panneau(m, 0), "Valeur de nombre"), "toutes");
  boutonExact(panneau(m, 1), "Essayer cette étape").click();
  porte(texte(panneau(m, 1)), "lister", "l'étape citée sans essai est nommée");
  porte(texte(panneau(m, 1)), "Pas encore d’essai", "on dit qu'il manque son essai");
  verifier(!aUneEtiquette(panneau(m, 1), "Valeur de sujet"), "une étape qui ne cite pas d'entrée n'en demande pas");
}

// ── Réussite : le résultat, les chemins, les échantillons ──────────────────

{
  const m = await monter({ detail: detail() });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  saisir(champ(panneau(m, 0), "Valeur de sujet"), "chat");
  saisir(champ(panneau(m, 0), "Valeur de nombre"), "3");
  boutonExact(panneau(m, 0), "Lancer l’essai").click();
  await attendre();
  egal(m.appels.essayer.length, 1, "un appel");
  const corps = m.appels.essayer[0];
  egal(corps.etape, detail().definition.steps[0], "l'étape complète part");
  egal(corps.entrees, { sujet: "chat", nombre: 3 }, "les entrées saisies, typées selon la composition");
  egal(corps.etapes, {}, "aucun échantillon encore");
  egal(corps.confirmer, false, "sans confirmation");
  const p = panneau(m, 0);
  porte(texte(p), "Essai réussi en 12 ms", "la réussite et sa durée");
  porte(texte(p), "lister.structured.images[*]", "les chemins disponibles pour la suite");
  porte(texte(p), '"images"', "le résultat, replié");
  verifier(tous(p).some((n) => n.tagName === "details"), "le résultat est replié");
  egal(m.state.compositionEchantillons.lister.structured, { images: ["a", "b"] }, "le résultat entre dans les échantillons");
  // Les échantillons nourrissent l'étape suivante.
  const sel = champ(carte(m.corps, 1), "Insérer une référence");
  verifier(sel.descendants().some((o) => o.value === "lister.structured.images[*]"), "le sélecteur de l'étape suivante propose les champs rendus");
  // L'essai de l'étape suivante reprend l'échantillon.
  boutonExact(panneau(m, 1), "Essayer cette étape").click();
  verifier(!texte(panneau(m, 1)).includes("Pas encore d’essai"), "l'échantillon est connu : rien ne manque");
  boutonExact(panneau(m, 1), "Lancer l’essai").click();
  await attendre();
  egal(m.appels.essayer[1].etapes.lister.text, "ok", "l'échantillon part avec l'essai");
}

// ── Échec ──────────────────────────────────────────────────────────────────

{
  const m = await monter({ detail: detail(), api: { essayerEtape: async () => ({ status: "echec", erreur: "Service injoignable", duree_ms: 3 }) } });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  boutonExact(panneau(m, 0), "Lancer l’essai").click();
  await attendre();
  porte(texte(panneau(m, 0)), "Service injoignable", "l'erreur de l'outil, telle quelle");
  egal(m.state.compositionEchantillons.lister, undefined, "un échec n'est pas un échantillon");
}

// ── Confirmation requise ───────────────────────────────────────────────────

{
  const reponses = [
    { status: "confirmation_requise", raison: "« genimg__list » peut modifier quelque chose : il sera appelé pour de vrai." },
    { status: "ok", resultat: { structured: { images: [] }, text: "[]", isError: false }, duree_ms: 7 },
  ];
  const m = await monter({ detail: detail(), api: { essayerEtape: async () => reponses.shift() } });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  boutonExact(panneau(m, 0), "Lancer l’essai").click();
  await attendre();
  porte(texte(panneau(m, 0)), "sera appelé pour de vrai", "la raison de la confirmation");
  boutonExact(panneau(m, 0), "Essayer pour de vrai").click();
  await attendre();
  porte(texte(panneau(m, 0)), "Essai réussi en 7 ms", "après accord, l'essai a lieu");
}

{
  let corps = [];
  const reponses = [{ status: "confirmation_requise", raison: "Il modifie." }, { status: "ok", resultat: { text: "x", structured: null }, duree_ms: 1 }];
  const m = await monter({ detail: detail(), api: { essayerEtape: async (_t, c) => { corps.push(c.confirmer); return reponses.shift(); } } });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  boutonExact(panneau(m, 0), "Lancer l’essai").click();
  await attendre();
  boutonExact(panneau(m, 0), "Essayer pour de vrai").click();
  await attendre();
  egal(corps, [false, true], "la confirmation relance avec confirmer: true");
}

// ── Refus du serveur (GPU, référence sans valeur) ──────────────────────────

{
  const refus = Object.assign(new Error("Étape « lister » : référence ${input.nombre} sans valeur."), { status: 400 });
  const m = await monter({ detail: detail(), api: { essayerEtape: async () => { throw refus; } } });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  boutonExact(panneau(m, 0), "Lancer l’essai").click();
  await attendre();
  porte(texte(panneau(m, 0)), "sans valeur", "le message exact du serveur");
  porte(texte(panneau(m, 0)), "Enregistrer et lancer", "avec le chemin à prendre");
}

{
  // Une étape ouverte à l'essai le reste après un redessin (déplacement d'une autre étape).
  const m = await monter({ detail: detail() });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  saisir(champ(panneau(m, 0), "Valeur de sujet"), "chat");
  m.actions.deplacerEtape(2, -1);
  verifier(aUneEtiquette(panneau(m, 0), "Valeur de sujet"), "le panneau reste ouvert");
  egal(champ(panneau(m, 0), "Valeur de sujet").value, "chat", "avec ce qu'on a saisi");
}

{
  // Une clé refusée pendant l'essai sort de la session.
  const m = await monter({ detail: detail(), api: { essayerEtape: async () => { throw Object.assign(new Error("non"), { status: 401 }); } } });
  boutonExact(panneau(m, 0), "Essayer cette étape").click();
  boutonExact(panneau(m, 0), "Lancer l’essai").click();
  await attendre();
  egal(m.deconnexions, ["Session expirée : saisissez à nouveau la clé."], "une session refusée est remontée");
}

bilan("compositeur-essai-ecran");
