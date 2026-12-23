// Ce que la fiche d'un projet dit en plus, sans route nouvelle : le dépôt, la structure et le pod,
// les bureaux que ses connecteurs déclarent, les projets voisins. Un manque se dit, il ne se tait pas.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import {
  bureauxDuProjet,
  lignesDuDepot,
  lignesDuDeploiement,
  liensEnMots,
} from "../../mcp_gateway/atelier/web/js/ui/fiche-details.js";
import { construireFiche } from "../../mcp_gateway/atelier/web/js/ui/fiche-projet.js";

const doc = installerDom();

// ── Le dépôt ──
egal(lignesDuDepot(null), null, "un dépôt non lu reste null : la fiche dit « Non lu »");
egal(lignesDuDepot({ repo: false }), [], "un projet sans dépôt n'a aucune ligne : la fiche le dit");
{
  const l = lignesDuDepot({ repo: true, branch: "main", commits: 12, pending: 0, remote: "https://github.com/nic/atlas.git" });
  egal(l.map((x) => x[0]), ["Branche", "Historique", "En attente", "Dépôt distant"], "quatre lignes pour un dépôt complet");
  egal(l[1][1], "12 enregistrements", "l'historique se compte");
  egal(l[2][1], "Rien en attente", "aucune modification en attente se dit");
  egal(l[3][1], "https://github.com/nic/atlas.git", "l'adresse du distant est reprise telle que le serveur la donne");
}
{
  const l = lignesDuDepot({ repo: true, branch: "dev", commits: 1, pending: 3, remote: "" });
  egal(l[1][1], "1 enregistrement", "le singulier s'accorde");
  egal(l[2][1], "3 fichiers modifiés non enregistrés", "des modifications en attente se comptent");
  egal(l[3][1], "Aucun : le projet n'est pas encore publié", "un dépôt sans distant se dit");
  egal(lignesDuDepot({ repo: true, branch: "", commits: 0, pending: 1, remote: "" })[2][1], "1 fichier modifié non enregistré", "singulier des fichiers");
}

// ── Le déploiement et la structure ──
egal(lignesDuDeploiement(null), null, "une carte non lue reste null");
{
  const l = lignesDuDeploiement({ atelier: { gabarit: "web", deploiement: { pod: "proj-atlas", service: "atlas.service.yml", gpu: true } } });
  egal(l.map((x) => x[0]), ["Structure", "Pod Onyxia", "Service", "GPU"], "structure et déploiement déclarés");
  egal(l[1][1], "proj-atlas", "le pod déclaré");
  egal(l[2][1], "atlas.service.yml", "le service déclaré");
  egal(l[3][1], "Oui", "un GPU déclaré se dit en clair");
}
{
  const l = lignesDuDeploiement({ atelier: { gabarit: null, deploiement: null } });
  egal(l, [["Structure", "Aucune structure appliquée"], ["Déploiement", "Aucun déploiement déclaré"]], "ni structure ni déploiement : deux lignes qui le disent");
  const g = lignesDuDeploiement({ atelier: { gabarit: "", deploiement: { pod: null, service: null, gpu: true } } });
  egal(g.map((x) => x[0]), ["Structure", "GPU"], "un GPU seul n'invente ni pod ni service");
}

