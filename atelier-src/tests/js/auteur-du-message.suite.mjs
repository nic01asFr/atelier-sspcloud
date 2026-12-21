// Qui parle, dit à l'œil : la réponse de l'agent porte le nom du modèle qui répond, une fois par prise de parole.

import { bilan, egal, verifier } from "./verifier.mjs";

const { nomDeLAuteur, debuteUneParole } = await import("../../mcp_gateway/atelier/web/js/ui/auteur-du-message.js");

const CATALOGUE = {
  default: "qwen3-6-35b",
  models: [
    { id: "qwen3-6-35b", label: "Recommandé" },
    { id: "gpt-oss-120b", label: "Albert API · gpt-oss-120b" },
  ],
};

// ── Le nom ───────────────────────────────────────────────────────────────
egal(nomDeLAuteur({ assistant: true, modele: "gpt-oss-120b", catalogue: CATALOGUE }), "Assistant", "dans l'Assistant, c'est l'Assistant, quel que soit le modèle");
egal(nomDeLAuteur({ assistant: false, modele: "gpt-oss-120b", catalogue: CATALOGUE }), "gpt-oss-120b", "en Code, le modèle de la conversation, sans son fournisseur");
egal(nomDeLAuteur({ assistant: false, modele: "", catalogue: CATALOGUE }), "qwen3-6-35b", "sans choix, le modèle par défaut du service");
egal(nomDeLAuteur({ assistant: false, modele: "opus", catalogue: CATALOGUE }), "opus", "un alias hors catalogue se dit tel quel");
egal(nomDeLAuteur({ assistant: false, modele: "", catalogue: null }), "Claude", "sans catalogue ni choix, le nom du rôle");
egal(nomDeLAuteur({ assistant: false, modele: "", catalogue: { models: [] } }), "Claude", "catalogue vide : idem");

// ── Quand on le montre ───────────────────────────────────────────────────
const u = (t) => ({ role: "user", text: t });
const a = (t) => ({ role: "assistant", text: t });
const outil = { role: "tool", name: "Bash" };
const note = { role: "system", text: "…" };
verifier(debuteUneParole([a("x")], 0), "la première réponse d'une conversation");
verifier(debuteUneParole([u("q"), a("r")], 1), "la réponse qui suit une question");
verifier(!debuteUneParole([u("q"), a("r1"), a("r2")], 2), "la suite d'une même parole n'est pas ré-étiquetée");
verifier(!debuteUneParole([u("q"), a("r1"), outil, a("r2")], 3), "un appel d'outil ne coupe pas la parole");
verifier(!debuteUneParole([u("q"), a("r1"), note, a("r2")], 3), "ni une note du système");
verifier(debuteUneParole([u("q"), a("r1"), u("q2"), a("r2")], 3), "une nouvelle question rouvre la parole");
verifier(debuteUneParole([a("r1"), { role: "error", text: "e" }, a("r2")], 2), "après une erreur, on re-dit qui parle");
verifier(!debuteUneParole([u("q"), outil], 1), "un message qui n'est pas de l'agent n'est pas concerné");

bilan("auteur-du-message");
