// La fiche d'un projet : tout ce qui s'y rattache sur une page, et un manque qui se dit.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { construireFiche, dateLisible, libelleDuMode } from "../../mcp_gateway/atelier/web/js/ui/fiche-projet.js";

const doc = installerDom();

const projet = { slug: "atlas", title: "Atlas des écoles", path: "/work/atlas", created_at: "2026-12-12T10:00:00+00:00", updated_at: "2026-12-20T10:00:00+00:00" };
const conversations = [
  { session_id: "s1", title: "Premier jet", state: "idle", turns: 3 },
  { session_id: "s2", title: "", state: "idle", turns: 1 },
];
const appels = [];
const actions = {
  nouvelle: () => appels.push("nouvelle"),
  ouvrir: (id) => appels.push(`ouvrir:${id}`),
  services: () => appels.push("services"),
};

egal(libelleDuMode("acceptEdits"), "Édite · demande le reste", "un mode se dit comme le compositeur le dit");
egal(libelleDuMode("autre"), "Défaut de l'Atelier", "un mode inconnu se dit sans jargon");
egal(dateLisible("pas une date"), "", "une date illisible ne s'affiche pas");
verifier(dateLisible("2026-12-20T10:00:00+00:00").includes("2026"), "une date se lit en français");

{
  const f = construireFiche({
    projet,
    conversations,
    mode: { mode: "acceptEdits", effectif: "acceptEdits", source: "projet" },
    connecteurs: { connecteurs: [{ id: "atelier", name: "Accès aux outils", active: true }, { id: "x", name: "X", active: false }], heriteDuPool: true },
    creations: [{ nom: "carte", titre: "Carte des écoles", etat: "pret", mode: "serveur", ouvrir: "/v1/apps/atlas/carte/ouvrir" }, { nom: "casse", etat: "invalide", ouvrir: "/x" }],
    actions,
    doc,
  });
  verifier(f.textContent.includes("Atlas des écoles"), "la fiche porte le nom du projet");
  verifier(f.textContent.includes("/work/atlas"), "et son dossier");
  verifier(f.textContent.includes("Créé le") && f.textContent.includes("modifié le"), "et ses dates");
  egal(f.querySelectorAll("h3").map((h) => h.textContent), ["Conversations", "Configuration", "Créations"], "trois sections");
  const lignes = f.querySelectorAll("button").filter((b) => b.className.includes("fiche-ligne"));
  egal(lignes.length, 2, "une ligne par conversation");
  verifier(lignes[1].textContent.startsWith("s2") || lignes[1].textContent.length > 0, "une conversation sans titre garde un nom lisible");
  lignes[0].click();
  f.querySelector(".fiche-nouvelle").click();
  f.querySelector(".fiche-gerer").click();
  egal(appels, ["ouvrir:s1", "nouvelle", "services"], "chaque geste appelle son action");
  verifier(f.textContent.includes("Accès aux outils") && !f.textContent.includes(", X"), "seuls les connecteurs actifs sont nommés");
  verifier(f.textContent.includes("tout ce qui est branché"), "un projet qui hérite du pool le dit");
  verifier(f.textContent.includes("(réglé pour ce projet)"), "un mode réglé pour le projet le dit");
  verifier(f.textContent.includes("Carte des écoles"), "une création se nomme par son titre");
  verifier(f.textContent.includes("serveur · prête"), "son mode et son état se disent en clair");
  const liens = f.querySelectorAll("a");
  egal(liens.length, 1, "un lien Ouvrir pour la création ouvrable, aucun pour un manifeste invalide");
  egal(liens[0].getAttribute("href"), "/v1/apps/atlas/carte/ouvrir", "le lien mène à l'ouverture de la création");
  verifier(liens[0].getAttribute("aria-label").includes("Carte des écoles"), "le lien dit ce qu'il ouvre");
}
{
  const f = construireFiche({ projet: { slug: "vide", title: "" }, conversations: [], mode: null, connecteurs: null, creations: [], actions, doc });
  verifier(f.textContent.includes("vide"), "sans titre, le projet garde son identifiant");
  verifier(f.textContent.includes("Aucune conversation pour l'instant"), "aucune conversation : la fiche le dit");
  verifier(f.textContent.includes("Aucune création"), "aucune création : la fiche le dit");
  verifier(f.textContent.includes("Non lu"), "une lecture qui a échoué se dit « Non lu », elle ne se tait pas");
}
{
  const f = construireFiche({ projet: { slug: "p", title: "P", systeme: true, archived: true }, conversations: [], mode: null, connecteurs: null, creations: null, actions, doc });
  verifier(f.textContent.includes("Projet de l'Atelier") && f.textContent.includes("Rangé"), "les marques du projet se disent");
  verifier(f.textContent.includes("Non lues"), "des créations non lues se disent");
}

bilan("fiche-projet");
