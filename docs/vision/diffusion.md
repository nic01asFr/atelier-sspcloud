# Mettre une création à disposition : la diffusion

> **État au 28/12/2026.** La porte est écrite et testée (`atelier-src/mcp_gateway/diffusion/porte.py`), et éprouvée sur
> SSPCloud devant une application factice, supprimée depuis. Le reste (installateur, réglage « Diffusion ») est une proposition.

On crée dans l'Atelier, puis on choisit qui s'en sert : soi, des personnes invitées, des programmes, tout le monde. Cette
note dit comment le faire sans exposer l'Atelier. Elle précise [`atelier-hebergement.md`](../atelier-hebergement.md) §3 et §6.

SSPCloud sert de démonstration : tous les modes doivent y marcher, accès public compris. Rien n'y est propre à SSPCloud,
hormis le nom des adresses : le même ensemble s'installe sur un autre cluster Kubernetes.

## La règle

**L'Atelier décide, il ne transporte pas.** Ce qui est partagé tourne ailleurs, dans son propre pod. Dans le pod de
l'Atelier, une application a le même utilisateur Unix que les agents : elle peut lire les projets et les secrets.

```
visiteur, programme ──> PORTE ──> application isolée
                          ▲
                          │ registre (empreintes seulement)
Atelier ── propose ──> DIFFUSION <── la personne confirme
```

| Pièce | Ce qu'elle fait | Ce qu'elle ne peut pas faire |
|---|---|---|
| **Porte** | reçoit tout le trafic, vérifie l'accès, compte, limite, note l'usage | rien créer dans le cluster ; joindre autre chose que les applications partagées |
| **Application isolée** | sert une version figée, avec ses données et ses seuls secrets | joindre l'Atelier, un autre service, Kubernetes ; voir une clé ou une session |
| **Diffusion** | la page où la personne ouvre un partage ; installe l'application, tient le registre | exécuter du code d'agent ; installer autre chose que le modèle de pod prévu |
| **Atelier** | propose une ouverture, montre l'état et l'usage, révoque, coupe | ouvrir |

**Fermer se fait de partout, ouvrir à un seul endroit.** La confirmation n'est pas dans l'Atelier parce qu'un agent, qui
partage son utilisateur Unix, pourrait l'imiter. La page de diffusion a sa propre clé, que le pod de l'Atelier n'a jamais.

## Qui entre, et comment

| Public | Moyen | Remarques |
|---|---|---|
| Un programme | une clé par usage, dans `Authorization: Bearer` | datée, révocable, plafond par jour |
| Une personne invitée | un lien, qui ouvre une session de 12 h | le jeton est après le `#` : ni journal ni aperçu de messagerie ne le voit |
| Tout le monde | rien | débit par visiteur, plafond par jour pour le partage entier |

Un partage peut combiner les trois. Les adresses `/mcp` passent par la même porte avec une clé.

Un lien d'invitation se transmet : il prouve qu'on l'a reçu, pas qui l'on est. Pour une identité, il faut une connexion
SSPCloud, qui demande à l'Insee d'enregistrer nos adresses. La porte est l'endroit où la brancher ; rien ne l'attend.

## Ce que la porte garantit

- L'application ne reçoit ni clé, ni session, ni en-tête `X-Atelier-*` inventé par un visiteur ; elle reçoit
  `X-Atelier-Acces` (`cle`, `invitation`, `public`) et `X-Atelier-Visiteur` (l'identifiant de l'accès).
- Révoquer un accès ferme aussi les sessions qu'il a ouvertes, à la requête suivante.
- Une écriture venue d'un hôte voisin est refusée : tous les services de SSPCloud sont « du même site » pour un navigateur.
- Le journal n'a ni adresse IP ni paramètres d'adresse. Le registre ne contient que des empreintes.
- Un registre abîmé ou douteux ferme, il n'élargit pas.

## Ce que l'essai a montré (28/12/2026, sur SSPCloud)

| Vérifié | Résultat |
|---|---|
| Un pod sans règle réseau atteint les autres services de l'espace | **oui** : l'isolation n'est pas acquise, elle se pose |
| Règle « rien ne sort » : services, Atelier, API Kubernetes, stockage, Internet, administration de la porte | tous fermés |
| Règle « Internet seul » | Internet ouvert, services internes fermés |
| Pod sans privilège, sans jeton Kubernetes, disque en lecture seule | accepté, l'application tourne |
| Clé, lien dans Chrome, public, corps trop gros, débit, tout couper | conformes, par la vraie adresse |
| Délai d'une révocation | moins d'une demi-seconde |
| Adresse IP inventée par un visiteur pour échapper au débit | sans effet |
| Mémoire de la porte | environ 55 Mo |

Deux enseignements :

- **Les modèles et le stockage de SSPCloud ont une adresse interne.** « Internet seul » les coupe donc. Les ouvrir ouvrirait
  aussi l'entrée du cluster, donc les adresses publiques des autres services. Une application qui a besoin d'un modèle
  passera par un **guichet** : il tient la clé, applique un budget, et l'application ne voit jamais la clé.
- **Un pod sans réseau attend longtemps chaque recherche de nom.** Le modèle de pod lui donne un résolveur local, qui refuse
  aussitôt.

## L'installateur, et ce qu'il coûte

L'Atelier n'a aucun droit de créer dans l'espace, et c'est à garder : ses agents en hériteraient. Il faut donc une pièce
qui l'ait. Un rôle limité aux objets utiles (déploiements, services, volumes, adresses, règles réseau) est accepté par
SSPCloud en simulation ; son attribution n'a pas été essayée.

Ce rôle n'est étroit qu'en apparence : **qui crée un pod choisit les secrets et le compte de service qu'il monte.** La
sûreté vient donc de ce que l'installateur ne fait pas : pas d'agent, pas de code tiers, un seul modèle de pod dont seuls
quelques champs varient, pas d'adresse publique autre que sa page.

## Ce que SSPCloud demande

Les [conditions d'utilisation](https://datalab.sspcloud.fr/custom-resources/tos_fr.md) visent l'expérimentation sur données
ouvertes, sans garantie de disponibilité, proscrivent les données directement identifiantes et permettent de suspendre un
usage excessif. D'où, pour tout partage :

- un plafond par jour **obligatoire** dès que le partage est public ;
- une date de fin par défaut (30 jours), prolongeable ;
- pour un envoi de fichiers : types et tailles limités, position retirée des photos, durée de conservation affichée,
  effacement à la demande ; ni plan nominatif ni photo de personnes.

## Lots

1. **Porte** : écrite, testée, éprouvée. Elle ne relaie pas encore les WebSocket ; un appel depuis la page d'un autre site
   (CORS) avec une clé n'est pas prévu.
2. **Diffusion** : la page de confirmation, le modèle de pod, la version figée et le retour à la précédente. Touche
   `charts/**`, zone protégée : relu par la personne.
3. **Réglage « Diffusion »** dans l'Atelier : proposer, voir l'usage, révoquer, tout couper. Les agents proposent, avec ce
   dont l'application a besoin (réseau, secrets, envois), montré en une page.
4. **Premier service réel**, avec le guichet des modèles.
5. **Pages seules** : servies figées par la même porte, sans pod.
