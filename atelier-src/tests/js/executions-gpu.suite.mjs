// La file du GPU : qui tient le slot, qui attend, depuis quand, et le geste réservé à la personne.

import { cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const { panneauDuGpu, depuisLisible } = await import("../../mcp_gateway/atelier/web/js/ui/file-du-gpu.js");

const MAINTENANT = Date.parse("2026-12-19T14:10:00+00:00");

function boutons(noeud) {
  return noeud.querySelectorAll("button");
}

// ── Depuis quand ───────────────────────────────────────────────────────────

egal(depuisLisible("2026-12-19T14:09:30+00:00", MAINTENANT), "depuis 30 s", "moins d'une minute");
egal(depuisLisible("2026-12-19T14:06:00+00:00", MAINTENANT), "depuis 4 min", "quelques minutes");
egal(depuisLisible("2026-12-19T12:40:00+00:00", MAINTENANT), "depuis 1 h 30 min", "plus d'une heure");
egal(depuisLisible(null, MAINTENANT), "", "sans date, rien");
egal(depuisLisible("pas une date", MAINTENANT), "", "une date illisible n'est pas écrite");

// ── Avant la lecture, et vide ──────────────────────────────────────────────

porte(texte(panneauDuGpu(null, {}, { maintenant: MAINTENANT })), "Lecture de la file du GPU", "avant la réponse, on dit qu'on lit");
porte(texte(panneauDuGpu({ file: [], ressources: [] }, {}, { maintenant: MAINTENANT })), "Le GPU est libre.", "une file vide et personne qui le tient");

// ── Tenu, personne n'attend ────────────────────────────────────────────────

{
  const t = texte(
    panneauDuGpu(
      { file: [], ressources: [{ run_id: "r9", step_id: "v", genre: "gpu", reference: "h3video", etat: "tenue", prise_le: "2026-12-19T14:00:00+00:00" }] },
      {},
      { maintenant: MAINTENANT }
    )
  );
  porte(t, "« h3video »", "le projet qui tient le GPU est nommé");
  porte(t, "Personne n'attend.", "et la file est dite vide");
  nePorte(t, "Le GPU est libre.", "un GPU tenu n'est pas libre");
}

// ── La file ────────────────────────────────────────────────────────────────

const file = [
  { run_id: "r1", step_id: "video", projet: "h3video", position: 1, depuis: "2026-12-19T14:06:00+00:00", detenteur: "autre-projet", externe: false },
  { run_id: "r2", step_id: "rendu", projet: "carte3d", position: 2, depuis: "2026-12-19T14:09:30+00:00", detenteur: "autre-projet", externe: false },
];

{
  const appels = [];
  const noeud = panneauDuGpu({ file, ressources: [] }, { libererLeDetenteur: (run) => appels.push(run.id || run.run_id) }, { maintenant: MAINTENANT });
  const t = texte(noeud);
  porte(t, "« autre-projet »", "qui tient le slot");
  porte(t, "depuis 4 min", "depuis quand la première attend");
  porte(t, "depuis 30 s", "et la seconde");
  verifier(t.indexOf("h3video") < t.indexOf("carte3d"), "dans l'ordre d'arrivée");
  porte(t, "Étape « video »", "l'étape qui attend");
  const liberer = boutons(noeud).filter((b) => b.textContent === "Libérer le détenteur");
  egal(liberer.length, 2, "un bouton par exécution en file");
  cliquer(liberer[1]);
  egal(appels, ["r2"], "le bouton agit sur son exécution");
}

{
  // Un détenteur hors de l'Atelier ne se libère pas d'ici : le dire plutôt que proposer un bouton qui échouerait.
  const externe = [{ ...file[0], externe: true }];
  const noeud = panneauDuGpu({ file: externe, ressources: [] }, { libererLeDetenteur() {} }, { maintenant: MAINTENANT });
  egal(boutons(noeud).filter((b) => b.textContent === "Libérer le détenteur").length, 0, "pas de bouton pour un détenteur externe");
  porte(texte(noeud), "hors de l'Atelier", "et la raison est dite");
}

{
  // Un service interactif (le bureau d'Unreal) se suspend d'ici, sur décision : le geste porte son vrai nom.
  const service = [{ ...file[0], detenteur: "unreal", service: true }];
  const appels = [];
  const noeud = panneauDuGpu({ file: service, ressources: [] }, { libererLeDetenteur: (run, qui, options) => appels.push([run.id, qui, options]) }, { maintenant: MAINTENANT });
  const t = texte(noeud);
  porte(t, "« unreal »", "le service qui tient le GPU est nommé");
  porte(t, "service interactif", "et on dit ce qu'il est");
  egal(boutons(noeud).filter((b) => b.textContent === "Libérer le détenteur").length, 0, "pas de « libérer » pour un service : on le suspend");
  const suspendre = boutons(noeud).filter((b) => b.textContent === "Suspendre le service");
  egal(suspendre.length, 1, "un bouton qui dit ce qu'il fait");
  cliquer(suspendre[0]);
  egal(appels, [["r1", "unreal", { service: true }]], "le contrôleur apprend que c'est un service");
}

{
  const noeud = panneauDuGpu({ file, ressources: [] }, { libererLeDetenteur() {} }, { maintenant: MAINTENANT, surligner: "r2" });
  const lignes = noeud.querySelectorAll("li");
  egal(lignes.filter((l) => l.classList.contains("gpu-file-courante")).length, 1, "l'exécution regardée est marquée dans la file");
  porte(texte(lignes.find((l) => l.classList.contains("gpu-file-courante"))), "carte3d", "et c'est la bonne");
}

{
  // Sans geste possible (écran sans actions), pas de bouton.
  const noeud = panneauDuGpu({ file, ressources: [] }, null, { maintenant: MAINTENANT });
  egal(boutons(noeud).length, 0, "sans action fournie, aucun bouton");
}

bilan("executions-gpu");
