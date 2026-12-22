// La gestion des profils d'outils : ce que la page montre, et ce que chaque geste fait faire à la passerelle.

import { EvenementSimule, installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { createState } from "../../mcp_gateway/atelier/web/js/state.js";
import { createProfilsOutils } from "../../mcp_gateway/atelier/web/js/controllers/profils-outils.js";
import {
  CLE_NOUVEAU_PROFIL,
  cleDeProfil,
  connecteursDisponibles,
  connecteursDuProfil,
  ficheDeProfil,
  formulaireDeProfil,
  ligneDeProfil,
} from "../../mcp_gateway/atelier/web/js/ui/profils-outils.js";

const doc = installerDom();

const catalog = {
  org: [{ id: "wikichat", name: "Mémoire" }, { id: "qgis", name: "QGIS" }],
  personal: [{ id: "mon-mcp", name: "Mon MCP" }],
};
const disponibles = connecteursDisponibles(catalog);
egal(disponibles.map((d) => `${d.portee}:${d.id}`), ["org:wikichat", "org:qgis", "registry:mon-mcp"], "les connecteurs disponibles : organisation d'abord, puis les siens");
egal(connecteursDuProfil({ org_servers: ["qgis"], registry_servers: ["mon-mcp", "inconnu"] }, disponibles), ["QGIS", "Mon MCP", "inconnu"], "un profil nomme ses connecteurs, et garde l'identifiant de celui qu'il ne connaît plus");

// ── La liste et la fiche ────────────────────────────────────────────────
const org = { kind: "org", id: "tout", label: "Tout", description: "Tout le pool", org_servers: ["wikichat"], registry_servers: [], tool_allowlist: [], editable: false };
const perso = { kind: "custom", id: "carto", label: "Cartographie", description: "QGIS seul", org_servers: ["qgis"], registry_servers: [], tool_allowlist: ["a", "b"], editable: true };

{
  const l = ligneDeProfil({ profil: perso, actif: true, selectionne: true, onSelect: () => {}, doc });
  verifier(l.textContent.includes("Cartographie") && l.textContent.includes("actif"), "la ligne dit le nom et « actif »");
  verifier(l.textContent.includes("le vôtre"), "un profil perso se dit « le vôtre »");
  verifier(l.getAttribute("aria-current") === "true", "la ligne sélectionnée est marquée");
  verifier(ligneDeProfil({ profil: org, actif: false, selectionne: false, onSelect: () => {}, doc }).textContent.includes("de l'organisation"), "un profil d'organisation se dit tel");
}
{
  const gestes = [];
  const actions = { activer: () => gestes.push("activer"), modifier: () => gestes.push("modifier"), supprimer: () => gestes.push("supprimer") };
  const f = ficheDeProfil({ profil: perso, actif: false, disponibles, actions, doc });
  const btn = (t) => f.querySelectorAll("button").find((b) => b.textContent === t);
  verifier(f.textContent.includes("QGIS"), "la fiche nomme les connecteurs");
  verifier(f.textContent.includes("Limité à 2 outils"), "la limite d'outils se dit, en lecture");
  verifier(f.textContent.includes("règle le profil de l'interface") && f.textContent.includes("par sa définition"), "la fiche dit ce que « Activer » règle : l'interface, pas les clients distants ; un agent le reçoit par sa définition");
  btn("Activer ce profil").click();
  btn("Modifier").click();
  btn("Supprimer").click();
  egal(gestes, ["activer", "modifier", "supprimer"], "chaque bouton appelle son geste");
  const fo = ficheDeProfil({ profil: org, actif: false, disponibles, actions, doc });
  verifier(!fo.querySelectorAll("button").some((b) => b.textContent === "Modifier" || b.textContent === "Supprimer"), "un profil d'organisation ne se modifie ni ne se supprime ici");
  const fa = ficheDeProfil({ profil: perso, actif: true, disponibles, actions, doc });
  const actif = fa.querySelectorAll("button").find((b) => b.textContent === "Profil actif");
  verifier(actif && actif.disabled, "un profil déjà actif n'offre pas de l'activer encore");
  verifier(ficheDeProfil({ profil: perso, actif: false, disponibles, actions, travail: "Activation…", doc }).textContent.includes("Activation…"), "un travail en cours se dit");
  verifier(ficheDeProfil({ profil: perso, actif: false, disponibles, actions, erreur: "Refusé", doc }).textContent.includes("Refusé"), "une erreur se dit");
}

// ── Le formulaire ───────────────────────────────────────────────────────
{
  const vu = [];
  const choisis = new Set(["org:qgis"]);
  const form = formulaireDeProfil({
    nouveau: false,
    valeurs: { nom: "Cartographie", description: "x", choisis },
    disponibles,
    actions: { changer: (c, v) => vu.push([c, v]), basculer: (c) => vu.push(["basculer", c]), enregistrer: () => vu.push("enregistrer"), annuler: () => vu.push("annuler") },
    doc,
  });
  const cases = form.querySelectorAll("input").filter((i) => i.type === "checkbox");
  egal(cases.length, 3, "une case par connecteur");
  egal(cases.map((c) => c.checked), [false, true, false], "les connecteurs du profil sont cochés");
  verifier(form.querySelector("#profil-nom").value === "Cartographie", "le nom est repris");
  verifier(form.querySelectorAll("label").some((l) => l.getAttribute("for") === "profil-nom"), "le champ nom a son libellé");
  cases[0].dispatchEvent(new EvenementSimule("change", { bubbles: true }));
  egal(vu, [["basculer", "org:wikichat"]], "cocher un connecteur le dit, avec sa portée");
  form.dispatchEvent(new EvenementSimule("submit", { bubbles: true }));
  egal(vu.at(-1), "enregistrer", "valider le formulaire enregistre");
  form.querySelectorAll("button").find((b) => b.textContent === "Annuler").click();
  egal(vu.at(-1), "annuler", "Annuler annule");
}

// ── Le formulaire, avec les outils : par service, par outil, par composition ──
const services = [
  { key: "meta:compositions", group: "Compositions", tools: [{ name: "composition_veille", short: "veille" }, { name: "composition_carte", short: "carte", label: "carte, variante de render" }] },
  { key: "wikichat", label: "Mémoire", tools: [{ name: "wikichat__recall", short: "recall", description: "Retrouver une note" }, { name: "wikichat__remember", short: "remember" }] },
  { key: "qgis", label: "QGIS", tools: [{ name: "qgis__lire", short: "lire" }] },
];
{
  const vu = [];
  const valeurs = { nom: "N", description: "", choisis: new Set(["org:wikichat"]), outils: null };
  const retour = (nom) => (valeurs.outils = nom);
  const form = formulaireDeProfil({
    nouveau: true,
    valeurs,
    disponibles,
    outils: services,
    actions: {
      changer() {},
      basculer: (c) => {
        vu.push(["service", c]);
        valeurs.choisis.has(c) ? valeurs.choisis.delete(c) : valeurs.choisis.add(c);
      },
      basculerOutil: (n) => {
        vu.push(["outil", n]);
        valeurs.outils = new Set(["wikichat__remember", "composition_veille", "composition_carte"]);
      },
      reglerService: (noms, coche) => vu.push(["service-tout", noms, coche]),
      enregistrer() {},
      annuler() {},
    },
    doc,
  });
  const outil = (nom) => form.querySelectorAll("input").find((i) => i.dataset.outil === nom);
  verifier(outil("wikichat__recall") && outil("wikichat__remember"), "un connecteur choisi montre ses outils, un par un");
  const bloc = (cle) => form.querySelectorAll(".profil-outils").find((b) => b.dataset.service === cle);
  egal(bloc("org:wikichat").hidden, false, "les outils d'un connecteur choisi se voient");
  egal(bloc("org:qgis").hidden, true, "ceux d'un connecteur non choisi se cachent : rien à cocher pour un service qu'on ne propose pas");
  verifier(outil("composition_veille") && outil("composition_carte"), "les compositions se cochent aussi, à part");
  egal(outil("wikichat__recall").checked, true, "sans limite, tout est coché");
  verifier(form.textContent.includes("Aucune limite"), "l'état « aucune limite » se dit");
  verifier(form.textContent.includes("2 sur 2"), "le compte d'un service se dit « n sur m »");
  verifier(form.textContent.includes("carte, variante de render"), "une composition garde son libellé");
  outil("wikichat__recall").dispatchEvent(new EvenementSimule("change", { bubbles: true }));
  egal(vu.at(-1), ["outil", "wikichat__recall"], "cocher un outil le dit, par son nom complet");
  egal(outil("wikichat__recall").checked, false, "l'écran suit la limite que le geste a posée");
  egal(outil("wikichat__remember").checked, true, "les autres restent cochés");
  verifier(form.textContent.includes("Limite active") && form.textContent.includes("1 sur 2"), "une limite se dit, avec le compte à jour");
  verifier(form.textContent.includes("ajouté plus tard"), "et dit ce qui arrive à un outil ajouté plus tard");
  const tout = form.querySelectorAll("button").filter((b) => b.textContent === "Tout décocher");
  verifier(tout.length >= 1, "un service offre « Tout décocher »");
  tout[0].click();
  egal(vu.at(-1)[0], "service-tout", "« Tout décocher » règle le service entier");
  egal(vu.at(-1)[2], false, "dans le sens demandé");
}
{
  // Les outils ne sont pas lus : le formulaire reste ce qu'il était et le dit.
  const form = formulaireDeProfil({
    nouveau: false,
    valeurs: { nom: "N", description: "", choisis: new Set(["org:qgis"]), outils: null },
    disponibles,
    outils: null,
    actions: { changer() {}, basculer() {}, enregistrer() {}, annuler() {} },
    doc,
  });
  egal(form.querySelectorAll("input").filter((i) => i.dataset.outil).length, 0, "sans outils lus, rien à cocher un par un");
  verifier(form.textContent.includes("limite actuelle est conservée"), "et le formulaire dit que la limite actuelle est conservée");
}
{
  // La fiche en lecture : combien d'outils sont proposés, par service et pour les compositions.
  const profil = { kind: "custom", id: "p", label: "P", org_servers: ["wikichat", "qgis"], registry_servers: [], tool_allowlist: ["wikichat__recall", "composition_veille"], editable: true };
  const f = ficheDeProfil({ profil, actif: false, disponibles, outils: services, actions: { activer() {}, modifier() {}, supprimer() {} }, doc });
  verifier(f.textContent.includes("Mémoire") && f.textContent.includes("1 sur 2"), "la fiche dit combien d'outils d'un service sont proposés");
  verifier(f.textContent.includes("QGIS") && f.textContent.includes("0 sur 1"), "un service dont rien n'est proposé le dit aussi");
  verifier(f.textContent.includes("Compositions") && f.textContent.includes("1 sur 2"), "et les compositions");
  const sans = ficheDeProfil({ profil: { ...profil, tool_allowlist: [] }, actif: false, disponibles, outils: services, actions: { activer() {}, modifier() {}, supprimer() {} }, doc });
  verifier(sans.textContent.includes("Tous les outils"), "sans limite, la fiche dit que tout est proposé");
}

// ── Le contrôleur, avec une passerelle simulée ──────────────────────────
function monde() {
  const etat = createState();
  etat.token = "t";
  let profils = structuredClone({ active: { kind: "org", id: "tout" }, org: [org], custom: [perso] });
  const appels = [];
  const api = {
    getMcpProfiles: async () => structuredClone(profils),
    activateMcpProfile: async (_t, c) => {
      appels.push(["activer", c]);
      profils.active = { kind: c.kind, id: c.id };
      return {};
    },
    createMcpProfile: async (_t, corps) => {
      appels.push(["creer", corps]);
      if (corps.name === "Refusé") throw Object.assign(new Error("Identifiant réservé"), { status: 400 });
      profils.custom.push({ kind: "custom", id: "nouveau-profil", label: corps.name, description: corps.description, org_servers: corps.org_servers, registry_servers: corps.registry_servers, tool_allowlist: [] });
      return structuredClone(profils);
    },
    updateMcpProfile: async (_t, id, corps) => {
      appels.push(["modifier", id, corps]);
      Object.assign(profils.custom.find((p) => p.id === id), { label: corps.name, org_servers: corps.org_servers });
      return structuredClone(profils);
    },
    deleteMcpProfile: async (_t, id) => {
      appels.push(["supprimer", id]);
      profils.custom = profils.custom.filter((p) => p.id !== id);
      return structuredClone(profils);
    },
  };
  let rendus = 0;
  const confirmations = [];
  const ctl = createProfilsOutils({ state: etat, render: () => rendus++, logout: () => {}, api, confirmer: (m) => (confirmations.push(m), true) });
  return { etat, ctl, appels, confirmations, rendus: () => rendus };
}

{
  const m = monde();
  await m.ctl.charger();
  egal(m.etat.mcpProfiles.custom.length, 1, "charger lit les profils");
  m.ctl.selectionner(m.etat.mcpProfiles.custom[0]);
  egal(m.etat.selectedConnectorId, cleDeProfil("custom", "carto"), "choisir un profil le sélectionne dans la page");
  verifier(m.ctl.profilSelectionne().id === "carto", "et le retrouve");
  await m.ctl.activer();
  egal(m.appels.at(-1), ["activer", { kind: "custom", id: "carto" }], "activer appelle la passerelle avec le bon profil");
  verifier(m.ctl.estActif(m.etat.mcpProfiles.custom[0]), "le profil activé est relu comme actif");
}
{
  const m = monde();
  await m.ctl.charger();
  m.ctl.nouveau();
  egal(m.etat.selectedConnectorId, CLE_NOUVEAU_PROFIL, "« Nouveau profil » ouvre la page de création");
  await m.ctl.enregistrer();
  verifier(m.etat.profilsOutils.erreur.includes("nom"), "sans nom, la création le demande");
  egal(m.appels.length, 0, "et n'appelle pas la passerelle");
  m.ctl.changer("nom", "Veille");
  m.ctl.basculer("org:wikichat");
  m.ctl.basculer("registry:mon-mcp");
  m.ctl.basculer("registry:mon-mcp");
  await m.ctl.enregistrer();
  egal(m.appels.at(-1), ["creer", { name: "Veille", description: "", org_servers: ["wikichat"], registry_servers: [] }], "créer envoie le nom et les connecteurs cochés, séparés par portée");
  egal(m.etat.selectedConnectorId, cleDeProfil("custom", "nouveau-profil"), "le profil créé s'ouvre");
  egal(m.etat.profilsOutils.edition, null, "le formulaire se ferme");
}
{
  const m = monde();
  await m.ctl.charger();
  m.ctl.nouveau();
  m.ctl.changer("nom", "Refusé");
  await m.ctl.enregistrer();
  egal(m.etat.profilsOutils.erreur, "Identifiant réservé", "un refus de la passerelle se dit tel quel");
  verifier(m.etat.profilsOutils.edition !== null, "et le formulaire reste ouvert, la saisie gardée");
}
{
  const m = monde();
  await m.ctl.charger();
  m.ctl.selectionner(m.etat.mcpProfiles.custom[0]);
  m.ctl.modifier();
  egal([...m.etat.profilsOutils.edition.choisis], ["org:qgis"], "modifier reprend les connecteurs du profil");
  m.ctl.changer("nom", "Carto 2");
  await m.ctl.enregistrer();
  const [, id, corps] = m.appels.at(-1);
  egal(id, "carto", "modifier vise le bon profil");
  verifier(!("tool_allowlist" in corps) && !("meta_tools" in corps), "et ne dit rien de la limite d'outils : la passerelle la garde");
}
{
  const m = monde();
  await m.ctl.charger();
  m.ctl.selectionner(m.etat.mcpProfiles.custom[0]);
  await m.ctl.supprimer();
  verifier(m.confirmations[0].includes("Cartographie"), "supprimer demande confirmation en nommant le profil");
  egal(m.appels.at(-1), ["supprimer", "carto"], "puis supprime");
  egal(m.etat.selectedConnectorId, null, "et quitte la page du profil supprimé");

  m.ctl.selectionner(m.etat.mcpProfiles.org[0]);
  const avant = m.appels.length;
  await m.ctl.supprimer();
  egal(m.appels.length, avant, "un profil d'organisation ne se supprime pas");
}

// ── Le contrôleur : la limite d'outils ──────────────────────────────────
function mondeAvecOutils() {
  const m = monde();
  m.etat.mcpOverview = { catalog };
  m.etat.toolsByService = structuredClone(services);
  return m;
}
{
  // Créer avec un outil décoché : la limite naît, avec tout le reste de ce que le profil propose.
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.ctl.nouveau();
  m.ctl.changer("nom", "Veille");
  m.ctl.basculer("org:wikichat");
  egal(m.etat.profilsOutils.edition.outils, null, "un profil neuf n'a aucune limite");
  m.ctl.basculerOutil("wikichat__recall");
  egal([...m.etat.profilsOutils.edition.outils].sort(), ["composition_carte", "composition_veille", "wikichat__remember"], "décocher un outil : le reste de ce que le profil propose reste coché");
  await m.ctl.enregistrer();
  const corps = m.appels.at(-1)[1];
  egal(corps.tool_allowlist.sort(), ["composition_carte", "composition_veille", "wikichat__remember"], "créer envoie la limite, outil par outil");
}
{
  // Décocher une composition : même mécanique.
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.ctl.nouveau();
  m.ctl.changer("nom", "Sans carte");
  m.ctl.basculer("org:wikichat");
  m.ctl.basculerOutil("composition_carte");
  await m.ctl.enregistrer();
  egal(m.appels.at(-1)[1].tool_allowlist.sort(), ["composition_veille", "wikichat__recall", "wikichat__remember"], "une composition décochée n'est pas proposée");
}
{
  // Sans limite, on envoie une liste vide : c'est ainsi que la passerelle comprend « tout ».
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.ctl.nouveau();
  m.ctl.changer("nom", "Tout");
  m.ctl.basculer("org:wikichat");
  await m.ctl.enregistrer();
  egal(m.appels.at(-1)[1].tool_allowlist, [], "sans limite : liste vide");
}
{
  // Un service ajouté alors qu'une limite existe est proposé en entier ; retiré, il emporte ses outils.
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.ctl.nouveau();
  m.ctl.changer("nom", "Deux");
  m.ctl.basculer("org:wikichat");
  m.ctl.basculerOutil("wikichat__recall");
  m.ctl.basculer("org:qgis");
  verifier(m.etat.profilsOutils.edition.outils.has("qgis__lire"), "un service ajouté sous limite est coché en entier");
  m.ctl.basculer("org:qgis");
  verifier(!m.etat.profilsOutils.edition.outils.has("qgis__lire"), "un service retiré emporte ses outils");
}
{
  // Régler un service entier d'un geste, puis tout recocher : la limite disparaît.
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.ctl.nouveau();
  m.ctl.changer("nom", "Tout décoché");
  m.ctl.basculer("org:wikichat");
  m.ctl.reglerService(["wikichat__recall", "wikichat__remember"], false);
  egal([...m.etat.profilsOutils.edition.outils].sort(), ["composition_carte", "composition_veille"], "tout décocher un service : seules restent les compositions");
  m.ctl.reglerService(["wikichat__recall", "wikichat__remember"], true);
  egal(m.etat.profilsOutils.edition.outils, null, "tout recocher : plus de limite");
}
{
  // Modifier un profil limité : la limite se reprend, et un nom que l'écran ne connaît pas (un agent exposé) est conservé.
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.etat.mcpProfiles.custom[0].tool_allowlist = ["qgis__lire", "agent_bati"];
  m.ctl.selectionner(m.etat.mcpProfiles.custom[0]);
  m.ctl.modifier();
  egal([...m.etat.profilsOutils.edition.outils].sort(), ["agent_bati", "qgis__lire"], "modifier reprend la limite du profil");
  await m.ctl.enregistrer();
  const corps = m.appels.at(-1)[2];
  verifier(corps.tool_allowlist.includes("agent_bati"), "un agent exposé en outil, que l'écran ne montre pas, est conservé");
  verifier(corps.tool_allowlist.includes("qgis__lire"), "et l'outil coché reste");
}
{
  // Recocher tout un profil limité : on envoie [] pour lever la limite.
  const m = mondeAvecOutils();
  await m.ctl.charger();
  m.etat.mcpProfiles.custom[0].tool_allowlist = ["qgis__lire"];
  m.ctl.selectionner(m.etat.mcpProfiles.custom[0]);
  m.ctl.modifier();
  m.ctl.reglerService(["qgis__lire"], true);
  m.ctl.reglerService(["composition_veille", "composition_carte"], true);
  await m.ctl.enregistrer();
  egal(m.appels.at(-1)[2].tool_allowlist, [], "tout recoché : liste vide, la limite est levée");
}
{
  // Outils non lus : la limite du profil n'est pas touchée.
  const m = monde();
  await m.ctl.charger();
  m.etat.mcpProfiles.custom[0].tool_allowlist = ["a", "b"];
  m.ctl.selectionner(m.etat.mcpProfiles.custom[0]);
  m.ctl.modifier();
  await m.ctl.enregistrer();
  verifier(!("tool_allowlist" in m.appels.at(-1)[2]), "sans outils lus, rien n'est dit de la limite : la passerelle la garde");
}

bilan("profils-outils");
