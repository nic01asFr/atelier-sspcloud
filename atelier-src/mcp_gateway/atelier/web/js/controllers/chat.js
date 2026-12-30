/**
 * La conversation affichée : ce qu'on y envoie, et ce que son flux en direct
 * en raconte.
 *
 * Un seul flux par conversation (`api.suivreSession`), d'où que parte le tour.
 * Il y en avait deux, celui de l'envoi et le direct ; quitter la conversation
 * puis y revenir laissait l'un muet et l'autre écarté comme un doublon.
 */

import { estSansNom, titreAuPremierMessage } from "../ui/projet-sans-nom.js";
import { choixAEnvoyer } from "../ui/connecteurs-avant-envoi.js";
import { verdictDeLaCause } from "../ui/verdict-decision.js";
import { commandeModele, ditLesModeles, resoudreModele } from "../ui/choix-du-modele.js";
import * as api from "../api.js";
import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { tourDeLaConversation } from "../ui/etat-du-tour.js";
import { nouveauFlux, noterAuFlux, reprendreLeTour } from "../ui/reprise-du-tour.js";
import { lireLeFil, refreshProjects, refreshSessions } from "../services/catalog.js";

function tryParseJson(s) {
  try {
    return JSON.parse(s);
  } catch {
    return s;
  }
}

function findStreamTool(stream, toolId) {
  // Un identifiant inconnu ne désigne pas « le dernier » : la sortie d'un outil
  // d'avant la relecture s'écrivait sur celui d'après.
  if (toolId) return stream.tools.find((t) => t.id === toolId);
  return stream.tools[stream.tools.length - 1];
}

/**
 * La cause d'une fin de tour, dite en français.
 *
 * Le service transmet le code de sortie du CLI tel quel : arrêter un tour
 * affichait « exit_143 » en bandeau d'erreur, comme une panne.
 */
export function causeLisible(cause) {
  const c = String(cause || "").trim();
  const code = /^exit_(\d+)$/.exec(c);
  if (!code) return c || "erreur";
  if (["130", "137", "143"].includes(code[1])) return "Tour arrêté.";
  return `Le tour s’est arrêté sur une erreur (code ${code[1]}).`;
}

/** Un arrêt demandé n'est pas une panne : il ne s'annonce pas en bandeau. */
export function estUnArret(cause) {
  return /^exit_(130|137|143)$/.test(String(cause || "").trim());
}

/** Le dernier bloc du fil, s'il est bien du type voulu — pour y coller la suite. */
export function blocCourant(stream, type) {
  const dernier = stream.blocs[stream.blocs.length - 1];
  return dernier && dernier.type === type ? dernier : null;
}

/**
 * Assemble les fragments de raisonnement.
 *
 * `mergeAssistantText` les refuse — c'est un garde-fou qui protège le texte
 * de la réponse d'y voir tomber du raisonnement. Seulement l'appelant s'en
 * servait aussi pour le tampon de réflexion, qui restait donc vide : le
 * raisonnement n'apparaissait jamais en direct, et ne se lisait qu'après
 * rechargement, relu du transcript.
 */
export function fusionnerReflexion(buf, chunk, rawType) {
  if (!chunk) return buf || "";
  if (!buf) return chunk;
  if (chunk === buf) return buf;
  if (rawType === "thinking_delta") return buf + chunk;
  if (chunk.startsWith(buf)) return chunk;
  return buf + chunk;
}

/**
 * Verse dans un bloc ce qui arrive du tour : fragments en direct, puis le bloc
 * complet que le CLI renvoie quand il l'a fini.
 *
 * Un fragment s'ajoute toujours. On jetait celui qui répétait la fin du
 * tampon, pour se garder d'un doublon qui n'arrive pas : « 33 tests » devenait
 * « 3 tests ». Le bloc complet, qui ne ressemblait plus au tampon, s'ajoutait
 * alors derrière lui au lieu de le remplacer, et chaque parole de l'agent se
 * lisait deux fois, la première fausse.
 *
 * Le bloc complet fait foi sur ce que ses fragments ont dit, et seulement
 * là-dessus : ce qui précédait dans le bloc reste.
 */
export function verserTexte(cible, texte, rawType = "") {
  const fragment =
    rawType === "content_block_delta" ||
    rawType === "text_delta" ||
    rawType === "thinking_delta";
  if (fragment) {
    if (cible.debutDirect === undefined) cible.debutDirect = cible.text.length;
    cible.text += texte;
    return cible;
  }
  if (cible.debutDirect !== undefined) {
    cible.text = cible.text.slice(0, cible.debutDirect) + texte;
    delete cible.debutDirect;
    return cible;
  }
  cible.text = api.isThinkingRawType(rawType)
    ? fusionnerReflexion(cible.text, texte, rawType)
    : api.mergeAssistantText(cible.text, texte, rawType);
  return cible;
}

