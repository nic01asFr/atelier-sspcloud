/**
 * Les paramètres d'un appel : un champ par paramètre, plutôt qu'un bloc de JSON.
 *
 * Le schéma de l'outil dit le type, la description du connecteur dit à quoi sert
 * chaque champ. Sans schéma (agent, sous-composition, outil absent du pool) on
 * propose des lignes « nom — valeur ». Le JSON brut reste là pour ce qu'un
 * formulaire ne sait pas dire.
 *
 * Chaque valeur peut être une référence `${…}` : un champ numérique, oui/non
 * ou à liste fermée en accepte une (un bouton y mène). Ne touche jamais aux
 * clés qu'il n'affiche pas : il écrit un paramètre à la fois, par `poser`.
 */

import { champListe, champTexte, champZone, lienAction, bouton, aideTexte } from "./champs.js";
import { contientReference } from "./references.js";
import { retenir } from "./selecteur-references.js";

/** Une valeur déjà écrite, telle qu'on la montre dans un champ. */
export function valeurAffichee(valeur) {
  if (valeur === undefined || valeur === null) return "";
  if (typeof valeur === "object") return JSON.stringify(valeur);
  return String(valeur);
}

const NOMBRE = /^-?\d+(?:[.,]\d+)?$/;

/**
 * Ce que le champ a saisi, rendu à la valeur du schéma : un nombre pour un
 * champ numérique, un booléen pour un oui/non, une structure pour un objet ou
 * une liste. Une référence reste du texte. Vide : `undefined` (le paramètre
 * disparaît).
 */
