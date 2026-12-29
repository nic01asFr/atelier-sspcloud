/**
 * L'onglet « Partage » du panneau : les applications du projet ouvertes hors de
 * l'Atelier. L'agent les tient ; la personne voit ici ce qui tourne, qui peut
 * l'ouvrir, ce qui attend son accord, et fait les mêmes gestes que lui.
 *
 * Chaque geste passe par les commandes `atelier_diffusion_*`, comme ceux de
 * l'agent : une règle, un journal. Le clic d'ici vaut accord, donc chaque
 * bouton dit ce qu'il fait et ce qu'il ouvre.
 *
 * Une relecture ne touche que ce qui a changé : un nom en cours de frappe
 * reste en place.
 */

import { icone } from "../ui/icones.js";

const RYTHME_INSTALLATION_MS = 3000;
const REGROUPER_MS = 800;
const DUREES = [[7, "7 jours"], [30, "30 jours"], [90, "90 jours"]];
const AVEC = [["personne", "Une personne"], ["programme", "Un programme"], ["tous", "Tout le monde"]];
const OUTIL_DU_PARTAGE = /atelier_(diffusion_|version_figer)/;

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function bouton(texte, action, classe = "ghost") {
  const b = el("button", `${classe} panneau-btn`, texte);
  b.type = "button";
  b.addEventListener("click", () => action(b));
  return b;
}

const nombre = (n) => Number(n).toLocaleString("fr-FR");
const leJour = (s) => new Date(s * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });

/** Les versions, de la plus récente à la plus ancienne. */
function versions(app) {
  return Object.entries(app.versions).map(([n, v]) => ({ numero: Number(n), ...v })).sort((a, b) => b.numero - a.numero);
}

/** La version qui attend un accord : la plus récente proposée, si elle suit celle en service. */
export function versionEnAttente(app) {
  return versions(app).find((v) => v.etat === "proposee" && v.numero > (app.en_service || 0)) || null;
}

/** Où en est l'application, en mots, et le ton de son point. */
export function etatDuPartage(app) {
  const pose = versions(app).find((v) => v.etat === "installation");
  if (pose) return { texte: `Version ${pose.numero} en cours d’installation${pose.etape ? ` : ${pose.etape}` : ""}`, ton: "busy" };
  if (!app.en_service) return { texte: "Pas encore en service", ton: "off" };
  if (!app.partage.ouvert) return { texte: `Partage coupé, version ${app.en_service} gardée`, ton: "warn" };
  return { texte: `Version ${app.en_service} en service`, ton: "ok" };
}

/** Ce qu'une version demande, en une phrase. */
export function ceQuElleDemande(v) {
  const dits = [
    v.demande.internet && "un accès à Internet",
    ...Object.keys(v.demande.secrets).map((n) => `le secret ${n}`),
    v.demande.donnees && "un espace pour garder ses données",
  ].filter(Boolean);
  return dits.length ? `Elle demande ${dits.join(", ")}.` : "Elle ne demande ni Internet, ni secret.";
}

