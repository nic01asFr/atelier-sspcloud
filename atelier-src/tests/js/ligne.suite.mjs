// « Messages par SMS » dans Réglages : relier le téléphone, ouvrir, couper, et lire l'état en toutes lettres.
//
//   - le jeton se saisit masqué, part une fois, et ne reste ni à l'écran ni en mémoire, refus compris ;
//   - rien n'est ouvert sans un geste à part ;
//   - chaque état a un mot, et dit quoi faire quand il y a quelque chose à faire ;
//   - retirer le jeton se confirme.

import { berceau, saisir, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const { createLigneActions, rendreLigne, resumeDeLaLigne } = await import("../../mcp_gateway/atelier/web/js/views/ligne.js");

const JETON = "jeton-fictif-0123456789abcdef-NE-DOIT-JAMAIS-RESTER";
const COUPEE = { sms: false, adresse: "", jeton_present: false, connexion: "coupee", telephone: {}, conversation: "", envois_du_jour: 0, envois_par_jour: 30, en_attente: 0, dernier_echec: null };

function monter(depart = {}, { refuser = "", suites = [] } = {}) {
  let ligne = { ...COUPEE, ...depart };
  const appels = [];
  const api = {
    lireLigne: async () => {
      if (suites.length) ligne = { ...ligne, ...suites.shift() };
      return { ...ligne };
    },
    reglerLigne: async (corps) => {
      appels.push(corps);
      if (refuser) throw new Error(refuser);
      const { jeton, ...reste } = corps;
      ligne = { ...ligne, ...reste, jeton_present: ligne.jeton_present || !!jeton };
      ligne.connexion = ligne.sms ? "ouverture" : "coupee";
      return { ...ligne };
    },
    oublierJetonLigne: async () => {
      appels.push("oublier");
      ligne = { ...COUPEE, adresse: ligne.adresse };
      return { ...ligne };
    },
  };
  const state = { reglages: {} };
  const parent = berceau();
  const vus = [];
  const rendre = () => {
    parent.innerHTML = "";
    rendreLigne(parent, state, actions);
  };
  const actions = createLigneActions({ state, api, render: rendre, voir: (id) => vus.push(id), attendre: async () => {} });
  return { state, api, appels, parent, actions, rendre, vus };
}
const bouton = (parent, libelle) => parent.querySelectorAll("button").find((b) => texte(b) === libelle);
const champ = (parent, nom) => parent.querySelectorAll("input").find((i) => i.name === nom);

// ── Relier : le jeton part une fois ─────────────────────────────────────
{
  const { state, appels, parent, actions, rendre } = monter();
  rendre();
  porte(texte(parent), "Lecture du réglage", "avant lecture, l'écran le dit");
  await actions.charger();
  porte(texte(parent), "coupé", "l'état se lit en toutes lettres");
  verifier(!bouton(parent, "Ouvrir les SMS"), "rien à ouvrir tant que le téléphone n'est pas relié");
  verifier(bouton(parent, "Enregistrer").disabled, "rien à envoyer sans adresse ni jeton");
  egal(champ(parent, "jeton").type, "password", "le jeton se saisit masqué");
  saisir(champ(parent, "adresse"), " https://relais.exemple.fr ");
  verifier(bouton(parent, "Enregistrer").disabled, "l'adresse seule ne suffit pas");
  saisir(champ(parent, "jeton"), JETON);
  verifier(!bouton(parent, "Enregistrer").disabled, "les deux : on peut enregistrer");
  await actions.enregistrer();
  egal(appels, [{ adresse: "https://relais.exemple.fr", jeton: JETON }], "le jeton part une fois, et rien ne s'ouvre");
  nePorte(texte(parent) + JSON.stringify(state), JETON, "le jeton ne reste nulle part");
  verifier(!!bouton(parent, "Ouvrir les SMS"), "ouvrir est un geste à part");
}

// ── Un refus : l'adresse reste, pas le jeton ────────────────────────────
{
  const { state, parent, actions } = monter({}, { refuser: "L'adresse du relais commence par https://." });
  await actions.charger();
  saisir(champ(parent, "adresse"), "http://relais.exemple.fr");
  saisir(champ(parent, "jeton"), JETON);
  await actions.enregistrer();
  porte(texte(parent), "commence par https://", "le refus se lit");
  egal(champ(parent, "adresse").value, "http://relais.exemple.fr", "l'adresse reste à corriger");
  egal(champ(parent, "jeton").value, "", "le jeton est à ressaisir");
  nePorte(JSON.stringify(state), JETON, "et ne reste pas en mémoire");
}

// ── Ouvrir, voir, couper ────────────────────────────────────────────────
{
  const relie = { jeton_present: true, adresse: "https://relais.exemple.fr", conversation: "c-1" };
  const { appels, parent, actions, vus } = monter(relie, {
    suites: [{}, {}, { connexion: "connectee", telephone: { connecte: true, batterie: 80, en_charge: true, numero_admis: true, sms_ouvert: true } }],
  });
  await actions.charger();
  await actions.ouvrir(true);
  egal(appels, [{ sms: true }], "ouvrir ne renvoie ni l'adresse ni le jeton");
  porte(texte(parent), "en service", "l'écran suit l'ouverture sans qu'on recharge");
  porte(texte(parent), "Batterie du téléphone : 80 %, en charge", "le téléphone se voit");
  bouton(parent, "Voir la conversation").click();
  egal(vus, ["c-1"], "on va à la conversation des SMS");
  await actions.ouvrir(false);
  egal(appels.at(-1), { sms: false }, "couper est un geste");
  porte(texte(parent), "SMS coupés", "et se dit");
}

// ── Retirer le jeton se confirme ────────────────────────────────────────
{
  const { appels, parent, actions } = monter({ jeton_present: true, adresse: "https://relais.exemple.fr", sms: true, connexion: "connectee" });
  await actions.charger();
  bouton(parent, "Retirer le jeton").click();
  egal(appels, [], "un premier geste ne retire rien");
  await actions.retirer();
  egal(appels, ["oublier"], "le second, oui");
  porte(texte(parent), "Révoquez-le aussi", "l'écran dit ce qui reste à faire ailleurs");
}

// ── Chaque état se comprend seul ────────────────────────────────────────
{
  const dire = (l) => resumeDeLaLigne({ ...COUPEE, ...l }).join(" ");
  porte(dire({ connexion: "acces_refuse", sms: true }), "créez-en un autre", "un jeton refusé dit quoi faire");
  porte(dire({ connexion: "injoignable", sms: true }), "réessaie tout seul", "un relais injoignable n'attend rien de la personne");
  porte(dire({ connexion: "telephone_absent", sms: true }), "allumé et connecté", "un téléphone absent dit quoi vérifier");
  porte(dire({ connexion: "connectee", sms: true, telephone: { numero_admis: false } }), "Aucun numéro", "sans numéro inscrit, on le dit");
  porte(dire({ connexion: "connectee", sms: true, telephone: { sms_ouvert: false } }), "application « Ligne »", "coupé sur le téléphone, on dit où");
  porte(dire({ connexion: "connectee", sms: true, telephone: { retenus: 2 } }), "code de connexion : 2", "un message retenu se compte");
  egal(dire({}), "", "coupée et jamais servie, rien à dire");
  const { parent, actions } = monter({ jeton_present: true, dernier_echec: { quand: Date.now() / 1000 - 7200, raison: "le SMS a pu partir" } });
  await actions.charger();
  porte(texte(parent), "le SMS a pu partir", "la dernière réponse non envoyée se lit");
}

// ── Dans la conversation : le SMS, sans la consigne jointe pour l'Assistant ─
{
  const { texteDUnSms } = await import("../../mcp_gateway/atelier/web/js/ui/auteur-du-message.js");
  const consigne = "\n\n[Atelier] Ta réponse finale part par SMS à la personne : texte simple.";
  egal(texteDUnSms(`[SMS reçu à 14 h 05] Où en est-on ?${consigne}`), "SMS, 14 h 05 : Où en est-on ?", "le message se lit seul");
  egal(texteDUnSms(`[SMS reçu à 14 h 05] Un\n[SMS reçu à 14 h 06] Deux${consigne}`), "SMS, 14 h 05 : Un\nSMS, 14 h 06 : Deux", "plusieurs messages, une ligne chacun");
  egal(texteDUnSms("Parle-moi de [SMS reçu à 14 h]"), "Parle-moi de [SMS reçu à 14 h]", "un message tapé ici n'est pas touché");
}

bilan("ligne");
