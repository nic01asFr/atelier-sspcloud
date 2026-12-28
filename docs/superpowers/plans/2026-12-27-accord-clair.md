# Accord clair (lot AP0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** un aperçu engageant ne s'exécute plus que sur le bouton « Oui » ou sur un « oui » écrit et clair, donné pour lui.

**Usage fluide** (demandé par Nicolas le 27/12) : quand plusieurs aperçus attendent, « oui les deux », « oui les trois », « lance tout » valent pour
tous, si le nombre dit est le bon. Un « oui » nu fait toujours reposer la question.

**Architecture:** aujourd'hui le catalogue regarde seulement si la personne a écrit après l'aperçu. On garde ce chemin, mais chaque message de la personne est jugé **à son arrivée** : une fonction pure dit si c'est un « oui » clair, et le catalogue inscrit le verdict sur les jetons en attente de cette conversation. Le jeton passé par le modèle ne vaut que si son verdict est « oui ».

**Tech Stack:** Python 3.11+, FastAPI, pytest. Aucune dépendance nouvelle, aucun appel à un modèle.

**Spec:** `docs/superpowers/specs/2026-12-27-assistants-de-projet-design.md`, §6 et §10 (AP0).

## Global Constraints

- Le bouton « Oui » (`Catalogue.confirmer`, contexte interface) vaut toujours accord pour son aperçu, même écarté ou déjà commenté.
- Un message d'agent, de la clé du propriétaire, de `atelier_envoyer` ou de `[Atelier]` ne vaut jamais accord.
- Le texte des messages n'est ni conservé ni journalisé par ce lot.
- Dans le doute, la question revient : jamais d'exécution sur une réponse ambiguë.
- Hors champ, inchangé : client distant, conversation inconnue de l'Atelier, commandes réservées, durée du jeton (600 s).
- L'accord dit à la voix n'est pas dans ce lot : `atelier_envoyer` ne note rien, donc une phrase dite n'accorde rien.
- `messages_humains.py`, `assistant.py` et `tests/test_profils_acces.py` sont protégés (`zones.json`) : branche `accord-clair` (pas `agent/*`), fusion par Nicolas seul.
- Code et messages en français, accents complets, sans emoji ; aucun test relâché ou ignoré.

## Review Focus

1. « oui » puis, aussitôt, « attends » avant que l'agent agisse : rien ne part (tâche 2).
2. Deux aperçus, « oui » ambigu, puis clic sur l'un : le vieux « oui » ne doit pas valider l'autre (tâche 2).
3. Aperçu corrigé (« plutôt dans Lyon »), nouvel aperçu, « oui » : seul le nouveau vaut (tâche 2).
4. L'agent redemande deux fois le même aperçu dans un tour : « oui » suffit, et n'exécute qu'une fois (tâche 2).
5. « oui » accompagné d'une pièce jointe, ou pièce jointe sans texte : le texte seul décide ; sans texte, pas d'accord (tâche 3).

Limite connue : un « oui » qui répond à une autre question de l'agent, posée après le seul aperçu en attente, vaut accord. L'écran ne permet pas de les distinguer.

---

### Task 1: Reconnaître un « oui » clair

**Files:**
- Create: `atelier-src/mcp_gateway/atelier/accord_ecrit.py`
- Test: `atelier-src/tests/test_accord_ecrit.py`

**Interfaces:**
- Produces: `accord_clair(texte: str) -> int` : 0, pas un accord ; 1, un « oui » ; 2 à 5, un « oui » pour ce nombre exact ; `TOUS` (-1), pour tous

- [ ] **Step 1: Write the failing test**

