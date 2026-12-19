// Les appels réseau des variantes d'outil, et la façon dont leurs refus remontent.
//
// Le serveur répond parfois par un détail structuré (`{message, problemes}`,
// `{message, obsolete}`, `{message, ecarts}`) : la personne doit lire le
// message du serveur tel quel, pas un fragment de JSON.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";

installerDom();

const appels = [];
let reponse = { status: 200, corps: {} };
globalThis.fetch = async (url, init = {}) => {
  appels.push({ url: String(url), methode: init.method || "GET", corps: init.body });
  const { status, corps } = reponse;
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "Statut",
    json: async () => {
      if (corps === undefined) throw new Error("pas de corps");
      return corps;
    },
  };
};

const api = await import("../../mcp_gateway/atelier/web/js/api.js");

async function refuse(appel) {
  try {
    await appel();
  } catch (e) {
    return e;
  }
  return null;
}

// ── Créer une variante ─────────────────────────────────────────────────────

{
  reponse = { status: 200, corps: { id: "v1", tool: "atelier__v1", avertissements: ["x"] } };
  const corps = { tool: "srv__outil", name: "V", description: "", modes: { a: { mode: "fixe", value: 1 } } };
  const rendu = await api.createToolVariant("t", corps);
  const a = appels.at(-1);
  egal(a.url, "/v1/mcp/tool-variants", "la création va à la route des variantes");
  egal(a.methode, "POST", "en POST");
  egal(JSON.parse(a.corps), corps, "avec le corps reçu, sans le déformer");
  egal(rendu.avertissements, ["x"], "la réponse, avertissements compris, est rendue");
}

// ── Reconfirmer la source ──────────────────────────────────────────────────

{
  reponse = { status: 200, corps: { id: "c 1", obsolete: null } };
  const rendu = await api.reconfirmerLaSource("t", "c 1");
  const a = appels.at(-1);
  egal(a.url, "/v1/compositions/c%201/reconfirmer-la-source", "la route est celle de la reconfirmation, l'identifiant échappé");
  egal(a.methode, "POST", "en POST");
  egal(a.corps, undefined, "sans corps");
  egal(rendu.id, "c 1", "la composition est rendue");
}

// ── Les refus ──────────────────────────────────────────────────────────────

{
  reponse = {
    status: 409,
    corps: { detail: { message: "Elle ne s'accorde plus à l'outil.", problemes: ["« limite » a changé de type", "« q » a disparu"] } },
  };
  const e = await refuse(() => api.reconfirmerLaSource("t", "c1"));
  egal(e.status, 409, "le statut reste lu");
  egal(e.message, "Elle ne s'accorde plus à l'outil.", "le message du serveur est le message de l'erreur, tel quel");
  egal(e.detail.problemes, ["« limite » a changé de type", "« q » a disparu"], "les problèmes restent lisibles");
}

{
  reponse = {
    status: 409,
    corps: { detail: { message: "Variante obsolète : l'outil a changé.", obsolete: { raison: "modifie", differences: ["a"] } } },
  };
  const e = await refuse(() => api.actOnComposition("t", "c1", "execute", { inputs: {} }));
  egal(e.message, "Variante obsolète : l'outil a changé.", "le refus d'un lancement obsolète se lit tel quel");
  egal(e.detail.obsolete.raison, "modifie", "et son détail reste joint");
}

{
  reponse = { status: 400, corps: { detail: { message: "« limite » est imposé par la variante.", ecarts: ["limite"] } } };
  const e = await refuse(() => api.actOnComposition("t", "c1", "execute", { inputs: { limite: 3 } }));
  egal(e.message, "« limite » est imposé par la variante.", "un paramètre imposé passé à tort : le message du serveur");
  egal(e.detail.ecarts, ["limite"], "avec ses écarts");
}

{
  reponse = { status: 400, corps: { detail: "La valeur fixée n'a pas le bon type." } };
  const e = await refuse(() => api.createToolVariant("t", {}));
  egal(e.message, "La valeur fixée n'a pas le bon type.", "un détail en chaîne passe comme avant");
  egal(e.status, 400, "avec son statut");
}

{
  // Un détail structuré sans message : on garde le JSON, comme avant.
  reponse = { status: 422, corps: { detail: [{ loc: ["body", "tool"], msg: "requis" }] } };
  const e = await refuse(() => api.createToolVariant("t", {}));
  porte(e.message, "requis", "un détail sans message garde sa forme brute");
  verifier(e.status === 422, "et son statut");

  reponse = { status: 500, corps: undefined };
  const f = await refuse(() => api.createToolVariant("t", {}));
  egal(f.message, "Statut", "sans corps lisible, le texte du statut");
}

bilan("variante-api");
