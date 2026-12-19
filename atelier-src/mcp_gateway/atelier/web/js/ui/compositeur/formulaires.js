/**
 * Un formulaire par genre d'étape.
 *
 * Chaque fonction reçoit le même contexte et rend un fragment de formulaire.
 * Aucune n'écrit l'étape elle-même : elles passent par `ctx.poser(chemin,
 * valeur)`, qui n'ajoute ou ne retire que la clé visée. Une clé que le
 * formulaire ne connaît pas n'est donc jamais lue, jamais réécrite, jamais
 * perdue. Les saisies n'appellent pas `redessiner` (le curseur se perdrait) ;
 * seuls un choix structurant — type, outil, case qui ouvre un bloc — le font.
 *
 * @typedef {object} Ctx
 * @property {object} etape        l'étape, objet du moteur
 * @property {number} i            son rang
 * @property {object} draft        le brouillon
 * @property {object} state
 * @property {object} contexte     le dernier champ où écrire une référence
 * @property {(chemin: string[], valeur: *, redessiner?: boolean) => void} poser
 * @property {(chemin: string[], ancien: string, nouveau: string) => void} renommer
 * @property {() => void} redessiner
 */

import { aideTexte, blocRepliable, champCase, champListe, champTexte, champZone, groupeNomme } from "./champs.js";
import { editeurDeCondition } from "./editeur-condition.js";
import { blocParametres } from "./parametres.js";
import { retenir } from "./selecteur-references.js";
import { selecteurOutil } from "./outil.js";
import { entreesAffichees } from "./definition.js";
import { referencesDisponibles } from "./references.js";
import { conditionVierge } from "./conditions.js";

const LIMITE_FOREACH = 50;
const CONCURRENCE_MAX = 10;

/** Un nombre saisi : un nombre si on le lit, le texte sinon (le serveur dira), `undefined` si vide. */
function nombreOuTexte(texte) {
  const t = String(texte ?? "").trim();
  if (t === "") return undefined;
  const n = Number(t.replace(",", "."));
  return Number.isFinite(n) ? n : t;
}

/** Un entier borné, ou `undefined` (vide) ; `null` quand le texte n'est pas encore un nombre. */
function entierBorne(texte, plancher, plafond) {
  const t = String(texte ?? "").trim();
  if (t === "") return undefined;
  const n = Number(t.replace(",", "."));
  if (!Number.isFinite(n)) return null;
  return Math.min(plafond, Math.max(plancher, Math.trunc(n)));
}

/** Un champ texte dont la saisie accepte les références. */
function champAvecReferences(ctx, { libelle, valeur, chemin, aide = "", placeholder = "", boucle = false, zone = false, traduire = (v) => v }) {
  const ecrire = (v) => ctx.poser(chemin, traduire(v));
  const options = { libelle, valeur, aide, placeholder, surSaisie: ecrire, surFocus: (s) => retenir(ctx.contexte, s, ecrire, { boucle }) };
  return zone ? champZone({ ...options, lignes: 2 }) : champTexte(options);
}

const lireDans = (objet, chemin) => chemin.reduce((o, c) => (o && typeof o === "object" ? o[c] : undefined), objet);

// ── Outil ──────────────────────────────────────────────────────────────────

function parametres(ctx, { cle, titre, libelleNom, chemin, schema, boucle = false }) {
  return blocParametres({
    cle,
    titre,
    libelleNom,
    ui: ctx.draft.ui,
    lire: () => lireDans(ctx.etape, chemin) || {},
    poser: (k, v) => ctx.poser([...chemin, k], v),
    renommer: (ancien, nouveau) => ctx.renommer(chemin, ancien, nouveau),
    remplacer: (objet) => ctx.poser(chemin, objet),
    schema,
    contexte: ctx.contexte,
    boucle,
    redessiner: ctx.redessiner,
  });
}

