// Le brouillon du compositeur ne perd rien : ce que l'écran n'édite pas passe intact.
//
// Défaut d'origine : l'écran réécrivait chaque étape depuis des champs plats et
// détruisait `step_id`, `when`, `foreach`, `poll`, `gpu`, `retry`... d'une
// composition écrite par un assistant. Cette suite tient le contrat inverse :
// le brouillon garde l'objet d'étape tel que le moteur le lit.

import "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";
import { copie, definitionRiche, detailDe } from "./compositeur-fixtures.mjs";

const D = await import("../../mcp_gateway/atelier/web/js/ui/compositeur/definition.js");

// ── Aller-retour sans perte ────────────────────────────────────────────────

{
  const detail = detailDe();
  const original = copie(detail.definition);
  const brouillon = D.brouillonDepuis(detail);
  const corps = D.corpsPourServeur(brouillon);
  egal(corps.definition.steps, original.steps, "chargée puis enregistrée sans modification : les étapes sont identiques");
  egal(corps.definition.input_schema, original.input_schema, "le schéma d'entrée aussi, clés inconnues comprises");
  egal(corps.name, "studio", "le nom part tel quel");
  egal(corps.description, "Le studio d'images", "la description aussi");
  egal(Object.keys(corps).sort(), ["definition", "description", "name"], "le corps ne porte que nom, description, définition");
  egal(detail.definition, original, "la définition chargée n'a pas été modifiée en place");
  verifier(brouillon.steps !== detail.definition.steps, "le brouillon travaille sur une copie");
}

{
  // Clés inconnues au niveau de la définition : elles traversent aussi.
  const detail = detailDe({ ...copie(definitionRiche), notes: { a: 1 } });
  const corps = D.corpsPourServeur(D.brouillonDepuis(detail));
  egal(corps.definition.notes, { a: 1 }, "une clé inconnue de la définition traverse");
  verifier(!("status" in corps.definition), "l'état reste au serveur");
}

{
  // Modifier un champ n'en touche aucun autre.
  const brouillon = D.brouillonDepuis(detailDe());
  brouillon.steps[0].label = "Autre libellé";
  const corps = D.corpsPourServeur(brouillon);
  egal(corps.definition.steps[0].step_id, "lister", "renommer le libellé ne change pas l'identifiant");
  egal(corps.definition.steps[0].label, "Autre libellé", "le libellé change");
  egal(corps.definition.steps[0].cle_inconnue, { a: [1, 2] }, "la clé inconnue est restée");
  egal(corps.definition.steps[2].foreach.autre, true, "le bloc foreach garde sa clé inconnue");
  egal(corps.definition.steps[3].wait_until.poll.inconnue, 1, "le bloc poll garde sa clé inconnue");
  egal(corps.definition.steps[9], definitionRiche.steps[9], "un type d'étape inconnu est conservé tel quel");
}

// ── Identifiants d'étape ───────────────────────────────────────────────────

egal(D.identifiantUnique("outil", []), "outil", "premier identifiant : la base");
egal(D.identifiantUnique("outil", ["outil"]), "outil2", "le suivant prend un numéro");
egal(D.identifiantUnique("outil", ["outil", "outil2"]), "outil3", "puis le suivant");
egal(D.identifiantUnique("outil", ["outil2"]), "outil", "un trou se comble par la base si elle est libre");
egal(D.identifiantUnique("Mon étape !", []), "mon_etape", "une base à accents est ramenée à un identifiant lisible");
egal(D.identifiantUnique("", []), "etape", "une base vide donne un identifiant");

{
  const e = D.etapeVierge("tool", ["outil"]);
  egal(e.step_id, "outil2", "une étape vierge reçoit un identifiant libre");
  egal([e.type, e.tool, e.parameters], ["tool", "", {}], "une étape outil vierge");
  for (const cle of ["parametersTexte", "message", "wait_seconds", "label"]) {
    verifier(!(cle in e), `plus de champ plat « ${cle} »`);
  }
}
egal(D.etapeVierge("wait_until", []).step_id, "attendre", "attendre : identifiant « attendre »");
egal(D.etapeVierge("wait_until", []).wait_until, { wait_seconds: 60 }, "attendre une durée");
{
  const job = D.etapeVierge("wait_job", ["attendre"]);
  egal(job.type, "wait_until", "attendre un job est un wait_until côté moteur");
  verifier(job.wait_until.poll && job.rejouable === true, "avec son bloc poll, rejouable");
  egal(job.wait_until.poll.done_when, { path: "structured.state", in: ["done", "succeeded"] }, "condition de fin proposée");
  egal(D.genreDEtape(job), "wait_job", "le formulaire d'un job se reconnaît à son poll");
  egal(D.genreDEtape(D.etapeVierge("wait_until")), "wait_until", "le formulaire d'une durée aussi");
}
egal(D.etapeVierge("foreach").foreach, { items: "", do: { tool: "", parameters: {} }, max_items: 50, concurrency: 1, on_error: "stop" }, "pour chaque vierge");
egal(D.etapeVierge("subcomposition").subcomposition, { composition: "", inputs: {} }, "sous-composition vierge");
egal(D.etapeVierge("agent").agent, "", "agent vierge");
egal(D.etapeVierge("approval").approval, { message: "", reponse_par: "personne" }, "approbation vierge : la personne répond");
{
  const q = D.etapeVierge("elicit");
  egal(q.elicit.schema.type, "object", "demander : le moteur exige un schéma objet");
  egal(q.elicit.message, "", "demander : message vide");
}
egal(D.genreDEtape({ type: "wait_callback" }), "inconnu", "un type que le formulaire ne connaît pas");

