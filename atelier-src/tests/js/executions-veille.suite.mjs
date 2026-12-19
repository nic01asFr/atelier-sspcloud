// La veille des exécutions : relire ce qui est affiché, vite quand quelque chose travaille, lentement sinon,
// s'arrêter hors des écrans qui les montrent, ne jamais mourir d'une lecture qui échoue.

import { bilan, egal, verifier } from "./verifier.mjs";

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const { veillerLesExecutions } = await import("../../mcp_gateway/atelier/web/js/services/veille-executions.js");

/** Une minuterie qu'on déclenche à la main, et qui se souvient de ce qu'on lui a demandé. */
function fausseMinuterie() {
  const actives = new Map();
  const historique = [];
  let prochain = 1;
  return {
    historique,
    minuterie: (fn, ms) => {
      const id = prochain++;
      actives.set(id, { fn, ms });
      historique.push({ id, ms });
      return id;
    },
    arreter: (id) => actives.delete(id),
    actives: () => [...actives.entries()].map(([id, t]) => ({ id, ms: t.ms })),
    delaiCourant: () => [...actives.values()].map((t) => t.ms).filter((ms) => ms !== 1000)[0],
    declencher: async (ms) => {
      const t = [...actives.values()].find((x) => x.ms === ms);
      if (!t) throw new Error(`aucune minuterie à ${ms} ms`);
      await t.fn();
    },
  };
}

function monde({ lectures = [], actif = true, visible = true } = {}) {
  const state = S.createState();
  const m = fausseMinuterie();
  const ctrl = { actif, visible, lectures: [...lectures], appels: 0, ecrits: [], battements: 0, heure: 1_000_000 };
  const veille = veillerLesExecutions({
    state,
    lire: async () => {
      ctrl.appels += 1;
      const suivante = ctrl.lectures.length ? ctrl.lectures.shift() : { rapide: false };
      if (suivante instanceof Error) throw suivante;
      return suivante;
    },
    actif: () => ctrl.actif,
    visible: () => ctrl.visible,
    quandChange: (v) => ctrl.ecrits.push({ ...v }),
    battement: () => {
      ctrl.battements += 1;
    },
    minuterie: m.minuterie,
    arreter: m.arreter,
    maintenant: () => ctrl.heure,
  });
  return { state, m, ctrl, veille };
}

const vider = () => new Promise((r) => setImmediate(r));

// ── Démarrer ───────────────────────────────────────────────────────────────

{
  const { state, m, ctrl, veille } = monde();
  veille.synchroniser();
  await vider();
  egal(ctrl.appels, 1, "une lecture immédiate au démarrage");
  egal(m.delaiCourant(), 15000, "puis une relecture lente quand rien ne travaille");
  verifier(m.actives().some((t) => t.ms === 1000), "et un battement d'une seconde pour les comptes à rebours");
  egal(state.veilleExecutions.lue_a, 1_000_000, "l'heure de la lecture est retenue");
  egal(state.veilleExecutions.erreur, "", "sans erreur");
  egal(state.veilleExecutions.active, true, "la veille se dit active");
  egal(state.veilleExecutions.delai_s, 15, "avec sa cadence");
  veille.synchroniser();
  veille.synchroniser();
  egal(m.actives().length, 2, "synchroniser deux fois ne double rien");
  egal(ctrl.appels, 1, "ni les lectures");
}

// ── La cadence ─────────────────────────────────────────────────────────────

{
  const { state, m, ctrl, veille } = monde({ lectures: [{ rapide: true }, { rapide: true }, { rapide: false }] });
  veille.synchroniser();
  await vider();
  egal(m.delaiCourant(), 4000, "une exécution en cours : on relit toutes les 4 s");
  egal(state.veilleExecutions.delai_s, 4, "l'état le dit");
  await m.declencher(4000);
  egal(ctrl.appels, 2, "chaque échéance relit");
  egal(m.delaiCourant(), 4000, "tant que quelque chose travaille");
  await m.declencher(4000);
  egal(m.delaiCourant(), 15000, "tout est fini : on repasse à 15 s");
  egal(m.actives().filter((t) => t.ms !== 1000).length, 1, "une seule minuterie de relecture à la fois");
}

// ── S'arrêter hors des écrans, reprendre au retour ─────────────────────────

{
  const { state, m, ctrl, veille } = monde();
  veille.synchroniser();
  await vider();
  ctrl.actif = false;
  veille.synchroniser();
  egal(m.actives(), [], "hors des écrans qui montrent des exécutions, toutes les minuteries sont arrêtées");
  egal(state.veilleExecutions.active, false, "la veille se dit arrêtée");
  const lectures = ctrl.appels;
  veille.synchroniser();
  egal(ctrl.appels, lectures, "arrêtée, elle ne lit plus");
  ctrl.actif = true;
  veille.synchroniser();
  await vider();
  egal(ctrl.appels, lectures + 1, "au retour, elle relit aussitôt");
  egal(m.actives().length, 2, "et reprend ses minuteries");
}