export function formulaireOutil(ctx) {
  const { etape } = ctx;
  const frag = document.createDocumentFragment();
  frag.appendChild(
    selecteurOutil({
      libelle: "Outil utilisé",
      valeur: etape.tool || "",
      state: ctx.state,
      surChoix: (nom) => ctx.poser(["tool"], nom || "", true, { chargerSchema: nom }),
    })
  );
  frag.appendChild(
    parametres(ctx, {
      cle: `${etape.step_id}/parameters`,
      titre: "Paramètres de l’outil",
      libelleNom: "Nom du paramètre",
      chemin: ["parameters"],
      schema: ctx.draft.schemas[etape.tool],
    })
  );
  frag.appendChild(reglagesAvances(ctx));
  return frag;
}

/** Réveil d'un service, GPU, nouvelles tentatives, rejouable : repliés, car rares. */
function reglagesAvances(ctx) {
  const { etape } = ctx;
  const ouvert = !!(etape.reveil || etape.gpu || etape.retry || etape.rejouable);
  const bloc = blocRepliable("Réglages avancés de l’outil", { ouvert, classe: "composition-avance" });

  // Réveil d'un service
  bloc.appendChild(
    champCase({
      libelle: "Réveiller un service avant l’appel",
      coche: !!etape.reveil,
      aide: "Un service hébergé à la demande peut être arrêté : le run attend qu’il réponde.",
      surChoix: (v) => ctx.poser(["reveil"], v ? { service: "", apres: "laisser" } : undefined, true),
    })
  );
  if (etape.reveil) {
    const g = groupeNomme("Réveil du service", "composition-sous-groupe");
    g.append(
      champTexte({ libelle: "Service à réveiller", valeur: etape.reveil.service, surSaisie: (v) => ctx.poser(["reveil", "service"], v) }),
      champTexte({
        libelle: "Attente maximale du réveil, en secondes",
        valeur: etape.reveil.attente_max_s,
        mode: "numeric",
        surSaisie: (v) => ctx.poser(["reveil", "attente_max_s"], nombreOuTexte(v)),
      }),
      champListe({
        libelle: "Après l’étape",
        valeur: etape.reveil.apres || "laisser",
        choix: [
          { value: "laisser", texte: "Laisser le service actif" },
          { value: "arreter", texte: "Arrêter le service" },
        ],
        surChoix: (v) => ctx.poser(["reveil", "apres"], v),
      })
    );
    bloc.appendChild(g);
  }

  // GPU
  bloc.appendChild(
    champCase({
      libelle: "Prendre le GPU",
      coche: !!etape.gpu,
      aide: "Un seul GPU : le run attend son tour. Cette étape ne s’essaie plus seule.",
      surChoix: (v) => ctx.poser(["gpu"], v ? { projet: "", liberer: "fin_du_run" } : undefined, true),
    })
  );
  if (etape.gpu) {
    const g = groupeNomme("GPU", "composition-sous-groupe");
    g.append(
      champTexte({ libelle: "Projet du GPU", valeur: etape.gpu.projet, surSaisie: (v) => ctx.poser(["gpu", "projet"], v) }),
      champListe({
        libelle: "Libération du GPU",
        valeur: etape.gpu.liberer || "fin_du_run",
        choix: [
          { value: "fin_du_run", texte: "À la fin de la composition" },
          { value: "apres_etape", texte: "Juste après cette étape" },
          { value: "jamais", texte: "Jamais" },
        ],
        surChoix: (v) => ctx.poser(["gpu", "liberer"], v),
      })
    );
    bloc.appendChild(g);
  }

  // Nouvelles tentatives
  bloc.appendChild(
    champCase({
      libelle: "Réessayer en cas d’échec",
      coche: !!etape.retry,
      surChoix: (v) => ctx.poser(["retry"], v ? { max: 2, delay_seconds: 5 } : undefined, true),
    })
  );
  if (etape.retry) {
    const g = groupeNomme("Nouvelles tentatives", "composition-sous-groupe");
    g.append(
      champTexte({ libelle: "Nombre d’essais", valeur: etape.retry.max, mode: "numeric", surSaisie: (v) => ctx.poser(["retry", "max"], nombreOuTexte(v)) }),
      champTexte({
        libelle: "Pause entre deux essais, en secondes",
        valeur: etape.retry.delay_seconds,
        mode: "numeric",
        surSaisie: (v) => ctx.poser(["retry", "delay_seconds"], nombreOuTexte(v)),
      })
    );
    bloc.appendChild(g);
  }

  bloc.appendChild(
    champCase({
      libelle: "Rejouable sans risque",
      coche: etape.rejouable === true,
      aide: "Une lecture ou une interrogation : après un redémarrage, l’étape peut être rejouée seule.",
      surChoix: (v) => ctx.poser(["rejouable"], v ? true : undefined),
    })
  );
  return bloc;
}