/** Ce que l'agent a dit, tous segments confondus — pour la copie et le repli. */
export function texteAssemble(stream) {
  return stream.blocs
    .filter((b) => b.type === "text")
    .map((b) => b.text)
    .join(String.fromCharCode(10, 10))
    .trim();
}

/**
 * Cet événement peut-il ouvrir une réponse ? Un tour s'annonce par le message
 * qui l'ouvre (`message_parti`) ; à défaut, par une parole, un outil, une
 * question, un mot d'un hook. Jamais par une fin ni par un verdict.
 */
export function ouvreUnTour(ev) {
  if (!ev) return false;
  if (ev.kind === "texte") return !!ev.text && ev.raw_type !== "result_text";
  if (ev.kind === "systeme") return ev.cause === "message_systeme" || ev.cause === "veille";
  return ev.kind === "outil_debut" || ev.kind === "decision_attendue";
}

/** Le suivi d'une conversation : le tour affiché (`flux`), et ce que le fil relu contenait déjà. */
export function creerSuivi(fil = null) {
  return {
    flux: fil?.flux || null,
    lignes: fil?.lignes || new Set(),
    reluJusqua: fil?.reluJusqua || 0,
  };
}

/**
 * Rend le tour dans son ordre, et non par catégories.
 *
 * Les blocs étaient assemblés par nature : tout le raisonnement, puis tous
 * les outils, puis toutes les demandes, puis tout le texte. Or un tour ne se
 * déroule pas ainsi — il dit, il agit, il redit. Les regrouper mettait les
 * appels d'outils en haut et la parole en bas, si bien qu'on ne pouvait plus
 * suivre : ce qui motivait un outil se lisait après lui, et une question
 * d'autorisation se retrouvait loin du geste qui l'avait provoquée.
 *
 * On garde donc l'ordre d'arrivée. `stream.blocs` est le fil, `stream.tools`
 * et `stream.decisions` n'en sont que des index — ils pointent sur les mêmes
 * objets, si bien qu'une mise à jour se voit des deux côtés.
 */
export function buildStreamBlocks(stream) {
  const outilsAQuestion = new Set(
    (stream.decisions || [])
      .filter((d) => d.demande?.genre === "question")
      .map((d) => d.demande?.tool_use_id)
  );
  const blocks = [];
  for (const b of stream.blocs) {
    if (b.type === "systeme") {
      if (b.text) blocks.push({ type: "systeme", text: b.text });
      continue;
    }
    if (b.type === "thinking" || b.type === "text") {
      if (b.text && b.text.trim()) blocks.push({ type: b.type, text: b.text.trim() });
      continue;
    }
    if (b.type === "tool") {
      blocks.push({
        type: "tool",
        // La carte de question montre déjà les options et la réponse en
        // clair ; répéter la charge brute et le résultat n'apprend rien.
        masquerDetails: outilsAQuestion.has(b.id),
        name: b.name,
        id: b.id,
        input: b.input,
        output: b.output || "",
        status: b.status || "done",
      });
      continue;
    }
    if (b.type === "decision") {
      blocks.push({
        type: "decision",
        demande: b.demande,
        etat: b.etat,
        resume: b.resume,
        // L'outil concerné est rendu juste au-dessus, paramètres compris.
        argumentsAilleurs: stream.tools.some(
          (o) => o.id && o.id === b.demande?.tool_use_id
        ),
      });
    }
  }
  return blocks;
}

function pushStreamToUi(state, stream) {
  // Tranchée ici, avant que le service l'ait confirmé : la carte ne se rouvre
  // pas à l'événement suivant.
  for (const d of stream.decisions) {
    const dite = state.tranchees?.[d.demande?.request_id];
    if (dite && d.etat === "en_attente") Object.assign(d, dite);
  }
  S.updateLastAssistant(state, {
    text: texteAssemble(stream),
    blocks: buildStreamBlocks(stream),
    phase: stream.phase,
  });
}

/**
 * Applique un événement du tour à l'écran.
 *
 * Sorti de la fermeture d'envoi pour servir deux fois : à celui qui a
 * lancé le tour, et à celui qui le regarde depuis un autre onglet. Les
 * deux reçoivent les mêmes événements et doivent en tirer le même fil.
 */
