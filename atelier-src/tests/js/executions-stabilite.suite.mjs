// La zone « Exécutions » ne se redessine pas sous les doigts.
//
// Relevé dans un vrai navigateur : à chaque lecture (toutes les quatre
// secondes) la zone était refaite, parce que la file du GPU porte un champ
// `vue_vivante_le` que le planificateur renouvelle toutes les cinq secondes et
// que le détail d'une exécution porte `ecoule_s`. Un clic sur « Répondre » tombait
// dans le vide : le bouton visé n'existait plus. Deux garanties :
//
//   1. ce qui change sans rien changer à l'écran ne compte pas comme un changement ;
//   2. ce qui s'affiche et avance — le temps écoulé — avance en place, une fois par
//      seconde, comme les comptes à rebours.

import { installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const Z = await import("../../mcp_gateway/atelier/web/js/ui/zone-executions.js");
const { empreinteDeLecture } = await import("../../mcp_gateway/atelier/web/js/ui/empreinte-lecture.js");

const MAINTENANT = Date.parse("2026-12-19T14:10:00+00:00");

// ── 1. L'empreinte d'une lecture ───────────────────────────────────────────

{
  const lecture = (vue, ecoule, statut = "suspended") => ({
    runs: [{ id: "r1", status: statut }],
    ouvert: { id: "r1", progression: { etape_courante: "attendre", ecoule_s: ecoule } },
    gpu: { file: [{ run_id: "r1", position: 1 }], ressources: [{ id: 1, vue_vivante_le: vue }] },
  });
  egal(
    empreinteDeLecture(lecture("2026-12-19T04:39:31+00:00", 98)),
    empreinteDeLecture(lecture("2026-12-19T04:39:41+00:00", 106)),
    "le renouvellement de la vue vivante et le temps écoulé ne font pas un changement"
  );
  verifier(
    empreinteDeLecture(lecture("a", 98)) !== empreinteDeLecture(lecture("a", 98, "completed")),
    "un changement de statut en est un"
  );
  verifier(
    empreinteDeLecture({ file: [{ position: 1 }] }) !== empreinteDeLecture({ file: [{ position: 2 }] }),
    "un changement de position dans la file en est un"
  );
}

// ── 2. Le temps écoulé avance en place ─────────────────────────────────────

{
  const etat = S.createState();
  etat.token = "session";
  etat.view = "connecteurs";
  etat.selectedCompositionId = "c1";
  etat.compositionRuns = [];
  etat.compositionRunOuvert = {
    id: "p", status: "suspended", created_at: "2026-12-19 14:09:00", events: [],
    state: { suspension: { reason: "approval", step_id: "ok", message: "Publier ?" } },
    progression: { etape_courante: "ok", etapes_faites: 1, etapes_total: 3, ecoule_s: 60 },
  };
  const actions = new Proxy({}, { get: () => () => {} });
  const zone = Z.construireZoneExecutions(etat, actions, { maintenant: MAINTENANT });
  document.body.appendChild(zone);
  porte(texte(zone), "écoulé : 1 min 00 s", "à l'instant de la lecture");
  Z.majCompteursARebours(document, MAINTENANT + 5000);
  porte(texte(zone), "écoulé : 1 min 05 s", "cinq secondes plus tard, sans redessiner");
  zone.remove();
}

{
  // Une exécution terminée ne bouge plus : son temps écoulé est celui qu'elle a mis.
  const etat = S.createState();
  etat.token = "session";
  etat.view = "connecteurs";
  etat.selectedCompositionId = "c1";
  etat.compositionRuns = [];
  etat.compositionRunOuvert = {
    id: "f", status: "completed", created_at: "2026-12-19 14:00:00", events: [], state: {},
    progression: { etape_courante: null, etapes_faites: 3, etapes_total: 3, ecoule_s: 125 },
  };
  const zone = Z.construireZoneExecutions(etat, new Proxy({}, { get: () => () => {} }), { maintenant: MAINTENANT });
  document.body.appendChild(zone);
  porte(texte(zone), "écoulé : 2 min 05 s", "la durée qu'elle a mise");
  Z.majCompteursARebours(document, MAINTENANT + 60000);
  porte(texte(zone), "écoulé : 2 min 05 s", "et elle ne change plus");
  zone.remove();
}

bilan();