{
  // Onglet caché : on ne lit pas, et un échéance qui tombe quand même arrête la veille.
  const { m, ctrl, veille } = monde({ visible: false });
  veille.synchroniser();
  await vider();
  egal(ctrl.appels, 0, "un onglet caché ne lit pas");
  egal(m.actives(), [], "et ne programme rien");
  ctrl.visible = true;
  veille.synchroniser();
  await vider();
  egal(ctrl.appels, 1, "il lit dès qu'il redevient visible");
  ctrl.visible = false;
  await m.declencher(15000);
  egal(ctrl.appels, 1, "une échéance dans un onglet devenu caché ne lit pas");
  egal(m.actives(), [], "et arrête la veille proprement");
}

{
  // La déconnexion : plus de jeton, donc plus d'écran à veiller.
  const { state, m, ctrl, veille } = monde();
  veille.synchroniser();
  await vider();
  ctrl.actif = false;
  await m.declencher(15000).catch(() => {});
  veille.synchroniser();
  egal(m.actives(), [], "après la déconnexion, plus rien ne tourne");
  egal(state.veilleExecutions.active, false, "la veille se dit arrêtée");
  veille.arreter();
  egal(m.actives(), [], "arreter() est sans danger à répétition");
}

// ── Une lecture qui échoue ne tue pas la veille ────────────────────────────

{
  const { state, m, ctrl, veille } = monde({ lectures: [{ rapide: true }, new Error("Connexion perdue"), new Error("Connexion perdue"), { rapide: true }] });
  veille.synchroniser();
  await vider();
  ctrl.heure = 1_004_000;
  await m.declencher(4000);
  egal(state.veilleExecutions.erreur, "Connexion perdue", "l'échec est dit");
  egal(state.veilleExecutions.depuis, 1_004_000, "depuis quand");
  egal(state.veilleExecutions.lue_a, 1_000_000, "la dernière lecture réussie reste connue");
  egal(state.veilleExecutions.delai_s, 4, "avec le délai du nouvel essai");
  egal(m.delaiCourant(), 4000, "la veille est toujours là, à la même cadence");
  ctrl.heure = 1_008_000;
  await m.declencher(4000);
  egal(state.veilleExecutions.depuis, 1_004_000, "un second échec garde la date du premier");
  ctrl.heure = 1_012_000;
  await m.declencher(4000);
  egal(state.veilleExecutions.erreur, "", "la lecture revenue efface l'erreur");
  egal(state.veilleExecutions.depuis, null, "et la date d'échec");
  egal(state.veilleExecutions.lue_a, 1_012_000, "et l'heure de lecture est la nouvelle");
  verifier(ctrl.ecrits.length >= 4, "chaque changement d'état est annoncé à l'écran");
}

{
  // Un premier échec sans aucune lecture réussie avant.
  const { state, m, veille } = monde({ lectures: [new Error("panne")] });
  veille.synchroniser();
  await vider();
  egal(state.veilleExecutions.erreur, "panne", "même au tout premier essai");
  egal(state.veilleExecutions.lue_a, null, "sans heure de lecture");
  egal(m.delaiCourant(), 15000, "et la veille continue, lentement");
}

// ── Pas de lectures qui se chevauchent ─────────────────────────────────────

{
  const state = S.createState();
  const m = fausseMinuterie();
  let appels = 0;
  let debloquer;
  const veille = veillerLesExecutions({
    state,
    lire: () => {
      appels += 1;
      return new Promise((r) => {
        debloquer = () => r({ rapide: false });
      });
    },
    actif: () => true,
    visible: () => true,
    minuterie: m.minuterie,
    arreter: m.arreter,
    maintenant: () => 5,
  });
  veille.synchroniser();
  await m.declencher(15000);
  await m.declencher(15000);
  egal(appels, 1, "une lecture lente n'est pas doublée par la suivante");
  debloquer();
  await vider();
  m.declencher(15000);
  await vider();
  egal(appels, 2, "la suivante part quand la précédente est finie");
  debloquer();
}

// ── Arrêtée pendant une lecture, elle ne range rien ────────────────────────

{
  const state = S.createState();
  const m = fausseMinuterie();
  let debloquer;
  let actif = true;
  const veille = veillerLesExecutions({
    state,
    lire: () => new Promise((r) => { debloquer = () => r({ rapide: true }); }),
    actif: () => actif,
    visible: () => true,
    minuterie: m.minuterie,
    arreter: m.arreter,
    maintenant: () => 77,
  });
  veille.synchroniser();
  actif = false;
  veille.synchroniser();
  debloquer();
  await vider();
  egal(state.veilleExecutions.lue_a, null, "une lecture revenue après l'arrêt n'écrit rien");
  egal(m.actives(), [], "et ne réarme aucune minuterie");
}

// ── Le battement ───────────────────────────────────────────────────────────

{
  const { m, ctrl, veille } = monde();
  veille.synchroniser();
  await vider();
  await m.declencher(1000);
  await m.declencher(1000);
  egal(ctrl.battements, 2, "chaque seconde, les comptes à rebours se rafraîchissent");
  ctrl.actif = false;
  veille.synchroniser();
  egal(m.actives(), [], "le battement s'arrête avec la veille");
}

bilan("executions-veille");
