// Demander ou executer : sur la fiche d'un connecteur, outil par outil, en mots.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const doc = installerDom();
const { sectionDuConnecteur, selectDAutorisation } = await import("../../mcp_gateway/atelier/web/js/ui/autorisations.js");

const outils = [
  { name: "webtools__search", short: "search" },
  { name: "webtools__publish", short: "publish" },
];

function choisir(select, valeur) {
  select.value = valeur;
  select.dispatchEvent(new Event("change"));
}

{
  const vus = [];
  const sec = sectionDuConnecteur({
    service: "webtools",
    outils,
    reglages: { publish: "demander" },
    lectures: ["search"],
    regler: (outil, valeur) => vus.push(`${outil || "*"}=${valeur}`),
    rendreLibres: () => vus.push("lectures"),
    doc,
  });
  verifier(sec.textContent.includes("demande avant chaque appel"), "le defaut est dit");
  verifier(sec.textContent.includes("lecture seule"), "ce que l'outil declare est dit en mots");
  const selects = [...sec.querySelectorAll("select")];
  egal(selects.length, 3, "un choix pour le service, un par outil");
  choisir(selects[0], "libre");
  choisir(selects[1], "libre");
  const bouton = [...sec.querySelectorAll("button")].find((b) => b.textContent.includes("lecture"));
  bouton?.click();
  egal(vus.join(), "*=libre,search=libre,lectures", "chaque geste part avec son outil");
}
{
  const sec = sectionDuConnecteur({ service: "webtools", outils, reglages: { search: "libre" }, lectures: ["search"], regler() {}, rendreLibres() {}, doc });
  verifier(![...sec.querySelectorAll("button")].length, "plus rien a proposer quand les lectures sont deja libres");
}
{
  let recu = null;
  const s = selectDAutorisation({ valeur: "demander", defaut: "Comme le service", etiquette: "publish", onChoix: (v) => (recu = v), doc });
  egal(s.getAttribute("aria-label"), "publish : demander ou exécuter", "le choix se nomme pour le clavier et les lecteurs");
  choisir(s, "");
  egal(recu, "", "revenir au defaut efface");
}

{
  const { formulaireDeProfil } = await import("../../mcp_gateway/atelier/web/js/ui/profils-outils.js");
  const vus = [];
  const form = formulaireDeProfil({
    nouveau: true,
    valeurs: { nom: "", description: "", choisis: new Set(["registry:webtools"]), outils: null, autorisations: {} },
    disponibles: [{ id: "webtools", nom: "webtools", portee: "registry" }],
    outils: [{ key: "registry:webtools", tools: outils }],
    actions: { autoriser: (cle, v) => vus.push(`${cle}=${v}`), changer() {}, basculer() {}, annuler() {}, enregistrer() {} },
    doc,
  });
  const selects = [...form.querySelectorAll("select")];
  egal(selects.length, 3, "dans un profil : un choix pour le service, un par outil");
  choisir(selects[0], "libre");
  choisir(selects[1], "demander");
  egal(vus.join(), "webtools=libre,webtools__search=demander", "le profil retient le service et l'outil qualifie");
}

bilan("autorisations");