```python
import pytest

from mcp_gateway.atelier.accord_ecrit import accord_clair


@pytest.mark.parametrize("texte", [
    "oui", "Oui !", "OUI.", "oui oui", "oui, vas-y", "Vas-y", "vasy", "ok", "Ok, vas-y", "d'accord", "d’accord",
    "oui merci", "oui, lance-le", "Lance-le", "Lance l'agent", "je valide", "oui je confirme", "oui c'est bon",
    "ok pour moi", "yes", "go", "Oui, s'il te plaît", "oui tu peux", "fais-le",
])
def test_un_oui_clair(texte: str) -> None:
    assert accord_clair(texte) == 1


@pytest.mark.parametrize("texte", [
    "", "attends", "non", "stop", "annule", "oui mais pas maintenant", "Oui\nmais attends", "oui et non", "oui ?",
    "tu en penses quoi ?", "ok et combien de temps", "ok merci", "d'accord merci", "merci", "c'est bon",
    "c'est bon merci", "parfait", "oui, mais sans la toiture", "oui pour Lyon", "oui 2",
    "oui, en mode plan", "oui demain", "oui j'ai vu", "ok je regarde", "ne lance pas", "non lance pas",
    "lance plutôt l'autre", "pas d'accord", "je ne valide pas", "surtout pas", "si tu veux", "peut-être",
    "oui " * 9,
])
def test_le_reste_n_est_pas_un_accord(texte: str) -> None:
    assert accord_clair(texte) == 0


@pytest.mark.parametrize("texte, attendu", [
    ("oui les deux", 2), ("ok pour les deux", 2), ("lance les trois", 3), ("oui aux 2", 2), ("oui tous", TOUS),
    ("lance tout", TOUS), ("oui à toutes", TOUS), ("oui les deux mais pas ce soir", 0), ("les deux", 0), ("tous", 0),
    ("oui les deux ou les trois", 0), ("lance les deux premiers", 0),
])
def test_un_oui_pour_plusieurs(texte: str, attendu: int) -> None:
    assert accord_clair(texte) == attendu
```

- [ ] **Step 2: Run test to verify it fails**

Run (dans `atelier-src`) : `python -m pytest -q -p no:cacheprovider tests/test_accord_ecrit.py`
Expected: FAIL, `ModuleNotFoundError: mcp_gateway.atelier.accord_ecrit`

- [ ] **Step 3: Implement `accord_clair(texte: str) -> bool`**

Liste fermée, message entier : tout mot inconnu fait refuser. Règle, essayée sur les phrases ci-dessus :
- un « ? » refuse ; minuscules, accents retirés, mots = suites de lettres ou chiffres ; 1 à 8 mots ;
- `FORTS` : oui, ouais, yes, go, vas y, vasy, allez y, allons y, bien sur, lance, lancez, valide, confirme, fais le ;
- `SIMPLES` : ok, okay, d accord, ca me convient, ca me va, ca marche ;
- `LIANTS` : je tu peux lancer c est bon bien tres parfait super pour moi stp svp s il te vous plait l le la les agent alors voila ;
- accord si le message contient au moins un `FORTS` ou `SIMPLES`, et que le reste n'est fait que de `LIANTS`, plus « merci » seulement avec un `FORTS`.

Un groupe au plus : (les | aux | pour les) + (deux à cinq | 2 à 5), ou tout, tous, toutes, à tous, à toutes. Deux groupes refusent.

La docstring dit pourquoi : « c'est bon merci » et « ok merci » servent aussi à clore ou à refuser.

- [ ] **Step 4: Run test to verify it passes**