export function valeurSaisie(texte, definition) {
  const t = String(texte ?? "");
  if (t.trim() === "") return undefined;
  if (contientReference(t)) return t;
  const type = definition && definition.type;
  if ((type === "number" || type === "integer") && NOMBRE.test(t.trim())) return Number(t.trim().replace(",", "."));
  if (type === "boolean" && (t.trim() === "true" || t.trim() === "false")) return t.trim() === "true";
  if (type === "object" || type === "array" || (!definition && /^\s*[[{]/.test(t))) {
    try {
      const v = JSON.parse(t);
      if (v && typeof v === "object") return v;
    } catch {
      /* texte libre : le serveur dira */
    }
  }
  return t;
}

/** Le même nom de paramètre se lit ou s'écrit sans ambiguïté ? */
const nomValable = (nom) => /^[A-Za-z_][\w.-]*$/.test(nom);

/**
 * @param {object} o
 * @param {string} o.cle            identifiant de ce bloc dans l'état de l'écran
 * @param {string} o.titre          légende du groupe
 * @param {string} o.libelleNom     étiquette du nom d'un paramètre ajouté
 * @param {object} o.ui             `brouillon.ui`
 * @param {() => object} o.lire     l'objet de paramètres courant
 * @param {(cle: string, valeur: *) => void} o.poser          écrit un paramètre (`undefined` le retire)
 * @param {(ancien: string, nouveau: string) => void} o.renommer
 * @param {(objet: object) => void} o.remplacer               remplace tout (JSON brut)
 * @param {object|null} o.schema    `{schema: {properties, required}, hints}` ou null
 * @param {object} o.contexte       le contexte de saisie des références
 * @param {boolean} [o.boucle]      les champs sont dans le `do` d'un « pour chaque »
 * @param {() => void} o.redessiner
 */
export function blocParametres({ cle, titre, libelleNom, ui, lire, poser, renommer, remplacer, schema, contexte, boucle = false, redessiner }) {
  const bloc = document.createElement("div");
  bloc.className = "composition-step-params";
  const t = document.createElement("p");
  t.className = "composition-sous-titre";
  t.textContent = titre;
  bloc.appendChild(t);

  const brut = ui.brut[cle];
  if (brut && brut.actif) {
    const texte = brut.texte;
    const erreur = document.createElement("p");
    erreur.className = "composition-step-erreur";
    erreur.setAttribute("role", "alert");
    erreur.textContent = brut.erreur || "";
    erreur.hidden = !brut.erreur;
    const surSaisieJson = (v) => {
      brut.texte = v;
      try {
        const obj = JSON.parse(v || "{}");
        if (obj === null || typeof obj !== "object" || Array.isArray(obj)) throw new Error("attendu un objet");
        brut.erreur = "";
        remplacer(obj);
      } catch (err) {
        brut.erreur = `JSON illisible : ${err.message || err}. Le dernier texte valide reste appliqué.`;
      }
      erreur.textContent = brut.erreur;
      erreur.hidden = !brut.erreur;
    };
    const zone = champZone({
      libelle: `${titre}, en JSON`,
      valeur: texte,
      lignes: 6,
      placeholder: '{"query": "${input.sujet}"}',
      surSaisie: surSaisieJson,
      surFocus: (saisie) => retenir(contexte, saisie, surSaisieJson, { boucle }),
    });
    bloc.append(zone, erreur);
    bloc.appendChild(
      lienAction({
        libelle: "Revenir au formulaire",
        surClic: () => {
          brut.actif = false;
          redessiner();
        },
      })
    );
    return bloc;
  }

  const proprietes = (schema && schema.schema && schema.schema.properties) || {};
  const requis = new Set((schema && schema.schema && schema.schema.required) || []);
  const aides = (schema && schema.hints) || {};
  const courant = lire();
  const noms = Object.keys(proprietes);

  if (schema && !noms.length && !Object.keys(courant).length) {
    bloc.appendChild(aideTexte("Cet outil ne prend aucun paramètre."));
  }

  for (const nom of noms) {
    bloc.appendChild(champType({ nom, def: proprietes[nom] || {}, requis: requis.has(nom), aide: aides[nom] || (proprietes[nom] || {}).description || "", cle, ui, lire, poser, contexte, boucle, redessiner }));
  }

  // Les paramètres que le schéma ne décrit pas : jamais cachés, jamais perdus.
  const lignes = Object.keys(courant).filter((k) => !(k in proprietes));
  const nouvelles = (ui.nouvelles[cle] ||= []);
  const zonePaires = document.createElement("div");
  zonePaires.className = "composition-paires";
  for (const nom of lignes) zonePaires.appendChild(lignePaire({ nom, ecrit: true, libelleNom, lire, poser, renommer, contexte, boucle, quand: null }));
  for (const l of nouvelles) zonePaires.appendChild(lignePaire({ nom: l.nom, valeur: l.valeur, ecrit: false, libelleNom, lire, poser, renommer, contexte, boucle, quand: l }));
  bloc.appendChild(zonePaires);

  const actions = document.createElement("div");
  actions.className = "composition-actions-bloc";
  actions.appendChild(
    bouton({
      libelle: "Ajouter un paramètre",
      icone: "plus",
      surClic: () => {
        nouvelles.push({ nom: "", valeur: "" });
        redessiner();
      },
    })
  );
  actions.appendChild(
    lienAction({
      libelle: "Éditer en JSON",
      titre: "Pour ce qu’un formulaire ne sait pas dire.",
      surClic: () => {
        ui.brut[cle] = { actif: true, texte: JSON.stringify(lire(), null, 2), erreur: "" };
        redessiner();
      },
    })
  );
  bloc.appendChild(actions);
  return bloc;
}

/** Un champ adapté au type que le schéma donne au paramètre. */
function champType({ nom, def, requis, aide, cle, ui, lire, poser, contexte, boucle, redessiner }) {
  const libelle = nom + (requis ? " *" : "");
  const brut = lire()[nom];
  const texte = valeurAffichee(brut);
  const estRef = typeof brut === "string" && contientReference(brut);
  const cleMode = `${cle}/${nom}`;
  const enModeRef = !!ui.modeRef[cleMode];
  const liste = Array.isArray(def.enum) ? def.enum.map(String) : null;
  const booleen = def.type === "boolean";
  const aideCourte = aide ? String(aide).slice(0, 140) : "";

  const ecrire = (v) => poser(nom, valeurSaisie(v, def));

  if ((liste || booleen) && !estRef && !enModeRef) {
    const choix = liste
      ? [{ value: "", texte: "— laisser libre —" }, ...liste.map((v) => ({ value: v, texte: v }))]
      : [{ value: "", texte: "— laisser libre —" }, { value: "true", texte: "oui" }, { value: "false", texte: "non" }];
    const wrap = document.createElement("div");
    wrap.className = "composition-champ-ref";
    wrap.appendChild(champListe({ libelle, valeur: texte, choix, aide: aideCourte, surChoix: ecrire }));
    wrap.appendChild(
      lienAction({
        libelle: "Utiliser une référence",
        nomAccessible: `Utiliser une référence pour ${nom}`,
        titre: "Écrire une référence ${…} à la place d’une valeur fixe.",
        surClic: () => {
          ui.modeRef[cleMode] = true;
          redessiner();
        },
      })
    );
    return wrap;
  }

  const objet = def.type === "object" || def.type === "array";
  const champ = objet
    ? champZone({ libelle, valeur: texte, lignes: 3, aide: aideCourte, surSaisie: ecrire, surFocus: (s) => retenir(contexte, s, ecrire, { boucle }) })
    : champTexte({
        libelle,
        valeur: texte,
        aide: aideCourte,
        placeholder: def.type === "number" || def.type === "integer" ? "nombre, ou ${…}" : "",
        mode: def.type === "number" || def.type === "integer" ? "decimal" : "",
        surSaisie: ecrire,
        surFocus: (s) => retenir(contexte, s, ecrire, { boucle }),
      });
  if (!(liste || booleen)) return champ;
  const wrap = document.createElement("div");
  wrap.className = "composition-champ-ref";
  wrap.appendChild(champ);
  wrap.appendChild(
    lienAction({
      libelle: "Choisir dans la liste",
      nomAccessible: `Choisir dans la liste pour ${nom}`,
      surClic: () => {
        ui.modeRef[cleMode] = false;
        redessiner();
      },
    })
  );
  return wrap;
}

/**
 * Une ligne « nom — valeur » : un paramètre que le schéma ne décrit pas, ou un
 * paramètre qu'on est en train d'ajouter. La clé n'entre dans l'objet que
 * lorsque le nom et la valeur sont là.
 */
function lignePaire({ nom, valeur = undefined, ecrit, libelleNom, lire, poser, renommer, contexte, boucle, quand }) {
  const ligne = document.createElement("div");
  ligne.className = "composition-paire";
  let nomEcrit = ecrit ? nom : null;
  let texteValeur = ecrit ? valeurAffichee(lire()[nom]) : valeur || "";
  let nomSaisi = nom;

  const erreur = document.createElement("p");
  erreur.className = "composition-step-erreur";
  erreur.hidden = true;

  const synchroniser = () => {
    const pris = Object.keys(lire());
    if (nomEcrit !== null) {
      if (!nomSaisi.trim()) {
        poser(nomEcrit, undefined);
        nomEcrit = null;
        return;
      }
      if (nomSaisi !== nomEcrit) {
        if (!nomValable(nomSaisi) || pris.includes(nomSaisi)) {
          erreur.textContent = pris.includes(nomSaisi) ? `« ${nomSaisi} » existe déjà.` : "Un nom s’écrit avec des lettres, des chiffres et des soulignés.";
          erreur.hidden = false;
          return;
        }
        renommer(nomEcrit, nomSaisi);
        nomEcrit = nomSaisi;
      }
      erreur.hidden = true;
      if (texteValeur === "") {
        poser(nomEcrit, undefined);
        nomEcrit = null;
      } else {
        poser(nomEcrit, valeurSaisie(texteValeur, null));
      }
      return;
    }
    if (nomSaisi.trim() && texteValeur !== "") {
      if (!nomValable(nomSaisi) || pris.includes(nomSaisi)) {
        erreur.textContent = pris.includes(nomSaisi) ? `« ${nomSaisi} » existe déjà.` : "Un nom s’écrit avec des lettres, des chiffres et des soulignés.";
        erreur.hidden = false;
        return;
      }
      erreur.hidden = true;
      poser(nomSaisi, valeurSaisie(texteValeur, null));
      nomEcrit = nomSaisi;
    }
  };

  const champNom = champTexte({
    libelle: libelleNom,
    valeur: nom,
    surSaisie: (v) => {
      nomSaisi = v;
      if (quand) quand.nom = v;
      synchroniser();
    },
  });
  const champValeur = champTexte({
    libelle: `Valeur de ${nom || "ce paramètre"}`,
    valeur: texteValeur,
    surSaisie: (v) => {
      texteValeur = v;
      if (quand) quand.valeur = v;
      synchroniser();
    },
    surFocus: (s) =>
      retenir(
        contexte,
        s,
        (v) => {
          texteValeur = v;
          synchroniser();
        },
        { boucle }
      ),
  });
  const retirer = bouton({
    libelle: `Retirer le paramètre ${nom || ""}`.trim(),
    icone: "croix",
    iconeSeule: true,
    surClic: () => {
      if (nomEcrit !== null) poser(nomEcrit, undefined);
      nomEcrit = null;
      if (quand && ligne.parentNode) ligne.parentNode.removeChild(ligne);
      else ligne.remove();
    },
  });
  ligne.append(champNom, champValeur, retirer, erreur);
  return ligne;
}
