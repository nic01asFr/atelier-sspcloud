// La limite d'outils d'un profil : par service, par outil, par composition.
// Ce que la passerelle sait faire (`tool_allowlist`) devient un réglage qu'on voit et qu'on coche.

import { bilan, egal, verifier } from "./verifier.mjs";

import {
  allowlistPourEnvoi,
  apresChoixDeService,
  basculerUnOutil,
  limiteDuProfil,
  nomsConserves,
  reglerDesOutils,
  nomsDesCompositions,
  nomsDuService,
  resumeDeLaLimite,
  tousLesNomsConnus,
  universDuProfil,
} from "../../mcp_gateway/atelier/web/js/ui/profils-limite.js";

const disponibles = [
  { id: "wikichat", nom: "Mémoire", portee: "org" },
  { id: "qgis", nom: "QGIS", portee: "org" },
  { id: "mon-mcp", nom: "Mon MCP", portee: "registry" },
];
// La forme de GET /v1/mcp/tools : une clé par service (« registry:<id> » pour les siens), et les compositions à part.
const services = [
  { key: "meta:acces", label: "Chercher et appeler un outil", group: "Accès aux outils", tools: [{ name: "gateway_find_tools", short: "find" }] },
  { key: "meta:compositions", label: "Compositions disponibles", group: "Compositions", tools: [{ name: "composition_veille", short: "veille" }, { name: "composition_carte", short: "carte", label: "carte — variante de render" }] },
  { key: "wikichat", label: "Mémoire", group: "Plateforme", tools: [{ name: "wikichat__recall", short: "recall" }, { name: "wikichat__remember", short: "remember" }] },
  { key: "qgis#lecture", label: "QGIS : lecture", group: "Mes connecteurs", tools: [{ name: "qgis__lire", short: "lire" }] },
  { key: "qgis#ecriture", label: "QGIS : écriture", group: "Mes connecteurs", tools: [{ name: "qgis__ecrire", short: "ecrire" }, { name: "qgis__effacer", short: "effacer" }] },
  { key: "registry:mon-mcp", label: "Mon MCP", group: "Mes connecteurs", tools: [{ name: "mon-mcp__a", short: "a" }] },
];

// ── Quels outils porte un service ──
egal(nomsDuService(disponibles[0], services), ["wikichat__recall", "wikichat__remember"], "un service de l'organisation : ses outils, par sa clé");
egal(nomsDuService(disponibles[2], services), ["mon-mcp__a"], "un service à soi : sa clé commence par « registry: »");
egal(nomsDuService(disponibles[1], services), ["qgis__lire", "qgis__ecrire", "qgis__effacer"], "un service éclaté en familles (« qgis#lecture ») rend tous ses outils, sans doublon");
egal(nomsDuService({ id: "absent", portee: "org" }, services), [], "un service sans outil connu n'invente rien");
egal(nomsDesCompositions(services), ["composition_veille", "composition_carte"], "les compositions promues sont listées à part");
egal(nomsDesCompositions([]), [], "sans compositions : rien");

// ── L'ensemble de ce que le profil propose ──
{
  const u = universDuProfil(new Set(["org:wikichat", "registry:mon-mcp"]), disponibles, services);
  egal([...u].sort(), ["composition_carte", "composition_veille", "mon-mcp__a", "wikichat__recall", "wikichat__remember"], "les outils des services choisis, plus toutes les compositions");
  egal(universDuProfil(new Set(), disponibles, services).size, 2, "aucun service choisi : il reste les compositions");
}

// ── Lire la limite d'un profil ──
egal(limiteDuProfil({ tool_allowlist: [] }), null, "pas de liste : aucune limite, tout est proposé");
egal(limiteDuProfil({}), null, "pas de champ : aucune limite");
egal([...limiteDuProfil({ tool_allowlist: ["a", "b"] })], ["a", "b"], "une liste devient l'ensemble des outils cochés");

// ── Cocher et décocher un outil ──
{
  const universe = new Set(["a", "b", "c"]);
  const sans_b = basculerUnOutil(null, "b", universe);
  egal([...sans_b].sort(), ["a", "c"], "décocher un outil sans limite : la limite naît, avec tout le reste coché");
  egal(basculerUnOutil(sans_b, "b", universe), null, "tout recocher : la limite disparaît");
  egal([...basculerUnOutil(sans_b, "a", universe)], ["c"], "décocher encore retire un deuxième outil");
  egal(sans_b.has("b"), false, "l'ensemble d'origine n'est pas modifié");
}