// ── Pauses ─────────────────────────────────────────────────────────────────

/** Les champs que la personne devra renseigner, lus du schéma (non éditables ici). */
function champsDemandes(schema) {
  const props = (schema && schema.properties) || {};
  const requis = new Set((schema && schema.required) || []);
  return Object.keys(props).map((nom) => `${nom} (${props[nom] && props[nom].type ? props[nom].type : "texte"}${requis.has(nom) ? ", obligatoire" : ""})`);
}

export function formulaireDemander(ctx) {
  const { etape } = ctx;
  const bloc = (etape.elicit && typeof etape.elicit === "object" ? etape.elicit : {});
  const frag = document.createDocumentFragment();
  frag.appendChild(champAvecReferences(ctx, { libelle: "Message", valeur: bloc.message, chemin: ["elicit", "message"], zone: true, placeholder: "Quelle valeur demander ?", aide: "Suspend l’exécution et demande une valeur à la personne." }));
  frag.appendChild(
    champTexte({
      libelle: "Délai de réponse, en secondes",
      valeur: bloc.ttl_seconds,
      mode: "numeric",
      aide: "Sans délai, la question attend aussi longtemps qu’il faut.",
      surSaisie: (v) => ctx.poser(["elicit", "ttl_seconds"], nombreOuTexte(v)),
    })
  );
  const demandes = champsDemandes(bloc.schema);
  frag.appendChild(aideTexte(demandes.length ? `Champs demandés : ${demandes.join(", ")}. Ils sont gardés tels quels.` : "Aucun champ précis demandé."));
  return frag;
}

export function formulaireApprobation(ctx) {
  const { etape } = ctx;
  const bloc = (etape.approval && typeof etape.approval === "object" ? etape.approval : {});
  const frag = document.createDocumentFragment();
  frag.appendChild(champAvecReferences(ctx, { libelle: "Message", valeur: bloc.message, chemin: ["approval", "message"], zone: true, placeholder: "Ce qu’il faut approuver", aide: "Suspend l’exécution jusqu’à un accord. Un refus fait échouer l’exécution." }));
  frag.appendChild(
    champListe({
      libelle: "Qui peut répondre",
      valeur: bloc.reponse_par || "personne",
      choix: [
        { value: "personne", texte: "La personne seule" },
        { value: "personne_ou_agent", texte: "La personne ou un agent" },
      ],
      aide: "Un agent ne peut pas répondre à une approbation réservée à la personne.",
      surChoix: (v) => ctx.poser(["approval", "reponse_par"], v),
    })
  );
  frag.appendChild(
    champTexte({
      libelle: "Délai de réponse, en secondes",
      valeur: bloc.ttl_seconds,
      mode: "numeric",
      surSaisie: (v) => ctx.poser(["approval", "ttl_seconds"], nombreOuTexte(v)),
    })
  );
  return frag;
}

export function formulaireAttendre(ctx) {
  const bloc = ctx.etape.wait_until || {};
  const frag = document.createDocumentFragment();
  frag.appendChild(
    champTexte({
      libelle: "Durée, en secondes",
      valeur: bloc.wait_seconds,
      mode: "numeric",
      aide: "Suspend l’exécution pendant une durée ; elle reprend toute seule.",
      surSaisie: (v) => ctx.poser(["wait_until", "wait_seconds"], nombreOuTexte(v)),
    })
  );
  // Les deux autres échéances du moteur ne se montrent que si l'étape les porte déjà.
  if (bloc.until !== undefined) {
    frag.appendChild(champTexte({ libelle: "Reprendre après (ex. +5m)", valeur: bloc.until, surSaisie: (v) => ctx.poser(["wait_until", "until"], v === "" ? undefined : v) }));
  }
  if (bloc.resume_at !== undefined) {
    frag.appendChild(champTexte({ libelle: "Reprendre à (date ISO 8601)", valeur: bloc.resume_at, surSaisie: (v) => ctx.poser(["wait_until", "resume_at"], v === "" ? undefined : v) }));
  }
  return frag;
}