Run: la même commande. Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add atelier-src/mcp_gateway/atelier/accord_ecrit.py atelier-src/tests/test_accord_ecrit.py
git commit -m "Reconnaître un « oui » écrit clair, par liste fermée"
```

### Task 2: Le verdict sur l'aperçu

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/commandes/catalogue.py` (`_Jeton`, `_emettre_jeton`, `_accord_manquant`, descriptions de `confirmation` et note de l'aperçu)
- Test: `atelier-src/tests/test_commandes_catalogue.py` (section « D-02 »)

**Interfaces:**
- Consumes: `accord_clair(texte: str) -> bool`
- Produces: `Catalogue.entendre_la_personne(conversation: str, texte: str) -> None` ; `_Jeton.reponse: str` parmi `""`, `"autre"`, `"plusieurs"`, `"oui"` ; `_Jeton.ecarte: bool = False`

- [ ] **Step 1: Write the failing tests**

Deux aides, puis les cas. `test_apres_un_message_de_la_personne_le_jeton_vaut` devient `test_un_oui_clair_vaut` : son message était sans texte, ce que la règle nouvelle refuse.

```python
def _apercu(catalogue, valeur, conv="c1"):
    r = _executer(catalogue.executer("atelier_essai_engageant", {"valeur": valeur}, _modele(f"conversation:{conv}")))
    return r.charge["confirmation"]


def _passer(catalogue, valeur, jeton, conv="c1"):
    return _executer(catalogue.executer(
        "atelier_essai_engageant", {"valeur": valeur, "confirmation": jeton}, _modele(f"conversation:{conv}")))


def test_un_oui_clair_vaut(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    jeton = _apercu(catalogue, 5)
    catalogue.entendre_la_personne("c1", "oui, vas-y")
    assert _passer(catalogue, 5, jeton).statut == FAIT and engageant.appels == [{"valeur": 5}]


@pytest.mark.parametrize("texte", ["attends", "oui mais pas maintenant", "combien de temps ?", ""])
def test_une_autre_reponse_ne_lance_rien(tmp_path, texte):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    jeton = _apercu(catalogue, 5)
    catalogue.entendre_la_personne("c1", texte)
    refus = _passer(catalogue, 5, jeton)
    assert refus.statut == REFUSE and engageant.appels == []
    assert "pas un « oui » clair" in refus.charge["erreur"] and "Rien n'a été fait" in refus.charge["erreur"]


def test_une_question_puis_oui(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    jeton = _apercu(catalogue, 5)
    catalogue.entendre_la_personne("c1", "combien de temps ?")
    catalogue.entendre_la_personne("c1", "oui")
    assert _passer(catalogue, 5, jeton).statut == FAIT


def test_attends_apres_oui_retire_l_accord(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    jeton = _apercu(catalogue, 5)
    catalogue.entendre_la_personne("c1", "oui")
    catalogue.entendre_la_personne("c1", "attends")
    assert _passer(catalogue, 5, jeton).statut == REFUSE and engageant.appels == []


def test_deux_apercus_font_reposer_la_question_meme_apres_un_clic(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    un, deux = _apercu(catalogue, 1), _apercu(catalogue, 2)
    catalogue.entendre_la_personne("c1", "oui")
    refus = _passer(catalogue, 1, un)
    assert refus.statut == REFUSE and "plusieurs aperçus" in refus.charge["erreur"]
    assert _executer(catalogue.confirmer(un, contexte_interface())).statut == FAIT
    assert _passer(catalogue, 2, deux).statut == REFUSE
    assert engageant.appels == [{"valeur": 1}]


def test_apres_une_correction_seul_le_nouvel_apercu_vaut(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    ancien = _apercu(catalogue, 1)
    catalogue.entendre_la_personne("c1", "plutôt 2")
    nouveau = _apercu(catalogue, 2)
    catalogue.entendre_la_personne("c1", "oui")
    refus = _passer(catalogue, 1, ancien)
    assert refus.statut == REFUSE and "aperçu plus récent" in refus.charge["erreur"]
    assert _passer(catalogue, 2, nouveau).statut == FAIT and engageant.appels == [{"valeur": 2}]


def test_le_meme_apercu_redemande_compte_pour_un(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    premier, second = _apercu(catalogue, 5), _apercu(catalogue, 5)
    catalogue.entendre_la_personne("c1", "oui")
    assert _passer(catalogue, 5, second).statut == FAIT
    assert _passer(catalogue, 5, premier).statut == REFUSE and engageant.appels == [{"valeur": 5}]


@pytest.mark.parametrize("texte, partent", [("oui les deux", True), ("lance tout", True), ("oui les trois", False)])
def test_un_oui_pour_plusieurs_compte_juste(tmp_path, texte, partent):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    un, deux = _apercu(catalogue, 1), _apercu(catalogue, 2)
    catalogue.entendre_la_personne("c1", texte)
    statuts = {_passer(catalogue, 1, un).statut, _passer(catalogue, 2, deux).statut}
    assert statuts == ({FAIT} if partent else {REFUSE}) and len(engageant.appels) == (2 if partent else 0)


def test_le_oui_ne_vaut_que_dans_sa_conversation(tmp_path):
    catalogue, engageant = _catalogue_gardé(tmp_path)
    jeton = _apercu(catalogue, 5)
    catalogue.entendre_la_personne("c2", "oui")
    assert _passer(catalogue, 5, jeton).statut == REFUSE and engageant.appels == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest -q -p no:cacheprovider tests/test_commandes_catalogue.py -k "oui or reponse or apercu or question or attends or correction"`
Expected: FAIL, `AttributeError: 'Catalogue' object has no attribute 'entendre_la_personne'`

- [ ] **Step 3: Implement the verdict in `catalogue.py`**

- `_emettre_jeton` : avant d'ajouter, `ecarte = True` sur les jetons du même acteur dont `reponse != ""` ou dont l'`empreinte` est la même.
- `entendre_la_personne` : sous `_verrou`, jetons non expirés de `conversation:<conversation>` et non écartés. Verdict 0 : tous reçoivent `"autre"`. Verdict 1 : un seul candidat reçoit `"oui"`, plusieurs reçoivent `"plusieurs"`. Verdict `TOUS`, ou égal au nombre de candidats : tous reçoivent `"oui"`. Autre nombre : `"plusieurs"`. Aucun texte gardé.
- `_accord_manquant` : mêmes exemptions qu'aujourd'hui. Jeton absent ou d'un autre acteur : `""` (le refus du jeton l'explique déjà). Il ne lit plus `suivi.dernier`. Écarté, puis `reponse` décident du motif :
  - écarté : « un aperçu plus récent a été montré : c'est lui que la personne a sous les yeux. Rien n'a été fait. »
  - `""` : le texte actuel ;
  - `"autre"` : « la réponse de la personne n'est pas un « oui » clair : réponds-lui, refais un aperçu si elle demande un changement, puis redemande son accord. Elle peut aussi cliquer « Oui » sur la carte. Rien n'a été fait. »
  - `"plusieurs"` : « plusieurs aperçus attendent et son « oui » n'en désigne aucun : demande-lui lesquels. Elle peut répondre « oui les deux », « oui tous », ou cliquer « Oui » sur chaque carte voulue. Rien n'a été fait. »