// ── Cocher ou décocher plusieurs outils d'un coup (« tout cocher » d'un service) ──
{
  const universe = new Set(["a", "b", "c"]);
  egal([...reglerDesOutils(null, ["a", "b"], false, universe)], ["c"], "tout décocher d'un service sans limite : la limite naît");
  egal(reglerDesOutils(new Set(["c"]), ["a", "b"], true, universe), null, "tout cocher le reste : la limite disparaît");
  egal([...reglerDesOutils(new Set(["c"]), ["a"], true, universe)].sort(), ["a", "c"], "tout cocher une partie");
}

// ── Cocher ou décocher un service entier ──
{
  const noms = ["qgis__lire", "qgis__ecrire"];
  const universe = new Set(["x", ...noms]);
  egal(apresChoixDeService(null, noms, true, universe), null, "sans limite, cocher un service ne crée pas de limite");
  egal(apresChoixDeService(null, noms, false, universe), null, "ni le décocher");
  egal([...apresChoixDeService(new Set(["x"]), noms, true, new Set(["x", "y", ...noms]))].sort(), ["qgis__ecrire", "qgis__lire", "x"], "avec une limite, un service qu'on ajoute est proposé en entier");
  egal([...apresChoixDeService(new Set(["x", ...noms]), noms, false, new Set(["x", "y"]))], ["x"], "un service retiré emporte ses outils");
  egal(apresChoixDeService(new Set(["x", ...noms]), ["b"], true, new Set(["x", ...noms, "b"])), null, "si tout est coché, la limite disparaît");
}

// ── Ce qu'on envoie à la passerelle ──
{
  const connus = tousLesNomsConnus(disponibles, services);
  verifier(connus.has("wikichat__recall") && connus.has("composition_carte") && connus.has("qgis__ecrire"), "tous les noms que l'écran connaît");
  verifier(!connus.has("gateway_find_tools"), "les outils de pilotage ne se cochent pas : ils sont toujours là");

  const universe = new Set(["wikichat__recall", "wikichat__remember", "composition_veille"]);
  egal(allowlistPourEnvoi({ outils: null, universe, conserves: ["agent_x"] }), [], "sans limite : liste vide, c'est la façon de dire « tout »");
  egal(allowlistPourEnvoi({ outils: new Set(["wikichat__recall"]), universe, conserves: [] }), ["wikichat__recall"], "une limite : les outils cochés");
  egal(allowlistPourEnvoi({ outils: new Set(["wikichat__recall", "qgis__lire"]), universe, conserves: [] }), ["wikichat__recall"], "un outil d'un service décoché n'est pas envoyé");
  egal(allowlistPourEnvoi({ outils: new Set(["wikichat__recall"]), universe, conserves: ["agent_bati"] }), ["wikichat__recall", "agent_bati"], "ce que l'écran ne montre pas (un agent exposé en outil) est conservé");
}
{
  egal(nomsConserves({ tool_allowlist: ["wikichat__recall", "agent_bati", "zzz__vieux"] }, disponibles, services), ["agent_bati", "zzz__vieux"], "les noms que l'écran ne connaît pas sont repérés, pour ne pas les perdre à l'enregistrement");
  egal(nomsConserves({ tool_allowlist: [] }, disponibles, services), [], "sans liste : rien à conserver");
  egal(nomsConserves({ tool_allowlist: ["a"] }, disponibles, null), ["a"], "outils non lus : tout est conservé tel quel");
}

// ── Le résumé en lecture, sur la fiche ──
{
  const profil = { org_servers: ["wikichat"], registry_servers: ["mon-mcp"], tool_allowlist: ["wikichat__recall", "composition_veille"] };
  const r = resumeDeLaLimite(profil, disponibles, services);
  egal(r.services, [{ nom: "Mémoire", propose: 1, total: 2 }, { nom: "Mon MCP", propose: 0, total: 1 }], "par service : combien d'outils sont proposés sur combien");
  egal(r.compositions, { propose: 1, total: 2 }, "et combien de compositions");
  egal(resumeDeLaLimite({ org_servers: ["wikichat"], tool_allowlist: [] }, disponibles, services), null, "sans limite : rien à résumer");
  egal(resumeDeLaLimite(profil, disponibles, null), null, "outils non lus : rien à dire de plus que le nombre");
}

bilan("profils-limite");