// ── Les bureaux des connecteurs du projet ──
const overview = {
  catalog: {
    personal: [
      { id: "blender", name: "Blender", config: { atelier: { vues: [{ nom: "bureau", titre: "Bureau Blender", genre: "bureau", amont: "http://b:80", par_projet: true }] } } },
      { id: "carto", name: "Carto", config: { atelier: { vues: [{ nom: "carte", titre: "Carte", genre: "application", amont: "http://c:80" }] } } },
      { id: "sans", name: "Sans vue", config: {} },
    ],
  },
};
egal(bureauxDuProjet({ connecteurs: null, overview }), null, "connecteurs non lus : null");
egal(bureauxDuProjet({ connecteurs: { connecteurs: [], heriteDuPool: false }, overview: null }), null, "catalogue non lu : null");
{
  const b = bureauxDuProjet({ connecteurs: { connecteurs: [{ id: "blender", name: "Blender", active: true }, { id: "carto", name: "Carto", active: false }], heriteDuPool: false }, overview });
  egal(b.map((x) => x.titre), ["Bureau Blender"], "seuls les connecteurs actifs du projet comptent");
  egal(b[0].connecteur, "Blender", "le connecteur d'où vient la vue est nommé");
  egal(b[0].marques, ["Bureau", "un par projet"], "genre et portée se disent");
}
{
  const b = bureauxDuProjet({ connecteurs: { connecteurs: [], heriteDuPool: true }, overview });
  egal(b.map((x) => x.titre), ["Bureau Blender", "Carte"], "un projet qui hérite du pool voit les vues de tout le catalogue");
}
egal(bureauxDuProjet({ connecteurs: { connecteurs: [{ id: "sans", active: true }], heriteDuPool: false }, overview }), [], "aucune vue déclarée : liste vide");

// ── Les voisins ──
egal(liensEnMots(null), null, "liens non lus : null");
egal(liensEnMots([]), [], "aucun lien");
{
  const l = liensEnMots([
    { projet: "geo", type: "relation", sous_type: "depend_de", sens: "vers" },
    { projet: "doc", type: "proximite", poids: 0.6 },
    { projet: "x", type: "meme_connecteur", connecteurs: ["blender", "github"] },
    { projet: "y", type: "inconnu" },
  ]);
  egal(l.map((x) => x.projet), ["geo", "doc", "x", "y"], "l'ordre du serveur est gardé");
  egal(l[0].mot, "relation (depend de)", "une relation dit son sous-type, sans tiret bas");
  egal(l[1].mot, "proche", "la proximité se dit « proche »");
  egal(l[2].mot, "mêmes connecteurs : blender, github", "un lien par connecteur nomme les connecteurs");
  egal(l[3].mot, "lié", "un type inconnu garde un mot neutre");
}

// ── Dans la fiche ──
const actions = { nouvelle() {}, services() {} };
const base = { projet: { slug: "atlas", title: "Atlas" }, mode: null, connecteurs: null, creations: [], actions, doc };
{
  const f = construireFiche(base);
  egal(f.querySelectorAll("h3").map((h) => h.textContent), ["Créations", "Configuration"], "sans détails, la fiche garde ses créations et sa configuration");
}
{
  const f = construireFiche({
    ...base,
    details: {
      depot: [["Branche", "main"], ["Historique", "2 enregistrements"]],
      structure: [["Structure", "web"], ["Pod Onyxia", "proj-atlas"]],
      bureaux: [{ titre: "Bureau Blender", connecteur: "Blender", marques: ["Bureau", "un par projet"] }],
      liens: [{ projet: "geo", mot: "proche" }],
      alertes: 2,
      aValider: 1,
    },
  });
  egal(
    f.querySelectorAll("h3").map((h) => h.textContent),
    ["Créations", "Configuration", "Dépôt", "Structure et déploiement", "Bureaux et pages", "Projets liés"],
    "les créations restent en tête, les cartes des détails suivent dans l'ordre par défaut",
  );
  verifier(f.textContent.includes("proj-atlas") && f.textContent.includes("2 enregistrements"), "les lignes lues sont affichées");
  verifier(f.textContent.includes("Bureau Blender") && f.textContent.includes("Blender"), "un bureau nomme son connecteur");
  verifier(f.textContent.includes("geo") && f.textContent.includes("proche"), "un projet lié se nomme avec son mot");
  verifier(f.textContent.includes("2 alertes") && f.textContent.includes("1 proposition à valider"), "alertes et propositions se comptent");
}
{
  const f = construireFiche({ ...base, details: { depot: null, structure: null, bureaux: null, liens: null } });
  const n = f.textContent;
  verifier(n.includes("Dépôt") && n.includes("Non lu"), "une lecture qui échoue se dit « Non lu » sans retirer la section");
  egal(f.querySelectorAll(".fiche-vide").filter((p) => p.textContent.startsWith("Non lu")).length >= 4, true, "chaque section non lue le dit");
}
{
  const f = construireFiche({ ...base, details: { depot: [], structure: [], bureaux: [], liens: [] } });
  verifier(f.textContent.includes("Pas de dépôt"), "un projet sans dépôt le dit");
  verifier(f.textContent.includes("Aucun bureau ni page"), "aucune vue déclarée se dit");
  verifier(f.textContent.includes("Aucun projet lié"), "aucun voisin se dit");
}