- Description de `confirmation` et `note` de l'aperçu : « après un « oui » clair de la personne ».

- [ ] **Step 4: Run the whole file**

Run: `python -m pytest -q -p no:cacheprovider tests/test_commandes_catalogue.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add atelier-src/mcp_gateway/atelier/commandes/catalogue.py atelier-src/tests/test_commandes_catalogue.py
git commit -m "Un aperçu ne part que sur un « oui » clair donné pour lui seul"
```

### Task 3: Brancher les messages de la personne

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/messages_humains.py` (protégé)
- Modify: `atelier-src/mcp_gateway/atelier/api.py` (les trois appels à `messages_humains.noter` : `/messages`, `/envois`, `/events`)
- Modify: `atelier-src/mcp_gateway/atelier/commandes/__init__.py` (après `catalogue.messages_humains = …`)
- Test: `atelier-src/tests/test_profils_acces.py` (protégé), après `test_le_message_ecrit_dans_l_interface_par_le_flux_compte_aussi`

**Interfaces:**
- Consumes: `Catalogue.entendre_la_personne(conversation, texte)`
- Produces: `MessagesHumains.noter(session_id: str, texte: str = "", quand: float | None = None) -> None` ; `MessagesHumains.a_la_reponse: Callable[[str, str], None] | None = None`

- [ ] **Step 1: Write the failing tests**

Dans `test_profils_acces.py`, avec un espion posé sur `app.state.messages_humains.a_la_reponse` :

```python
def _en_tetes_de_la_personne(atelier) -> dict[str, str]:
    from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME

    sid = atelier.app.state.auth.ouvrir_session()
    return {"Cookie": f"{COOKIE_NAME}={sid}", "X-Atelier-Interface": "1", "Origin": ATELIER}


@pytest.mark.parametrize("route", ["messages", "envois"])
def test_le_catalogue_entend_la_personne_et_elle_seule(atelier: TestClient, route: str) -> None:
    conv, entendus = conversation(atelier, "demo"), []
    atelier.app.state.messages_humains.a_la_reponse = lambda c, t: entendus.append((c, t))
    adresse = f"/v1/sessions/{conv}/{route}"
    assert atelier.post(adresse, json={"message": "oui"}, headers=porteur(atelier)).status_code == 200
    assert entendus == [], "la clé du propriétaire n'est pas la personne"
    assert atelier.post(adresse, json={"message": "oui"}, headers=_en_tetes_de_la_personne(atelier)).status_code == 200
    assert entendus == [(conv, "oui")]


def test_le_catalogue_est_branche_au_demarrage(atelier: TestClient) -> None:
    app = atelier.app
    assert app.state.messages_humains.a_la_reponse == app.state.commandes.entendre_la_personne
