/**
 * La liste des créations d'un projet (le catalogue du panneau).
 *
 * Dans le panneau (`actions.montrer` fourni), « Montrer » ouvre la création
 * dans un onglet du panneau, à côté du fil : plus de nouvel onglet du
 * navigateur. Sans lui, l'ancien lien « Ouvrir » demeure.
 *
 * Il remplace le lien « Artefacts ». Un artefact est un dossier
 * `artifacts/<nom>/` et une adresse : autonome (des fichiers, en bac à sable)
 * ou serveur (un processus, déclaré par son `artefact.json`). Pour chacun :
 * son mode, son état, son auteur, et les gestes — Ouvrir, Démarrer ou
 * Arrêter, Télécharger (une page autonome), Journal, Copier l'URL.
 *
 * Tout ce qui vient d'une application ou d'un manifeste (nom, titre, raison
 * d'un échec, journal) est posé en `textContent`, jamais en HTML : un journal
 * porte ce que l'application a écrit, balises comprises, et l'interface vit
 * dans l'origine de l'Atelier.
 *
 * « Ouvrir » est un lien vers `/v1/apps/<slug>/<nom>/ouvrir` : c'est
 * l'Atelier qui renvoie vers l'hôte des applications, avec un code d'usage
 * unique. Sans hôte des applications déclaré, le lien est grisé.
 */

import { enregistrerSurLePoste } from "../ui/telechargement.js";

const LIBELLES = {
  pret: "prête",
  demarrage: "démarre…",
  redemarrage: "redémarre…",
  arret: "s'arrête…",
  arrete: "arrêtée",
  en_echec: "en échec",
  statique: "fichiers",
  invalide: "manifeste invalide",
};

// Les états qu'une application ne fait que traverser. Tant qu'une fiche en
// porte un, le panneau relit l'état : sans cela il restait figé sur
// « démarre… » plus de 90 s après une application prête en 1 s (essai du
// 26/09), puisque la route de démarrage rend la main aussitôt, en
// `demarrage`, et que rien ne relisait ensuite.
export const LIBELLES_D_ETAT = LIBELLES;

const TRANSITOIRES = new Set(["demarrage", "redemarrage", "arret"]);

/**
 * Le rythme de la relecture : serré au début, où la plupart des
 * applications deviennent prêtes, plus lâche ensuite ; abandonnée au-delà du
 * plus long démarrage qu'un manifeste peut déclarer (600 s).
 */
export const SUIVI_DES_ETATS = {
  pasCourtMs: 1000,
  pasLongMs: 3000,
  bascule: 15000,
  dureeMaxMs: 610000,
};

/**
 * Relit l'état tant qu'une fiche est en transition, et s'arrête dès que
 * toutes sont stables.
 *
 * Une seule relecture en attente par conteneur : un rendu annule la
 * précédente avant d'en poser une. Rien n'est relu si le conteneur n'est plus
 * affiché. `actions.planifier`, `actions.annuler` et `actions.maintenant`
 * remplacent l'horloge dans les tests.
 */
function suivreLesTransitions(conteneur, fiches, actions) {
  const suivi = conteneur.suiviDesEtats || (conteneur.suiviDesEtats = { minuterie: null, debut: 0 });
  const planifier = actions.planifier || ((f, ms) => setTimeout(f, ms));
  const annuler = actions.annuler || ((m) => clearTimeout(m));
  const maintenant = actions.maintenant || (() => Date.now());
  if (suivi.minuterie !== null) {
    annuler(suivi.minuterie);
    suivi.minuterie = null;
  }
  const enTransition = fiches.some((f) => TRANSITOIRES.has(f.etat));
  if (!enTransition || !actions.recharger) {
    suivi.debut = 0;
    return;
  }
  const t = maintenant();
  if (!suivi.debut) suivi.debut = t;
  const ecoule = t - suivi.debut;
  if (ecoule > SUIVI_DES_ETATS.dureeMaxMs) {
    // Au-delà, l'état n'est plus transitoire, il est bloqué : le superviseur
    // l'aurait déclaré en échec. On cesse de relire ; « Journal » dira pourquoi.
    suivi.debut = 0;
    return;
  }
  const pas = ecoule < SUIVI_DES_ETATS.bascule ? SUIVI_DES_ETATS.pasCourtMs : SUIVI_DES_ETATS.pasLongMs;
  suivi.minuterie = planifier(() => {
    suivi.minuterie = null;
    if (conteneur.hidden || conteneur.isConnected === false) {
      suivi.debut = 0;
      return;
    }
    actions.recharger();
  }, pas);
}

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

/** Un geste d'une fiche (création ou bureau) : même bouton dans les deux rayons du catalogue. */
export function boutonDeFiche(libelle, action, options) {
  return bouton(libelle, action, options);
}

