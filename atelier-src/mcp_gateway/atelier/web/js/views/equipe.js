/**
 * L'onglet « En cours » : l'agent de la conversation, et l'équipe qui travaille
 * pour lui. L'agent lui-même est dessiné par `views/tour.js` ; ici, le reste.
 *
 * Deux sortes de membres, lus par `GET /v1/sessions/<id>/equipe` : les
 * sous-agents de Claude Code, et les agents lancés dans un projet. En tête, ce
 * qui attend un accord : la carte est celle du fil (`appendBlock`), et sa
 * réponse passe par la même porte.
 *
 * L'onglet se relit pendant que la personne écrit un motif ou lit un détail :
 * une carte et une ligne se construisent une fois, puis se mettent à jour en
 * place.
 */

import { libelleEtape } from "../ui/etapes.js";
import { icone } from "../ui/icones.js";
import { renderMarkdown } from "../ui/markdown.js";
import { appendBlock, appendMessageBody } from "../ui/message-render.js";
import { dureeHumaine, libelleEtatLancement } from "./lancements.js";

const RYTHME_AFFICHE_MS = 5000;
// Masqué, l'onglet guette seulement un accord demandé : les agents lancés
// n'écrivent rien dans le flux de cette conversation-ci.
const RYTHME_MASQUE_MS = 30000;
const REGROUPER_MS = 800;
const MUET_APRES_MS = 2 * 60 * 1000;

const ETATS_PROPRES = {
  attend: { texte: "Attend un accord", ton: "warn" },
  sans_reponse: { texte: "Fini sans réponse", ton: "warn" },
  fini: { texte: "Fini", ton: "ok" },
};

export function libelleEtatDuMembre(etat) {
  return ETATS_PROPRES[etat] || libelleEtatLancement(etat);
}

function estActif(m) {
  return m.etat === "en_cours" || m.etat === "attend";
}

/** « 1 en cours · 12 finis · 1 accord attendu » ; un nombre nul ne se dit pas. */
export function resumeDeLEquipe({ membres = [], demandes = [] } = {}) {
  const enCours = membres.filter((m) => m.etat === "en_cours").length;
  const finis = membres.filter((m) => m.etat === "fini").length;
  const autres = membres.filter((m) => !estActif(m) && m.etat !== "fini").length;
  const s = (n) => (n > 1 ? "s" : "");
  return [
    enCours && `${enCours} en cours`,
    finis && `${finis} fini${s(finis)}`,
    autres && `${autres} à regarder`,
    demandes.length && `${demandes.length} accord${s(demandes.length)} attendu${s(demandes.length)}`,
  ].filter(Boolean).join(" · ");
}

/** Rôle, modèle, travail fait, durée ; et le silence d'un agent qui devrait écrire. */
export function sousTitreDuMembre(m, maintenant = Date.now()) {
  const muet = maintenant - Date.parse(m.dernier_signe || "");
  return [
    m.role,
    m.modele,
    m.projet && `projet ${m.projet}`,
    m.etapes && `${m.etapes} étape${m.etapes > 1 ? "s" : ""}`,
    m.debut && dureeHumaine(m.debut, estActif(m) ? "" : m.fin, maintenant),
    m.etat === "en_cours" && muet > MUET_APRES_MS && `sans nouvelle depuis ${Math.floor(muet / 60000)} min`,
  ].filter(Boolean).join(" · ");
}

/** Qui travaille ou attend d'abord ; le service donne déjà les plus récents en tête. */
function ordonner(membres) {
  return [...membres.filter(estActif), ...membres.filter((m) => !estActif(m))];
}

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function bouton(texte, action) {
  const b = el("button", "ghost panneau-btn", texte);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}

function ecrire(noeud, texte) {
  if (noeud.textContent !== texte) noeud.textContent = texte;
}

