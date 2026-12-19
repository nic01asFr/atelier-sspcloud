// La création d'une variante d'outil : un mode par paramètre (exposé, fixé, caché).
//
// Ce que l'écran demande, et ce qu'il envoie au serveur. Le serveur compile la
// variante ; l'écran ne fait que lui donner, paramètre par paramètre, ce que la
// personne a réglé — avec les bons types, car « 3 » n'est pas 3 et « false »
// n'est pas faux — et refuser de créer une variante qui n'apporte rien.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const { champsDeVariante, corpsDeVariante, ouvrirVariante } = await import(
  "../../mcp_gateway/atelier/web/js/ui/tool-variant.js"
);

const PROPS = {
  project: { type: "string", description: "Le projet visé" },
  limite: { type: "integer", description: "Nombre maximal" },
  actif: { type: "boolean" },
  format: { type: "string", enum: ["court", "long"] },
  etiquettes: { type: "array", items: { type: "string" } },
  cle_api: { type: "string" },
};
const REQUIS = ["project"];
const SUGGESTIONS = {
  projets: [{ value: "atelier", label: "Atelier" }],
  chemins: [],
  agents: [],
};

const champ = (champs, nom) => champs.find((c) => c.name === nom);
const options = (c) => c.options.map((o) => o.value);

// ── Les champs : un choix de mode par paramètre, des réglages à la demande ──

{
  const champs = champsDeVariante({ props: PROPS, requis: REQUIS, short: "outil", suggestions: SUGGESTIONS });
  for (const cle of Object.keys(PROPS)) {
    const mode = champ(champs, `mode__${cle}`);
    verifier(!!mode, `« ${cle} » a son choix de mode`);
    egal(mode.type, "select", `le mode de « ${cle} » est une liste`);
    egal(options(mode), ["expose", "fixe", "cache"], `« ${cle} » propose les trois modes`);
    egal(mode.value, "expose", `« ${cle} » est exposé par défaut`);
    egal(
      mode.options.map((o) => o.label),
      ["Exposé", "Fixé", "Caché"],
      "les modes se disent en français",
    );
  }
  egal(champ(champs, "mode__project").label, "project *", "un paramètre obligatoire le dit");
  egal(champ(champs, "mode__limite").label, "limite", "et un facultatif non");
  porte(champ(champs, "mode__project").hint, "Le projet visé", "la description de l'outil aide à choisir");

  // Exposé : nom (pré-rempli), description (pré-remplie), défaut.
  const nom = champ(champs, "nom__project");
  egal(nom.value, "project", "le nom pour l'appelant est pré-rempli du nom d'origine");
  egal(nom.showWhen, { name: "mode__project", value: "expose" }, "il ne se montre qu'en mode exposé");
  egal(nom.pattern, "[A-Za-z_][A-Za-z0-9_]*", "le navigateur le contrôle comme un identifiant");
  const desc = champ(champs, "desc__project");
  egal(desc.value, "Le projet visé", "la description est pré-remplie de celle de l'outil");
  egal(desc.showWhen, { name: "mode__project", value: "expose" }, "elle ne se montre qu'en mode exposé");
  egal(champ(champs, "desc__actif").value, "", "sans description d'origine, le champ est vide");
  egal(
    champ(champs, "defaut__project").showWhen,
    { name: "mode__project", value: "expose" },
    "la valeur par défaut ne se montre qu'en mode exposé",
  );

  // Fixé ou caché : la valeur imposée, avec le contrôle du type.
  const valeur = champ(champs, "valeur__project");
  egal(valeur.showWhen, { name: "mode__project", values: ["fixe", "cache"] }, "la valeur imposée sert aux deux modes");
  egal(valeur.datalist, SUGGESTIONS.projets, "les suggestions de projets sont gardées");
  egal(champ(champs, "defaut__project").datalist, SUGGESTIONS.projets, "y compris pour la valeur par défaut");

  egal(champ(champs, "valeur__limite").type, "number", "un entier se saisit en nombre");
  egal(champ(champs, "defaut__limite").type, "number", "la valeur par défaut aussi");
  const oui = champ(champs, "valeur__actif");
  egal(oui.type, "select", "un booléen est une liste oui/non");
  egal(options(oui), ["", "true", "false"], "avec un choix vide pour forcer à choisir");
  egal(oui.options.slice(1).map((o) => o.label), ["oui", "non"], "dits en français");
  egal(options(champ(champs, "valeur__format")), ["", "court", "long"], "une liste fermée reste une liste fermée");
  porte(champ(champs, "valeur__etiquettes").placeholder, "séparées par des virgules", "un tableau se saisit en virgules");
  egal(options(champ(champs, "defaut__actif")), ["", "true", "false"], "le défaut booléen est aussi une liste");
  verifier(champ(champs, "defaut__actif").options[0].label !== champ(champs, "valeur__actif").options[0].label,
    "le choix vide ne dit pas la même chose pour un défaut et pour une valeur imposée");
}

