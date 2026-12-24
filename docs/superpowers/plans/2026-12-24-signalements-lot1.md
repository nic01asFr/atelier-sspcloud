# Signalements, lot 1 : signaler et suivre — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un agent, ou la personne, signale un défaut de l'Atelier ou demande une évolution en un appel ; l'Atelier en tient une fiche par problème, que la personne lit et écarte depuis le suivi.

**Architecture:** Un registre de fiches JSON (`mcp_gateway/atelier/signalements/`), sans dépendance au service. Quatre commandes du catalogue s'en servent. Le profil `code` reçoit `atelier_signaler` ; la règle qui l'accorde d'avance s'écrit là où sont déjà celles des connecteurs choisis, dans `.claude/settings.local.json` du projet, donc sur toutes les surfaces.

**Tech Stack:** Python 3.11, FastAPI, pytest ; JavaScript sans dépendance. Rien de nouveau.

**Spec:** [`2026-12-24-signalements-design.md`](../specs/2026-12-24-signalements-design.md), §4.1, §4.2 et la dernière ligne de §4.6. Tri, correction, publication et réponse à l'auteur (lots 2 à 4) sont hors périmètre.

## Global Constraints

- `genre` vaut `bug` ou `evolution`. Requis : `genre`, `resume`, `attendu`, `obtenu`. Facultatifs : `contexte`, `outil`, `bloquant`.
- Une fiche : `~/work/.atelier-etat/signalements/sg-<AAAAMMJJ>-<8 hex>.json`, écrite de façon atomique.
- Dix signalements par conversation et par jour. La personne n'est pas limitée.
- Accord d'avance : la règle `mcp__atelier__atelier_signaler`, et elle seule ; jamais `mcp__atelier`.
- Les secrets connus et les motifs de jetons sont retirés avant l'écriture. Le journal ne garde ni l'attendu, ni l'obtenu, ni le contexte.
- Interface : variables existantes, texte ≥ 14 px, cibles ≥ 44 px (32 px dans l'arbre, dense), jamais la couleur seule, tout au clavier.
- Français, commits à l'infinitif, pas d'emoji. Aucun nom de produit tiers interne dans le code ni les commits.
- Fichiers protégés touchés : `commandes/profils.py`, `tests/test_profils_acces.py`, `tests/test_profils_surfaces.py`. La personne fusionne ce lot.

## Écarts à la conception, décidés ici

- `atelier_signalements` (lire) vient dès ce lot : le suivi exige un projet de l'Atelier désigné, et il n'y en a pas aujourd'hui ; sans elle, rien ne serait lisible.
- `atelier_signalement_ecarter` et `_rouvrir` aussi : sans tri, la personne doit pouvoir vider la liste, et « Annuler » a besoin d'un inverse.
- Le contournement rendu à l'auteur attend le lot 2, qui le produit. D'ici là, une fiche écartée rend son motif.

## Review Focus

1. **Une conversation sans projet** : elle doit pouvoir signaler, sans projet noté (Task 3).
2. **Un secret collé dans un message d'erreur** : absent de la fiche, du journal et de la réponse (Task 2).
3. **Deux outils différents, même phrase** (« X ne répond pas ») : deux fiches (Task 1).
4. **Une trace d'erreur très longue** : acceptée et coupée, jamais refusée (Task 1).
5. **Un fichier de fiche abîmé** : ignoré, les autres restent lisibles et on peut encore signaler (Task 1).

---

### Task 1: Le registre des fiches

**Files:**
- Create: `atelier-src/mcp_gateway/atelier/signalements/__init__.py` (réexporte), `.../signalements/fiches.py`
- Test: `atelier-src/tests/test_signalements_fiches.py`

**Interfaces — Produces:**
- `GENRES = ("bug", "evolution")`, `NOUVELLE = "nouvelle"`, `ECARTEE = "ecartee"`, `ETATS = (NOUVELLE, ECARTEE)`, `class ErreurDeSignalement(ValueError)`
- `@dataclass Fiche` : `id, genre, resume, attendu, obtenu, contexte, outil, bloquant, etat, motif, empreinte, creee_le, modifiee_le, total, occurrences: list[dict]`, méthode `to_dict()`
- `RegistreDesSignalements(dossier: Path)` : `signaler(*, genre, resume, attendu, obtenu, contexte="", outil="", bloquant=False, acteur="", projet="", conversation="", commit="") -> tuple[Fiche, bool]` (vrai si la fiche est neuve) ; `lire(id) -> Fiche | None` ; `lister(*, etat="", genre="") -> list[Fiche]` (bloquantes d'abord, puis plus récentes) ; `ecarter(id, motif) -> Fiche` ; `rouvrir(id) -> Fiche`
- `empreinte_du_probleme(genre, outil, obtenu) -> str` ; `dossier_des_signalements(work_dir) -> Path` ; `commit_en_service() -> str` (`ATELIER_COMMIT`, sinon `/opt/atelier/VERSION`, sinon vide)

Règles : l'empreinte ignore casse, accents, nombres, identifiants hexadécimaux et chemins. Regroupement : même genre, et (même empreinte, ou bien fiche non écartée, même outil, et résumés faits des mêmes mots ; `sont_proches` de `a_valider.py`, prévu d'abord, fondait « exporter en zip » et « exporter en pdf »). Une fiche écartée ne reprend que la même empreinte et reste écartée. Bornes : résumé 200, autres textes 2000, coupés avec « … ». Vingt occurrences détaillées gardées, `total` compte tout. `signaler`, `ecarter` et `rouvrir` sous un seul verrou.

- [ ] **Step 1: Tests**

```python
def test_un_signalement_ouvre_une_fiche(registre):            # neuve, id ^sg-\d{8}-[0-9a-f]{8}$, etat nouvelle, total 1, relue à l'identique
def test_la_meme_erreur_au_detail_pres_compte_une_occurrence(registre):
    # "Erreur 502 sur /home/a/x (id 3f9a2b1c)" puis "erreur 504 sur /home/b/y (id 77ab01cd)" : 1 fiche, total 2
def test_des_resumes_proches_sur_le_meme_outil_se_regroupent(registre)
def test_deux_outils_differents_font_deux_fiches(registre)    # même résumé, outil différent
def test_un_bug_et_une_evolution_ne_se_melangent_pas(registre)
def test_un_texte_trop_long_est_coupe_pas_refuse(registre)    # 50 000 caractères : len <= 2010, coupé au milieu, la fin (l'erreur) est gardée
def test_un_genre_inconnu_ou_un_texte_vide_est_refuse(registre)
def test_un_fichier_abime_n_empeche_rien(registre)            # sg-…json = "{" : lister() rend les autres, signaler() marche
def test_une_fiche_ecartee_ne_reprend_que_la_meme_erreur(registre)
def test_bloquant_reste_vrai_une_fois_dit_et_passe_devant(registre)
def test_vingt_occurrences_gardees_toutes_comptees(registre)  # 25 : len 20, total 25
def test_deux_depots_simultanes_font_une_fiche(registre)      # 8 fils : 1 fiche, total 8
def test_un_identifiant_forge_ne_sort_pas_du_dossier(registre) # "../../x" : lire -> None, ecarter -> ErreurDeSignalement
```

- [ ] **Step 2:** `python -m pytest -q -p no:cacheprovider tests/test_signalements_fiches.py` : échoue (module absent)
- [ ] **Step 3:** Écrire `fiches.py`
- [ ] **Step 4:** Même commande : tout passe
- [ ] **Step 5: Commit** — « Tenir une fiche par problème signalé sur l'Atelier »

### Task 2: Les commandes, et la phrase quand une commande plante

**Files:**
- Create: `atelier-src/mcp_gateway/atelier/commandes/signalements.py`
- Modify: `commandes/__init__.py` (`enregistrer`, après `inscrire_le_suivi`), `commandes/catalogue.py` (branche `except Exception` de `executer`)
- Test: `atelier-src/tests/test_commandes_signalements.py`

**Interfaces:**
- Consumes: Task 1 ; `filtre_pour(settings)` de `filtre_transcripts.py` ; `Journal.lire`
- Produces: `inscrire_les_signalements(app, catalogue)`, qui pose `app.state.signalements` ; `SIGNALER = "atelier_signaler"` ; `PAR_JOUR = 10`

| Commande | Classe | Inverse | Arguments |
|---|---|---|---|
| `atelier_signaler` | réversible | `atelier_signalement_ecarter` | ceux des contraintes, plus `projet` facultatif |
| `atelier_signalements` | lecture | | `etat` (défaut `nouvelle`, `toutes`), `genre`, `id` (une fiche avec ses occurrences) |
| `atelier_signalement_ecarter` | réversible | `atelier_signalement_rouvrir` | `id`, `motif` |
| `atelier_signalement_rouvrir` | réversible | `atelier_signalement_ecarter` | `id` |

`atelier_signaler` rend `{signalement, deja_connu, occurrences, etat, message}`, plus `motif` si la fiche est écartée. L'inverse n'est proposé que pour une fiche neuve. Conversation prise de `ctx.acteur` (`conversation:<id>`), projet pris de l'argument (cadré par le profil), sinon de la fiche de la conversation. Quota lu au journal : commandes faites ce jour par cet acteur.
La phrase, ajoutée à la charge sous la clé `a_signaler` quand une commande **lève une exception imprévue** (jamais sur un refus, jamais pour `atelier_signaler`) : « L'Atelier a planté, ce n'est pas ta faute : signale-le avec atelier_signaler (genre bug, outil <nom>), puis continue autrement. »

- [ ] **Step 1: Tests** (fixture `atelier`)

```python
def test_un_agent_signale_et_reprend(atelier)                 # FAIT, fiche avec conversation et projet, inverse dans la carte
def test_la_deuxieme_fois_est_deja_connue(atelier)            # deja_connu True, occurrences 2, pas d'« Annuler »
def test_le_onzieme_signalement_du_jour_est_refuse(atelier)   # REFUSE ; une autre conversation et la personne passent
def test_un_secret_ne_reste_nulle_part(atelier)               # valeur de secrets_dir : absente du fichier, du journal et de la réponse
def test_le_journal_ne_garde_pas_les_textes(atelier)          # ni attendu ni obtenu ; genre et outil y sont
def test_ecarter_puis_annuler_rouvre(atelier)                 # par atelier_annuler
def test_une_commande_qui_plante_invite_a_signaler(atelier)   # "a_signaler" présent ; absent sur un Refus
```

- [ ] **Step 2:** `python -m pytest -q -p no:cacheprovider tests/test_commandes_signalements.py` : échoue
- [ ] **Step 3:** Écrire les commandes, l'inscription, la phrase
- [ ] **Step 4:** Même commande, plus `tests/test_commandes_catalogue.py` : tout passe
- [ ] **Step 5: Commit** — « Signaler un défaut ou une évolution de l'Atelier par une commande »

### Task 3: Tout agent peut signaler, sans demander

**Files:**
- Modify: `commandes/profils.py` (`OUTILS_DU_PROFIL_CODE`, `INSTRUCTIONS_CODE`, `message_hors_profil`, `cadrer_les_arguments`), `mcp_sync.py` (`lier_le_projet`, `autoriser_d_avance_dans_les_reglages_du_dossier`)
- Test: `tests/test_profils_acces.py`, `tests/test_profils_surfaces.py`, `tests/test_commandes_connecteurs.py`

**Interfaces — Produces:** `profils.OUTILS_SANS_PROJET = frozenset({"atelier_signaler"})` ; `mcp_sync.REGLE_DE_SIGNALER = "mcp__atelier__atelier_signaler"`

`cadrer_les_arguments` : pour un outil de `OUTILS_SANS_PROJET`, un projet qu'on ne peut pas établir vaut `""` au lieu d'un refus ; un projet demandé qui n'est pas celui de la conversation reste refusé. La règle s'écrit pour tout dossier de profil `code`, hérité du pool ou non ; l'Assistant a déjà `mcp__atelier`.

- [ ] **Step 1: Tests**

```python
# test_profils_acces.py : "atelier_signaler" entre dans OUTILS_CODE ; puis
def test_une_conversation_sans_projet_peut_signaler(atelier)          # fiche créée, projet ""
def test_les_autres_outils_exigent_toujours_un_projet(atelier)        # atelier_artefacts : refus inchangé
def test_un_agent_ne_signale_pas_au_nom_d_un_autre_projet(atelier)    # projet "autre" : refus
# test_commandes_connecteurs.py
def test_signaler_est_accorde_d_avance_dans_tout_projet(atelier)      # règle présente une fois, "mcp__atelier" absente, stable à la 2e liaison, présente après changement de connecteurs
```
Deux tests existants comparent toute la liste `allow` : ils admettent cette règle, nommée par la constante, et rien d'autre.

- [ ] **Step 2:** Les lancer : échec
- [ ] **Step 3:** Écrire
- [ ] **Step 4:** Les trois fichiers, plus `test_conformite_configuration.py`, `test_contexte_surfaces.py`, `test_assistant.py` : passent
- [ ] **Step 5: Commit** — « Donner à tout agent le droit de signaler, sans accord à demander »

### Task 4: Le suivi montre les fiches, la personne signale

**Files:**
- Modify: `commandes/suivi_atelier.py` (clé `signalements`), `web/js/views/suivi-atelier.js`, `web/js/views/code-tree.js` (passe l'ouverture de fenêtre), `web/css/app.css`, `web/js/ui/etapes.js`, `web/js/views/journal.js` (libellés)
- Create: `web/js/ui/signaler.js` : `champsDuSignalement()`, `signalementDepuis(data) -> {args} | {refus}`
- Test: `tests/test_suivi_atelier.py`, `tests/js/suivi-atelier.suite.mjs`, `tests/js/signaler.suite.mjs`

**Interfaces:**
- Consumes: `app.state.signalements` (Task 2)
- Produces: `suivi.charge["signalements"] = {"nouvelles": int, "liste": [{id, genre, resume, outil, bloquant, total, creee_le}]}` (douze au plus) ; `creerSuivi({actions, rerender, ouvrirFenetre})`

À l'écran, au-dessus des défauts : « Signalements (n) », chaque fiche avec son genre en toutes lettres, « bloquant » écrit, « vu n fois » au-delà d'une, et un bouton « Écarter » qui demande le motif. Un bouton « Signaler un problème » toujours là, même quand le suivi n'a rien. Après un envoi, le suivi se relit.

- [ ] **Step 1: Tests** — Python : la liste et le compte ; JavaScript : textes affichés, fiche vide, envoi (`atelier_signaler` avec ses arguments), « Écarter » (`atelier_signalement_ecarter` avec motif), relecture, champ manquant refusé sans appel
- [ ] **Step 2:** Les lancer : échec
- [ ] **Step 3:** Écrire
- [ ] **Step 4:** `python -m pytest -q -p no:cacheprovider tests/test_suivi_atelier.py tests/test_interface_js.py tests/test_filet_js.py` : passe
- [ ] **Step 5: Commit** — « Montrer les signalements dans le suivi de l'Atelier »

### Task 5: Documenter et éprouver de bout en bout

**Files:** Modify `CHANGELOG.md`, `docs/fonctionnalites.md` (§3 : 14 outils ; §5 : quatre commandes ; §6 : le stockage), la conception (état du lot 1)

- [ ] **Step 1:** Écrire la documentation ; `node scripts/verifier-liens.mjs` : 0 lien cassé
- [ ] **Step 2:** Sur un Atelier isolé (`--fake`, profil jetable) : signaler deux fois par la vraie porte `/mcp` en profil `code`, lire la fiche, l'écarter, relancer le service et la relire ; ouvrir le suivi dans un navigateur
- [ ] **Step 3:** Suite complète, en parts parallèles : aucun échec que la base n'a pas
- [ ] **Step 4: Commit** — « Documenter les signalements »