/** N'y touche que si l'ordre change : déplacer un nœud lui ferait perdre le focus. */
function ranger(conteneur, noeuds) {
  const memes = conteneur.children.length === noeuds.length && noeuds.every((n, i) => conteneur.children[i] === n);
  if (!memes) conteneur.replaceChildren(...noeuds);
}

/** Une partie du détail (« Sa mission », « Sa réponse ») : absente quand elle est vide. */
function partie(titre, dessiner) {
  const bloc = el("section", "equipe-partie");
  const contenu = el("div", "equipe-partie-texte");
  bloc.append(el("h4", "equipe-partie-titre", titre), contenu);
  let connu = null;
  return {
    bloc,
    dire(valeur) {
      bloc.hidden = !valeur;
      if (valeur === connu) return;
      connu = valeur;
      contenu.replaceChildren(dessiner(valeur || ""));
    },
  };
}

/**
 * @param {object} ctx
 * @param {HTMLElement} ctx.zone         où l'équipe se dessine
 * @param {object} ctx.api               le module `api.js`
 * @param {object} [ctx.state]           l'état de l'application (pour la clé)
 * @param {{ouvrirConversation?: Function}} [ctx.actions]
 * @param {{tete: HTMLElement, suite: HTMLElement}} [ctx.tour]  l'agent de la conversation (`views/tour.js`)
 * @param {() => void} [ctx.apres]       après chaque lecture : le panneau redessine ses onglets
 */