{
  // Un outil sans paramètre : une phrase, pas de champ de mode.
  const champs = champsDeVariante({ props: {}, requis: [], short: "x", suggestions: SUGGESTIONS });
  verifier(!champs.some((c) => String(c.name || "").startsWith("mode__")), "aucun paramètre, aucun mode");
  porte(champs.map((c) => c.label || "").join(" "), "ne prend aucun paramètre", "la page le dit");
  verifier(champs.some((c) => c.name === "__nom") && champs.some((c) => c.name === "__desc"), "le nom et la description restent");
}

// ── Le corps envoyé au serveur ─────────────────────────────────────────────

const TOUT_EXPOSE = Object.fromEntries(Object.keys(PROPS).map((c) => [`mode__${c}`, "expose"]));
const donnees = (extra) => ({ __nom: "Ma variante", __desc: "Pour essayer", ...TOUT_EXPOSE, ...extra });
const corps = (data) => corpsDeVariante({ outil: { name: "srv__outil" }, props: PROPS, data });
const refus = (data) => {
  try {
    corps(data);
    return null;
  } catch (e) {
    return e.message;
  }
};

{
  // Fixé, caché, et valeurs typées.
  const b = corps(
    donnees({
      mode__limite: "fixe",
      valeur__limite: "0",
      mode__actif: "cache",
      valeur__actif: "false",
      mode__etiquettes: "fixe",
      valeur__etiquettes: "a, b ,, c",
      mode__format: "fixe",
      valeur__format: "long",
    }),
  );
  egal(b.tool, "srv__outil", "l'outil source");
  egal(b.name, "Ma variante", "le nom affiché");
  egal(b.description, "Pour essayer", "la description");
  egal(
    b.modes,
    {
      limite: { mode: "fixe", value: 0 },
      actif: { mode: "cache", value: false },
      etiquettes: { mode: "fixe", value: ["a", "b", "c"] },
      format: { mode: "fixe", value: "long" },
    },
    "un nombre nul et un faux restent des valeurs ; un tableau est découpé ; les exposés intacts ne sont pas cités",
  );
  verifier(!("parameters" in b), "l'ancienne forme n'est plus envoyée");
}

{
  // Exposé : renommé, redécrit, avec défaut typé.
  const b = corps(
    donnees({
      nom__project: "dossier",
      desc__project: "Le dossier du projet",
      defaut__project: "atelier",
      defaut__limite: "10",
      nom__limite: "limite",
      desc__limite: "Nombre maximal",
      defaut__actif: "true",
      defaut__etiquettes: "x, y",
    }),
  );
  egal(
    b.modes,
    {
      project: { mode: "expose", name: "dossier", description: "Le dossier du projet", default: "atelier" },
      limite: { mode: "expose", default: 10 },
      actif: { mode: "expose", default: true },
      etiquettes: { mode: "expose", default: ["x", "y"] },
    },
    "seul ce qui change est envoyé ; les défauts sont typés",
  );
}

{
  // Un renommage seul, ou une redescription seule, apporte quelque chose.
  egal(corps(donnees({ nom__cle_api: "jeton" })).modes, { cle_api: { mode: "expose", name: "jeton" } }, "un renommage suffit");
  egal(corps(donnees({ desc__cle_api: "La clé" })).modes, { cle_api: { mode: "expose", description: "La clé" } }, "une redescription suffit");
  // Les champs masqués ne sont pas envoyés par la modale : leur absence ne casse rien.
  const sansChamps = { __nom: "V", mode__project: "fixe", valeur__project: "atelier" };
  egal(corps(sansChamps).modes, { project: { mode: "fixe", value: "atelier" } }, "un mode non renseigné vaut exposé");
}

