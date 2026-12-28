/** Vue Code — barre session, fil de chat, composer. */

import { tourDeLaConversation } from "../ui/etat-du-tour.js";
import { rendreNoteDuMode } from "../ui/mode-processus.js";
import * as api from "../api.js";
import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { appendMessageBody, replierLesResultats, texteDeLaReponse } from "../ui/message-render.js";
import { reconcilier } from "../ui/reconcilier.js";
import { creerSuiveur } from "../ui/suivi-du-bas.js";
import { icone } from "../ui/icones.js";
import { construireAccueil, remplirLeChamp } from "../ui/accueil.js";
import { empreinteDuMenu, rendreMenuDeChoix } from "../ui/menu-de-choix.js";
import { groupesDesModeles, optionsDuMode, pastilleDuMode, pastilleDuModele } from "../ui/reglages-du-message.js";
import { construireFiche } from "../ui/fiche-projet.js";
import { nomDeLAgent, rangerParAgent } from "../ui/agents-du-projet.js";
import { debuteUneParole, nomDeLAuteur } from "../ui/auteur-du-message.js";
import { LIBELLES as LIBELLES_ASSISTANT } from "./assistant.js";
import { construireDepartDeLAssistant } from "../ui/assistant-du-projet.js";
import { marquerNonVerifie, nonVerifie } from "./assistant-cartes.js";

/**
 * L'heure d'un message : « 14:05 » le jour même, « 26/09 14:05 » avant.
 *
 * @param {string | number | undefined} quand ISO ou millisecondes
 * @param {Date} [maintenant]
 */
export function heureDuMessage(quand, maintenant = new Date()) {
  if (!quand) return "";
  const d = new Date(quand);
  if (Number.isNaN(d.getTime())) return "";
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  const memeJour =
    d.getFullYear() === maintenant.getFullYear()
    && d.getMonth() === maintenant.getMonth()
    && d.getDate() === maintenant.getDate();
  if (memeJour) return `${hh}:${mm}`;
  const jj = String(d.getDate()).padStart(2, "0");
  const mo = String(d.getMonth() + 1).padStart(2, "0");
  return `${jj}/${mo} ${hh}:${mm}`;
}

/** Qui parle, pour un lecteur d'écran : le fil le montre par la mise en page. */
export function nomDeLOrateur(role, assistant) {
  if (role === "user") return "Vous";
  if (role === "assistant") return assistant ? "Assistant" : "Claude";
  if (role === "error") return "Erreur";
  return "";
}

/** La question de la personne à laquelle répond le message de ce rang. */
export function questionPrecedente(messages, rang) {
  for (let i = rang - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role === "user") return typeof m.rang === "number" && (m.text || "").trim() ? m : null;
  }
  return null;
}

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {() => void} [ctx.apresLeFil]  le fil vient d'être redessiné
 */
/** Le fil sans les demandes classées ; une carte vidée disparaît. */
export function retirerLesClassees(messages, classees) {
  return (messages || [])
    .map((m) => ({
      ...m,
      blocks: (m.blocks || [])
        .map((b) =>
          b.type === "perimees" ? { ...b, demandes: (b.demandes || []).filter((d) => !classees.has(d.request_id)) } : b
        )
        .filter((b) => b.type !== "perimees" || b.demandes.length),
    }))
    .filter((m) => m.role !== "system" || m.blocks.length || m.text);
}

/**
 * Le lien « VS Code » de la barre de conversation. Il ouvre **la conversation
 * courante** dans code-server, ou n'existe pas : jamais celle d'avant. Pour un
 * projet comme pour l'Assistant, la porte `/v1/vscode/open` retrouve le dossier
 * et l'identifiant du CLI par la fiche de la conversation.
 */
export function lienVsCode({ vscodeUrl, sessionId, slug, titre }) {
  if (!vscodeUrl || !sessionId) return { hidden: true, href: "", title: "" };
  return { hidden: false, href: api.vscodeOpenUrl(slug, sessionId), title: titre || slug || "" };
}

function poserLienVsCode(etat) {
  const lien = $("session-vscode-link");
  if (!lien) return;
  lien.hidden = etat.hidden;
  if (etat.hidden) {
    lien.removeAttribute("href");
    return;
  }
  lien.href = etat.href;
  lien.title = etat.title;
}

