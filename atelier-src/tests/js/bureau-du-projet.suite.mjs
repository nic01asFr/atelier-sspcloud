// Le bureau d'un service ouvert sur le projet de la conversation
// (docs/vision/apps-bureau-contrat.md, section 5).
//
// Ce qu'il doit tenir :
//   - un service `par_projet` s'ouvre par `/v1/bureaux/<c>/<vue>/ouvrir?projet=<slug>`
//     quand la conversation affichée est dans un projet ;
//   - hors projet, ou pour un service qui ne travaille pas par projet, l'adresse
//     d'aujourd'hui, sans `projet` ;
//   - deux projets ne partagent pas l'onglet du même bureau.

import { egal, verifier, bilan } from "./verifier.mjs";
import { adresseDeLaVue, vueDeService } from "../../mcp_gateway/atelier/web/js/views/panneau.js";

const PAR_PROJET = { connecteur: "blender", nom: "bureau", genre: "bureau", titre: "Blender", par_projet: true };
const COMMUN = { connecteur: "qgis", nom: "bureau", genre: "bureau", titre: "QGIS" };

{
  egal(
    adresseDeLaVue(vueDeService(PAR_PROJET, "bati-3d")),
    "/v1/bureaux/blender/bureau/ouvrir?projet=bati-3d",
    "le bureau du projet de la conversation",
  );
  egal(
    adresseDeLaVue(vueDeService(PAR_PROJET, "")),
    "/v1/bureaux/blender/bureau/ouvrir",
    "hors projet : l'adresse commune",
  );
  egal(adresseDeLaVue(vueDeService(PAR_PROJET)), "/v1/bureaux/blender/bureau/ouvrir", "sans projet passé");
  egal(
    adresseDeLaVue(vueDeService(COMMUN, "bati-3d")),
    "/v1/bureaux/qgis/bureau/ouvrir",
    "un service qui ne travaille pas par projet ignore le projet",
  );
  verifier(
    vueDeService(PAR_PROJET, "bati-3d").id !== vueDeService(PAR_PROJET, "autre").id,
    "deux projets, deux onglets",
  );
  egal(vueDeService(COMMUN, "bati-3d").id, "s_qgis_bureau", "l'onglet d'un service commun ne change pas");
  // Un bureau commun dont le service ouvre la scène du projet (Blender partagé).
  const SUIT = { connecteur: "blender", nom: "bureau", genre: "bureau", titre: "Blender", suit_le_projet: true };
  egal(
    adresseDeLaVue(vueDeService(SUIT, "bati-3d")),
    "/v1/bureaux/blender/bureau/ouvrir?projet=bati-3d",
    "un bureau qui suit le projet l'ouvre sur celui de la conversation",
  );
  egal(adresseDeLaVue(vueDeService(SUIT, "")), "/v1/bureaux/blender/bureau/ouvrir", "hors projet : rien à ouvrir");
  egal(
    adresseDeLaVue(vueDeService(PAR_PROJET, "a b")),
    "/v1/bureaux/blender/bureau/ouvrir?projet=a%20b",
    "le projet est encodé (le serveur refuse ensuite un slug invalide)",
  );
}

bilan("bureau-du-projet");
