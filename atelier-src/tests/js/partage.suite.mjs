// L'onglet « Partage » : les applications du projet ouvertes hors de l'Atelier.
//
// Ce qu'il doit tenir :
//   - il n'existe que si le projet a une application proposée ou en service ;
//   - ce qui attend un accord dit ce qu'il demande, et se signale sans ouvrir le panneau ;
//   - chaque geste passe par la commande de l'agent, sur l'application affichée ;
//   - un échec se dit à côté, et rend son bouton ;
//   - une relecture garde le nom en cours de frappe ;
//   - une clé se copie, elle ne s'affiche pas.

import { cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const { ceQuElleDemande, creerPartage, etatDuPartage, versionEnAttente } = await import(
  "../../mcp_gateway/atelier/web/js/views/partage.js"
);
const { createPanneauView } = await import("../../mcp_gateway/atelier/web/js/views/panneau.js");

const version = (etat, plus = {}) => ({
  etat, etape: "", raison: "", commit: "a", resume: "", tests: "", changements: [], memoire_mo: 1024,
  demande: { internet: false, donnees: false, secrets: {} }, de_plus: [], ...plus,
});
const application = (plus = {}) => ({
  projet: "demo", nom: "compteur", titre: "Compteur", en_service: 1, adresse: "https://x-compteur.test/",
  partage: { ouvert: true, public: false, par_jour: null }, mises_a_jour: "agents", acces: [],
  versions: { 1: version("en_service") }, a_copier: [], ...plus,
});
const neuve = application({
  en_service: null, adresse: null, mises_a_jour: "personne",
  versions: { 1: version("proposee", { resume: "Compte les clics", de_plus: ["une première mise en service"], demande: { internet: true, donnees: true, secrets: { CLE_API: "cle" } } }) },
});

const attendre = async () => {
  for (let i = 0; i < 12; i++) await Promise.resolve();
};
const bouton = (n, t) => n.querySelectorAll("button").find((b) => texte(b).trim() === t);

// ── Les mots ───────────────────────────────────────────────────────────
egal(etatDuPartage(neuve).texte, "Pas encore en service", "proposée n'est pas en service");
egal(etatDuPartage(application()).texte, "Version 1 en service", "en service se dit avec son numéro");
porte(etatDuPartage(application({ versions: { 1: version("en_service"), 2: version("installation", { etape: "préparation" }) } })).texte, "Version 2 en cours d’installation : préparation", "l'installation dit où elle en est");
porte(etatDuPartage(application({ partage: { ouvert: false, public: false } })).texte, "coupé", "coupé se dit");
egal(versionEnAttente(application({ en_service: 3, versions: { 2: version("proposee"), 3: version("en_service") } })), null, "une vieille proposition n'attend plus rien");
porte(ceQuElleDemande(neuve.versions[1]), "un accès à Internet, le secret CLE_API, un espace", "tout ce qu'elle demande");
porte(ceQuElleDemande(version("proposee")), "ni Internet, ni secret", "rien se dit aussi");

function monter(applications, { refuse = "" } = {}) {
  const appels = [];
  const zone = document.createElement("div");
  const etat = { applications, minuteries: [], copies: [], refuse };
  const partage = creerPartage({
    zone,
    api: {
      executerCommande: async (nom, args) => {
        appels.push([nom, args]);
        if (etat.applications instanceof Error) throw etat.applications;
        return { statut: "fait", resultat: { applications: etat.applications } };
      },
      faireCommande: async (nom, args) => {
        appels.push([nom, args]);
        if (etat.refuse) throw new Error(etat.refuse);
        return { statut: "fait" };
      },
    },
    copier: async (t) => etat.copies.push(t),
    planifier: (f, ms) => (etat.minuteries.push({ f, ms }), etat.minuteries.length),
    annuler: () => {},
  });
  return { zone, appels, etat, partage };
}
const gestes = (appels) => appels.filter(([n]) => n !== "atelier_diffusion_etat");

// ── Une première version ───────────────────────────────────────────────
{
  const { zone, appels, etat, partage } = monter([neuve]);
  await partage.charger("demo");
  verifier(partage.existe() && partage.attendUnAccord(), "elle attend un accord");
  porte(texte(zone), "Compte les clics", "elle dit ce qu'elle fait");
  porte(texte(zone), "Personne ne pourra l’ouvrir", "et que rien ne s'ouvre d'office");
  verifier(!bouton(zone, "Couper tout accès") && zone.querySelector(".partage-ouvrir").hidden, "pas encore de réglage ni d'accès à donner");
  etat.refuse = "le secret cle n'existe pas";
  cliquer(bouton(zone, "Mettre en service"));
  await attendre();
  egal(gestes(appels)[0], ["atelier_diffusion_servir", { projet: "demo", nom: "compteur", version: 1 }], "le même geste que l'agent");
  porte(texte(zone.querySelector(".panneau-note")), "le secret cle", "l'échec se dit");
  verifier(!bouton(zone, "Mettre en service").disabled, "et on peut réessayer");
  // Pendant l'installation, il suit seul ; ensuite plus rien ne tourne.
  etat.refuse = "";
  etat.applications = [application({ en_service: null, versions: { 1: version("installation") } })];
  await partage.relire();
  egal(etat.minuteries.at(-1).ms, 3000, "il suit l'installation");
  etat.applications = [application()];
  const avant = etat.minuteries.length;
  await etat.minuteries.at(-1).f();
  egal(etat.minuteries.length, avant, "en service, plus rien ne tourne");
  egal(zone.querySelectorAll("a").map((a) => a.href), ["https://x-compteur.test/"], "elle s'ouvre d'ici");
}

// ── Qui peut l'ouvrir ──────────────────────────────────────────────────
{
  const app = application({
    partage: { ouvert: true, public: true, par_jour: 1000 },
    acces: [{ id: "a1", nom: "Marie", sorte: "invitation", expire_le: 1800000000 }],
    a_copier: [{ id: "a2", libelle: "Copier la clé de n8n", valeur: "atp_secrete" }],
    versions: { 1: version("gardee"), 2: version("en_service") }, en_service: 2,
  });
  const { zone, appels, etat, partage } = monter([app]);
  await partage.charger("demo");
  const t = texte(zone);
  porte(t, "Tout le monde", "le public se voit");
  porte(t, "Marie", "et chacun");
  nePorte(t, "atp_secrete", "une clé ne s'affiche pas");
  cliquer(bouton(zone, "Copier la clé de n8n"));
  await attendre();
  egal(etat.copies, ["atp_secrete"], "elle se copie");
  for (const [libelle, attendu] of [
    ["Fermer", ["atelier_diffusion_retirer", { acces: "tous" }]],
    ["Retirer", ["atelier_diffusion_retirer", { acces: "a1" }]],
    ["Revenir à la version 1", ["atelier_diffusion_servir", { version: 1 }]],
    ["Couper tout accès", ["atelier_diffusion_couper", {}]],
  ]) {
    cliquer(bouton(zone, libelle));
    await attendre();
    egal(gestes(appels).at(-1), [attendu[0], { projet: "demo", nom: "compteur", ...attendu[1] }], libelle);
  }

  // Le formulaire : la frappe survit à une relecture, puis il part.
  const champ = zone.querySelectorAll("input").find((i) => i.getAttribute("maxlength") === "60");
  champ.value = "Paul";
  etat.applications = [{ ...app, acces: [] }];
  await partage.relire();
  verifier(zone.contains(champ) && champ.value === "Paul", "le nom en cours de frappe reste");
  const form = zone.querySelector("form");
  form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  await attendre();
  egal(gestes(appels).at(-1)[1], { projet: "demo", nom: "compteur", avec: "personne", pour: "Paul", jours: 30 }, "l'invitation part");
  egal(champ.value, "", "et le champ se vide");
  const avec = zone.querySelectorAll("select")[0];
  avec.value = "tous";
  avec.dispatchEvent(new Event("change", { bubbles: true }));
  porte(texte(form), "sans invitation ni clé", "ouvrir à tous dit ce que cela veut dire");
  form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  await attendre();
  egal(gestes(appels).at(-1)[1], { projet: "demo", nom: "compteur", avec: "tous", par_jour: 1000 }, "avec un plafond");
}

// ── Sans service de diffusion ──────────────────────────────────────────
{
  const { etat, partage } = monter([application()]);
  await partage.charger("demo");
  etat.applications = new Error("coupure");
  await partage.relire();
  verifier(partage.existe(), "un service muet un instant ne fait pas disparaître l'onglet");
  etat.applications = Object.assign(new Error("absente"), { status: 404 });
  await partage.relire();
  verifier(!partage.existe(), "sans la commande, pas d'onglet");
}

// ── Dans le panneau ────────────────────────────────────────────────────
{
  const poser = (id, balise = "div") => {
    const n = document.createElement(balise);
    n.id = id;
    document.body.appendChild(n);
    return n;
  };
  if (!document.getElementById("panneau")) {
    for (const id of ["view-code", "panneau", "panneau-onglets", "panneau-outils", "panneau-corps", "panneau-catalogue", "panneau-note"]) poser(id);
    for (const id of ["session-panneau-button", "panneau-ajouter", "panneau-replier", "panneau-agrandir"]) poser(id, "button");
  }
  let applications = [];
  const state = { view: "code", sessionId: "c1", sessions: [{ session_id: "c1", slug: "demo" }], token: "" };
  const lus = [];
  const panneau = createPanneauView({
    state,
    api: {
      panneauVues: async () => ({ vues: [{ id: "v", projet: "demo", nom: "carte", titre: "Carte" }] }),
      equipe: async () => ({ membres: [], demandes: [], tour_en_cours: false }),
      ecranEtat: async () => ({ disponible: false }),
      executerCommande: async (nom, args) => (lus.push(args), { statut: "fait", resultat: { applications } }),
    },
    render: () => {},
  });
  panneau.bind();
  panneau.renderPanneau();
  await attendre();
  await attendre();
  const bascule = document.getElementById("session-panneau-button");
  const onglets = () => document.getElementById("panneau-onglets").querySelectorAll("button").filter((b) => b.getAttribute("role") === "tab");
  egal(lus[0], { projet: "demo" }, "il lit le projet de la conversation");
  egal(texte(bascule), "Panneau (1)", "sans application partagée, pas d'onglet");
  applications = [neuve];
  await panneau.relireLePartage();
  verifier(document.getElementById("panneau").hidden, "une version proposée n'ouvre pas le panneau");
  porte(texte(bascule), "●", "elle met un signal");
  porte(bascule.title, "Une application attend votre accord", "qui dit pourquoi");
  cliquer(bascule);
  egal(onglets().map((b) => texte(b)), ["● Partage", "Carte"], "l'onglet vient avant les pages");
  cliquer(onglets()[0]);
  verifier(!document.querySelector(".partage").hidden, "il se montre");
  verifier(document.getElementById("panneau-outils").hidden, "sans les gestes d'une page");
}

bilan("partage");