const CHEMINS_DE_STATUT = ["structured.state", "structured.status", "structured.done", "structured.progress", "text"];

export function formulaireJob(ctx) {
  const { etape } = ctx;
  const poll = (etape.wait_until && etape.wait_until.poll) || {};
  const frag = document.createDocumentFragment();
  frag.appendChild(aideTexte("Interroge un outil de statut à intervalle régulier, jusqu’à ce que le job soit fini ou ait échoué."));
  frag.appendChild(
    selecteurOutil({
      libelle: "Outil de statut",
      valeur: poll.tool || "",
      state: ctx.state,
      surChoix: (nom) => ctx.poser(["wait_until", "poll", "tool"], nom || "", true, { chargerSchema: nom }),
    })
  );
  frag.appendChild(
    parametres(ctx, {
      cle: `${etape.step_id}/poll.parameters`,
      titre: "Paramètres de l’outil de statut",
      libelleNom: "Nom du paramètre de statut",
      chemin: ["wait_until", "poll", "parameters"],
      schema: ctx.draft.schemas[poll.tool],
    })
  );
  const chemins = () => CHEMINS_DE_STATUT;
  frag.appendChild(
    editeurDeCondition({
      legende: "Le job est fini quand",
      condition: poll.done_when,
      chemins,
      aide: "Un champ du statut rendu par l’outil : structured.state, par exemple.",
      surChangement: (c) => ctx.poser(["wait_until", "poll", "done_when"], c),
      redessiner: ctx.redessiner,
    })
  );
  frag.appendChild(
    champCase({
      libelle: "Détecter aussi l’échec du job",
      coche: poll.failed_when !== undefined,
      surChoix: (v) => ctx.poser(["wait_until", "poll", "failed_when"], v ? conditionVierge() : undefined, true),
    })
  );
  if (poll.failed_when !== undefined) {
    frag.appendChild(
      editeurDeCondition({
        legende: "Le job a échoué quand",
        condition: poll.failed_when,
        chemins,
        aide: "Un champ du statut rendu par l’outil : structured.state, par exemple.",
        surChangement: (c) => ctx.poser(["wait_until", "poll", "failed_when"], c),
        redessiner: ctx.redessiner,
      })
    );
  }
  const reglage = (libelle, cle, aide = "") =>
    champTexte({ libelle, valeur: poll[cle], mode: "numeric", aide, surSaisie: (v) => ctx.poser(["wait_until", "poll", cle], nombreOuTexte(v)) });
  frag.append(
    reglage("Interroger toutes les… (secondes)", "every_seconds"),
    reglage("Attendre au plus… (secondes)", "max_seconds", "Au-delà, l’étape échoue."),
    reglage("Erreurs de lecture tolérées", "max_errors", "Erreurs consécutives avant d’échouer.")
  );
  return frag;
}

// ── Actions ────────────────────────────────────────────────────────────────

