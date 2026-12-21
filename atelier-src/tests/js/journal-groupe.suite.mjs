// Le journal : par jour, sans les redites, avec l'annulation.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { createState } from "../../mcp_gateway/atelier/web/js/state.js";
import { createValidationActions } from "../../mcp_gateway/atelier/web/js/controllers/validation.js";
import { actionsAnnulees, estAnnulable, libelleDuJour, momentDeLaLigne, regrouperLeJournal } from "../../mcp_gateway/atelier/web/js/ui/journal-groupe.js";
import { phraseDeLEvenement, rendreJournal } from "../../mcp_gateway/atelier/web/js/views/journal.js";

const doc = installerDom();
// Le fuseau local : on construit les dates en heure locale, la suite ne dépend pas du fuseau.
const local = (j, h, m) => new Date(2026, 11, j, h, m).toISOString();
const MAINTENANT = new Date(2026, 11, 20, 23, 0).getTime();

const ev = (id, quand, commande, resultat = "fait", extra = {}) => ({
  id, quand, source: "commande", acteur: "personne", objet: {}, resultat, action: { commande, arguments: {}, ...extra },
});

// ── Les jours ───────────────────────────────────────────────────────────
egal(libelleDuJour(new Date(2026, 11, 20, 1, 0), MAINTENANT), "Aujourd’hui", "le jour même");
egal(libelleDuJour(new Date(2026, 11, 19, 23, 59), MAINTENANT), "Hier", "la veille");
egal(libelleDuJour(new Date(2026, 11, 18, 10, 0), MAINTENANT), "Vendredi 18 décembre", "avant-hier : le jour en toutes lettres, avec une majuscule");

// ── Les redites ─────────────────────────────────────────────────────────
{
  const evenements = [
    ev("a3", local(20, 22, 15), "atelier_memoire_retenir", "refus"),
    ev("a2", local(20, 20, 33), "atelier_memoire_retenir", "refus"),
    ev("a1", local(20, 19, 56), "atelier_memoire_retenir", "refus"),
    ev("b1", local(20, 19, 0), "atelier_projet_creer"),
    ev("c1", local(19, 9, 5), "atelier_projet_creer"),
  ];
  const jours = regrouperLeJournal(evenements, { phrase: (e) => phraseDeLEvenement(e), maintenant: MAINTENANT });
  egal(jours.map((j) => j.titre), ["Aujourd’hui", "Hier"], "deux jours, chacun son titre");
  egal(jours[0].lignes.length, 2, "trois refus identiques de suite tiennent en une ligne, plus la création");
  const rep = jours[0].lignes[0];
  egal(rep.nombre, 3, "la ligne compte ses répétitions");
  egal(momentDeLaLigne(rep), "19:56 à 22:15", "et dit de quand à quand");
  egal(momentDeLaLigne(jours[0].lignes[1]), "19:00", "une ligne seule dit son heure");
  verifier(rep.marquee, "un refus reste marqué");
  egal(rep.annulable, null, "une répétition n'offre pas d'annuler : on ne saurait laquelle");
}
{
  // Deux choses différentes entrecoupées ne se confondent pas.
  const evenements = [
    ev("1", local(20, 12, 0), "atelier_memoire_retenir", "refus"),
    ev("2", local(20, 11, 0), "atelier_projet_creer"),
    ev("3", local(20, 10, 0), "atelier_memoire_retenir", "refus"),
  ];
  const [jour] = regrouperLeJournal(evenements, { phrase: (e) => phraseDeLEvenement(e), maintenant: MAINTENANT });
  egal(jour.lignes.map((l) => l.nombre), [1, 1, 1], "seules les redites consécutives se regroupent");
}
{
  const evenements = [ev("x", "pas une date", "atelier_projet_creer")];
  const jours = regrouperLeJournal(evenements, { phrase: (e) => phraseDeLEvenement(e), maintenant: MAINTENANT });
  egal(jours[0].titre, "Sans date", "une date illisible ne casse rien : un titre qui le dit");
}

// ── L'annulation ────────────────────────────────────────────────────────
const rangement = ev("r1", local(20, 10, 0), "atelier_projet_ranger", "fait", { inverse: { commande: "atelier_projet_ressortir", arguments: { slug: "p" } } });
verifier(estAnnulable(rangement), "une action faite qui a une inverse s'annule");
verifier(!estAnnulable({ ...rangement, resultat: "refus" }), "une action refusée n'a rien fait : rien à annuler");
verifier(!estAnnulable({ ...rangement, action: { commande: "atelier_projet_ranger" } }), "sans inverse, pas d'annulation");
verifier(!estAnnulable({ ...rangement, id: "" }), "sans identifiant, pas d'annulation");
verifier(!estAnnulable({ ...rangement, action: { commande: "atelier_annuler", inverse: { commande: "x" } } }), "annuler n'est pas annulable");
{
  const defaite = ev("u1", local(20, 11, 0), "atelier_annuler", "fait", { arguments: { action: "r1" } });
  egal([...actionsAnnulees([defaite, rangement])], ["r1"], "les actions déjà défaites se retrouvent au journal");
  const [jour] = regrouperLeJournal([defaite, rangement], { phrase: (e) => phraseDeLEvenement(e), maintenant: MAINTENANT });
  const ligne = jour.lignes.find((l) => l.texte.includes("rangé"));
  egal(ligne.annulable, null, "une action déjà défaite n'offre plus d'annuler");
  verifier(ligne.annulee, "et se dit annulée");
}

