// La veille des exécutions : tenir à jour ce que l'écran en montre, sans le secouer.
//
// L'Atelier n'a pas de canal poussé global : une conversation a son flux, une exécution n'en a pas. On
// relit donc, à intervalle, ce qui est affiché — la liste, l'exécution ouverte, la file du GPU — toutes les
// 4 s tant que quelque chose travaille ou attend, toutes les 15 s sinon.
//
// Elle ne tourne que là où l'on regarde : onglet visible, écran des connecteurs sur une composition, une
// exécution ou la fiche du service Compositions. Hors de là, ses minuterie sont arrêtées (rien ne se relit
// pour personne) ; au retour, elle relit aussitôt. Une lecture qui échoue ne l'arrête pas : elle le dit, et
// retente à l'échéance suivante.
//
// Les minuteries sont injectables, pour qu'une épreuve règle le temps sans dormir (voir `version-interface.js`).

import * as S from "../state.js";

const RAPIDE_MS = 4000;
const LENT_MS = 15000;
const BATTEMENT_MS = 1000;

/**
 * @param {object} o
 * @param {object} o.state
 * @param {() => Promise<{rapide?: boolean}>} o.lire  relit l'écran ; rejette si la lecture échoue
 * @param {() => boolean} o.actif  vrai quand un écran montre des exécutions et que la personne est connectée
 * @param {() => boolean} [o.visible]  vrai quand l'onglet est visible
 * @param {(veille: object) => void} [o.quandChange]  appelée à chaque changement d'état, pour l'écrire à l'écran
 * @param {() => void} [o.battement]  appelée chaque seconde tant que la veille tourne (comptes à rebours)
 */
export function veillerLesExecutions({
  state,
  lire,
  actif,
  visible = () => document.visibilityState === "visible",
  quandChange = () => {},
  battement = null,
  minuterie = setInterval,
  arreter = clearInterval,
  maintenant = () => Date.now(),
}) {
  let tournante = false;
  let enCours = false;
  let delai = LENT_MS;
  let idLecture = null;
  let idBattement = null;
  // Un numéro par démarrage : une lecture partie avant un arrêt ne range rien après.
  let generation = 0;

  function ecrire(veille) {
    S.setVeilleExecutions(state, veille);
    quandChange(state.veilleExecutions);
  }

  function armer() {
    idLecture = minuterie(echeance, delai);
    if (battement && idBattement === null) idBattement = minuterie(battement, BATTEMENT_MS);
  }

  function desarmer() {
    if (idLecture !== null) arreter(idLecture);
    if (idBattement !== null) arreter(idBattement);
    idLecture = null;
    idBattement = null;
  }

  function regler(rapide) {
    const voulu = rapide ? RAPIDE_MS : LENT_MS;
    if (voulu === delai) return;
    delai = voulu;
    if (idLecture !== null) arreter(idLecture);
    idLecture = minuterie(echeance, delai);
  }

  async function echeance() {
    // Une échéance tombée dans un onglet caché, ou sur un autre écran : on s'arrête là.
    if (!actif() || !visible()) {
      synchroniser();
      return;
    }
    await passer();
  }

  /** Une lecture, tout de suite. Jamais deux à la fois. */
  async function passer() {
    if (enCours || !tournante) return;
    enCours = true;
    const miens = generation;
    try {
      const lecture = await lire();
      if (miens !== generation) return;
      regler(!!lecture?.rapide);
      ecrire({ lue_a: maintenant(), erreur: "", depuis: null, delai_s: delai / 1000, active: true });
    } catch (err) {
      if (miens !== generation) return;
      const avant = state.veilleExecutions || {};
      ecrire({
        lue_a: avant.lue_a ?? null,
        erreur: (err && err.message) || String(err) || "lecture impossible",
        // La date du premier échec de la série : « impossible depuis 14:02:50 » ne change pas à chaque essai.
        depuis: avant.erreur && avant.depuis ? avant.depuis : maintenant(),
        delai_s: delai / 1000,
        active: true,
      });
    } finally {
      if (miens === generation) enCours = false;
    }
  }

  /**
   * Met la veille en accord avec l'écran : la démarre là où l'on regarde des exécutions, l'arrête ailleurs.
   * Sans effet si rien n'a changé : on peut l'appeler à chaque rendu.
   */
  function synchroniser() {
    const voulue = !!actif() && !!visible();
    if (voulue && !tournante) {
      tournante = true;
      generation += 1;
      enCours = false;
      delai = LENT_MS;
      armer();
      ecrire({ ...state.veilleExecutions, active: true });
      passer();
    } else if (!voulue && tournante) {
      tournante = false;
      generation += 1;
      enCours = false;
      desarmer();
      ecrire({ ...state.veilleExecutions, active: false });
    }
  }

  return {
    synchroniser,
    passer,
    arreter: () => {
      if (!tournante) return;
      tournante = false;
      generation += 1;
      enCours = false;
      desarmer();
      ecrire({ ...state.veilleExecutions, active: false });
    },
  };
}