export function createCodeChatView(ctx) {
  const { state, render, composerInput, actions } = ctx;


  /**
   * Corriger une question, puis repartir d'elle.
   *
   * On ne réécrit pas le passé : une session Claude ne se rembobine pas. Le
   * serveur ouvre une conversation qui reprend celle-ci jusqu'avant ce
   * message, et la version corrigée y est envoyée. L'originale reste intacte,
   * et le fil qu'on lit continue bien à partir d'ici.
   */
  function ouvrirEdition(div, m, texte) {
    if (div.querySelector(".msg-edition")) return;
    const zone = document.createElement("div");
    zone.className = "msg-edition";
    const champ = document.createElement("textarea");
    champ.className = "msg-edition-champ";
    champ.value = texte;
    champ.rows = Math.min(8, texte.split("\n").length + 1);
    const barre = document.createElement("div");
    barre.className = "msg-actions";

    const valider = document.createElement("button");
    valider.type = "button";
    valider.className = "msg-action";
    valider.textContent = "Reprendre ici";
    valider.addEventListener("click", () => {
      const nouveau = champ.value.trim();
      if (!nouveau) return;
      actions?.reprendreIci?.(m.rang, nouveau);
    });

    const annuler = document.createElement("button");
    annuler.type = "button";
    annuler.className = "msg-action";
    annuler.textContent = "Annuler";
    annuler.addEventListener("click", () => zone.remove());

    champ.addEventListener("keydown", (e) => {
      if (e.key === "Escape") zone.remove();
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        valider.click();
      }
    });

    barre.append(valider, annuler);
    zone.append(champ, barre);
    div.appendChild(zone);
    champ.focus();
    champ.select();
  }

  /**
   * Les gestes qu'on peut faire d'un message, discrètement.
   *
   * On ne pouvait rien en faire : ni copier une réponse — le geste le plus
   * attendu d'une interface conversationnelle — ni reposer une question quand
   * un tour avait échoué.
   *
   * Corriger un message déjà envoyé n'y figure pas, et ce n'est pas un oubli :
   * une session Claude ne se rembobine pas, il faudrait la forker. Offrir la
   * correction serait mentir sur ce qui se passe.
   */
  function boutonAction(nomIcone, libelle, titre) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "msg-action";
    b.title = titre;
    const dit = document.createElement("span");
    dit.textContent = libelle;
    b.append(icone(nomIcone), dit);
    return b;
  }

  /**
   * Le pied d'un message : l'heure, puis les gestes.
   *
   * Pour une réponse de l'agent : « Copier » (la réponse seule, sans la
   * narration des étapes) et « Relancer » (reposer la même question dans une
   * conversation qui reprend d'avant elle — une session Claude ne se
   * rembobine pas, voir « Modifier »). Pour un message de la personne :
   * « Copier » et « Modifier ».
   */
  function renderMessageActions(div, m, rang) {
    const role = m.role || "";
    const texte = role === "assistant" ? texteDeLaReponse(m) : (m.text || "").trim();
    if (m.streaming || (!texte && role !== "user")) return;

    const barre = document.createElement("div");
    barre.className = "msg-actions";

    const heure = heureDuMessage(m.horodatage);
    if (heure) {
      const t = document.createElement("time");
      t.className = "msg-heure";
      t.textContent = heure;
      if (m.horodatage) t.setAttribute("datetime", new Date(m.horodatage).toISOString());
      barre.appendChild(t);
    }

    const copier = boutonAction("copier", "Copier", role === "assistant" ? "Copier la réponse" : "Copier le texte du message");
    copier.addEventListener("click", async () => {
      const dit = copier.querySelector("span:last-child");
      try {
        await navigator.clipboard.writeText(texte);
        if (dit) dit.textContent = "Copié";
        setTimeout(() => {
          if (dit) dit.textContent = "Copier";
        }, 1500);
      } catch {
        S.setError(state, "Copie refusée par le navigateur.");
        render();
      }
    });
    barre.appendChild(copier);

    if (role === "user" && texte && typeof m.rang === "number") {
      const modifier = boutonAction("crayon", "Modifier", "Corriger cette question et repartir d’ici");
      modifier.disabled = tourDeLaConversation(state).enCours;
      modifier.addEventListener("click", () => ouvrirEdition(div, m, texte));
      barre.appendChild(modifier);
    }

    if (role === "assistant") {
      const question = questionPrecedente(state.messages || [], rang);
      if (question) {
        const relancer = boutonAction(
          "relancer",
          "Relancer",
          "Reposer la même question dans une nouvelle conversation qui reprend d’avant elle"
        );
        relancer.disabled = tourDeLaConversation(state).enCours;
        relancer.addEventListener("click", () => {
          relancer.disabled = true;
          actions?.reprendreIci?.(question.rang, question.text.trim());
        });
        barre.appendChild(relancer);
      }
    }

    div.appendChild(barre);
  }

  // Une réponse en cours appelle le rendu des centaines de fois — mesuré : 269
  // fragments pour une seule réponse. Or chaque rendu reconstruit le fil puis
  // lit `scrollHeight`, ce qui force une mise en page synchrone de tout
  // l'arbre. Mesuré à la trace : 2 968 ms de mise en page bloquante pour une
  // seule réponse sur 33 messages, et l'onglet se fige sur une conversation
  // plus longue.
  //
  // On ne rend donc qu'une fois par image d'écran. Les appels intermédiaires
  // se fondent dans celui qui vient, et le navigateur retrouve la main entre
  // deux.
  let renduEnAttente = false;
  // Une longue réponse coûte de plus en plus cher à redessiner. Au-delà d'une
  // image et demie, on espace les rendus à proportion, pour que la page reste
  // à la main : défiler, cliquer, ouvrir un pli.
  let dernierCout = 0;
  const COUT_SANS_ATTENTE = 24;
  const ATTENTE_MAX = 400;

  function renderThread() {
    if (renduEnAttente) return;
    renduEnAttente = true;
    const dessiner = () => requestAnimationFrame(() => {
      renduEnAttente = false;
      const debut = performance.now();
      const suite = rendreLeFil();
      dernierCout = performance.now() - debut;
      ctx.apresLeFil?.();
      // Le défilement attend l'image suivante. Écrit dans la foulée, il
      // oblige le navigateur à calculer la mise en page sur-le-champ pour
      // savoir où est le bas ; une image plus tard, elle est déjà faite et
      // l'écriture ne coûte rien.
      if (suite) requestAnimationFrame(suite);
    });
    if (state.busy && dernierCout > COUT_SANS_ATTENTE) {
      setTimeout(dessiner, Math.min(ATTENTE_MAX, dernierCout * 4));
    } else dessiner();
  }

  // Ce qui dit si l'on suit le bas du fil : les gestes de la personne.
  let suiveur = null;
  let filSuivi = null;

  function suivreLeFil(thread) {
    if (!suiveur) {
      suiveur = creerSuiveur(thread);
      const bouton = $("btn-bas-du-fil");
      if (bouton) {
        bouton.addEventListener("click", () => suiveur.recoller());
        suiveur.quandChange((suit) => {
          bouton.hidden = suit;
        });
      }
    }
    // Une autre conversation s'ouvre à son dernier message.
    if (filSuivi !== state.sessionId) {
      filSuivi = state.sessionId;
      suiveur.recoller();
    }
    return suiveur;
  }

  // Une seule écoute, posée sur le fil et non sur les cartes : le fil est
  // reconstruit à chaque rendu, les cartes ne survivent pas, le conteneur si.
  let ecouteDecisions = false;

  /**
   * Rend la décision au serveur, qui réveille le tour.
   *
   * La carte annonce, elle n'agit pas. Un 409 dit que plus personne
   * n'attendait — tour fini, interrompu, ou service redémarré : on le dit
   * plutôt que de laisser croire qu'on a débloqué quelque chose.
   */
  async function repondre(detail) {
    // Le geste se voit tout de suite : la carte se referme sur ce qu'on a
    // choisi avant même que le service ait répondu. On attendait sa réponse,
    // et le clic sur « Autoriser » restait plusieurs secondes sans effet
    // visible (essais du 26/09) — on recliquait. Un refus du service rouvre
    // la carte et dit pourquoi.
    const avant = etatDecision(detail.requestId);
    const etat = detail.decision === "allow" ? "allow" : "deny";
    const reponses = detail.reponses ? { reponses: detail.reponses } : {};
    state.tranchees = { ...(state.tranchees || {}), [detail.requestId]: { etat, ...reponses } };
    marquerDecision(detail.requestId, etat, detail.reponses);
    render();
    try {
      await api.repondreDecision(state.token, detail.requestId, {
        decision: detail.decision,
        motif: detail.motif,
        portee: detail.portee,
        reponses: detail.reponses,
      });
    } catch (e) {
      // 409 : le tour n'attend plus. 404 : la demande a été tranchée ailleurs.
      const plusAttendue = [404, 409].includes(e?.status);
      if (!plusAttendue) delete state.tranchees[detail.requestId];
      // Plus personne n'attend : la carte reste close, c'est la vérité.
      if (!plusAttendue && avant) marquerDecision(detail.requestId, avant);
      S.setError(
        state,
        plusAttendue ? "Ce tour n’attend plus cette décision." : e?.message || "Réponse refusée."
      );
      render();
    }
  }

  /** L'état d'une carte de décision du fil, avant qu'on n'y touche. */
  function etatDecision(requestId) {
    for (const m of state.messages || []) {
      for (const b of m.blocks || []) {
        if (b.type === "decision" && b.demande?.request_id === requestId) return b.etat || "en_attente";
      }
    }
    return "";
  }

  /**
   * Classe les demandes d'un tour disparu : un refus rendu à chacune la clôt
   * côté service, et elle ne revient plus à l'ouverture.
   */
  async function classer(requestIds) {
    const classees = new Set();
    for (const id of requestIds) {
      try {
        await api.repondreDecision(state.token, id, {
          decision: "deny",
          motif: "classée sans réponse",
          reprendre: false,
        });
        classees.add(id);
      } catch (e) {
        // Déjà close ailleurs : elle est classée quand même.
        if (/404/.test(e?.message || "") || e?.status === 404) classees.add(id);
      }
    }
    state.messages = retirerLesClassees(state.messages, classees);
    render();
  }

  /** Referme une carte, où qu'elle soit dans le fil. */
  function marquerDecision(requestId, etat, reponses) {
    for (const m of state.messages || []) {
      for (const b of m.blocks || []) {
        if (b.type !== "decision" || b.demande?.request_id !== requestId) continue;
        b.etat = etat;
        // Ce qu'on a répondu se garde avec la carte : sans cela le fil
        // conserverait la question sans sa réponse.
        if (reponses) b.reponses = reponses;
      }
    }
    // Tranchée, la carte se retire et son verdict rejoint la ligne de l'outil.
    S.rattacherUnVerdict(state, requestId, etat);
  }

  function rendreLeFil() {
    const thread = $("thread");
    if (!thread) return;
    // Dans le fil de l'Assistant, le résultat brut d'un outil est replié : la
    // carte d'action dit ce qui s'est passé. En Code, seulement s'il est long.
    replierLesResultats(S.parleALAssistant(state));
    if (!ecouteDecisions) {
      ecouteDecisions = true;
      thread.addEventListener("atelier:decision", (e) => repondre(e.detail));
      thread.addEventListener("atelier:classer", (e) => classer(e.detail?.requestIds || []));
    }
    // Une réponse en cours redessine le fil des centaines de fois. La position
    // n'est écrite que si la personne suit le bas ; sinon rien n'y touche.
    const suivi = suivreLeFil(thread);
    if (state.view !== "code") {
      thread.replaceChildren();
      return;
    }
    if (!state.sessionId) {
      if (S.estAssistant(state)) {
        const hint = document.createElement("p");
        hint.className = "empty-hint";
        hint.textContent = LIBELLES_ASSISTANT.vide;
        thread.replaceChildren(hint);
        return;
      }
      const fiche = actions.ficheProjet;
      const projetFiche = fiche?.projetAMontrer();
      if (projetFiche) {
        const lues = fiche.donnees(projetFiche.slug);
        if (!lues) {
          thread.replaceChildren(squeletteDuFil());
          return;
        }
        const { agents } = rangerParAgent(state.agentsDeclares, S.sessionsForSlug(state, projetFiche.slug), projetFiche.slug);
        thread.replaceChildren(
          construireFiche({
            projet: projetFiche,
            mode: lues.mode,
            connecteurs: lues.connecteurs,
            creations: lues.creations,
            details: lues.details,
            profils: lues.profils,
            agents: state.agentsDeclares || agents.length ? agents : null,
            actions: {
              solliciterAgent: (a) => actions.solliciterAgent(a),
              ouvrirAgent: (id) => actions.ouvrirAgent(id),
              ouvrirConversation: (id) => actions.ouvrirConversation(id),
              nouvelle: () => actions.nouvelleConversation(projetFiche.slug),
              ouvrirAssistant: () => actions.ouvrirAssistant(projetFiche.slug),
              services: () => actions.choisirLesConnecteurs(),
              choisirProfil: (id) => fiche.choisirProfil(projetFiche.slug, id),
            },
          }),
        );
        return;
      }
      thread.replaceChildren(
        construireAccueil({
          projets: S.codeProjects(state).map((p) => ({ slug: p.slug, title: p.title })),
          valeur: S.projetDAccueil(state),
          choisir: (slug) => {
            actions.accueil?.oublier();
            S.setPendingProjectSlug(state, slug);
            render();
            // Le rendu refait l'accueil : le focus revient sur le choix qu'on vient de faire.
            requestAnimationFrame(() => $("accueil-projet")?.focus());
          },
          remplir: (texte) => remplirLeChamp(texte),
          ...(actions.accueil?.donnees() || {}),
          partirDe: (s) => actions.accueil?.partirDe(s),
          chercherDepot: (t) => actions.accueil?.chercherDepot(t),
          ouvrirDepot: (n) => actions.accueil?.ouvrirDepot(n),
          ouvrirReglages: () => actions.accueil?.ouvrirReglages(),
        }),
      );
      return;
    }
    if (!state.messages.length && state.chargementFil === state.sessionId) {
      thread.replaceChildren(squeletteDuFil());
      return;
    }
    if (!state.messages.length && S.assistantDeProjetOuvert(state)) {
      thread.replaceChildren(construireDepartDeLAssistant({ nom: nomDeLAssistantAffiche(), remplir: (texte) => remplirLeChamp(texte) }));
      return;
    }
    if (!state.messages.length) {
      const hint = document.createElement("p");
      hint.className = "empty-hint";
      hint.textContent = "Aucun message pour l’instant : écrivez le premier.";
      thread.replaceChildren(hint);
      return;
    }
    // Pendant une réponse, un seul message change — le dernier. Reconstruire
    // les autres coûte leur rendu markdown et invalide toute la mise en page,
    // pour un résultat identique au caractère près. On garde donc le nœud d'un
    // message dont l'empreinte n'a pas bougé.
    // On reconnaît un message à sa place dans le fil, non à son contenu :
    // un message qui change garde son nœud et se met à jour dedans. Sur son
    // contenu, le moindre changement — un outil qui apparaît, une
    // autorisation qu'on accorde — refaisait tout le message : mesuré, 242
    // blocs de code et 270 000 caractères reconstruits, près de deux
    // secondes de gel. C'était le clignotement.
    const anciens = new Map();
    for (const noeud of [...thread.children]) {
      if (noeud.dataset?.cle) anciens.set(noeud.dataset.cle, noeud);
    }
    const voulus = [];
    state.messages.forEach((m, rang) => {
      const cle = rang + ":" + (m.role || "system");
      const garde = anciens.get(cle);
      const noeud = garde || construireMessage(m, cle, rang);
      if (garde) {
        anciens.delete(cle);
        majMessage(garde, m, rang);
      }
      // L'Assistant qui annonce un résultat sans carte d'action dans le tour.
      marquerNonVerifie(noeud, S.parleALAssistant(state) && nonVerifie(state.messages, rang));
      voulus.push(noeud);
    });
    // Ce qui attend son tour se montre au bout du fil, à sa place : après ce
    // qui est déjà dit, avant ce qui viendra. Sans cela on écrirait dans le
    // vide, sans savoir si le message a été pris.
    for (const attente of state.enFile || []) {
      const cle = "file:" + (attente.id || attente.envoi || attente.texte.slice(0, 24));
      const garde = anciens.get(cle);
      if (garde) {
        anciens.delete(cle);
        voulus.push(garde);
        continue;
      }
      voulus.push(construireEnAttente(attente, cle));
    }
    reconcilier(thread, voulus);
    // On rend le geste au lieu de le faire : l'appelant l'exécutera à l'image
    // suivante, quand la mise en page sera déjà calculée.
    return () => suivi.apresRendu();
  }

  /** La forme d'un fil qui se charge : deux échanges esquissés, sans texte. */
  function squeletteDuFil() {
    const boite = document.createElement("div");
    boite.className = "fil-squelette";
    boite.setAttribute("role", "status");
    const dit = document.createElement("span");
    dit.className = "sr-only";
    dit.textContent = "Chargement de la conversation…";
    boite.appendChild(dit);
    for (const cote of ["user", "assistant", "user", "assistant"]) {
      const bulle = document.createElement("div");
      bulle.className = `squelette-bulle squelette-${cote}`;
      bulle.setAttribute("aria-hidden", "true");
      for (let i = 0; i < (cote === "user" ? 1 : 3); i += 1) {
        const ligne = document.createElement("span");
        ligne.className = "squelette-ligne";
        bulle.appendChild(ligne);
      }
      boite.appendChild(bulle);
    }
    return boite;
  }

  /**
   * Un message écrit pendant qu'un tour travaille, et qui n'est pas parti.
   *
   * Il s'affiche comme ce qu'il est — la parole de l'utilisateur, en attente —
   * et se retire tant qu'il n'a pas quitté la file. Une fois parti, il devient
   * un message ordinaire : c'est le service qui l'annonce.
   */
  function construireEnAttente(attente, cle) {
    const div = document.createElement("div");
    div.dataset.cle = cle;
    div.className = "msg user msg-en-file";

    const etiquette = document.createElement("span");
    etiquette.className = "role";
    etiquette.textContent = "en attente";
    div.appendChild(etiquette);

    const texte = document.createElement("div");
    texte.className = "msg-text-plain";
    texte.textContent = attente.texte || "Fichiers joints";
    div.appendChild(texte);

    // Sans identifiant, le service ne l'a pas encore pris : rien à lui retirer.
    if (!attente.id) return div;
    const barre = document.createElement("div");
    barre.className = "msg-actions";
    const retirer = document.createElement("button");
    retirer.type = "button";
    retirer.className = "msg-action";
    retirer.textContent = "Retirer";
    retirer.title = "Retirer ce message avant qu'il ne parte";
    retirer.addEventListener("click", () => {
      div.dispatchEvent(
        new CustomEvent("atelier:annuler-file", {
          bubbles: true,
          detail: { id: attente.id },
        })
      );
    });
    barre.appendChild(retirer);
    div.appendChild(barre);
    return div;
  }

  /**
   * Le nom de qui parle. Au début d'une prise de parole de l'agent, il se voit (le nom du modèle qui
   * répond) ; ailleurs il n'est dit qu'au lecteur d'écran. Une erreur s'annonce aussi à l'œil.
   */
  function poserLAuteur(div, m, rang) {
    const role = m.role || "system";
    const visible = role === "assistant" && debuteUneParole(state.messages, rang);
    const nom = visible
      ? nomDeLAuteur({
          assistant: S.parleALAssistant(state),
          nom: nomDeLAssistantAffiche(),
          modele: modeleDeLaConversation(),
          catalogue: state.modelsCatalog,
        })
      : nomDeLOrateur(role, S.parleALAssistant(state));
    let label = div.querySelector(":scope > .role");
    if (!nom) {
      label?.remove();
      return;
    }
    if (!label) {
      label = document.createElement("span");
      if (div.firstChild) div.insertBefore(label, div.firstChild);
      else div.appendChild(label);
    }
    label.className = role === "error" ? "role" : visible ? "role msg-auteur" : "role sr-only";
    if (label.textContent !== nom) label.textContent = nom;
  }

  /** « Assistant Reconstitution » quand c'est celui d'un projet qu'on lit ; vide sinon. */
  function nomDeLAssistantAffiche() {
    const s = S.assistantDeProjetOuvert(state);
    return s ? S.nomDeLAssistantDuProjet(state, s.slug) : "";
  }

  /** Le modèle de la conversation affichée ; vide : celui du service. */
  function modeleDeLaConversation() {
    const courante = state.sessions?.find((x) => x.session_id === state.sessionId);
    return state.sessionId ? courante?.model || "" : state.modeleEnAttente || "";
  }

  /** Rafraîchit un message sans le refaire : seul ce qui bouge est redessiné. */
  function majMessage(div, m, rang) {
    div.classList.toggle("msg-streaming", !!m.streaming);
    poserLAuteur(div, m, rang);
    appendMessageBody(div, m);
    // Le pied se reconstruit, sauf s'il n'a pas bougé : c'est lui qu'on
    // survole, et un bouton remplacé sous le pointeur perdait son clic.
    const cleDuPied = [m.streaming ? 1 : 0, state.busy ? 1 : 0, m.horodatage || "", (m.text || "").length].join(":");
    const pied = div.querySelector(":scope > .msg-actions");
    if (pied && pied.dataset.cle === cleDuPied) return;
    pied?.remove();
    renderMessageActions(div, m, rang);
    const neuf = div.querySelector(":scope > .msg-actions");
    if (neuf) neuf.dataset.cle = cleDuPied;
  }

  function construireMessage(m, cle, rang) {
    const div = document.createElement("div");
    div.dataset.cle = cle;
    const role = m.role || "system";
    div.className = `msg ${role === "user" ? "user" : role === "assistant" ? "assistant" : role === "error" ? "error-msg" : role === "tool" ? "tool" : "system"}`;
    if (m.streaming) div.classList.add("msg-streaming");
    // Qui parle : la personne se voit à la mise en page (à droite) ; l'agent se nomme au début de chaque
    // prise de parole ; ailleurs, le nom n'est dit qu'au lecteur d'écran.
    poserLAuteur(div, m, rang);
    appendMessageBody(div, m);
    renderMessageActions(div, m, rang);
    const pied = div.querySelector(":scope > .msg-actions");
    if (pied) pied.dataset.cle = [m.streaming ? 1 : 0, state.busy ? 1 : 0, m.horodatage || "", (m.text || "").length].join(":");
    return div;
  }

  function renderComposer() {
    const sessionReady = state.view === "code" && !!state.token;
    // On écrit même pendant un tour : le message attend son tour au lieu
    // d'être refusé. Seul le premier message d'une conversation neuve doit
    // attendre, faute de conversation où le déposer.
    const tour = tourDeLaConversation(state);
    const canSend = sessionReady && (!state.busy || !!state.sessionId);
    const input = $("composer-input");
    const send = $("btn-send");
    const stop = $("btn-stop");
    const attach = $("btn-composer-attach");
    const attachInput = $("composer-attach-input");
    const hasContent =
      !!input?.value.trim() || (state.composerAttachments?.length > 0);
    if (input) {
      input.disabled = !canSend;
      input.placeholder = S.parleALAssistant(state) ? LIBELLES_ASSISTANT.composeur : "Message…";
    }
    if (send) {
      send.disabled = !canSend || !hasContent;
      // Il reste visible pendant un tour : on peut toujours écrire à l'agent.
      send.hidden = false;
      send.textContent = "Envoyer";
      send.title = tour.enCours ? "L’agent lira ce message à sa prochaine étape" : "";
    }
    // « Arrêter » vaut pour la conversation affichée : son propre flux, ou un
    // tour lancé ailleurs (un autre onglet, VS Code, un agent) qui la fait tourner.
    if (stop) {
      const demande = tour.enCours && state.arretDemande === state.sessionId;
      stop.hidden = !tour.enCours;
      stop.textContent = demande ? "Arrêt…" : "Arrêter";
      stop.title = demande ? "L’agent s’arrête. Cliquer encore pour forcer l’arrêt." : "Arrêter la réponse en cours";
    }
    // Avant le premier message, il n'y a pas encore de conversation où les
    // déposer : elles attendent côté écran, et partent dès que la conversation
    // naît (voir `assurerConversation`).
    const peutJoindre = sessionReady;
    if (attach) attach.disabled = !peutJoindre;
    if (attachInput) attachInput.disabled = !peutJoindre;

    // Le modèle et le mode appartiennent à la conversation. Ils se choisissent
    // avant le premier message (ils valent dès le premier tour, la conversation
    // naît avec eux) et se changent ensuite, pour les tours à venir.
    renderReglagesDuMessage(sessionReady);
    // Ce que vaut le changement de mode : n'est dit que pour la conversation
    // où on l'a fait, et tant qu'on y reste.
    const mp = state.modeProcessus;
    rendreNoteDuMode(
      $("composer-mode-note"),
      sessionReady && mp && mp.sessionId === state.sessionId ? mp.note : null
    );
    composerInput?.syncGrow?.();
    composerInput?.renderAttachments?.();
  }

  /**
   * Les deux pastilles du composeur, avec leur fenêtre de choix. Une fenêtre
   * n'est reconstruite que si ce qu'elle montre a changé : un rendu pendant
   * qu'elle est ouverte ne doit pas lui faire perdre le focus.
   */
  function renderReglagesDuMessage(sessionReady) {
    const courante = state.sessions?.find((x) => x.session_id === state.sessionId);
    const modele = state.sessionId ? courante?.model || "" : state.modeleEnAttente || "";
    const mode = state.sessionId ? courante?.permission_mode || "" : state.modeEnAttente || "";
    const assistant = S.parleALAssistant(state);
    composerInput?.chargerLesModeles?.();
    const occupe = !!state.busy;

    const pm = pastilleDuModele({ modele, catalogue: state.modelsCatalog });
    poserUnePastille("modele", { texte: pm.texte, titre: pm.titre, visible: sessionReady, occupe, danger: false, defaut: !modele });
    const menuModele = $("composer-modele-menu");
    if (menuModele) {
      const spec = { titre: "Modèle", note: "S'applique aux tours à venir.", groupes: groupesDesModeles(state.modelsCatalog, modele), valeur: modele, pied: [] };
      if (menuModele.dataset.empreinte !== empreinteDuMenu(spec)) {
        // Une longue liste de modèles (plusieurs fournisseurs) se cherche en tapant.
        rendreMenuDeChoix(menuModele, {
          ...spec,
          choisir: (v) => composerInput?.appliquerModele?.(v),
          recherche: { etiquette: "Chercher un modèle", vide: "Aucun modèle ne correspond." },
        });
        menuModele.dataset.empreinte = empreinteDuMenu(spec);
      }
    }

    const pd = pastilleDuMode({ mode, assistant });
    poserUnePastille("mode", { texte: pd.texte, titre: pd.titre, visible: sessionReady, occupe, danger: pd.danger, defaut: !mode });
    const menuMode = $("composer-mode-menu");
    if (menuMode) {
      const aUnProjet = !assistant && !!mode;
      const spec = {
        titre: "Mode de travail",
        note: "Le même mode dans VS Code et au terminal. S'applique aux tours à venir.",
        groupes: [{ titre: "", options: optionsDuMode(assistant) }],
        valeur: mode,
        pied: aUnProjet ? [{ texte: "Retenir pour le projet", aide: "Les conversations sans choix propre l'auront par défaut." }] : [],
      };
      if (menuMode.dataset.empreinte !== empreinteDuMenu(spec)) {
        rendreMenuDeChoix(menuMode, {
          ...spec,
          choisir: (v) => composerInput?.choisirLeMode?.(v),
          pied: spec.pied.map((p) => ({ ...p, agir: () => composerInput?.retenirLeModeDuProjet?.() })),
        });
        menuMode.dataset.empreinte = empreinteDuMenu(spec);
      }
    }
  }

  /** Le texte, l'infobulle et l'état d'une pastille ; sa fenêtre se ferme si elle disparaît. */
  function poserUnePastille(cle, { texte, titre, visible, occupe, danger, defaut }) {
    const bouton = $(`btn-composer-${cle}`);
    if (!bouton) return;
    bouton.hidden = !visible;
    bouton.disabled = occupe;
    const t = $(`composer-${cle}-texte`);
    if (t && t.textContent !== texte) t.textContent = texte;
    bouton.title = titre;
    bouton.setAttribute("aria-label", `${cle === "modele" ? "Modèle" : "Mode de travail"} : ${texte}`);
    bouton.classList.toggle("composer-chip-danger", danger);
    bouton.classList.toggle("composer-chip-defaut", defaut);
    const menu = $(`composer-${cle}-menu`);
    if (menu && (!visible || occupe) && !menu.hidden) {
      menu.hidden = true;
      bouton.setAttribute("aria-expanded", "false");
    }
  }

  /**
   * Barre de conversation — deux etats sur le meme composant :
   * conversation ouverte (projet fige) ou accueil (projet a choisir).
   */
  function renderSessionBar() {
    const bar = $("session-bar");
    if (!bar) return;
    if (state.view !== "code") {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;

    const enConversation = !!state.sessionId;
    const current = enConversation
      ? state.sessions.find((s) => s.session_id === state.sessionId)
      : null;
    const slug = enConversation
      ? state.slug || current?.slug || ""
      : S.projetDAccueil(state);
    const project = state.projects.find((p) => p.slug === slug);

    if (S.assistantDeProjetOuvert(state)) {
      const nom = nomDeLAssistantAffiche();
      $("session-title-display").textContent = nom;
      $("session-title-display").title = nom;
      const etiquette = $("session-project-label");
      if (etiquette) {
        etiquette.hidden = false;
        etiquette.textContent = "Suit ce projet et ses agents";
      }
      const choix = $("session-project-select");
      if (choix) choix.hidden = true;
      // Ses bornes sont posées par l'Atelier, tour par tour : elles n'ont pas été vérifiées dans VS Code.
      poserLienVsCode({ hidden: true, href: "", title: "" });
      return;
    }
    if (S.estAssistant(state)) {
      // L'Assistant n'a pas de projet à choisir : son nom tient lieu de projet.
      const titreAssistant = current ? S.sessionLabel(current) : LIBELLES_ASSISTANT.nouvelle;
      $("session-title-display").textContent = titreAssistant;
      $("session-title-display").title = titreAssistant;
      const etiquette = $("session-project-label");
      if (etiquette) {
        etiquette.hidden = false;
        etiquette.textContent = LIBELLES_ASSISTANT.titre;
      }
      const choix = $("session-project-select");
      if (choix) choix.hidden = true;
      poserLienVsCode(
        lienVsCode({
          vscodeUrl: state.meta?.vscode_url,
          sessionId: enConversation ? state.sessionId : "",
          slug: current?.slug || slug,
          titre: LIBELLES_ASSISTANT.titre,
        }),
      );
      return;
    }
    const titleEl = $("session-title-display");
    if (titleEl) {
      const surLaFiche = !enConversation && !!actions.ficheProjet?.projetAMontrer();
      titleEl.textContent = enConversation
        ? (current ? S.sessionLabel(current) : "Conversation")
        : surLaFiche
          ? project?.title || slug
          : "Nouvelle conversation";
      // Le titre se tronque sur une ligne : entier au survol.
      titleEl.title = titleEl.textContent;
    }

    // Projet : fige en conversation, choisissable sur l'accueil.
    const projectEl = $("session-project-label");
    const selectEl = $("session-project-select");
    // Le projet se dit sous le titre ; le choisir se fait sur l'accueil, pas dans la barre.
    if (projectEl) {
      projectEl.hidden = false;
      const agent = enConversation ? nomDeLAgent(state.agentsDeclares, current) : "";
      projectEl.textContent = enConversation
        ? [project?.title || slug || "—", agent && `agent ${agent}`].filter(Boolean).join(" · ")
        : actions.ficheProjet?.projetAMontrer()
          ? "Projet"
          : project?.title || "Projet créé avec votre message";
    }
    if (selectEl) selectEl.hidden = true;

    // L'état et le nombre de tours se lisent déjà dans la liste, en face de
    // chaque conversation ; les répéter ici doublait sans rien apprendre.
    poserLienVsCode(
      lienVsCode({
        vscodeUrl: state.meta?.vscode_url,
        sessionId: enConversation ? state.sessionId : "",
        slug: current?.slug || slug,
        titre: project?.path || slug,
      }),
    );

    // Les créations du projet ne s'ouvrent plus dans un autre onglet : le
    // bouton « Panneau » les montre à côté du fil (voir `views/panneau.js`).
  }

  function renderCodeChat() {
    renderSessionBar();
    renderThread();
    renderComposer();
  }

  return { renderCodeChat, renderThread, renderComposer, renderSessionBar };
}