export function creerEquipe({
  zone,
  api,
  state = {},
  actions = {},
  tour = null,
  apres = () => {},
  maintenant = () => Date.now(),
  planifier = (f, ms) => setTimeout(f, ms),
  annuler = (n) => clearTimeout(n),
}) {
  let session = "";
  let donnees = null;
  let erreur = "";
  let visible = false;
  let minuterie = null;
  let lecture = 0;
  // Un agent vient d'être appelé : sa fiche peut n'exister qu'à la fin de l'appel.
  let appele = false;
  const cartes = new Map();
  const lignes = new Map();
  // Répondues d'ici, pas encore retirées par le service.
  const repondues = new Set();

  const resume = el("p", "equipe-resume");
  resume.setAttribute("role", "status");
  const note = el("p", "panneau-note");
  note.setAttribute("role", "alert");
  const titreDemandes = el("h3", "equipe-titre", "À valider");
  const listeDemandes = el("ul", "equipe-demandes");
  const titreMembres = el("h3", "equipe-titre", "Équipe");
  const listeMembres = el("ul", "equipe-membres");
  zone.replaceChildren(
    ...(tour ? [tour.tete] : []), note, titreDemandes, listeDemandes,
    ...(tour ? [tour.suite] : []), titreMembres, resume, listeMembres,
  );
  zone.addEventListener("atelier:decision", (e) => repondre(e.detail));

  const demandesAMontrer = () => (donnees?.demandes || []).filter((d) => !repondues.has(d.request_id));
  const existe = () => !!(donnees?.membres?.length);
  // La demande de l'agent pilote lui-même a sa carte dans le fil, sous les yeux.
  const attendUnAccord = () => demandesAMontrer().some((d) => d.de);

  function echouer(err) {
    erreur = err?.message || String(err);
    rendre();
  }

  async function repondre(detail) {
    repondues.add(detail.requestId);
    erreur = "";
    rendre();
    apres();
    try {
      await api.repondreDecision(state.token, detail.requestId, detail);
    } catch (err) {
      repondues.delete(detail.requestId);
      echouer(err);
      return;
    }
    prevoir(REGROUPER_MS);
  }

  async function arreter(id) {
    try {
      await api.arreterLancement(id);
    } catch (err) {
      echouer(err);
      return;
    }
    await relire();
  }

  function carteDe(d) {
    const li = el("li", "equipe-demande");
    li.append(
      el("p", "equipe-demande-qui", d.de_nom || "L’agent de cette conversation"),
      el(
        "p",
        "equipe-demande-regle",
        d.repond === "pilote"
          ? "L’agent pilote peut répondre ; vous pouvez le faire à sa place."
          : `À vous de répondre${d.pourquoi ? ` : ${d.pourquoi}` : ""}.`,
      ),
    );
    appendBlock(li, { type: "decision", demande: d, etat: "en_attente" });
    return li;
  }

  /** Le fil d'un sous-agent, lu quand on le déplie, puis tenu à jour s'il avance. */
  function filDe(membre) {
    const pli = el("details", "equipe-fil");
    const corps = el("div", "equipe-fil-corps");
    const tete = el("summary", "equipe-fil-tete");
    tete.append(icone("chevron-droite", "equipe-pli"), el("span", "", "Son fil"));
    pli.append(tete, corps);
    const messages = [];
    let lu = null;
    async function suivre(m) {
      if (!pli.open || lu === m.dernier_signe) return;
      lu = m.dernier_signe;
      if (!messages.length) corps.replaceChildren(el("p", "apps-note", "Lecture de son fil…"));
      try {
        const rendu = await api.filDuSousAgent(session, m.id);
        // Sa consigne est déjà au-dessus : on montre ce qu'il en a fait.
        api.messagesFromTranscript(rendu.fil).filter((x) => x.role !== "user").forEach((x, i) => {
          messages[i] ||= el("div", "equipe-fil-message");
          appendMessageBody(messages[i], x);
        });
        corps.replaceChildren(...(messages.length ? messages : [el("p", "apps-note", "Il n’a encore rien écrit.")]));
      } catch (err) {
        lu = null;
        corps.replaceChildren(el("p", "apps-note", `Fil illisible : ${err.message}`));
      }
    }
    let courant = membre;
    pli.addEventListener("toggle", () => suivre(courant));
    return { pli, dire: (m) => { courant = m; suivre(m); } };
  }

  function ligneDe(membre) {
    const li = el("li", "equipe-membre");
    li.dataset.membre = membre.id;
    const detail = el("details", "equipe-detail");
    const tete = el("summary", "equipe-tete");
    const point = el("span", "status-dot");
    point.setAttribute("aria-hidden", "true");
    const nom = el("strong", "equipe-nom");
    const etat = el("span", "automate-genre");
    const sous = el("span", "agent-queue-sub equipe-sous");
    tete.append(icone("chevron-droite", "equipe-pli"), point, nom, etat, sous);

    const texteSimple = (t) => el("p", "equipe-texte", t);
    const mission = partie("Sa mission", texteSimple);
    const etape = partie("Dernière étape", texteSimple);
    const reponse = partie("Sa réponse", renderMarkdown);
    const echec = partie("Ce qui a échoué", texteSimple);
    const gestes = el("div", "agent-queue-actions");
    detail.append(tete, mission.bloc, etape.bloc, reponse.bloc, echec.bloc);
    let fil = null;
    let stop = null;
    if (membre.genre === "lance") {
      if (membre.conversation) {
        gestes.append(bouton("Ouvrir sa conversation", () => actions.ouvrirConversation?.(membre.projet, membre.conversation)));
      }
      stop = bouton("Arrêter", () => arreter(membre.id));
      gestes.append(stop);
      detail.append(gestes);
    } else {
      fil = filDe(membre);
      detail.append(fil.pli);
    }
    li.append(detail);
    return {
      li,
      dire(m) {
        const e = libelleEtatDuMembre(m.etat);
        point.className = `status-dot status-dot-${e.ton}`;
        ecrire(nom, m.nom);
        ecrire(etat, e.texte);
        ecrire(sous, sousTitreDuMembre(m, maintenant()));
        mission.dire(m.mission);
        etape.dire(estActif(m) && m.derniere_etape ? libelleEtape(m.derniere_etape) : "");
        reponse.dire(m.reponse);
        echec.dire(m.erreur);
        if (stop) stop.hidden = !estActif(m);
        fil?.dire(m);
      },
    };
  }

  /** Garde ce qui existe, construit ce qui arrive, oublie ce qui part. */
  function tenir(gardes, elements, cle, construire) {
    const vus = new Set(elements.map(cle));
    for (const k of [...gardes.keys()]) if (!vus.has(k)) gardes.delete(k);
    return elements.map((e) => {
      if (!gardes.has(cle(e))) gardes.set(cle(e), construire(e));
      return gardes.get(cle(e));
    });
  }

  function rendre() {
    const demandes = demandesAMontrer();
    const membres = ordonner(donnees?.membres || []);
    ecrire(note, erreur);
    note.hidden = !erreur;
    // L'agent de la conversation occupe déjà l'onglet : une équipe absente ne se dit pas.
    const seul = !!tour && !membres.length;
    resume.hidden = seul;
    ecrire(resume, seul ? "" : resumeDeLEquipe({ membres, demandes }) || "Aucun autre agent ne travaille pour cette conversation.");
    titreDemandes.hidden = listeDemandes.hidden = !demandes.length;
    ranger(listeDemandes, tenir(cartes, demandes, (d) => d.request_id, carteDe));
    titreMembres.hidden = !membres.length;
    const tenues = tenir(lignes, membres, (m) => m.id, ligneDe);
    tenues.forEach((l, i) => l.dire(membres[i]));
    ranger(listeMembres, tenues.map((l) => l.li));
  }

  function prevoir(ms) {
    if (minuterie !== null) annuler(minuterie);
    minuterie = ms ? planifier(() => { minuterie = null; return relire(); }, ms) : null;
  }

  function rythme() {
    const travail = donnees && (donnees.tour_en_cours && existe() || donnees.membres.some(estActif));
    if (!session || !travail) return 0;
    return visible ? RYTHME_AFFICHE_MS : RYTHME_MASQUE_MS;
  }

  async function relire() {
    const sid = session;
    if (!sid || !api.equipe) return;
    const numero = ++lecture;
    try {
      const lue = await api.equipe(sid);
      if (numero !== lecture) return;
      donnees = lue;
      erreur = "";
      const attendues = new Set(lue.demandes.map((d) => d.request_id));
      for (const id of [...repondues]) if (!attendues.has(id)) repondues.delete(id);
    } catch (err) {
      if (numero !== lecture) return;
      erreur = err?.message || String(err);
    }
    rendre();
    prevoir(rythme());
    apres();
  }

  /** L'équipe d'une autre conversation (ou d'aucune) : on repart de rien. */
  async function charger(sessionId) {
    session = sessionId || "";
    lecture += 1;
    donnees = null;
    erreur = "";
    appele = false;
    cartes.clear();
    lignes.clear();
    repondues.clear();
    prevoir(0);
    rendre();
    await relire();
  }

  /** Affiché, l'onglet suit de près ; masqué, il guette. */
  function montrer(oui) {
    if (visible === !!oui) return;
    visible = !!oui;
    // Une relecture déjà prévue à court terme donnera elle-même le nouveau rythme.
    if (visible) prevoir(donnees ? REGROUPER_MS : 0);
    else prevoir(rythme());
  }

  /** Un événement du flux qui change l'équipe : une seule relecture par rafale. */
  function surEvenement(ev) {
    const appel = ev?.kind === "outil_debut" && /^(Agent|Task)$|atelier_lancer_agent$/.test(ev.tool || "");
    if (appel || ev?.cause === "sous_agent") appele = true;
    // Une demande de l'agent lui-même se montre ici aussi, avec ou sans équipe.
    const demande = !!tour && ["decision_attendue", "decision_rendue"].includes(ev?.kind);
    const change = ["outil_fin", "decision_attendue", "decision_rendue", "fin"].includes(ev?.kind);
    if (appel || demande || ev?.cause === "sous_agent" || (change && (appele || existe()))) prevoir(REGROUPER_MS);
  }

  rendre();
  return { charger, relire, montrer, surEvenement, existe, attendUnAccord };
}