/** Le formulaire « Ouvrir à… » : ses champs suivent à qui l'on ouvre. */
function formulaire(partager) {
  const pli = el("details", "partage-ouvrir");
  const tete = el("summary", "partage-ouvrir-tete");
  tete.append(icone("chevron-droite", "equipe-pli"), el("span", "", "Ouvrir à quelqu’un d’autre"));
  const form = el("form", "partage-form");
  const champ = (texte, saisie) => {
    const label = el("label", "partage-champ");
    label.append(el("span", "", texte), saisie);
    return label;
  };
  const choix = (options, valeur) => {
    const s = el("select");
    for (const [v, t] of options) {
      const o = el("option", "", t);
      o.value = String(v);
      s.append(o);
    }
    s.value = String(valeur);
    return s;
  };
  const avec = choix(AVEC, "personne");
  const nom = el("input");
  nom.setAttribute("maxlength", "60");
  const jours = choix(DUREES, 30);
  const parJour = el("input");
  for (const [k, v] of [["type", "number"], ["min", "1"], ["max", "100000"]]) parJour.setAttribute(k, v);
  parJour.value = "1000";
  const champs = { nom: champ("Son nom", nom), jours: champ("Pendant", jours), parJour: champ("Demandes par jour, au plus", parJour) };
  const dit = el("p", "partage-note");
  const envoyer = el("button", "primary panneau-btn");
  envoyer.type = "submit";
  function accorder() {
    const tous = avec.value === "tous";
    champs.nom.hidden = champs.jours.hidden = tous;
    champs.parJour.hidden = !tous;
    dit.textContent = {
      personne: "Un lien à lui envoyer. Il ouvre l’application, et rien d’autre.",
      programme: "Une clé à copier dans le programme. Elle ouvre l’application, et rien d’autre.",
      tous: "Il suffira de connaître l’adresse, sans invitation ni clé.",
    }[avec.value];
    envoyer.textContent = { personne: "Créer le lien", programme: "Créer la clé", tous: "Ouvrir à tous" }[avec.value];
  }
  avec.addEventListener("change", accorder);
  accorder();
  form.append(champ("À qui", avec), champs.nom, champs.jours, champs.parJour, dit, envoyer);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const tous = avec.value === "tous";
    const args = tous
      ? { avec: "tous", par_jour: Number(parJour.value) }
      : { avec: avec.value, pour: nom.value.trim(), jours: Number(jours.value) };
    if (await partager(args, envoyer)) {
      nom.value = "";
      pli.open = false;
    }
  });
  pli.append(tete, form);
  return pli;
}

/**
 * @param {object} ctx
 * @param {HTMLElement} ctx.zone   où l'onglet se dessine
 * @param {object} ctx.api         `executerCommande`, `faireCommande`
 * @param {() => void} [ctx.apres] après chaque lecture : le panneau redessine ses onglets
 * @param {(texte: string) => Promise<void>} [ctx.copier]
 */