{
  const dup = D.dupliquerEtape(definitionRiche.steps[0], ["lister", "controle"]);
  egal(dup.step_id, "lister2", "une copie reçoit un nouvel identifiant");
  egal(dup.cle_inconnue, { a: [1, 2] }, "la copie garde tout");
  dup.cle_inconnue.a.push(3);
  egal(definitionRiche.steps[0].cle_inconnue, { a: [1, 2] }, "la copie est profonde");
}

// ── Entrées déclarées et citées ────────────────────────────────────────────

egal(
  D.entreesCitees([{ step_id: "a", parameters: { x: "${input.sujet}", y: "avant ${input.nombre.sous} après", z: "$${input.faux}" } }]),
  ["nombre", "sujet"],
  "les entrées citées, chemin imbriqué ramené à l'entrée, échappement ignoré"
);
egal(D.entreesCitees([{ parameters: { x: "${input.a ?? 3}" } }]), ["a"], "une citation avec repli compte");
egal(D.entreesCitees([{ when: { path: "input.zz", equals: 1 } }]), [], "un chemin de condition n'est pas une citation");

{
  const b = D.brouillonDepuis(detailDe());
  b.steps[1].parameters = { q: "${input.nouveau}" };
  const lignes = D.entreesAffichees(b);
  egal(lignes.map((l) => l.nom), ["sujet", "nombre", "nouveau"], "les entrées déclarées, puis celles que les étapes citent");
  egal(lignes[2].declaree, false, "une entrée citée mais non déclarée se dit");
  egal(lignes[0], { nom: "sujet", type: "string", description: "Le sujet", requis: true, declaree: true }, "une entrée déclarée");
  const corps = D.corpsPourServeur(b);
  egal(corps.definition.input_schema.properties.nouveau, { type: "string", title: "nouveau" }, "ajoutée en texte, comme le serveur");
  egal(corps.definition.input_schema.required, ["nouveau", "sujet"], "et obligatoire, comme le serveur");
  egal(b.input_schema.properties.nouveau, undefined, "le brouillon, lui, n'est pas modifié par l'envoi");
}

{
  // Renommer une entrée réécrit les citations des étapes, et elles seules.
  const steps = copie(definitionRiche.steps);
  D.renommerEntree(steps, "sujet", "theme");
  egal(steps[0].parameters.query, "${input.theme}", "la citation suit le nom");
  egal(steps[8].parameters.sujet, "${input.theme}", "partout");
  egal(steps[1].when.not.path, "input.nombre", "un autre chemin n'est pas touché");
  D.renommerEntree(steps, "nombre", "quantite");
  egal(steps[1].when.not.path, "input.quantite", "le chemin d'une condition suit aussi");
  egal(steps[2].when.path, "input.quantite", "dans toutes les conditions");
  egal(steps[2].foreach.items, "${lister.structured.images}", "le reste est intact");
  egal(steps[0].tool, "genimg__list", "les champs sans citation aussi");
}

// ── Une entrée citée dans un `when` doit être déclarée : le serveur le dira, l'écran n'invente rien ──
{
  const b = D.brouillonVide();
  egal(b.steps.length, 1, "un brouillon neuf a une étape");
  egal(b.steps[0].step_id, "outil", "d'identifiant « outil »");
  egal(b.input_schema, { type: "object", properties: {}, required: [] }, "sans entrée");
  egal(D.corpsPourServeur(b).definition.steps[0], { step_id: "outil", type: "tool", tool: "", parameters: {} }, "et rien d'autre");
}

{
  // Copie d'une composition : repartir de zéro côté identité, étapes intactes.
  const b = D.brouillonDepuis(detailDe(), { copie: true });
  egal(b.id, null, "une copie n'a pas d'identifiant de composition");
  egal(b.name, "studio_copie", "son nom le dit");
  egal(D.corpsPourServeur(b).definition.steps, definitionRiche.steps, "les étapes sont identiques");
}

{
  // Une étape sans identifiant (écrite à la main) en reçoit un, comme le serveur le fait, sans rien perdre d'autre.
  const detail = detailDe({
    name: "x",
    description: "",
    input_schema: { type: "object", properties: {} },
    steps: [
      { label: "Chercher les images", type: "tool", tool: "a__b", parameters: {}, inconnue: 1 },
      { type: "tool", tool: "a__lister", parameters: {} },
      { type: "tool", tool: "a__lister", parameters: {} },
      { step_id: "garde", type: "approval", approval: { message: "?" } },
    ],
  });
  const b = D.brouillonDepuis(detail);
  egal(b.steps.map((s) => s.step_id), ["chercher_les_images", "lister", "lister2", "garde"], "un identifiant lisible, unique, pour chaque étape qui n'en avait pas");
  egal(b.steps[0].inconnue, 1, "le reste de l'étape est intact");
}

bilan("compositeur-definition");