export function formulairePourChaque(ctx) {
  const { etape } = ctx;
  const bloc = (etape.foreach && typeof etape.foreach === "object" ? etape.foreach : {});
  const faire = (bloc.do && typeof bloc.do === "object" ? bloc.do : {});
  const frag = document.createDocumentFragment();
  frag.appendChild(
    champAvecReferences(ctx, {
      libelle: "Liste à parcourir",
      valeur: typeof bloc.items === "string" ? bloc.items : bloc.items === undefined ? "" : JSON.stringify(bloc.items),
      chemin: ["foreach", "items"],
      aide: "Une référence à une liste, par exemple ${lister.structured.images}.",
      placeholder: "${etape.structured.liste}",
      traduire: (v) => {
        if (/^\s*\[/.test(v)) {
          try {
            return JSON.parse(v);
          } catch {
            return v;
          }
        }
        return v;
      },
    })
  );
  frag.appendChild(
    selecteurOutil({
      libelle: "Outil appelé pour chaque élément",
      valeur: faire.tool || "",
      state: ctx.state,
      surChoix: (nom) => ctx.poser(["foreach", "do", "tool"], nom || "", true, { chargerSchema: nom }),
    })
  );
  frag.appendChild(
    parametres(ctx, {
      cle: `${etape.step_id}/foreach.do.parameters`,
      titre: "Paramètres pour chaque élément",
      libelleNom: "Nom du paramètre",
      chemin: ["foreach", "do", "parameters"],
      schema: ctx.draft.schemas[faire.tool],
      boucle: true,
    })
  );
  frag.appendChild(aideTexte("Dans ces paramètres : ${_item} (l’élément), ${_index} (son rang) et ${_root} (la liste entière)."));

  const borne = (libelle, cle, plancher, plafond, aide) => {
    const champ = champTexte({
      libelle,
      valeur: bloc[cle],
      mode: "numeric",
      aide,
      surSaisie: (v) => {
        const n = entierBorne(v, plancher, plafond);
        if (n === null) return;
        if (n !== undefined && String(n) !== v.trim()) champ.saisie.value = String(n);
        ctx.poser(["foreach", cle], n);
      },
    });
    return champ;
  };
  frag.appendChild(borne("Nombre maximal d’éléments", "max_items", 1, LIMITE_FOREACH, `Au plus ${LIMITE_FOREACH} : le plafond ne se relève pas, on peut seulement l’abaisser. Au-delà, l’exécution refuse avant tout appel.`));
  frag.appendChild(borne("Appels en parallèle", "concurrency", 1, CONCURRENCE_MAX, `De 1 à ${CONCURRENCE_MAX}. Un seul à la fois par défaut : un seul GPU.`));
  frag.appendChild(
    champListe({
      libelle: "Si un élément échoue",
      valeur: bloc.on_error || "stop",
      choix: [
        { value: "stop", texte: "Arrêter la boucle (défaut)" },
        { value: "continue", texte: "Continuer avec les autres" },
      ],
      aide: "En continuant, l’étape n’échoue que si tous les éléments échouent.",
      surChoix: (v) => ctx.poser(["foreach", "on_error"], v),
    })
  );
  return frag;
}

export function formulaireSousComposition(ctx) {
  const { etape, draft, state } = ctx;
  const bloc = (etape.subcomposition && typeof etape.subcomposition === "object" ? etape.subcomposition : {});
  const autres = (state.compositions || []).filter((c) => c.id !== draft.id);
  const cible = autres.find((c) => c.name === bloc.composition || c.id === bloc.composition);
  const frag = document.createDocumentFragment();
  frag.appendChild(
    champListe({
      libelle: "Composition à lancer",
      valeur: bloc.composition || "",
      choix: [{ value: "", texte: "— choisir une composition —" }, ...autres.map((c) => ({ value: c.name, texte: c.name }))],
      aide: "La composition lancée doit exister avant celle-ci : enregistrez-la d’abord. L’échec de la fille fait échouer cette étape.",
      surChoix: (v) => ctx.poser(["subcomposition", "composition"], v, true),
    })
  );
  frag.appendChild(
    parametres(ctx, {
      cle: `${etape.step_id}/subcomposition.inputs`,
      titre: "Entrées de la composition lancée",
      libelleNom: "Nom de l’entrée",
      chemin: ["subcomposition", "inputs"],
      schema: cible && cible.input_schema && cible.input_schema.properties ? { schema: cible.input_schema } : null,
    })
  );
  return frag;
}

export function formulaireAgent(ctx) {
  const { etape, state } = ctx;
  const agents = ((state.piloteOverview && state.piloteOverview.agents) || []).filter((a) => a && a.id);
  const frag = document.createDocumentFragment();
  if (agents.length) {
    frag.appendChild(
      champListe({
        libelle: "Agent à lancer",
        valeur: etape.agent || "",
        choix: [{ value: "", texte: "— choisir un agent —" }, ...agents.map((a) => ({ value: a.id, texte: a.name && a.name !== a.id ? `${a.name} (${a.id})` : a.id }))],
        aide: "Lance l’agent et attend sa fin.",
        surChoix: (v) => ctx.poser(["agent"], v),
      })
    );
  } else {
    frag.appendChild(
      champTexte({ libelle: "Agent à lancer", valeur: etape.agent, aide: "L’identifiant de l’agent. Lance l’agent et attend sa fin.", surSaisie: (v) => ctx.poser(["agent"], v) })
    );
  }
  frag.appendChild(
    parametres(ctx, {
      cle: `${etape.step_id}/parameters`,
      titre: "Paramètres de l’agent",
      libelleNom: "Nom du paramètre de l’agent",
      chemin: ["parameters"],
      schema: null,
    })
  );
  return frag;
}

export function formulaireInconnu(ctx) {
  const frag = document.createDocumentFragment();
  frag.appendChild(
    aideTexte(`Type d’étape « ${ctx.etape.type} » : l’écran ne sait pas le dessiner. Il est conservé tel quel à l’enregistrement.`)
  );
  return frag;
}

/** Les références que le sélecteur propose depuis cette étape. */
export function referencesDeLEtape(ctx, dansBoucle) {
  return referencesDisponibles({
    steps: ctx.draft.steps,
    indice: ctx.i,
    entrees: entreesAffichees(ctx.draft).map((e) => e.nom),
    echantillons: ctx.state.compositionEchantillons || {},
    dansBoucle,
  });
}

/** Facultative, délai maximal, « Seulement si… » : les réglages communs à tous les genres. */
export function reglagesCommuns(ctx) {
  const { etape } = ctx;
  const ouvert = !!(etape.optional || etape.timeout_seconds || etape.when !== undefined);
  const bloc = blocRepliable("Réglages de l’étape", { ouvert, classe: "composition-communs" });
  bloc.appendChild(
    champCase({
      libelle: "Facultative",
      coche: etape.optional === true,
      aide: "Si elle échoue, l’exécution continue.",
      surChoix: (v) => ctx.poser(["optional"], v),
    })
  );
  bloc.appendChild(
    champTexte({
      libelle: "Délai maximal, en secondes",
      valeur: etape.timeout_seconds,
      mode: "numeric",
      aide: "Pour chaque appel de l’étape. Sans délai, l’étape attend aussi longtemps qu’il faut.",
      surSaisie: (v) => ctx.poser(["timeout_seconds"], nombreOuTexte(v)),
    })
  );
  bloc.appendChild(
    champCase({
      libelle: "Seulement si…",
      coche: etape.when !== undefined,
      aide: "Sinon l’étape est ignorée, sans faire échouer l’exécution.",
      surChoix: (v) => ctx.poser(["when"], v ? conditionVierge() : undefined, true),
    })
  );
  if (etape.when !== undefined) {
    bloc.appendChild(
      editeurDeCondition({
        legende: "Condition de l’étape",
        condition: etape.when,
        chemins: () => cheminsPourCondition(ctx),
        surChangement: (c) => ctx.poser(["when"], c),
        redessiner: ctx.redessiner,
      })
    );
  }
  return bloc;
}

/** Les chemins qu'une condition peut lire : les entrées et les étapes antérieures, sans `${}`. */
export function cheminsPourCondition(ctx) {
  const groupes = referencesDisponibles({
    steps: ctx.draft.steps,
    indice: ctx.i,
    entrees: entreesAffichees(ctx.draft).map((e) => e.nom),
    echantillons: ctx.state.compositionEchantillons || {},
    dansBoucle: false,
  });
  return groupes.filter((g) => g.groupe === "entrees" || g.groupe === "etape").flatMap((g) => g.refs.map((r) => r.chemin));
}

export const FORMULAIRES = {
  tool: formulaireOutil,
  elicit: formulaireDemander,
  approval: formulaireApprobation,
  wait_until: formulaireAttendre,
  wait_job: formulaireJob,
  foreach: formulairePourChaque,
  subcomposition: formulaireSousComposition,
  agent: formulaireAgent,
  inconnu: formulaireInconnu,
};
