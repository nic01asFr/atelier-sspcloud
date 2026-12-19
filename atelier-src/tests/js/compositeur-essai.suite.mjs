// L'essai d'une étape seule : ce qu'on demande, ce qu'on envoie, ce qu'on dit du retour.

import "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";

const E = await import("../../mcp_gateway/atelier/web/js/ui/compositeur/essai.js");

const steps = [
  { step_id: "lister", type: "tool", tool: "a__lister", parameters: { q: "${input.sujet}" } },
  {
    step_id: "vignette",
    type: "tool",
    tool: "a__vignette",
    parameters: { url: "${lister.structured.images[0]}", n: "${input.nombre}", t: "${input.sujet}", repli: "${lister.text ?? rien}", maintenant: "${_now}" },
  },
  { step_id: "gros", type: "tool", tool: "a__gros", parameters: {}, gpu: { projet: "p" } },
  { step_id: "reveil", type: "tool", tool: "a__r", parameters: {}, reveil: { service: "s" } },
  { step_id: "boucle", type: "foreach", foreach: { items: "${lister.text}", do: { tool: "a__v" } } },
  { step_id: "libre", type: "tool", tool: "", parameters: {} },
];

// ── Ce que l'étape réclame ─────────────────────────────────────────────────

{
  const r = E.referencesDeLEtape(steps[1]);
  egal(r.entrees, ["nombre", "sujet"], "les entrées que l'étape cite");
  egal(r.etapes, ["lister"], "les étapes antérieures qu'elle cite");
}

{
  const m = E.manquants({ etape: steps[1], indice: 1, steps, echantillons: {}, entrees: {} });
  egal(m.entrees, ["nombre", "sujet"], "sans valeur saisie : toutes les entrées manquent");
  egal(m.etapes, ["lister"], "sans essai : l'étape citée n'a pas d'échantillon");
  const m2 = E.manquants({
    etape: steps[1],
    indice: 1,
    steps,
    echantillons: { lister: { structured: {}, text: "x" } },
    entrees: { nombre: "3", sujet: "" },
  });
  egal(m2.entrees, ["sujet"], "une valeur vide manque encore");
  egal(m2.etapes, [], "un échantillon suffit");
}

// ── Peut-on l'essayer seule ? ──────────────────────────────────────────────

egal(E.peutEtreEssayee(steps[0]).ok, true, "une étape outil s'essaie");
egal(E.peutEtreEssayee(steps[2]).ok, false, "une étape qui prend le GPU, non");
porte(E.peutEtreEssayee(steps[2]).raison, "Enregistrer et lancer", "elle renvoie vers « Enregistrer et lancer »");
egal(E.peutEtreEssayee(steps[3]).ok, false, "une étape qui réveille un pod, non");
egal(E.peutEtreEssayee(steps[4]).ok, false, "un « pour chaque » ne s'essaie pas seul");
egal(E.peutEtreEssayee(steps[5]).ok, false, "sans outil, rien à essayer");

// ── Les valeurs envoyées ───────────────────────────────────────────────────

{
  const schema = { properties: { sujet: { type: "string" }, nombre: { type: "number" }, actif: { type: "boolean" }, n: { type: "integer" } } };
  egal(E.entreesTypees({ sujet: "chat", nombre: "3", actif: "true", n: "4", libre: "x" }, schema), { sujet: "chat", nombre: 3, actif: true, n: 4, libre: "x" }, "les valeurs saisies reprennent le type déclaré");
  egal(E.entreesTypees({ nombre: "abc", vide: "" }, schema), { nombre: "abc" }, "illisible : texte, le serveur dira ; vide : omise");
}

// ── Lancer l'essai ─────────────────────────────────────────────────────────

function apiDe(reponse) {
  const appels = [];
  return { appels, essayerEtape: async (token, corps) => { appels.push({ token, corps }); const r = typeof reponse === "function" ? reponse(corps, appels.length) : reponse; if (r instanceof Error) throw r; return r; } };
}

{
  const api = apiDe({ status: "ok", resultat: { structured: { images: ["a", "b"] }, text: "ok", isError: false }, duree_ms: 120 });
  const sortie = await E.lancerEssai({ api, token: "T", etape: steps[0], entrees: { sujet: "chat" }, echantillons: { autre: { text: "x" } }, confirmer: false });
  egal(api.appels[0].token, "T", "le jeton part");
  egal(api.appels[0].corps, { etape: steps[0], entrees: { sujet: "chat" }, etapes: { autre: { text: "x" } }, confirmer: false }, "le corps : étape, entrées, échantillons, confirmation");
  egal(sortie.etat, "ok", "essai réussi");
  egal(sortie.duree_ms, 120, "avec sa durée");
  egal(sortie.resultat.text, "ok", "et ce que l'outil a rendu");
  verifier(sortie.chemins.includes("lister.structured.images[*]"), "les chemins disponibles pour la suite");
}

{
  const api = apiDe({ status: "echec", erreur: "Pas de réseau", duree_ms: 5 });
  const sortie = await E.lancerEssai({ api, token: "T", etape: steps[0], entrees: {}, echantillons: {}, confirmer: false });
  egal([sortie.etat, sortie.erreur], ["echec", "Pas de réseau"], "un échec dit l'erreur de l'outil, telle quelle");
}

{
  const api = apiDe({ status: "confirmation_requise", raison: "« a__lister » peut modifier quelque chose." });
  const sortie = await E.lancerEssai({ api, token: "T", etape: steps[0], entrees: {}, echantillons: {}, confirmer: false });
  egal([sortie.etat, sortie.raison], ["confirmation", "« a__lister » peut modifier quelque chose."], "une étape qui agit demande d'abord l'accord");
  const e = Object.assign(new Error("Étape « gros » : elle mobilise un pod ou prend le GPU. Essayez la composition entière."), { status: 400 });
  const refus = await E.lancerEssai({ api: apiDe(e), token: "T", etape: steps[2], entrees: {}, echantillons: {}, confirmer: false });
  egal(refus.etat, "refuse", "le 400 du serveur est un refus expliqué");
  porte(refus.erreur, "Essayez la composition entière", "avec les mots du serveur");
  porte(refus.suite, "Enregistrer et lancer", "et le chemin à prendre");
}

{
  const reseau = new Error("Failed to fetch");
  const sortie = await E.lancerEssai({ api: apiDe(reseau), token: "T", etape: steps[0], entrees: {}, echantillons: {}, confirmer: false });
  egal([sortie.etat, sortie.erreur], ["erreur", "Failed to fetch"], "une panne se dit aussi");
  const nonAutorise = Object.assign(new Error("non"), { status: 401 });
  const s401 = await E.lancerEssai({ api: apiDe(nonAutorise), token: "T", etape: steps[0], entrees: {}, echantillons: {}, confirmer: false });
  egal(s401.etat, "non_autorise", "une clé refusée se distingue");
}

// ── Résultat replié, borné ─────────────────────────────────────────────────

{
  const court = E.apercuDuResultat({ structured: { a: 1 }, text: '{"a":1}' });
  porte(court, '"a": 1', "l'aperçu est lisible");
  const gros = E.apercuDuResultat({ structured: { x: "y".repeat(9000) } });
  verifier(gros.length < 4200 && gros.endsWith("…"), "un gros résultat est tronqué");
  egal(E.apercuDuResultat({ text: "bonjour" }), "bonjour", "sans structure : le texte");
}

bilan("compositeur-essai");
