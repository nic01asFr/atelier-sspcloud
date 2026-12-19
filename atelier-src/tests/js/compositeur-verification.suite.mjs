// La validation en direct : le serveur dit ce qui ne va pas, pendant la saisie.
//
// Tenu ici : le délai anti-rebond (une frappe ne part pas seule), les messages
// du serveur affichés tels quels, leur rattachement à l'étape qu'ils nomment, et
// surtout qu'un serveur muet ne soit jamais un arrêt silencieux.

import "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const V = await import("../../mcp_gateway/atelier/web/js/ui/compositeur/verification.js");

/** Une minuterie à la main : rien ne part tant que le test ne le décide pas. */
function fausseMinuterie() {
  const taches = new Map();
  let n = 0;
  return {
    planifier: (fn, ms) => {
      n += 1;
      taches.set(n, { fn, ms });
      return n;
    },
    annuler: (id) => taches.delete(id),
    en_attente: () => taches.size,
    delais: () => [...taches.values()].map((t) => t.ms),
    declencher: async () => {
      const liste = [...taches.entries()];
      taches.clear();
      for (const [, t] of liste) await t.fn();
    },
  };
}

function monter({ reponse, delaiMs } = {}) {
  const m = fausseMinuterie();
  const appels = [];
  const verdicts = [];
  const majs = [];
  const v = V.creerVerificateur({
    lire: () => ({ name: "n", description: "", definition: { steps: [], input_schema: {} } }),
    verifier: async (corps) => {
      appels.push(corps);
      return reponse ? reponse(corps) : { ok: true, errors: [] };
    },
    poser: (verdict) => verdicts.push(verdict),
    surMaj: (verdict) => majs.push(verdict),
    minuterie: m,
    delaiMs,
  });
  return { v, m, appels, verdicts, majs };
}

// ── Anti-rebond ────────────────────────────────────────────────────────────

{
  const { v, m, appels } = monter();
  v.demander();
  v.demander();
  v.demander();
  egal(appels.length, 0, "rien ne part pendant la frappe");
  egal(m.en_attente(), 1, "plusieurs frappes : une seule échéance");
  egal(m.delais(), [600], "délai d'environ 600 ms");
  await m.declencher();
  egal(appels.length, 1, "une seule vérification pour la rafale");
  egal(appels[0].definition.input_schema, {}, "le corps est celui du brouillon");
}

{
  const { v, m, appels } = monter({ delaiMs: 250 });
  v.demander();
  egal(m.delais(), [250], "le délai est réglable");
  await m.declencher();
  egal(appels.length, 1, "puis part");
}

// ── Les états visibles ─────────────────────────────────────────────────────

{
  const { v, m, verdicts, majs } = monter();
  v.demander();
  egal(verdicts.at(-1).etat, "verification", "dès la saisie : « Vérification… »");
  egal(V.libelleDuVerdict(verdicts.at(-1)), "Vérification…", "le mot de l'état");
  await m.declencher();
  egal(verdicts.at(-1), { etat: "ok", ok: true, errors: [] }, "serveur content : état ok");
  egal(V.libelleDuVerdict(verdicts.at(-1)), "Aucune erreur trouvée", "le mot de l'état ok");
  egal(majs.length, verdicts.length, "chaque état est annoncé à l'écran");
}

{
  const { v, m, verdicts } = monter({ reponse: () => ({ ok: false, errors: ["Étape « a » : outil MCP requis", "name requis"] }) });
  v.demander();
  await m.declencher();
  egal(verdicts.at(-1), { etat: "erreurs", ok: false, errors: ["Étape « a » : outil MCP requis", "name requis"] }, "les messages sont gardés tels que le serveur les donne");
  egal(V.libelleDuVerdict(verdicts.at(-1)), "2 problèmes à corriger", "le compte, au pluriel");
  egal(V.libelleDuVerdict({ etat: "erreurs", errors: ["x"] }), "1 problème à corriger", "au singulier");
}

