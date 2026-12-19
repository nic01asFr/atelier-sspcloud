/**
 * Le panneau « Essayer cette étape » : appeler l'outil d'une étape seule.
 *
 * Un champ par `${input.x}` que l'étape cite ; pour les étapes antérieures
 * qu'elle cite, on prend ce que leur essai a rendu (`compositionEchantillons`)
 * et l'on dit lesquelles manquent. Le panneau se redessine seul (sans toucher
 * au reste de l'écran) : `rafraichir()`.
 */

import { aideTexte, bouton, champTexte } from "./champs.js";
import { apercuDuResultat, manquants, peutEtreEssayee, referencesDeLEtape } from "./essai.js";

/** L'état d'essai d'une étape, créé à la demande. */
export function essaiDe(draft, stepId) {
  return (draft.ui.essais[stepId] ||= { ouvert: false, entrees: {}, etat: "repos" });
}

/**
 * @param {object} o
 * @param {object} o.etape
 * @param {number} o.i
 * @param {object} o.draft
 * @param {object} o.state
 * @param {(confirmer: boolean) => void} o.lancer
 */
export function panneauEssai({ etape, i, draft, state, lancer }) {
  const racine = document.createElement("div");
  racine.className = "composition-essai";

  const dessiner = () => {
    racine.innerHTML = "";
    const essai = essaiDe(draft, etape.step_id);
    const droit = peutEtreEssayee(etape);
    if (!droit.ok) {
      // Un outil absent ou une étape non-outil n'ont pas de bouton ; une étape qui mobilise un pod dit pourquoi.
      if (etape.gpu || etape.reveil) racine.appendChild(aideTexte(droit.raison, "composition-essai-refus"));
      return;
    }
    racine.appendChild(
      bouton({
        libelle: essai.ouvert ? "Fermer l’essai" : "Essayer cette étape",
        icone: "terminal",
        surClic: () => {
          essai.ouvert = !essai.ouvert;
          dessiner();
          // Le bouton a été redessiné : le focus reste dans le panneau.
          const premier = racine.querySelector("button");
          if (premier) premier.focus();
        },
      })
    );
    if (!essai.ouvert) return;

    const panneau = document.createElement("div");
    panneau.className = "composition-essai-panneau";
    const cite = referencesDeLEtape(etape);
    for (const nom of cite.entrees) {
      panneau.appendChild(
        champTexte({
          libelle: `Valeur de ${nom}`,
          valeur: essai.entrees[nom] ?? "",
          aide: `Utilisée pour \${input.${nom}} pendant cet essai.`,
          surSaisie: (v) => {
            essai.entrees[nom] = v;
          },
        })
      );
    }
    const absents = manquants({ etape, indice: i, steps: draft.steps, echantillons: state.compositionEchantillons || {}, entrees: essai.entrees });
    if (absents.etapes.length) {
      panneau.appendChild(
        aideTexte(
          `Pas encore d’essai pour : ${absents.etapes.join(", ")}. Essayez d’abord ces étapes, sinon le serveur refusera la référence qui n’a pas de valeur.`,
          "composition-essai-manque"
        )
      );
    }
    panneau.appendChild(
      bouton({
        libelle: "Lancer l’essai",
        classe: "primary btn-sm",
        actif: essai.etat !== "en_cours",
        surClic: () => lancer(false),
      })
    );

    const verdict = document.createElement("div");
    verdict.className = "composition-essai-verdict";
    verdict.setAttribute("aria-live", "polite");
    remplirVerdict(verdict, essai, lancer, () => {
      essai.etat = "repos";
      dessiner();
    });
    panneau.appendChild(verdict);
    racine.appendChild(panneau);
  };

  racine.rafraichir = dessiner;
  dessiner();
  return racine;
}

function remplirVerdict(zone, essai, lancer, annuler) {
  const ligne = (texte, classe = "") => {
    const p = document.createElement("p");
    p.className = `composition-essai-ligne ${classe}`.trim();
    p.textContent = texte;
    zone.appendChild(p);
    return p;
  };
  switch (essai.etat) {
    case "en_cours":
      ligne("Essai en cours…");
      break;
    case "ok": {
      ligne(`Essai réussi${essai.duree_ms !== undefined ? ` en ${essai.duree_ms} ms` : ""}.`, "composition-essai-ok");
      const d = document.createElement("details");
      d.className = "composition-essai-resultat";
      const s = document.createElement("summary");
      s.textContent = "Ce que l’outil a rendu";
      const pre = document.createElement("pre");
      pre.className = "composition-run-sortie";
      pre.textContent = apercuDuResultat(essai.resultat);
      d.append(s, pre);
      zone.appendChild(d);
      if ((essai.chemins || []).length) {
        ligne("Champs disponibles pour les étapes suivantes :");
        const ul = document.createElement("ul");
        ul.className = "composition-essai-chemins";
        for (const c of essai.chemins) {
          const li = document.createElement("li");
          const code = document.createElement("code");
          code.textContent = c;
          li.appendChild(code);
          ul.appendChild(li);
        }
        zone.appendChild(ul);
      }
      break;
    }
    case "echec":
      ligne("L’outil a répondu par une erreur :", "composition-step-erreur");
      ligne(essai.erreur || "(sans détail)", "composition-essai-erreur");
      break;
    case "confirmation":
      ligne(essai.raison, "composition-essai-confirmation");
      zone.appendChild(bouton({ libelle: "Essayer pour de vrai", classe: "primary btn-sm", surClic: () => lancer(true) }));
      zone.appendChild(bouton({ libelle: "Ne pas essayer", surClic: annuler }));
      break;
    case "refuse":
      ligne(essai.erreur, "composition-step-erreur");
      ligne(essai.suite || "", "modal-hint");
      break;
    case "erreur":
      ligne(`L’essai n’a pas pu avoir lieu : ${essai.erreur}`, "composition-step-erreur");
      break;
    default:
      break;
  }
}