function bouton(libelle, action, { desactive = false, titre = "" } = {}) {
  const b = el("button", "ghost apps-action", libelle);
  b.setAttribute("type", "button");
  if (titre) b.setAttribute("title", titre);
  if (desactive) b.setAttribute("disabled", "");
  b.addEventListener("click", (ev) => {
    if (ev && ev.preventDefault) ev.preventDefault();
    if (!b.hasAttribute("disabled")) action(b);
  });
  return b;
}

/**
 * Rend le panneau dans `conteneur`.
 *
 * `etat` : `{ slug, expose, artefacts, artefactsUrl, titre? }`, tel que
 * `GET /v1/apps?slug=` le rend (plus l'adresse des artefacts). `titre` remplace
 * « Créations du projet » : l'Assistant liste les créations de plusieurs projets.
 * `actions` : `{ demarrer(nom), arreter(nom), journal(nom), copier(texte),
 * telecharger(nom)?, recharger() }`, des promesses ; injectées pour que le panneau se teste
 * sans réseau. Tant qu'une fiche est en transition, `recharger` est rappelé
 * à intervalle court (voir `suivreLesTransitions`).
 */
export function rendrePanneauApplications(conteneur, etat, actions) {
  const liste = el("div", "apps-liste");
  const titre = el("div", "apps-titre", etat.titre || "Créations du projet");
  liste.appendChild(titre);

  if (!etat.expose) {
    liste.appendChild(
      el(
        "p",
        "apps-note",
        "Pas d'hôte des applications sur cette installation : les applications se démarrent, mais ne s'ouvrent pas.",
      ),
    );
  }

  // L'index du dossier `artifacts/` : toujours là, même vide. Dans le
  // panneau, on montre les créations une à une : l'index n'y a pas d'onglet.
  const artefacts = el("div", "apps-ligne");
  artefacts.hidden = !!actions.montrer;
  artefacts.appendChild(el("span", "apps-nom", "Index"));
  artefacts.appendChild(el("span", "apps-etat", "dossier artifacts/"));
  const lienArtefacts = el("a", "session-face-link apps-ouvrir", "Ouvrir");
  lienArtefacts.setAttribute("href", etat.artefactsUrl);
  lienArtefacts.setAttribute("target", "_blank");
  lienArtefacts.setAttribute("rel", "noopener");
  artefacts.appendChild(lienArtefacts);
  liste.appendChild(artefacts);

  const fiches = etat.artefacts || [];
  if (!fiches.length) {
    liste.appendChild(el("p", "apps-note", "Aucune création pour l'instant (dossier artifacts/<nom>/)."));
  }

  const zoneJournal = el("pre", "apps-journal");
  zoneJournal.hidden = true;

  for (const f of fiches) {
    const ligne = el("div", "apps-ligne");
    ligne.dataset.app = f.nom;
    ligne.appendChild(el("span", "apps-nom", f.titre || f.nom));
    // Ce qu'on en sait, en une ligne sous le nom. Une page autonome n'a pas
    // d'état à dire (« fichiers » n'apprenait rien) : le mode suffit.
    const meta = el("span", "apps-meta");
    if (f.etat !== "statique") {
      const statut = el("span", `apps-etat apps-etat-${f.etat}`, LIBELLES[f.etat] || f.etat);
      if (f.raison || f.erreur) statut.setAttribute("title", f.erreur || f.raison);
      meta.appendChild(statut);
    }
    meta.appendChild(el("span", "apps-mode", f.mode === "serveur" ? "serveur" : "page autonome"));
    if (f.version) {
      const version = el("span", "apps-mode", `version ${f.version} en service`);
      version.setAttribute("title", "Une copie figée : modifier les fichiers du projet ne la change pas");
      meta.appendChild(version);
    }
    if (f.auteur) {
      const auteur = el("span", "apps-auteur", f.auteur);
      auteur.setAttribute("title", "Conversation qui l'a créé");
      meta.appendChild(auteur);
    }
    ligne.appendChild(meta);
    // Les gestes, groupés à droite de la fiche.
    const gestes = el("span", "apps-gestes");
    ligne.appendChild(gestes);

    // Une fiche au manifeste invalide ne s'ouvre ni ne se démarre : on dit pourquoi.
    const invalide = f.etat === "invalide";
    if (invalide) {
      if (!f.erreur && f.raison) ligne.appendChild(el("div", "apps-erreur", f.raison));
    } else if (actions.montrer && (etat.expose || f.mode !== "serveur")) {
      gestes.appendChild(
        bouton("Montrer", () => actions.montrer(f), { titre: "Afficher dans le panneau, à côté du fil" }),
      );
    } else if (f.ouvrir) {
      const lien = el("a", "session-face-link apps-ouvrir", "Ouvrir");
      lien.setAttribute("href", f.ouvrir);
      lien.setAttribute("target", "_blank");
      lien.setAttribute("rel", "noopener");
      gestes.appendChild(lien);
    } else {
      gestes.appendChild(
        bouton("Ouvrir", () => {}, { desactive: true, titre: "Pas d'hôte des applications" }),
      );
    }

    if (f.brouillon?.ouvrir) {
      const lien = el("a", "session-face-link apps-ouvrir", "Ouvrir le brouillon");
      lien.setAttribute("href", f.brouillon.ouvrir);
      lien.setAttribute("target", "_blank");
      lien.setAttribute("rel", "noopener");
      lien.setAttribute("title", "Les fichiers du projet, tels que les agents les modifient");
      gestes.appendChild(lien);
    }

    // Un geste qui échoue le dit sur la fiche, sans la redessiner : le bouton se rend.
    let alerte = null;
    const dire = (message) => {
      if (!message) {
        alerte?.remove();
        alerte = null;
        return;
      }
      if (!alerte) {
        alerte = el("div", "apps-erreur", "");
        alerte.setAttribute("role", "alert");
        ligne.appendChild(alerte);
      }
      alerte.textContent = message;
    };

    // Une application serveur n'a pas ce geste : son code peut être ailleurs dans le projet.
    if (actions.telecharger && f.mode !== "serveur" && !invalide) {
      gestes.appendChild(
        bouton("Télécharger", async (b) => {
          b.setAttribute("disabled", "");
          b.textContent = "Préparation…";
          try {
            await actions.telecharger(f.nom);
            dire("");
          } catch (err) {
            dire(`Téléchargement impossible : ${err?.message || err}`);
          }
          b.textContent = "Télécharger";
          b.removeAttribute("disabled");
        }, { titre: "Enregistrer ses fichiers sur ce poste" }),
      );
    }
    if (f.mode === "serveur" && !invalide) {
      const tourne = ["pret", "demarrage", "redemarrage"].includes(f.etat);
      gestes.appendChild(
        bouton(tourne ? "Arrêter" : "Démarrer", async (b) => {
          b.setAttribute("disabled", "");
          try {
            await (tourne ? actions.arreter(f.nom) : actions.demarrer(f.nom));
          } catch (err) {
            b.removeAttribute("disabled");
            dire(`${tourne ? "Arrêt" : "Démarrage"} impossible : ${err?.message || err}`);
            return;
          }
          await actions.recharger();
        }),
      );
    }
    if (f.mode === "serveur") {
      gestes.appendChild(
        bouton("Journal", async () => {
          const texte = await actions.journal(f.nom);
          // Du texte, rien d'autre : jamais interprété comme du HTML.
          zoneJournal.textContent = texte || "(journal vide)";
          zoneJournal.hidden = false;
        }),
      );
    }
    if (f.url) {
      const planifier = actions.planifier || ((fn, ms) => setTimeout(fn, ms));
      gestes.appendChild(
        bouton("Copier l'URL", async (b) => {
          try {
            await actions.copier(f.url);
            b.textContent = "Copiée";
          } catch {
            b.textContent = "Copie impossible";
          }
          planifier(() => {
            b.textContent = "Copier l'URL";
          }, 2000);
        }),
      );
    }
    if (f.erreur) ligne.appendChild(el("div", "apps-erreur", f.erreur));
    liste.appendChild(ligne);
  }

  liste.appendChild(zoneJournal);
  conteneur.replaceChildren(liste);
  suivreLesTransitions(conteneur, fiches, actions);
  return liste;
}

/** Charge l'état depuis l'API et rend le panneau ; `api` est le module `api.js`. */
export async function chargerPanneauApplications(conteneur, slug, api) {
  const recharger = () => chargerPanneauApplications(conteneur, slug, api);
  let etat;
  try {
    etat = await api.listApps(slug);
  } catch (err) {
    conteneur.replaceChildren(el("p", "apps-note", `Applications illisibles : ${err.message}`));
    return;
  }
  rendrePanneauApplications(
    conteneur,
    { slug, expose: etat.expose, artefacts: etat.artefacts, artefactsUrl: api.artifactsUrl(slug) },
    {
      demarrer: (nom) => api.startApp(slug, nom),
      arreter: (nom) => api.stopApp(slug, nom),
      journal: (nom) => api.appJournal(slug, nom, 200),
      telecharger: async (nom) => enregistrerSurLePoste(await api.telechargerApp(slug, nom)),
      copier: (texte) => (navigator.clipboard ? navigator.clipboard.writeText(texte) : Promise.resolve()),
      recharger,
    },
  );
}