function appliquerEvenement(ctx, stream, ev) {
  const { state, render, views } = ctx;
    if (ev.kind === "texte" && ev.text) {
      const reflexion = api.isThinkingRawType(ev.raw_type);
      stream.phase = reflexion ? "reflexion" : "reponse";
      // Le texte complet arrive une seconde fois à la fin du tour. Il
      // servait à repartir de zéro sur un tampon unique ; avec des
      // segments il écraserait le dernier et doublerait les précédents.
      // On ne le prend donc que si rien n'est venu en direct.
      const dejaDit = stream.blocs.some(
        (b) => b.type === "text" && b.text.trim()
      );
      if (ev.raw_type === "result_text" && dejaDit) return;
      const type = reflexion ? "thinking" : "text";
      const entier = !/_delta$/.test(ev.raw_type || "");
      let cible = blocCourant(stream, type);
      // Un paragraphe fini ne reçoit plus rien : le suivant est une autre parole,
      // comme à la relecture. Sauf si c'est lui, renvoyé plus long.
      if (cible?.clos && !(entier && ev.text.startsWith(cible.text))) cible = null;
      if (!cible) {
        cible = { type, text: "" };
        stream.blocs.push(cible);
      }
      verserTexte(cible, ev.text, ev.raw_type || "");
      cible.clos = entier;
      pushStreamToUi(state, stream);
      views.codeChat.renderThread();
    } else if (ev.kind === "outil_debut") {
      stream.phase = "outil";
      const toolId = ev.tool_id || ev.cause || "";
      if (ev.raw_type === "input_json_delta") {
        const tool = findStreamTool(stream, toolId);
        if (tool) {
          tool.inputPartial = (tool.inputPartial || "") + (ev.text || "");
          try {
            tool.input = JSON.parse(tool.inputPartial);
          } catch {
            /* partial */
          }
        }
      } else {
        let input = ev.text ? tryParseJson(ev.text) : undefined;
        const existing = stream.tools.find((t) => t.id === toolId);
        if (existing) {
          existing.name = ev.tool || existing.name;
          if (input && typeof input === "object") existing.input = input;
          if (!existing.status) existing.status = "running";
        } else {
          const bloc = {
            type: "tool",
            id: toolId,
            name: ev.tool || "?",
            input,
            output: "",
            status: "running",
            inputPartial: "",
          };
          stream.tools.push(bloc);
          stream.blocs.push(bloc);
        }
      }
      pushStreamToUi(state, stream);
      views.codeChat.renderThread();
    } else if (ev.kind === "outil_fin") {
      if (ev.raw_type === "tool_result" || ev.text) {
        const toolId = ev.tool_id || ev.tool || ev.cause || "";
        const tool = findStreamTool(stream, toolId);
        if (tool) {
          if (ev.text) tool.output = ev.text;
          // `ev.erreur` est le `is_error` du CLI (events.py) : un résultat
          // normal est « terminé », même si la page lue parle de permission.
          tool.status =
            ev.raw_type === "permission_denials"
              ? "denied"
              : api.statutDuResultat(ev.erreur, ev.text);
        }
        pushStreamToUi(state, stream);
        views.codeChat.renderThread();
      }
    } else if (ev.kind === "permission_demandee" && ev.text) {
      const denials = tryParseJson(ev.text);
      if (Array.isArray(denials)) {
        for (const d of denials) {
          if (!d || typeof d !== "object") continue;
          const toolId = d.tool_use_id || "";
          // Une question voyage dans le message d'un refus, et le CLI la
          // compte donc parmi ses refus. L'afficher ainsi contredirait la
          // carte juste en dessous, qui dit « Répondu ».
          const etaitUneQuestion = (stream.decisions || []).some(
            (q) => q.demande?.genre === "question" && q.demande?.tool_use_id === toolId
          );
          const existing = stream.tools.find((t) => t.id === toolId);
          // Un outil qui a rendu un résultat normal s'est exécuté : aucun
          // décompte de fin de tour ne le fait passer pour refusé.
          const aAbouti = existing && existing.status === "done" && !!existing.output;
          if (existing) {
            existing.status = etaitUneQuestion || aAbouti ? "done" : "denied";
            if (d.tool_name) existing.name = d.tool_name;
            if (d.tool_input) existing.input = d.tool_input;
          } else {
            const bloc = {
              type: "tool",
              id: toolId,
              name: d.tool_name || "?",
              input: d.tool_input,
              output: "",
              status: "denied",
              inputPartial: "",
            };
            stream.tools.push(bloc);
            stream.blocs.push(bloc);
          }
        }
        pushStreamToUi(state, stream);
        views.codeChat.renderThread();
      }
    } else if (ev.kind === "decision_attendue" && ev.text) {
      // Le tour est suspendu : il attend qu'on réponde, aussi longtemps
      // qu'il le faudra. On montre la question là où l'œil est déjà.
      const demande = tryParseJson(ev.text);
      // Déjà au fil : la conversation s'est ouverte pendant qu'elle attendait.
      const connue = stream.decisions.some((d) => d.demande?.request_id === demande?.request_id);
      if (demande && typeof demande === "object" && !connue) {
        const bloc = { type: "decision", demande, etat: "en_attente" };
        S.noterLaDemande(state, demande);
        stream.decisions.push(bloc);
        stream.blocs.push(bloc);
        stream.phase = "decision";
        pushStreamToUi(state, stream);
        views.codeChat.renderThread();
        // La liste latérale doit dire « autorisation demandée » : c'est
        // elle qu'on regarde depuis un autre fil.
        refreshSessions(state).then(render);
      }
    } else if (ev.kind === "decision_rendue") {
      refreshSessions(state).then(render);
      const posee = stream.decisions.find(
        (d) => d.demande?.request_id === ev.tool_id
      );
      if (posee) {
        // « relachee » n'est pas un refus : le tour a rendu sa mémoire
        // faute de réponse, mais la question reste posée et répondable.
        // L'afficher comme refusée mentirait sur ce qui s'est passé.
        // Une question n'est ni accordée ni refusée : elle est
        // répondue. Le libellé du refus n'est qu'un véhicule, et
        // l'afficher comme tel mentirait sur ce qui s'est passé.
        const question = posee.demande?.genre === "question";
        posee.etat = question
          ? // Une question relâchée n'a pas été répondue : le tour est
            // reparti sans cet avis, et rien ne la rattrapera.
            ev.cause === "relachee"
            ? "orpheline"
            : "repondu"
          : ev.cause === "allow" || ev.cause?.startsWith("regle:")
            ? "allow"
            : ev.cause === "relachee"
              ? "orpheline"
              : "deny";
        if (question && ev.text) posee.resume = ev.text;
        stream.phase = "reponse";
        pushStreamToUi(state, stream);
        views.codeChat.renderThread();
      } else {
        // Une demande trouvée déjà posée à l'ouverture n'est pas dans ce flux :
        // sa carte est à part. Tranchée (ici, ailleurs, ou par un lanceur), elle
        // se retire et son verdict rejoint la ligne de l'outil.
        if (S.rattacherUnVerdict(state, ev.tool_id, verdictDeLaCause(ev.cause))) views.codeChat.renderThread();
      }
    } else if (ev.kind === "systeme" && ev.cause === "veille") {
      // Personne n'a répondu : le tour s'est endormi, sans rien refuser. La
      // question reste posée et répondable ; la réponse relancera l'agent.
      const demande = ev.text ? tryParseJson(ev.text) : null;
      if (demande && typeof demande === "object" && demande.request_id) {
        const deja = stream.decisions.some((d) => d.demande?.request_id === demande.request_id);
        if (!deja) {
          // Un tour que personne ne regardait : la carte n'a jamais été posée.
          const bloc = { type: "decision", demande, etat: "en_attente" };
          S.noterLaDemande(state, demande);
          stream.decisions.push(bloc);
          stream.blocs.push(bloc);
        }
      }
      stream.blocs.push({
        type: "systeme",
        text: "L’agent s’est mis en veille en attendant votre réponse. Il reprendra dès que vous aurez répondu.",
      });
      stream.phase = "decision";
      pushStreamToUi(state, stream);
      views.codeChat.renderThread();
      refreshSessions(state).then(render);
    } else if (ev.kind === "systeme" && ev.cause === "message_systeme" && ev.text) {
      // Ce qu'un hook dit à la personne : une relance de wikichat, le plus
      // souvent (« tour prolongé — réponse attendue par… »). Dit à sa place
      // dans le tour, sans se mêler à la parole de l'agent.
      stream.blocs.push({ type: "systeme", text: ev.text });
      pushStreamToUi(state, stream);
      views.codeChat.renderThread();
      views.fils?.renderFils({ relire: true });
    }
}