{
  // Une variante qui n'apporte rien.
  const m = refus(donnees({ nom__project: "project", desc__project: "Le projet visé" }));
  verifier(m !== null, "tout exposé, rien changé : refusé");
  porte(m, "n’apporte rien", "le message dit pourquoi");
  porte(m, "fixez", "et ce qu'il faut faire");
  verifier(refus({ ...donnees({}), __nom: "" }) !== null, "sans nom : refusé");
  porte(refus({ ...donnees({ mode__limite: "fixe", valeur__limite: "1" }), __nom: "  " }), "nom", "le message parle du nom");
}

{
  // Valeurs imposées : obligatoires et bien typées.
  porte(refus(donnees({ mode__limite: "fixe", valeur__limite: "" })), "limite", "une valeur fixée manquante le dit");
  porte(refus(donnees({ mode__limite: "cache", valeur__limite: "" })), "limite", "une valeur cachée manquante aussi");
  porte(refus(donnees({ mode__limite: "fixe", valeur__limite: "abc" })), "nombre", "un nombre qui n'en est pas un est refusé");
  porte(refus(donnees({ mode__limite: "fixe", valeur__limite: "1.5" })), "entier", "un entier décimal est refusé");
  porte(refus(donnees({ mode__actif: "fixe", valeur__actif: "" })), "actif", "un oui/non non choisi est refusé");
  porte(refus(donnees({ mode__etiquettes: "fixe", valeur__etiquettes: " , " })), "etiquettes", "une liste vide est refusée");
  porte(refus(donnees({ defaut__limite: "abc" })), "nombre", "un défaut faux est refusé aussi");
}

{
  // Noms pour l'appelant : identifiants, et distincts.
  porte(refus(donnees({ nom__project: "mon projet" })), "identifiant", "un nom avec espace est refusé");
  porte(refus(donnees({ nom__project: "1projet" })), "identifiant", "un nom qui commence par un chiffre aussi");
  porte(refus(donnees({ nom__project: "limite" })), "limite", "deux paramètres sous le même nom : refusé");
  egal(
    corps(donnees({ nom__project: "limite", mode__limite: "fixe", valeur__limite: "3" })).modes.project.name,
    "limite",
    "un nom pris par un paramètre fixé est libre : l'appelant ne voit pas ce dernier",
  );
}

// ── Ouvrir la modale, de bout en bout ──────────────────────────────────────

const erreurServeur = (message) => Object.assign(new Error(message), { status: 400 });
const attendre = () => new Promise((r) => setImmediate(r));

function monde({ schema, creation } = {}) {
  const state = S.createState();
  state.token = "session";
  state.piloteOverview = { agents: [{ id: "veille", name: "Veille" }] };
  state.projects = [{ slug: "atelier", title: "Atelier", path: "/p/atelier", kind: "code" }];
  const appels = { schema: [], creation: [], rendus: 0, ouvertures: [], creees: [] };
  const api = {
    mcpToolSchema: async (_t, outil) => {
      appels.schema.push(outil);
      if (schema instanceof Error) throw schema;
      return schema || { schema: { properties: PROPS, required: REQUIS }, short: "Lire un projet" };
    },
    createToolVariant: async (_t, body) => {
      appels.creation.push(body);
      if (creation instanceof Error) throw creation;
      return creation || { id: "v1", tool: "atelier__v1", composition: {}, validation: {}, avertissements: [] };
    },
  };
  const openModal = (_s, opts) => appels.ouvertures.push(opts);
  return { state, api, appels, openModal, render: () => (appels.rendus += 1) };
}

