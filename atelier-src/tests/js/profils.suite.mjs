// Les profils d'outils : un nom lisible, deux groupes.

import { bilan, egal } from "./verifier.mjs";
import { GROUPE_ORGANISATION, GROUPE_PERSONNEL, lireCommeUnNom, nomDuProfil, optionsDesProfils } from "../../mcp_gateway/atelier/web/js/ui/profils.js";

egal(lireCommeUnNom("veille-geo_v2"), "Veille geo v2", "un identifiant se lit comme un nom");
egal(lireCommeUnNom(""), "", "un identifiant vide ne donne rien");
egal(nomDuProfil({ id: "x", label: "  Cartographie  " }), "Cartographie", "le libellé l'emporte, nettoyé");
egal(nomDuProfil({ id: "agent-code" }), "Agent code", "sans libellé, l'identifiant se lit comme un nom");
egal(nomDuProfil({}), "Profil sans nom", "ni libellé ni identifiant : un nom qui le dit");

const o = optionsDesProfils({ org: [{ id: "tout", label: "Tout" }], custom: [{ id: "mes-outils" }] });
egal(o.map((x) => [x.value, x.label, x.groupe]), [
  ["org:tout", "Tout", GROUPE_ORGANISATION],
  ["custom:mes-outils", "Mes outils", GROUPE_PERSONNEL],
], "organisation d'abord, puis les siens, chacun avec son groupe");
egal(optionsDesProfils(null), [], "sans profils, aucune option");

bilan("profils");
