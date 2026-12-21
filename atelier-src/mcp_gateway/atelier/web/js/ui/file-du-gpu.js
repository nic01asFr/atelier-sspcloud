/**
 * La file d'attente du GPU : qui tient le slot, qui attend, depuis quand.
 *
 * Un seul slot, plusieurs projets. Sans cette vue, une exécution « en
 * attente » ne disait pas de quoi elle dépendait, ni si cela allait durer.
 * Libérer le détenteur est le seul geste proposé : il prive un autre projet du
 * GPU, c'est donc la décision de la personne, jamais d'un agent.
 */

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte !== undefined) n.textContent = texte;
  return n;
}

/** « depuis 30 s », « depuis 4 min », « depuis 1 h 30 min » ; rien si la date est illisible. */
export function depuisLisible(iso, maintenant = Date.now()) {
  if (!iso) return "";
  const debut = Date.parse(String(iso));
  if (Number.isNaN(debut)) return "";
  const s = Math.max(0, Math.round((maintenant - debut) / 1000));
  if (s < 60) return `depuis ${s} s`;
  const minutes = Math.floor(s / 60);
  if (minutes < 60) return `depuis ${minutes} min`;
  const heures = Math.floor(minutes / 60);
  const reste = minutes % 60;
  return `depuis ${heures} h${reste ? " " + reste + " min" : ""}`;
}

/**
 * @param {{file: object[], ressources: object[]}|null} etat  la réponse de `GET /v1/composition-gpu`
 * @param {{libererLeDetenteur?: Function}|null} actions
 * @param {{maintenant?: number, surligner?: string}} options
 */
export function panneauDuGpu(etat, actions, options = {}) {
  const maintenant = options.maintenant ?? Date.now();
  const bloc = el("section", "gpu-file");
  bloc.setAttribute("aria-label", "File du GPU");
  bloc.appendChild(el("h4", "gpu-file-titre", "File du GPU"));
  if (!etat) {
    bloc.appendChild(el("p", "mcp-empty", "Lecture de la file du GPU…"));
    return bloc;
  }
  const file = etat.file || [];
  const tenu = (etat.ressources || []).find((r) => r.genre === "gpu" && r.etat === "tenue");
  const detenteur = file[0]?.detenteur || tenu?.reference || "";
  if (!file.length && !tenu) {
    bloc.appendChild(el("p", "mcp-empty", "Le GPU est libre."));
    return bloc;
  }
  if (detenteur) {
    const externe = file[0]?.externe;
    const service = file[0]?.service;
    const precision = externe ? ", hors de l'Atelier : il ne se libère pas d'ici" : service ? ", un service interactif : le suspendre arrête sa session" : "";
    const qui = el("p", "gpu-file-detenteur", `Tenu par « ${detenteur} »${precision}.`);
    bloc.appendChild(qui);
  }
  if (!file.length) {
    bloc.appendChild(el("p", "agent-section-hint", "Personne n'attend."));
    return bloc;
  }
  const ol = el("ol", "gpu-file-liste");
  for (const entree of file) {
    const li = el("li", "gpu-file-ligne");
    if (options.surligner && entree.run_id === options.surligner) li.classList.add("gpu-file-courante");
    const texte = el("div", "gpu-file-texte");
    texte.appendChild(el("strong", "", entree.projet ? `${entree.position}. « ${entree.projet} »` : `${entree.position}.`));
    const quand = depuisLisible(entree.depuis, maintenant);
    texte.appendChild(
      el("span", "agent-queue-sub", `Étape « ${entree.step_id} »${quand ? " · attend " + quand : ""}`)
    );
    li.appendChild(texte);
    if (actions?.libererLeDetenteur && entree.detenteur && !entree.externe) {
      const b = el("button", "ghost btn-sm", entree.service ? "Suspendre le service" : "Libérer le détenteur");
      b.type = "button";
      b.title = entree.service
        ? `« ${entree.detenteur} » est suspendu, son volume reste : c'est votre décision.`
        : `« ${entree.detenteur} » perd le GPU : c'est votre décision.`;
      b.addEventListener("click", () =>
        actions.libererLeDetenteur({ id: entree.run_id }, entree.detenteur, entree.service ? { service: true } : undefined)
      );
      li.appendChild(b);
    }
    ol.appendChild(li);
  }
  bloc.appendChild(ol);
  return bloc;
}