```

Compléter le test existant du flux (`/events`) par le même espion : `entendus == [(conv, "bonjour")]`.
Ajouter à `test_commandes_catalogue.py` : un message dont `noter` lève dans `a_la_reponse` n'empêche pas l'envoi (`noter` ne propage rien) et n'accorde rien ; un message noté sans texte (pièce jointe seule) donne `reponse == "autre"`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest -q -p no:cacheprovider tests/test_profils_acces.py -k "entend or branche or flux"`
Expected: FAIL (`a_la_reponse` n'est jamais appelé)

- [ ] **Step 3: Implement**

- `noter` écrit l'instant comme aujourd'hui, puis appelle `a_la_reponse(session_id, texte)` s'il est posé ; une exception est journalisée sans le texte, jamais propagée.
- `api.py` : passer `body.message` (deux routes) et `message or ""` (`/events`). L'appel reste **avant** `store.send` / `store.envoyer` : l'agent ne peut pas agir avant le verdict.
- `/envois` et `/events` : noter **après** le contrôle du doublon (`_envois_recus.premier`), pour qu'une reconnexion ne rejoue pas un vieux « oui ». Déjà vrai pour `/envois`.
- `commandes/__init__.py` : `catalogue.messages_humains.a_la_reponse = catalogue.entendre_la_personne` quand il n'est pas `None`.

Pour `/events`, ajouter le test : le même `envoi` rejoué rend 409 et `entendus` ne contient qu'une entrée.

- [ ] **Step 4: Run tests to verify they pass**

Run, en même temps : `python -m pytest -q -p no:cacheprovider tests/test_profils_acces.py` et `python -m pytest -q -p no:cacheprovider tests/test_commandes_catalogue.py tests/test_accord_ecrit.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add atelier-src/mcp_gateway/atelier/messages_humains.py atelier-src/mcp_gateway/atelier/api.py atelier-src/mcp_gateway/atelier/commandes/__init__.py atelier-src/tests/test_profils_acces.py atelier-src/tests/test_commandes_catalogue.py
git commit -m "Le catalogue entend la réponse de la personne, jamais celle d'un agent"
```

### Task 4: Consigne, documents, suite entière

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/assistant.py` (protégé ; « Confier un travail », point 2)
- Modify: `docs/vision/registre-des-defauts.md` (D-02), `docs/vision/decisions.md` (A-4), `CHANGELOG.md`
- Test: `atelier-src/tests/test_assistant.py`

- [ ] **Step 1: Write the failing test**

```python
def test_la_consigne_demande_un_oui_clair() -> None:
    from mcp_gateway.atelier.assistant import texte_des_consignes

    texte = texte_des_consignes()
    assert "un « oui » clair" in texte and "une carte à la fois" in texte
```

- [ ] **Step 2: Run it** : `python -m pytest -q -p no:cacheprovider tests/test_assistant.py -k oui_clair`. Expected: FAIL

- [ ] **Step 3: Write the copy**

`assistant.py`, point 2 : « La personne clique « Oui » sur l'aperçu, ou te répond un « oui » clair : alors seulement, rappelle la même commande avec les mêmes arguments et `confirmation`. Présente une carte à la fois ; si plusieurs attendent, « oui » seul ne suffit pas : « oui les deux », « oui tous », ou le bouton. »
`CHANGELOG.md`, sous 0.3.0 : « **Un accord est un vrai « oui »** : après un aperçu, « attends » ou une question ne lance plus rien. Le bouton « Oui » ne change pas. »
`registre-des-defauts.md` : D-02 complété, daté, avec la limite connue de ce plan. `decisions.md` : A-4 précisée, « N (27/12) ».

- [ ] **Step 4: Run the whole suite, in parts**

La suite entière dure environ 8 minutes d'un bloc. La répartir en quatre groupes de fichiers lancés ensemble, chacun avec son `--basetemp`, puis lire les quatre verdicts ; ne rien conclure avant. Comparer les échecs à ceux de `origin/main` sur la même machine (base connue sous Windows : 28).
Puis : `python scripts/verifier-zones.py origin/main HEAD`
Expected: aucun échec nouveau ; trois fichiers protégés signalés (`messages_humains.py`, `assistant.py`, `test_profils_acces.py`).

- [ ] **Step 5: Commit**

```bash
git add atelier-src/mcp_gateway/atelier/assistant.py atelier-src/tests/test_assistant.py docs/vision/registre-des-defauts.md docs/vision/decisions.md CHANGELOG.md
git commit -m "Consigne et documents : l'accord est un « oui » clair"
```

## Après fusion, avec Nicolas

Sur le pod, dans une conversation d'essai de l'Assistant : demander un lancement, répondre « attends » (rien ne part), puis « oui, vas-y » (l'agent part). Recommencer avec le bouton « Oui ». Pousser, fusionner et déployer attendent son accord.
