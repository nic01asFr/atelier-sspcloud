// Les définitions que les suites du compositeur se partagent.
//
// `definitionRiche` porte tous les types d'étape que le moteur connaît, des
// clés que l'écran ne dessine pas (`cle_inconnue`, `extra`, `autre`...) et des
// blocs entiers qu'il ne sait pas éditer (`wait_callback`) : c'est ce que
// l'enregistrement doit laisser passer sans y toucher. Les étapes portent aussi
// les clés vides que le serveur ajoute (`tool: null`, `optional: false`).

export const definitionRiche = {
  name: "studio",
  description: "Le studio d'images",
  status: "temporary",
  input_schema: {
    type: "object",
    properties: {
      sujet: { type: "string", title: "sujet", description: "Le sujet" },
      nombre: { type: "number", title: "nombre" },
    },
    required: ["sujet"],
    additionalProperties: false,
  },
  steps: [
    {
      step_id: "lister",
      label: "Lister",
      type: "tool",
      tool: "genimg__list",
      parameters: { query: "${input.sujet}", limite: 3 },
      optional: true,
      timeout_seconds: 90,
      retry: { max: 2, delay_seconds: 5 },
      rejouable: true,
      cle_inconnue: { a: [1, 2] },
      reveil: { service: "genimg", attente_max_s: 600, apres: "laisser" },
      gpu: { projet: "genimg", liberer: "apres_etape" },
    },
    {
      step_id: "controle",
      type: "tool",
      tool: "x__check",
      parameters: {},
      when: { not: { path: "input.nombre", lt: 3 } },
      extra: "garde",
    },
    {
      step_id: "vignettes",
      type: "foreach",
      tool: null,
      parameters: {},
      optional: false,
      timeout_seconds: null,
      foreach: {
        items: "${lister.structured.images}",
        do: { tool: "genimg__vignette", parameters: { image: "${_item}" }, note: "x" },
        max_items: 20,
        concurrency: 2,
        on_error: "continue",
        autre: true,
      },
      when: { path: "input.nombre", gte: 2 },
    },
    {
      step_id: "rendu",
      type: "wait_until",
      rejouable: true,
      wait_until: {
        poll: {
          tool: "h3video__job_status",
          parameters: { job_id: "${lister.structured.job_id}" },
          done_when: { path: "structured.state", in: ["done"] },
          failed_when: { path: "structured.state", in: ["error"] },
          every_seconds: 30,
          max_seconds: 3600,
          max_errors: 3,
          inconnue: 1,
        },
      },
    },
    { step_id: "pause", type: "wait_until", wait_until: { wait_seconds: 30, until: "+5m" } },
    {
      step_id: "question",
      type: "elicit",
      tool: null,
      parameters: {},
      optional: false,
      timeout_seconds: null,
      elicit: {
        message: "Quoi ?",
        schema: { type: "object", properties: { a: { type: "string" } }, required: ["a"] },
        ttl_seconds: 600,
      },
    },
    {
      step_id: "accord",
      type: "approval",
      approval: {
        message: "D'accord ?",
        reponse_par: "personne_ou_agent",
        ttl_seconds: 3600,
        response_schema: { type: "object" },
      },
    },
    {
      step_id: "fin",
      type: "subcomposition",
      subcomposition: { composition: "habiller", inputs: { image: "${rendu.structured.url}" } },
    },
    { step_id: "lanceur", type: "agent", agent: "veille", parameters: { sujet: "${input.sujet}" } },
    { step_id: "futur", type: "wait_callback", wait_callback: { x: 1 } },
  ],
};

/** Ce que `GET /v1/compositions/{id}` rend pour cette définition. */
export function detailDe(definition = definitionRiche, id = "c1") {
  return {
    id,
    name: definition.name,
    description: definition.description,
    status: "temporary",
    input_schema: definition.input_schema,
    steps: definition.steps.length,
    definition,
  };
}

export const copie = (v) => JSON.parse(JSON.stringify(v));