/** Les outils encore au travail quand le tour se ferme ne finiront plus. */
function fermerLesOutils(flux, etat) {
  for (const t of flux.tools) if (t.status === "running") t.status = etat;
}

function marquerLArret(state, flux) {
  fermerLesOutils(flux, "arrete");
  noterAuFlux(flux, api.NOTE_D_ARRET);
  state.arretDemande = null;
  pushStreamToUi(state, flux);
}

function ouvrirUneReponse(state, extra = {}) {
  S.appendMessage(state, {
    role: "assistant",
    text: "",
    blocks: [],
    streaming: true,
    phase: "attente",
    ...(extra.envoi ? { envoi: extra.envoi } : {}),
  });
  return nouveauFlux(extra);
}

/** Un envoi montré d'avance rejoint la file : un autre tour l'avait précédé. */
function rendreALaFile(state, suivi) {
  const { envoi, dit } = suivi.flux;
  state.messages = state.messages.filter((m) => m.envoi !== envoi);
  S.noterEnFile(state, { envoi, texte: dit.text, attachments: dit.attachments });
  suivi.flux = null;
}

/** Un tour commence : son message entre dans le fil, et une réponse s'ouvre. */
function commencerUnTour(ctx, suivi, ev) {
  const { state, render } = ctx;
  if (suivi.flux?.envoi && suivi.flux.envoi === ev.envoi) {
    // Le nôtre, déjà à l'écran.
    suivi.flux.envoi = "";
    return;
  }
  const mot = api.motDeLAtelier(ev.text);
  if (suivi.flux?.envoi) rendreALaFile(state, suivi);
  const attendait = S.retirerDeLaFile(state, { id: ev.tool_id, envoi: ev.envoi, texte: ev.text });
  if (suivi.lignes.has(ev.tool_id)) {
    // Le fil relu contenait déjà ce message, et peut-être un début de réponse.
    if (!suivi.flux) {
      const repris = reprendreLeTour(state.messages);
      state.messages = repris.messages;
      suivi.flux = repris.flux;
    }
  } else if (mot) {
    // L'Atelier relance l'agent (accord donné, rappel) : la réponse continue.
    suivi.flux ||= ouvrirUneReponse(state);
    noterAuFlux(suivi.flux, mot);
    pushStreamToUi(state, suivi.flux);
  } else {
    S.finalizeAssistant(state);
    S.ajouterParole(state, { text: ev.text, attachments: attendait?.attachments });
    suivi.flux = ouvrirUneReponse(state);
  }
  S.setBusy(state, true);
  render();
}