{
  // Serveur muet : jamais un arrêt silencieux.
  const { v, m, verdicts } = monter({ reponse: () => { throw new Error("réseau"); } });
  v.demander();
  await m.declencher();
  egal(verdicts.at(-1).etat, "muet", "le serveur n'a pas répondu : état « muet »");
  egal(V.libelleDuVerdict(verdicts.at(-1)), "Le serveur n’a pas répondu — nouvel essai à la prochaine modification", "le mot de l'état muet");
  // La modification suivante relance.
  const avant = verdicts.length;
  v.demander();
  egal(m.en_attente(), 1, "la prochaine modification replanifie");
  verifier(verdicts.length > avant && verdicts.at(-1).etat === "verification", "et le redit : « Vérification… »");
}

{
  // Une 401 n'est pas un serveur muet : la session est finie.
  let sortie = 0;
  const m = fausseMinuterie();
  const v = V.creerVerificateur({
    lire: () => ({}),
    verifier: async () => { const e = new Error("non"); e.status = 401; throw e; },
    poser: () => {},
    surNonAutorise: () => { sortie += 1; },
    minuterie: m,
  });
  v.demander();
  await m.declencher();
  egal(sortie, 1, "une clé refusée est remontée, pas avalée");
}

{
  // Une réponse tardive d'une vérification périmée ne remplace pas la récente.
  const m = fausseMinuterie();
  const verdicts = [];
  const portes = [];
  const v = V.creerVerificateur({
    lire: () => ({}),
    verifier: () => new Promise((resolve) => portes.push(resolve)),
    poser: (x) => verdicts.push(x),
    minuterie: m,
  });
  v.demander();
  const premiere = m.declencher();
  await Promise.resolve();
  v.demander();
  const seconde = m.declencher();
  await Promise.resolve();
  portes[1]({ ok: true, errors: [] });
  await seconde;
  portes[0]({ ok: false, errors: ["périmée"] });
  await premiere;
  egal(verdicts.at(-1).etat, "ok", "la réponse périmée est ignorée");
}

{
  // Sans brouillon (écran fermé), rien ne part.
  const m = fausseMinuterie();
  let appels = 0;
  const v = V.creerVerificateur({ lire: () => null, verifier: async () => { appels += 1; return { ok: true, errors: [] }; }, poser: () => {}, minuterie: m });
  v.demander();
  await m.declencher();
  egal(appels, 0, "pas de brouillon, pas d'appel");
  v.demander();
  v.annuler();
  egal(m.en_attente(), 0, "annuler retire l'échéance");
}

{
  const { v, appels } = monter();
  await v.maintenant();
  egal(appels.length, 1, "« maintenant » vérifie sans attendre");
}

// ── Rattacher un message à l'étape qu'il nomme ─────────────────────────────

{
  const etapes = [
    { step_id: "lister", label: "Lister les images" },
    { step_id: "controle" },
    { step_id: "rendu", label: "Rendu" },
  ];
  const erreurs = [
    "Étape « lister » : timeout_seconds doit être un nombre de secondes positif",
    "step controle: tool requis",
    "Étape « Rendu » : outil MCP requis",
    "Référence ${zzz.text} : étape « zzz » inconnue ou ordre invalide",
    "name requis",
    "Étape « controle » : when : chemin illisible",
  ];
  const p = V.messagesParEtape(erreurs, etapes);
  egal(p.lister, [erreurs[0]], "un message qui cite « x » va à l'étape x");
  egal(p.controle, [erreurs[1], erreurs[5]], "« step x » aussi, et plusieurs messages s'additionnent");
  egal(p.rendu, [erreurs[2]], "le libellé cité retrouve son étape");
  egal(Object.keys(p).sort(), ["controle", "lister", "rendu"], "un message qui ne nomme aucune étape reste global");
  egal(V.messagesParEtape(["step lister2: x"], etapes), {}, "un identifiant qui en prolonge un autre ne s'y rattache pas");
  egal(V.messagesParEtape(["Étape « a.b » : x"], [{ step_id: "a.b" }]), { "a.b": ["Étape « a.b » : x"] }, "les caractères spéciaux d'un identifiant ne cassent pas la recherche");
}

bilan("compositeur-verification");