// ── L'écran ─────────────────────────────────────────────────────────────
function etat(evenements, plus = {}) {
  const s = createState();
  s.journal = { evenements, charge: true, erreur: "", filtres: {}, ...plus };
  return s;
}
{
  const demandes = [];
  const corps = doc.createElement("div");
  rendreJournal(corps, etat([rangement, ev("n1", local(20, 9, 0), "atelier_projet_creer")]), { filtrer: () => {}, recharger: () => {}, annuler: (id, p) => demandes.push([id, p]) }, { maintenant: MAINTENANT });
  egal(corps.querySelectorAll("h3").map((h) => h.textContent), ["Aujourd’hui"], "l'écran titre chaque jour");
  const boutons = corps.querySelectorAll("button").filter((b) => b.textContent === "Annuler");
  egal(boutons.length, 1, "un « Annuler » pour la seule action annulable");
  verifier(boutons[0].getAttribute("aria-label").startsWith("Annuler : "), "le bouton dit ce qu'il annule");
  boutons[0].click();
  egal(demandes[0][0], "r1", "le bouton demande l'annulation de la bonne action");
}
{
  const corps = doc.createElement("div");
  rendreJournal(corps, etat([rangement], { annulation: "r1" }), { filtrer: () => {}, recharger: () => {}, annuler: () => {} }, { maintenant: MAINTENANT });
  const b = corps.querySelectorAll("button").find((x) => x.textContent === "Annulation…");
  verifier(b && b.disabled, "pendant une annulation, le bouton le dit et se bloque");
}
{
  const corps = doc.createElement("div");
  const doubles = [ev("d2", local(20, 12, 0), "atelier_memoire_retenir", "refus"), ev("d1", local(20, 11, 0), "atelier_memoire_retenir", "refus")];
  rendreJournal(corps, etat(doubles), { filtrer: () => {}, recharger: () => {} }, { maintenant: MAINTENANT });
  verifier(corps.textContent.includes("2 fois"), "une redite s'affiche « 2 fois »");
  egal(corps.querySelectorAll(".journal-source").length, 0, "la source « Actions », la plus courante, n'est pas redite sur chaque ligne");
  egal(corps.querySelectorAll("li").length, 1, "en une seule ligne");
}

{
  const corps = doc.createElement("div");
  const gardien = { id: "g1", quand: local(20, 12, 0), source: "controle", acteur: "gardiens", objet: { id: "x" }, resultat: "alerte", action: { commande: "x", apres: { resume: "Disque plein" } } };
  rendreJournal(corps, etat([gardien]), { filtrer: () => {}, recharger: () => {} }, { maintenant: MAINTENANT });
  egal(corps.querySelectorAll(".journal-source").map((x) => x.textContent), ["Gardiens : alertes"], "une autre source (gardiens) reste nommée");
}

// ── Le geste, avec une passerelle simulée ───────────────────────────────
{
  const s = etat([rangement]);
  const appels = [];
  let chargements = 0;
  const api = {
    executerCommande: async (nom, args) => { appels.push([nom, args]); return {}; },
    lireJournal: async () => (chargements++, { evenements: [rangement] }),
  };
  let confirmations = [];
  const c = createValidationActions({ state: s, api, render: () => {}, confirmer: (m) => (confirmations.push(m), true) });
  await c.annuler("r1", "Vous avez rangé le projet « p »");
  egal(appels, [["atelier_annuler", { action: "r1" }]], "annuler appelle la commande d'annulation avec l'action");
  verifier(confirmations[0].includes("rangé le projet"), "après avoir dit ce qui sera défait");
  egal(chargements, 1, "puis relit le journal");
  egal(s.journal.annulation, "", "et lève le blocage");

  const refus = { executerCommande: async () => { throw new Error("déjà annulée"); }, lireJournal: async () => ({ evenements: [rangement] }) };
  const s2 = etat([rangement]);
  const c2 = createValidationActions({ state: s2, api: refus, render: () => {}, confirmer: () => true });
  await c2.annuler("r1", "x");
  egal(s2.journal.erreur, "déjà annulée", "un refus se dit, tel que la passerelle le donne");

  const non = [];
  const c3 = createValidationActions({ state: etat([rangement]), api: { executerCommande: async () => non.push(1), lireJournal: async () => ({ evenements: [] }) }, render: () => {}, confirmer: () => false });
  await c3.annuler("r1", "x");
  egal(non.length, 0, "si la personne renonce, rien n'est fait");
}

bilan("journal-groupe");