/** L'agent lit un message écrit pendant qu'il travaillait : sa suite répond à celui-là. */
function enchainer(ctx, suivi, ev) {
  const { state, render } = ctx;
  const attendait = S.retirerDeLaFile(state, { id: ev.tool_id, texte: ev.text });
  if (!suivi.lignes.has(ev.tool_id)) {
    const mot = api.motDeLAtelier(ev.text);
    if (mot) {
      suivi.flux ||= ouvrirUneReponse(state);
      noterAuFlux(suivi.flux, mot);
      pushStreamToUi(state, suivi.flux);
    } else {
      if (suivi.flux) {
        fermerLesOutils(suivi.flux, "done");
        pushStreamToUi(state, suivi.flux);
      }
      S.finalizeAssistant(state);
      S.ajouterParole(state, {
        text: ev.text,
        attachments: attendait?.attachments,
        pendantLeTour: ev.raw_type === "pendant_le_tour",
      });
      suivi.flux = ouvrirUneReponse(state);
    }
  }
  state.arretDemande = null;
  S.setBusy(state, true);
  render();
}

/** Le tour est fini pour de bon : la conversation est rendue à la personne. */
function clore(ctx, suivi, ev) {
  const { state, render, views } = ctx;
  const { flux } = suivi;
  const arret = ev.cause === "interrompu" || estUnArret(ev.cause);
  if (flux && arret) marquerLArret(state, flux);
  else if (flux && ev.cause !== "veille") {
    fermerLesOutils(flux, ev.kind === "erreur" ? "error" : "done");
    pushStreamToUi(state, flux);
  }
  suivi.flux = null;
  S.finalizeAssistant(state);
  if (ev.kind === "erreur" && !arret) {
    // L'erreur relue avec le fil n'y est pas écrite une seconde fois.
    if (!ev.uuid || !suivi.lignes.has(ev.uuid)) {
      S.appendMessage(state, { role: "error", text: causeLisible(ev.cause) });
    }
    S.setError(state, causeLisible(ev.cause));
  }
  S.setBusy(state, false);
  render();
  views.fils?.renderFils({ relire: true });
  refreshSessions(state).then(render, () => {});
}

/** Ce qui a été publié pendant qu'on relisait le fil y est peut-être déjà. */
function dejaAuFil(suivi, ev) {
  if (!["texte", "outil_debut", "outil_fin"].includes(ev.kind)) return false;
  if (ev.uuid && suivi.lignes.has(ev.uuid)) return true;
  if (ev.kind !== "texte" || !ev.seq || ev.seq > suivi.reluJusqua) return false;
  if (/_delta$/.test(ev.raw_type || "")) return false;
  const type = api.isThinkingRawType(ev.raw_type) ? "thinking" : "text";
  return !!suivi.flux?.blocs.some((b) => b.type === type && b.text.trim() === String(ev.text || "").trim());
}

/**
 * Un événement du flux de la conversation affichée.
 *
 * @param {{ state: object, render: Function, views: object }} ctx
 * @param {ReturnType<typeof creerSuivi>} suivi
 */
export function recevoir(ctx, suivi, ev) {
  const { state, render } = ctx;
  if (ev.kind === "heartbeat") return;
  if (ev.kind === "systeme") {
    if (ev.cause === "message_parti") return commencerUnTour(ctx, suivi, ev);
    if (ev.cause === "message_suivant") return enchainer(ctx, suivi, ev);
    if (ev.cause === "message_en_file") {
      S.noterEnFile(state, { id: ev.tool_id, texte: ev.text || "" });
      return render();
    }
    if (ev.cause === "message_retire") {
      S.retirerDeLaFileParId(state, ev.tool_id);
      return render();
    }
    if (ev.cause === "messages_abandonnes") {
      // Seul un arrêt venu d'ailleurs (l'agent qui l'a lancé, une durée
      // dépassée) abandonne la file : la personne doit savoir ce qui n'est pas parti.
      state.enFile = (state.enFile || []).filter((m) => !m.id);
      S.appendMessage(state, {
        role: "system",
        text: `Conversation arrêtée : ${ev.text === "1" ? "un message en attente n’est pas parti" : `${ev.text} messages en attente ne sont pas partis`}.`,
      });
      return render();
    }
    if (ev.cause === "interrompu") {
      if (suivi.flux) marquerLArret(state, suivi.flux);
      return render();
    }
  }
  if (ev.kind === "fin" || ev.kind === "erreur") return clore(ctx, suivi, ev);
  if (dejaAuFil(suivi, ev)) return;
  if (!suivi.flux) {
    // Le verdict d'une demande trouvée déjà posée à l'ouverture arrive sans
    // tour ouvert ici : il se rattache à son outil au lieu d'être perdu.
    if (ev.kind === "decision_rendue") {
      if (S.rattacherUnVerdict(state, ev.tool_id, verdictDeLaCause(ev.cause))) render();
      return;
    }
    if (!ouvreUnTour(ev)) return;
    suivi.flux = ouvrirUneReponse(state);
    S.setBusy(state, true);
    render();
  }
  appliquerEvenement(ctx, suivi.flux, ev);
}