export function creerPartage({
  zone,
  api,
  apres = () => {},
  copier = (t) => navigator.clipboard.writeText(t),
  planifier = (f, ms) => setTimeout(f, ms),
  annuler = (n) => clearTimeout(n),
}) {
  let projet = "";
  let applications = [];
  let lecture = 0;
  let minuterie = null;
  const blocs = new Map();

  const existe = () => applications.length > 0;
  const attendUnAccord = () => applications.some(versionEnAttente);

  /** Un geste de la personne : le bouton attend, l'échec se dit à côté. Vrai si c'est fait. */
  async function faire(app, commande, args, b) {
    const bloc = blocs.get(app.nom);
    bloc.dire("");
    if (b) b.disabled = true;
    let fait = true;
    try {
      await api.faireCommande(commande, { projet, nom: app.nom, ...args });
    } catch (err) {
      fait = false;
      bloc.dire(err?.message || String(err));
    }
    if (b) b.disabled = false;
    await relire();
    return fait;
  }

  function copie(texte, valeur) {
    return bouton(texte, async (b) => {
      try {
        await copier(valeur);
        b.textContent = "Copié";
        planifier(() => { b.textContent = texte; }, 2000);
      } catch {
        b.replaceWith(el("code", "partage-valeur", valeur));
      }
    });
  }

  // ── Les parties d'une application ──────────────────────────────────

  function tete(app) {
    const e = etatDuPartage(app);
    const ligne = el("p", "partage-etat");
    const point = el("span", `status-dot status-dot-${e.ton}`);
    point.setAttribute("aria-hidden", "true");
    ligne.append(point, el("span", "", e.texte));
    const noeuds = [el("h3", "partage-nom", app.titre), ligne];
    if (app.adresse && app.partage.ouvert) {
      const gestes = el("div", "partage-gestes");
      const a = el("a", "ghost panneau-btn", "Ouvrir");
      a.href = app.adresse;
      a.target = "_blank";
      a.rel = "noopener";
      gestes.append(a, copie("Copier l’adresse", app.adresse));
      noeuds.push(gestes);
    }
    return noeuds;
  }

  function attente(app) {
    const v = versionEnAttente(app);
    const derniere = versions(app)[0];
    if (!v) {
      if (derniere?.etat !== "echec") return [];
      const p = el("p", "partage-note", `La version ${derniere.numero} n’a pas pris : ${derniere.raison}`);
      return app.en_service ? [p, el("p", "partage-note", "Ce qui était en service continue.")] : [p];
    }
    const boite = el("section", "partage-attente");
    boite.append(el("h4", "", `La version ${v.numero} attend votre accord`));
    if (v.resume) boite.append(el("p", "", v.resume));
    boite.append(el("p", "", ceQuElleDemande(v)));
    if (app.en_service && v.de_plus.length) boite.append(el("p", "partage-plus", `En plus de la version en service : ${v.de_plus.join(", ")}.`));
    if (v.tests) boite.append(el("p", "partage-note", `Tests : ${v.tests}`));
    boite.append(
      bouton("Mettre en service", (b) => faire(app, "atelier_diffusion_servir", { version: v.numero }, b), "primary"),
      ...(app.en_service ? [] : [el("p", "partage-note", "Personne ne pourra l’ouvrir avant que vous l’ayez décidé.")]),
    );
    return [boite];
  }

  function aCopier(app) {
    if (!app.a_copier?.length) return [];
    const gestes = el("div", "partage-gestes");
    gestes.append(...app.a_copier.map((c) => copie(c.libelle, c.valeur)));
    return [el("h4", "partage-titre", "À copier"), gestes, el("p", "partage-note", "Gardé une heure ici, puis oublié.")];
  }

  function acces(app) {
    if (!app.en_service) return [];
    const liste = el("ul", "partage-acces");
    const ligne = (nom, detail, geste, id) => {
      const li = el("li");
      const dit = el("span", "partage-acces-dit");
      dit.append(el("strong", "", nom), el("span", "partage-note", detail));
      const b = bouton(geste, () => faire(app, "atelier_diffusion_retirer", { acces: id }, b));
      b.setAttribute("aria-label", `${geste} : ${nom}`);
      li.append(dit, b);
      liste.append(li);
    };
    if (app.partage.public) ligne("Tout le monde", `${nombre(app.partage.par_jour)} demandes par jour au plus`, "Fermer", "tous");
    for (const a of app.acces) {
      ligne(a.nom, `${a.sorte === "cle" ? "clé de programme" : "invitation"}, jusqu’au ${leJour(a.expire_le)}`, "Retirer", a.id);
    }
    const titre = el("h4", "partage-titre", "Qui peut l’ouvrir");
    return liste.children.length ? [titre, liste] : [titre, el("p", "partage-note", "Personne pour l’instant.")];
  }

  function reglages(app) {
    if (!app.en_service) return [];
    const label = el("label", "partage-bascule");
    const case_ = el("input");
    case_.setAttribute("type", "checkbox");
    case_.checked = app.mises_a_jour === "agents";
    case_.addEventListener("change", () =>
      faire(app, "atelier_diffusion_mises_a_jour", { par: case_.checked ? "agents" : "personne" }, case_));
    const dit = el("span", "partage-acces-dit");
    dit.append(
      el("span", "", "Mes agents la mettent à jour sans me redemander"),
      el("span", "partage-note", "Sauf si une version demande plus : Internet ou un secret."),
    );
    label.append(case_, dit);
    const gestes = el("div", "partage-gestes");
    const gardee = versions(app).find((v) => v.etat === "gardee");
    if (gardee) {
      gestes.append(bouton(`Revenir à la version ${gardee.numero}`, (b) => faire(app, "atelier_diffusion_servir", { version: gardee.numero }, b)));
    }
    gestes.append(
      app.partage.ouvert
        ? bouton("Couper tout accès", (b) => faire(app, "atelier_diffusion_couper", {}, b), "ghost danger")
        : bouton("Rouvrir le partage", (b) => faire(app, "atelier_diffusion_rouvrir", {}, b), "primary"),
    );
    return [el("h4", "partage-titre", "Réglages"), label, gestes];
  }

  function blocDe(app) {
    const li = el("li", "partage-app");
    const note = el("p", "panneau-note");
    note.setAttribute("role", "alert");
    note.hidden = true;
    let courante = app;
    const parties = [tete, attente, aCopier, acces].map((dessiner) => ({ dessiner, noeud: el("div", "partage-partie"), connu: null }));
    const ouvrir = formulaire((args, b) => faire(courante, "atelier_diffusion_partager", args, b));
    const fin = { dessiner: reglages, noeud: el("div", "partage-partie"), connu: null };
    li.append(parties[0].noeud, note, ...parties.slice(1).map((p) => p.noeud), ouvrir, fin.noeud);
    return {
      li,
      dire(texte) {
        note.textContent = texte;
        note.hidden = !texte;
      },
      montrer(a) {
        courante = a;
        const signe = JSON.stringify(a);
        for (const p of [...parties, fin]) {
          if (p.connu === signe) continue;
          p.connu = signe;
          const noeuds = p.dessiner(a);
          p.noeud.replaceChildren(...noeuds);
          p.noeud.hidden = !noeuds.length;
        }
        ouvrir.hidden = !a.en_service || !a.partage.ouvert;
      },
    };
  }

  const liste = el("ul", "partage-liste");
  zone.replaceChildren(liste);

  function rendre() {
    const noms = new Set(applications.map((a) => a.nom));
    for (const nom of [...blocs.keys()]) if (!noms.has(nom)) blocs.delete(nom);
    const noeuds = applications.map((a) => {
      if (!blocs.has(a.nom)) blocs.set(a.nom, blocDe(a));
      blocs.get(a.nom).montrer(a);
      return blocs.get(a.nom).li;
    });
    const memes = liste.children.length === noeuds.length && noeuds.every((n, i) => liste.children[i] === n);
    if (!memes) liste.replaceChildren(...noeuds);
  }

  function prevoir(ms) {
    if (minuterie !== null) annuler(minuterie);
    minuterie = ms ? planifier(() => { minuterie = null; return relire(); }, ms) : null;
  }

  async function relire() {
    if (!projet || !api.executerCommande) return;
    const numero = ++lecture;
    try {
      const lu = await api.executerCommande("atelier_diffusion_etat", { projet });
      if (numero !== lecture) return;
      applications = lu.resultat?.applications || [];
    } catch (err) {
      if (numero !== lecture) return;
      // Sans service de diffusion, la commande n'existe pas : rien à montrer.
      // Un service muet un instant garde ce qu'on savait.
      if (err?.status === 404) applications = [];
    }
    rendre();
    prevoir(applications.some((a) => versions(a).some((v) => v.etat === "installation")) ? RYTHME_INSTALLATION_MS : 0);
    apres();
  }

  /** Le projet d'une autre conversation (ou d'aucune) : on repart de rien. */
  async function charger(slug) {
    projet = slug || "";
    lecture += 1;
    applications = [];
    blocs.clear();
    prevoir(0);
    rendre();
    await relire();
  }

  const appels = new Set();
  /** L'agent vient de s'en servir : une seule relecture par rafale. */
  function surEvenement(ev) {
    if (ev?.kind === "outil_debut" && OUTIL_DU_PARTAGE.test(ev.tool || "")) appels.add(ev.tool_id);
    else if (ev?.kind === "outil_fin" && appels.delete(ev.tool_id)) prevoir(REGROUPER_MS);
  }

  return { charger, relire, surEvenement, existe, attendUnAccord };
}