// ── L'ordre des cartes suit la structure du projet ──
const details = (gabarit) => ({ gabarit, depot: [], structure: [], bureaux: [], liens: [] });
const titres = (f) => f.querySelectorAll("h3").map((h) => h.textContent);
{
  const f = construireFiche({ ...base, details: details("application") });
  egal(titres(f), ["Créations", "Structure et déploiement", "Bureaux et pages", "Configuration", "Dépôt", "Projets liés"], "une application montre d'abord son déploiement et ses bureaux");
}
{
  const f = construireFiche({ ...base, details: details("service-mcp") });
  egal(titres(f).slice(0, 3), ["Créations", "Structure et déploiement", "Configuration"], "un service MCP montre d'abord son déploiement, puis sa configuration");
}
for (const g of ["donnees", "document"]) {
  const f = construireFiche({ ...base, details: details(g) });
  egal(titres(f).slice(0, 3), ["Créations", "Dépôt", "Configuration"], `un projet « ${g} » montre d'abord son dépôt`);
}
for (const g of ["vide", "", undefined, "inconnu"]) {
  egal(titres(construireFiche({ ...base, details: details(g) })).slice(0, 3), ["Créations", "Configuration", "Dépôt"], `structure « ${g} » : ordre par défaut`);
}
{
  const f = construireFiche({ ...base, creations: [{ nom: "carte", titre: "Carte", etat: "pret", ouvrir: "/o" }, { nom: "b", titre: "B", etat: "pret", ouvrir: "/p" }], details: details("application") });
  const corps = f.children.map((c) => c.className.split(" ")[0]);
  egal(corps.indexOf("fiche-creations") < corps.indexOf("fiche-grille"), true, "les créations précèdent les cartes");
  egal(f.querySelectorAll(".fiche-creation-carte").length, 2, "une carte par création");
  egal(f.querySelectorAll("a.fiche-ouvrir").length, 2, "chaque création a son « Ouvrir »");
}

// ── Le profil d'outils du projet ──
{
  const vus = [];
  const f = construireFiche({
    ...base,
    profils: { disponibles: [{ id: "reco", label: "Reconstitution" }], choisis: [] },
    actions: { ...actions, choisirProfil: (id) => vus.push(id) },
  });
  const choix = f.querySelector("select.fiche-profil");
  egal(choix?.querySelectorAll("option").length, 2, "aucun profil, ou l'un des profils");
  verifier(choix?.getAttribute("aria-label"), "le choix a un nom");
  verifier(choix.textContent.includes("Reconstitution"), "un profil se nomme par son libelle");
  choix.value = "reco";
  choix.dispatchEvent(new Event("change"));
  egal(vus, ["reco"], "choisir pose le profil");
}
{
  const f = construireFiche({ ...base, profils: { disponibles: [], choisis: ["parti"] } });
  verifier(f.textContent.includes("supprimé"), "un profil disparu se dit : il ne laisse aucun connecteur");
  verifier(construireFiche({ ...base, profils: { disponibles: [], choisis: [] } }).textContent.includes("Aucun profil créé"), "sans profil, on dit où en créer");
  const nonLu = construireFiche({ ...base, profils: { nonLu: true } });
  verifier(!nonLu.querySelector("select.fiche-profil"), "non lu : pas de choix à faire à l'aveugle");
  verifier(nonLu.textContent.includes("Profil d'outils") && nonLu.textContent.includes("Non lu"), "et la ligne le dit");
}

bilan();