/** Le nom du premier fichier joint, sans son extension : un nom de projet à défaut de texte. */
export function nomDuPremierFichier(pieces) {
  const nom = String(pieces?.[0]?.name || "").trim();
  return nom.replace(/\.[^.]{1,8}$/, "").replace(/[-_]+/g, " ").trim();
}

/**
 * @param {object} ctx
 */
export function createChatController(ctx) {
  const { state, render, views, composerInput, writeQuery } = ctx;

  /**
   * Creation implicite : la conversation — et au besoin le projet qui
   * l'accueille — nait du premier message. Rien n'est ecrit sur le pod
   * tant que l'utilisateur n'a rien envoye.
   */
  /** Les connecteurs cochés avant le premier message valent dès ce premier tour. */
  async function appliquerLesConnecteursEnAttente(sessionId) {
    const choix = choixAEnvoyer(state.sessionMcp?.connectors, state.mcpEnAttente);
    state.mcpEnAttente = {};
    if (!Object.keys(choix).length) return;
    try {
      await api.patchSessionMcp(state.token, sessionId, { overlay: choix });
    } catch (err) {
      S.setError(state, `Connecteurs non appliqués : ${err.message}`);
    }
  }

  let enCreation = null; // { lieu, suivis, promesse } : la conversation qu'on crée, tant qu'elle n'est pas là

  /** Une seule création à la fois au même endroit : qui en demande une pendant ce temps reçoit la même. */
  function assurerConversation(texte, { suivre = () => true } = {}) {
    const lieu = S.estAssistant(state) ? "assistant" : `projet ${S.projetDAccueil(state)}`;
    if (enCreation?.lieu === lieu) {
      enCreation.suivis.push(suivre);
      return enCreation.promesse;
    }
    const suivis = [suivre];
    const celle = (enCreation = { lieu, suivis });
    celle.promesse = creerLaConversation(texte, {
      suivre: (id) => suivis.map((s) => s(id)).some(Boolean),
    }).finally(() => {
      if (enCreation === celle) enCreation = null;
    });
    return celle.promesse;
  }

  /**
   * Fait naître la conversation, et rend son identifiant.
   *
   * @param {string} texte — le premier message, dont un projet neuf tire son nom
   * @param {{ suivre: (id: string) => boolean }} options — faux : l'écran est parti ailleurs pendant la
   *   naissance, il y reste, et les réglages choisis attendent la prochaine
   */
  async function creerLaConversation(texte, { suivre }) {
    if (S.estAssistant(state)) {
      // L'Assistant n'a pas de projet : sa conversation naît dans son dossier.
      const { modeleEnAttente, mcpEnAttente } = state;
      const rec = await api.createSession(state.token, {
        slug: S.assistantSlug(state),
        kind: "assistant",
        model: modeleEnAttente || undefined,
      });
      state.modeleEnAttente = "";
      await appliquerLesConnecteursEnAttente(rec.session_id);
      if (!suivre(rec.session_id)) {
        state.modeleEnAttente ||= modeleEnAttente;
        // Ceux des connecteurs s'oublient avec l'espace, comme toujours.
        if (state.espace === S.ESPACE_ASSISTANT) state.mcpEnAttente = { ...mcpEnAttente, ...state.mcpEnAttente };
        return rec.session_id;
      }
      S.setSessionId(state, rec.session_id);
      S.poserLeFil(state, rec.session_id, { curseur: 0 });
      S.setPendingProjectSlug(state, null);
      await refreshSessions(state);
      writeQuery?.();
      return rec.session_id;
    }
    let slug = S.projetDAccueil(state);
    // Le projet créé par « Nouveau projet » n'a pas été renommé : il prend le nom
    // du premier message, comme un projet créé à l'envoi.
    const projetExistant = slug ? (state.projects || []).find((p) => p.slug === slug) : null;
    const titreAuDepart = titreAuPremierMessage(projetExistant, texte, S.projectNameFromMessage);
    if (!slug) {
      const titre = S.projectNameFromMessage(texte) || "Projet sans nom";
      const base = S.slugifyProjectName(titre) || "projet";
      slug = S.uniqueProjectSlug(state, base);
      await api.createProject(state.token, { slug, kind: "code", title: titre });
      await refreshProjects(state);
    }
    const rec = await api.createSession(state.token, {
      slug,
      kind: "code",
      model: state.modeleEnAttente || undefined,
    });
    state.modeleEnAttente = "";
    // Le mode choisi avant le premier message vaut dès ce premier tour.
    if (state.modeEnAttente) {
      try {
        await api.patchSession(state.token, rec.session_id, { permission_mode: state.modeEnAttente });
      } catch (err) {
        S.setError(state, `Mode non appliqué : ${err.message}`);
      }
      state.modeEnAttente = "";
    }
    await appliquerLesConnecteursEnAttente(rec.session_id);
    if (!suivre(rec.session_id)) return rec.session_id;
    if (titreAuDepart && estSansNom(projetExistant)) {
      try {
        await api.patchProject(state.token, slug, { title: titreAuDepart });
        await refreshProjects(state);
      } catch {
        /* le projet garde son nom de départ : la personne peut le renommer */
      }
    }
    S.setSlug(state, slug);
    S.ensureExpanded(state, slug);
    S.setSessionId(state, rec.session_id);
    S.poserLeFil(state, rec.session_id, { curseur: 0 });
    S.setPendingProjectSlug(state, null);
    await refreshSessions(state);
    try {
      S.setSessionMcp(state, await api.getSessionMcp(state.token, rec.session_id));
    } catch {
      S.setSessionMcp(state, null);
    }
    writeQuery?.();
    return rec.session_id;
  }

  /**
   * `/model` et `/model <nom>`, comme dans Claude Code : la commande ne part
   * pas au modèle, elle change celui de la conversation (ou le dit).
   */
  async function commandeDeModele(commande) {
    $("composer-input").value = "";
    composerInput?.resetGrow?.();
    const dire = (texte) => S.appendMessage(state, { role: "system", text: texte });
    const courante = state.sessions?.find((x) => x.session_id === state.sessionId);
    const actuel = state.sessionId ? courante?.model || "" : state.modeleEnAttente || "";
    if (!commande.nom) {
      dire(ditLesModeles(state.modelsCatalog, actuel));
      render();
      return;
    }
    const modele = resoudreModele(commande.nom, state.modelsCatalog);
    if (modele === null) {
      dire(`Modèle inconnu : ${commande.nom}. /model liste ceux qui existent.`);
      render();
      return;
    }
    if (await composerInput?.appliquerModele?.(modele)) {
      dire(`Modèle : ${modele || "celui du service"}, pour les tours à venir.`);
    }
    render();
  }

  // Vrai pendant qu'une conversation neuve se crée : un second « Envoyer » en
  // créerait une autre.
  let naissance = false;

  async function onSend(ev) {
    ev.preventDefault();
    const text = $("composer-input")?.value.trim() || "";
    let attachments = state.composerAttachments || [];
    if ((!text && !attachments.length) || state.view !== "code" || naissance) {
      return;
    }
    const commande = commandeModele(text);
    if (commande && !attachments.length) {
      if (tourDeLaConversation(state).enCours) {
        S.setError(state, "Un tour est en cours : le modèle se change entre deux tours.");
        render();
        return;
      }
      await commandeDeModele(commande);
      return;
    }
    S.setError(state, "");

    if (!state.sessionId) {
      naissance = true;
      S.setBusy(state, true);
      try {
        // Sans texte, le premier fichier donne son nom au projet.
        await assurerConversation(text || nomDuPremierFichier(attachments));
        // Les fichiers choisis avant la conversation partent maintenant qu'elle existe.
        attachments = (await composerInput?.deposerLesFichiersEnAttente?.()) || attachments;
      } catch (err) {
        S.setBusy(state, false);
        S.setError(state, state.sessionId ? `Pièce jointe non déposée — ${err.message || err}` : err.message || String(err));
        render();
        return;
      } finally {
        naissance = false;
      }
    }

    // On suit la conversation avant de lui écrire : la réponse ne passe que par là.
    const sid = state.sessionId;
    observer(sid);
    const { suivi } = branche || {};
    const ici = () => state.sessionId === sid && branche?.suivi === suivi;
    const envoi = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
    const jointes = attachments.map((a) => ({ ...a }));

    $("composer-input").value = "";
    composerInput?.resetGrow?.();
    composerInput?.clearAttachments?.();

    // Le message se voit tout de suite, là où il va : en attente si l'agent
    // travaille, sinon dans le fil avec la réponse qui s'ouvre.
    const libre = !!suivi && !suivi.flux && !tourDeLaConversation(state).enCours;
    if (libre) {
      S.ajouterParole(state, { text, attachments: jointes, envoi });
      suivi.flux = ouvrirUneReponse(state, { envoi, dit: { text, attachments: jointes } });
      S.setBusy(state, true);
    } else {
      S.noterEnFile(state, { envoi, texte: text, attachments: jointes });
    }
    render();

    try {
      const rendu = await api.envoyerMessage(state.token, sid, {
        message: text,
        attachments: jointes.map((a) => a.id).filter(Boolean),
        envoi,
      });
      if (state.sessionId !== sid) return;
      if (rendu.etat === "en_file") {
        if (ici() && suivi?.flux?.envoi === envoi) rendreALaFile(state, suivi);
        S.nommerEnFile(state, envoi, rendu.message_id);
        render();
      }
      verifierLeDepart(sid, envoi);
    } catch (err) {
      if (state.sessionId !== sid) return;
      // La réponse à l'envoi s'est perdue, mais le flux a montré le message parti.
      if (libre && ici() && suivi.flux?.envoi !== envoi) return;
      // Rien n'est parti : le message revient dans le champ, prêt à renvoyer.
      if (ici() && suivi?.flux?.envoi === envoi) {
        suivi.flux = null;
        S.setBusy(state, false);
      }
      state.messages = state.messages.filter((m) => m.envoi !== envoi);
      S.retirerDeLaFile(state, { envoi, texte: text });
      const champ = $("composer-input");
      if (champ && !champ.value.trim()) champ.value = text;
      state.composerAttachments = [...jointes, ...(state.composerAttachments || [])];
      S.setError(state, err.message || String(err));
      render();
    }
  }

  /**
   * Le message est pris : le flux doit le montrer parti dans la seconde. S'il
   * reste provisoire (flux coupé au mauvais moment), on relit le fil.
   */
  function verifierLeDepart(sid, envoi) {
    setTimeout(() => {
      if (state.sessionId !== sid) return;
      const provisoire = (state.enFile || []).some((m) => !m.id && m.envoi === envoi);
      if (provisoire || branche?.suivi.flux?.envoi === envoi) rechargerLeFil(sid);
    }, 6000);
  }

  // Le flux de la conversation affichée : { sessionId, fil, suivi, fermer }.
  let branche = null;

  function cesserDObserver() {
    branche?.fermer();
    branche = null;
  }

  /**
   * Suit la conversation affichée, à partir du fil qu'on en a lu.
   *
   * Appelé à chaque rendu ; sans effet tant que ni la conversation ni le fil
   * lu n'ont changé. Pendant qu'un fil se charge, on ne suit rien : la suite
   * se reprendra exactement où la lecture s'arrête.
   */
  function observer(sessionId) {
    const enLecture = !!sessionId && state.chargementFil === sessionId;
    const fil = state.fil?.sessionId === sessionId ? state.fil : null;
    if (branche && !enLecture && branche.sessionId === sessionId && branche.fil === fil) return;
    cesserDObserver();
    if (!sessionId || enLecture) return;
    const suivi = creerSuivi(fil);
    branche = { sessionId, fil, suivi, fermer: () => {} };
    const cetteBranche = branche;
    branche.fermer = api.suivreSession(sessionId, {
      depuis: fil?.curseur ?? null,
      onEvent: (ev) => {
        if (branche !== cetteBranche || state.sessionId !== sessionId) return;
        // « Montrer » : l'agent ouvre une création dans le panneau, pendant
        // son tour même (décision J-f : le panneau s'ouvre seul).
        if (views.panneau?.surEvenement(ev)) return;
        if (ev.kind === "systeme" && (ev.cause === "relire" || ev.cause === "journal_change")) {
          // `relire` : le service ne peut plus rendre la suite (il a redémarré).
          // `journal_change` : on a écrit ailleurs, dans VS Code le plus souvent.
          if (ev.cause === "relire" || !suivi.flux) rechargerLeFil(sessionId);
          return;
        }
        recevoir({ state, render, views }, suivi, ev);
      },
    });
  }

  let relecture = 0;

  /** Relit le fil sans le vider, et le suit de là. Le service peut être en train de redémarrer : on insiste. */
  async function rechargerLeFil(sessionId) {
    const rang = ++relecture;
    const aJour = () => rang === relecture && state.sessionId === sessionId;
    for (let essai = 0; essai < 20 && aJour(); essai += 1) {
      try {
        const lu = await lireLeFil(state, sessionId);
        if (!aJour() || state.chargementFil === sessionId) return;
        S.poserLeFil(state, sessionId, lu);
        render();
        refreshSessions(state).then(render, () => {});
        return;
      } catch {
        await new Promise((r) => setTimeout(r, Math.min(10000, 1000 * (essai + 1))));
      }
    }
  }

  /** Retire un message de la file, tant que l'agent ne l'a pas lu. */
  async function annulerEnFile(messageId) {
    if (!state.sessionId || !messageId) return;
    const visee = state.sessionId;
    const retire = (state.enFile || []).find((m) => m.id === messageId);
    S.retirerDeLaFileParId(state, messageId);
    render();
    try {
      await api.annulerMessageEnFile(state.token, visee, messageId);
    } catch (err) {
      // 404 : l'agent vient de le lire. Le flux le montre dans le fil.
      if (err?.status === 404 || /404|not queued/.test(err?.message || "") || state.sessionId !== visee) return;
      if (retire) S.noterEnFile(state, retire);
      S.setError(state, err.message || String(err));
      render();
    }
  }

  return { onSend, observer, cesserDObserver, annulerEnFile, assurerConversation };
}
