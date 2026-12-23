/**
 * Demander ou executer, outil par outil : la fiche d'un connecteur et le formulaire d'un profil.
 *
 * Ne fait que dessiner : les donnees et les gestes viennent de l'appelant, tout
 * texte venu des donnees est pose en `textContent`.
 */

const VALEURS = [["", ""], ["libre", "Sans demander"], ["demander", "Demander"]];

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

/** Le choix a trois valeurs ; `defaut` nomme ce que vaut « rien de regle ». */
export function selectDAutorisation({ valeur = "", defaut, etiquette, onChoix, doc = document }) {
  const select = el(doc, "select", "autorisation-choix");
  select.setAttribute("aria-label", `${etiquette} : demander ou exécuter`);
  for (const [v, texte] of VALEURS) {
    const option = el(doc, "option", "", v ? texte : defaut);
    option.value = v;
    if (v === valeur) option.selected = true;
    select.appendChild(option);
  }
  select.value = valeur;
  select.addEventListener("change", () => onChoix(select.value));
  return select;
}

function ligne(doc, nom, detail, select) {
  const l = el(doc, "div", "autorisation-ligne");
  const texte = el(doc, "span", "autorisation-nom", nom);
  if (detail) texte.appendChild(el(doc, "span", "autorisation-detail", ` · ${detail}`));
  l.appendChild(texte);
  l.appendChild(select);
  return l;
}

/**
 * La section « Demander ou exécuter » d'un connecteur.
 * @param {object} p
 * @param {string} p.service
 * @param {{ name: string, short?: string, label?: string }[]} p.outils
 * @param {Record<string, string>} [p.reglages] par nom court ; « » pour tout le service
 * @param {string[]} [p.lectures] les outils que le service déclare en lecture seule
 * @param {(outil: string, valeur: string) => void} p.regler
 * @param {() => void} p.rendreLibres
 */
export function sectionDuConnecteur({ service, outils, reglages = {}, lectures = [], regler, rendreLibres, doc = document }) {
  const sec = el(doc, "section", "agent-section autorisations");
  sec.appendChild(el(doc, "h3", "connectors-sub", "Demander ou exécuter"));
  sec.appendChild(
    el(doc, "p", "reglages-aide", "Sans réglage, un agent demande avant chaque appel. Ceci vaut pour les agents lancés ; un profil peut le préciser."),
  );
  sec.appendChild(
    ligne(doc, "Tout le service", "", selectDAutorisation({
      valeur: reglages[""] || "",
      defaut: "Par défaut : demander",
      etiquette: `Tout le service ${service}`,
      onChoix: (v) => regler("", v),
      doc,
    })),
  );

  const aLiberer = lectures.filter((nom) => reglages[nom] !== "libre");
  if (aLiberer.length) {
    const b = el(doc, "button", "ghost", `Exécuter sans demander les outils en lecture seule (${aLiberer.length})`);
    b.type = "button";
    b.addEventListener("click", () => rendreLibres());
    sec.appendChild(b);
  }

  if (outils.length) {
    const bloc = el(doc, "details", "autorisations-outils");
    bloc.appendChild(el(doc, "summary", "", `Outil par outil (${outils.length})`));
    for (const t of outils) {
      const court = t.short || t.name;
      const nom = t.label || court;
      bloc.appendChild(
        ligne(doc, nom, lectures.includes(court) ? "lecture seule déclarée" : "", selectDAutorisation({
          valeur: reglages[court] || "",
          defaut: "Comme le service",
          etiquette: nom,
          onChoix: (v) => regler(court, v),
          doc,
        })),
      );
    }
    sec.appendChild(bloc);
  }
  return sec;
}