{
  const m = monde();
  await ouvrirVariante({
    state: m.state,
    outil: { name: "srv__outil", short: "x" },
    render: m.render,
    api: m.api,
    openModal: m.openModal,
    onCreated: async (c) => m.appels.creees.push(c),
  });
  egal(m.appels.schema, ["srv__outil"], "le schéma de l'outil est lu");
  egal(m.appels.ouvertures.length, 1, "la modale s'ouvre");
  const o = m.appels.ouvertures[0];
  egal(o.title, "Personnaliser un outil", "avec son titre");
  porte(o.lead, "Lire un projet", "et la phrase de l'outil");
  verifier(o.fields.some((c) => c.name === "mode__project"), "les champs de mode y sont");

  // Envoi : succès, onCreated est appelé comme avant.
  await o.onSubmit(donnees({ mode__limite: "fixe", valeur__limite: "5" }));
  egal(m.appels.creation.length, 1, "la création part");
  egal(m.appels.creation[0].modes, { limite: { mode: "fixe", value: 5 } }, "avec les modes");
  egal(m.appels.creees.length, 1, "onCreated est appelé");
  egal(m.appels.creees[0].id, "v1", "avec la réponse du serveur");
  egal(m.state.error, "", "sans avertissement, aucune bannière");
}

{
  // Un avertissement du serveur est montré, sans bloquer.
  const m = monde({
    creation: {
      id: "v2",
      tool: "atelier__v2",
      composition: {},
      validation: {},
      avertissements: ["La valeur fixée pour « cle_api » ressemble à un secret.", "Autre remarque."],
    },
  });
  const ordre = [];
  await ouvrirVariante({
    state: m.state,
    outil: { name: "srv__outil", short: "x" },
    render: () => {
      ordre.push(["rendu", m.state.error]);
      m.appels.rendus += 1;
    },
    api: m.api,
    openModal: m.openModal,
    onCreated: async () => ordre.push(["cree"]),
  });
  await m.appels.ouvertures[0].onSubmit(donnees({ mode__cle_api: "cache", valeur__cle_api: "abc" }));
  porte(m.state.error, "ressemble à un secret", "l'avertissement du serveur est montré en bannière");
  porte(m.state.error, "Autre remarque.", "tous le sont");
  porte(m.state.error, "créée", "avec la mention que la variante existe");
  egal(ordre[0], ["cree"], "onCreated passe d'abord");
  verifier(ordre.some((e) => e[0] === "rendu" && e[1].includes("secret")), "l'écran est redessiné avec la bannière");
}

{
  // Le refus du serveur remonte dans la modale, et rien n'est créé deux fois.
  const m = monde({ creation: erreurServeur("La valeur de « limite » doit être un entier.") });
  await ouvrirVariante({
    state: m.state,
    outil: { name: "srv__outil", short: "x" },
    render: m.render,
    api: m.api,
    openModal: m.openModal,
    onCreated: async (c) => m.appels.creees.push(c),
  });
  let message = null;
  try {
    await m.appels.ouvertures[0].onSubmit(donnees({ mode__limite: "fixe", valeur__limite: "5" }));
  } catch (e) {
    message = e.message;
  }
  egal(message, "La valeur de « limite » doit être un entier.", "le message du serveur est relancé tel quel");
  egal(m.appels.creees.length, 0, "onCreated n'est pas appelé");
  egal(m.state.error, "", "et aucune bannière ne double la modale");

  // Une variante qui n'apporte rien n'atteint jamais le serveur.
  const avant = m.appels.creation.length;
  let refuse = null;
  try {
    await m.appels.ouvertures[0].onSubmit(donnees({}));
  } catch (e) {
    refuse = e.message;
  }
  porte(refuse, "n’apporte rien", "la variante vide est refusée");
  egal(m.appels.creation.length, avant, "sans appel au serveur");
}

{
  // Le schéma illisible : on le dit à l'écran, sans ouvrir de modale.
  const m = monde({ schema: new Error("Outil inconnu") });
  await ouvrirVariante({
    state: m.state,
    outil: { name: "srv__fantome", short: "x" },
    render: m.render,
    api: m.api,
    openModal: m.openModal,
  });
  egal(m.appels.ouvertures.length, 0, "pas de modale sans schéma");
  porte(m.state.error, "Outil inconnu", "l'erreur est montrée");
  verifier(m.appels.rendus >= 1, "l'écran est redessiné");
}

bilan("variante-creation");
