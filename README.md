# factory-kit

Kit de démarrage de la méthode « dark factory » : une usine logicielle où un agent transforme une issue en pull
request fusionnée seule, sous des garde-fous que l'agent ne peut pas modifier. Le kit est tiré de l'analyseur
statique de thème Shopify (`morgan2023972/analyseur-statique-theme-shopify`), où la méthode a atteint le niveau 5 ;
il n'en reprend que la partie générique, paramétrée par un seul fichier, `factory.toml`.

Ce dépôt est un **modèle GitHub** et un **produit valide** : il contient un produit témoin minimal (`exemple`) sur
lequel tourne son propre noyau d'usine.

## Contenu

| Partie | Fichiers | Rôle |
|---|---|---|
| Noyau figé | `scripts/verifier.py`, `scripts/usine_config.py`, `scripts/controle_message.py`, `scripts/installer_hook.py`, `scripts/hook_tests_ajouter.py`, `scripts/scenarios.py`, `scripts/amorcer.py`, `scripts/audit_usine.py`, `.github/workflows/*.yml`, `.claude/settings.json`, section Noyau de `CLAUDE.md` | Garde-fous. Empreintes dans `factory.lock` |
| Paramètres | `factory.toml` | La seule chose qu'un produit adapte |
| Couche adaptable | `scripts/lire_page.py`, `.claude/consignes-factory.md`, `.claude/skills/ajouter-un-element/` (gabarit) | Outils et consignes métier du produit |
| Produit témoin | `src/exemple/`, `tests/produit/` | Une CLI qui reconnaît le format des fichiers d'un dossier |
| Tests de l'usine | `tests/usine/` | Portés de l'analyseur et généralisés, plus les critères du kit |

Produit témoin : `PYTHONPATH=src python -m exemple <dossier> [--json]`. Codes : 0 tous les formats reconnus,
1 au moins un format inconnu, 2 dossier absent ou illisible. Sortie JSON triée et déterministe.

## Méthode

1. Plan d'abord, validé par une personne.
2. Tests commités avant l'implémentation, dans un commit `tests:` séparé ; après lui, `tests/` ne change plus.
3. Implémentation dans des commits `feat:` qui ne touchent que les chemins `[chemins].autorises`.
4. Le vérificateur juge le périmètre depuis le dernier commit `tests:` (la référence), le noyau figé, puis lance pytest.
5. En CI, une PR doit contenir des commits `tests:` puis des commits `feat:`, sans fusion ni chemin interdit.

### Vérificateur (`scripts/verifier.py [<commit_tests>] [--sans-reseau] [--rapide] [--pr BASE] [--hook]`)

Ordre des contrôles : `factory.toml` lisible et complet (sinon code 2), noyau commité conforme à `factory.lock`
(sinon code 1 « noyau modifié : <fichier> »), règles de PR avec `--pr`, périmètre des commits depuis la référence,
puis pytest (en parallèle avec pytest-xdist s'il est installé). La sortie de pytest est affichée en direct et écrite
telle quelle dans `resultat-tests.txt`. Avec `--pr BASE`, la configuration est lue dans le `factory.toml` **de la
base** : une PR ne choisit pas ses propres règles. Codes : 0 vert ; 1 noyau modifié, périmètre violé ou tests
rouges ; 2 contrôle impossible.

### Hook git

`python scripts/installer_hook.py` installe un hook `commit-msg` :

- tout message est refusé s'il contient un mot-clé de fermeture GitHub suivi d'un vrai numéro d'issue
  (`scripts/controle_message.py` ; 0 et 99999 sont des numéros de test) ;
- un commit de recette (`[recette].prefixe`, par défaut `tests: ajouter <Nom>`) n'est accepté que si le fichier de
  tests `[recette].fichier` existe et qu'aucun test n'est vert ; la sortie brute de pytest est recopiée dans le
  message, mots-clés de fermeture neutralisés ;
- un commit non `tests:` lance `scripts/verifier.py --hook` : tests de la version (fichiers `tests/**/test_*.py` des
  commits `tests:` qui finissent à la référence) et noyau de tests (`[tests].noyau`), sans les tests `reseau` ni
  `lent`. Le hook affiche la « durée totale du hook ». La suite complète tourne en CI.

### CI GitHub

| Workflow | Déclencheur | Rôle |
|---|---|---|
| `verifier.yml` (check `verifier`) | push et PR vers `main` | Installe `[tests].dependances_dev`, puis `verifier.py` ; sur une PR, le `verifier.py` et le `factory.toml` de la base avec `--pr` |
| `garde-chemins.yml` (check `garde-chemins`) | `pull_request_target` vers `main` | Liste blanche `[chemins].pr_autorises` lue dans le `factory.toml` de la base par l'API, sans checkout du code de la PR |
| `scenarios.yml` (check `scenarios-caches`) | push et PR vers `main` | Scénarios cachés ; sur une PR, scripts et `factory.toml` de la base. Désactivable seulement explicitement |
| `factory.yml` | label `factory` posé par le propriétaire sur une issue ouverte | Agent : branche `factory/issue-<n>`, commits `tests:` puis `feat:`, PR, auto-merge ; sinon commentaire et label `bloqué` ; étape Bilan si l'agent finit sans résultat |
| `windows.yml` | push sur `main` | Tests sous Windows, informatif, si `[windows].actif = true` |

## factory.toml

La seule chose qu'un produit adapte. Fichier protégé. Une clé **obligatoire** absente ou mal typée donne le code 2
avec un message qui la nomme (`factory.toml : clé manquante [chemins].pr_autorises`) ; jamais de valeur par défaut.
Une entrée finissant par `/` est un préfixe de dossier, sinon un nom exact.

### `[chemins]` (obligatoire)

- `proteges` : chemins qui ne changent que dans un commit `tests:` (un fichier non suivi sous l'un d'eux est refusé).
- `autorises` : seuls chemins qu'un commit non `tests:` peut toucher.
- `pr_autorises` : liste blanche de `garde-chemins` pour une PR.
- `interdits_pr` : chemins qu'aucun commit d'une PR ne peut toucher, même `tests:`.

**Minimum imposé par le noyau**, quoi que dise `factory.toml` : `factory.toml`, `factory.lock`, `.github/`,
`scripts/`, `.claude/` et `pyproject.toml` sont toujours ajoutés à `proteges` et à `interdits_pr`, jamais autorisés
hors commit `tests:`, et toujours refusés par `garde-chemins`. La configuration ne peut pas se déprotéger elle-même.

### `[tests]` (obligatoire)

- `noyau` : fichiers de tests lancés par le hook en plus des tests de la version.
- `dependances_dev` : paquets installés par `pip` en CI (`python scripts/usine_config.py installer`).
- `installations` (facultatif) : commandes shell lancées après `pip` (par exemple l'installation d'un navigateur).

### `[scenarios]` (obligatoire)

- `actif` : `true` ou `false`.
- Si `actif = false` : `raison` (obligatoire), affichée par le job `scenarios-caches`, qui reste vert.
- Si `actif = true` : `depot` (`propriétaire/<nom>-scenarios-caches`, privé, cloné avec le secret
  `SCENARIOS_TOKEN`), `commande` (liste ; `{entree}` est remplacé par le chemin du dossier `entree/` du scénario ;
  `python` en premier élément désigne l'interpréteur courant), `installation` (facultatif, par exemple `pip install .`).

Un scénario = `scenarios/<nom>/entree/` + `scenarios/<nom>/attendu.json` (`{"code_sortie": 0|1|2, "sortie": <JSON>}`).
Le JSON de la sortie standard est comparé à l'identique (ordre des listes compris, types distingués). Seul
« `<nom>` OK / ÉCHEC » est affiché. Codes : 0 conformes ou désactivés ; 1 un ÉCHEC ; 2 exécution impossible.

### `[recette]` (facultatif)

- `prefixe` : début du sujet d'un commit de recette (commence par `tests:`).
- `fichier` : fichier de tests exigé, avec `{slug}` (nom en minuscules sans espaces).

### `[windows]` (facultatif)

- `actif` : `true` pour lancer `windows.yml` (défaut `false`). Le kit l'active : ses tests d'amorçage tournent aussi
  sous Windows (job informatif, non requis).
- `installations` : commandes lancées par `cmd` à la place de `[tests].installations` sous Windows, où `bash`
  désigne celui de WSL, absent du runner (facultatif, défaut : aucune). Le kit n'en a pas : le job Windows exclut
  les tests navigateur et PDF.

### `[kit]` (facultatif)

- `modele` : adresse git du dépôt modèle, clonée par `scripts/amorcer.py` (obligatoire si la section est présente).
  Un produit amorcé la garde : elle servira aux mises à jour du kit.

## factory.lock

Version du kit et SHA-256 de chaque fichier du noyau figé, plus la section entre `<!-- noyau:debut -->` et
`<!-- noyau:fin -->` de `CLAUDE.md` (entrée `CLAUDE.md#noyau`). `verifier.py` compare le **contenu commité** (index
git, donc sans conversion de fin de ligne à l'extraction) à ces empreintes : un seul espace ajouté donne
« noyau modifié : <fichier> », code 1, même dans un commit `tests:`. Lock absent, illisible ou incomplet : code 2.
Le mainteneur du kit régénère le lock avec `python scripts/usine_config.py lock`, dans un commit `tests:`.
`scripts/lire_page.py` et `.claude/consignes-factory.md` sont hors lock : couche adaptable, mais protégée.

## Créer un produit avec le kit

Sur le PC de Yann, dans PowerShell (`git`, `gh` et Python 3.11+ installés). Une seule fois : `gh auth login`, puis
`gh auth setup-git` pour que `git push` utilise le compte de `gh`.

```powershell
cd "$env:USERPROFILE\Documents"
gh repo clone morgan2023972/factory-kit
cd factory-kit
python scripts/amorcer.py <nom> --description "Ce que fait le produit"
```

`amorcer.py` contrôle tout avant d'agir (`gh` présent et connecté, nom libre, dossier local absent) : sinon code 2
et rien n'est créé. Puis il crée le dépôt public `<nom>` et y pousse l'historique du kit (le vérificateur y trouve sa
référence `tests:`), crée le dépôt privé `<nom>-scenarios-caches` avec les scénarios du témoin, active les scénarios
dans `factory.toml` (commit `tests: amorçage <nom>`), pose les labels `factory` et `bloqué`, règle la fusion (rebase
seul, auto-merge, branches fusionnées supprimées) et protège `main` (checks requis `verifier`, `scenarios-caches`,
`garde-chemins`, historique linéaire). Le clone est créé à côté (`--dossier` pour un autre endroit), hook installé.
Si une étape échoue : la sortie dit ce qui est fait et ce qui reste ; corriger, puis relancer avec `--reprendre`
(rien n'est dupliqué).

Il reste à faire à la main, liens affichés en fin de sortie :

1. Secret `SCENARIOS_TOKEN` : jeton à accès fin, lecture seule (Contents: read) sur `<nom>-scenarios-caches`. Tant
   qu'il manque, `scenarios-caches` est rouge sur `main` : rouge attendu, pas une panne.
2. Secret `CLAUDE_CODE_OAUTH_TOKEN` (agent de `factory.yml`).
3. Policy Actions qui autorise `pull_request_target` pour `.github/workflows/garde-chemins.yml` (Settings › Actions ›
   Policies) : sans elle, `garde-chemins` finit en `startup_failure`.
4. App Claude GitHub installée sur le nouveau dépôt.
5. Dans le clone : `python scripts/audit_usine.py`. Il ne fait que lire et nomme chaque manque (code 1). Il répond 0
   quand tout est en place, après une première PR de contrôle (`tests:` puis `feat:`), que l'on fusionne avec
   « Rebase and merge » : `garde-chemins` doit avoir tourné au moins une fois.

Recette jetable avant le premier vrai produit : `python scripts/amorcer.py kit-essai-1`, puis
`python scripts/audit_usine.py proprietaire/kit-essai-1` (code 1 attendu, avec exactement les étapes manuelles
ci-dessus), puis supprimer les deux dépôts d'essai (`kit-essai-1` et `kit-essai-1-scenarios-caches`) et le dossier
local. Cela éprouve les vraies réponses de `gh`, que les tests du kit simulent.

Le produit témoin (`src/exemple/`, `tests/produit/`) reste dans le nouveau dépôt : la première version du vrai
produit le remplace dans ses propres commits `tests:` puis `feat:` (et adapte `[scenarios].commande`).
Les tests de l'usine (`tests/usine/`) passent dans le kit (scénarios désactivés) comme dans un produit amorcé
(scénarios activés) : `verifier` doit être vert sur `main` dès l'amorçage.

## Tests

`python -m pytest -v`. Marqueurs : `lent` (dépôts git temporaires, hook), `scenarios`, `navigateur` et `pdf`
(lire_page.py : ignorés hors CI sans Playwright ou pypdf, en échec en CI s'ils manquent), `reseau`, `reseau_externe`.
Aucun test ne touche le réseau.

## Limites connues

- Seul un produit Python + pytest est éprouvé. `factory.toml` ne prévoit pas encore d'autre commande de tests.
- `amorcer.py` et `audit_usine.py` ne sont éprouvés que par un faux gh (dépôts git locaux) tant que la recette
  jetable `kit-essai-1` n'a pas tourné sur le PC de Yann : le format réel des réponses de `gh` n'est pas encore prouvé.
- `amorcer.py` pousse avec les identifiants git du PC : sans `gh auth setup-git` (ou un gestionnaire d'identifiants),
  le push échoue et l'amorçage s'arrête (reprise avec `--reprendre`).
- Les secrets, la policy Actions et l'app Claude restent manuels ; `audit_usine.py` contrôle les secrets par leur nom et
  la policy par le dernier run de `garde-chemins`, pas l'app Claude.
- Le produit témoin reste dans un produit amorcé jusqu'à sa première version ; `[scenarios].commande` vise le témoin.
- Le job Windows (informatif) lance toute la suite sauf réseau, navigateur et PDF : un échec propre à Windows ne bloque
  rien mais se voit sur `main`. Les tests d'installation des scénarios (par `bash`) n'y tournent pas : le job
  `scenarios-caches` ne tourne que sous Ubuntu.
- La branche par défaut est `main`, en dur dans les workflows (un déclencheur ne peut pas lire `factory.toml`).
- **La première PR du kit** (amorçage) : `main` ne contient encore aucun noyau, donc l'étape `--pr` de `verifier`
  (verifier.py de la base absent) et `scenarios-caches` (scripts de la base absents) sont rouges, et `garde-chemins`
  ne tourne pas. Elle est jugée sur la suite complète ; la preuve vient du run vert sur `main` après fusion, puis
  d'une PR de contrôle qui passe et d'une PR qui touche `scripts/` et doit être bloquée.
- `garde-chemins` (`pull_request_target`) ne démarre pas dans un dépôt public tant qu'une Actions policy du dépôt
  n'autorise pas cet événement (blocage par défaut de GitHub depuis le 02/12/2026) : le run finit en `startup_failure`,
  sans job. Réglage à poser à la main (Settings › Actions › Policies) : `amorcer.py` le liste, `audit_usine.py` le contrôle.
- Une évolution de l'usine (`factory.toml`, `scripts/`, `.github/`…) passe par un commit `tests:` dans une PR que
  `verifier --pr` et `garde-chemins` refusent toujours : le propriétaire la fusionne à la main, en rebase.
- `factory.yml` n'a pas encore tourné en réel dans le kit (secret `CLAUDE_CODE_OAUTH_TOKEN` et labels à poser).
- Le hook ne lance que les tests de la version et le noyau de tests : il ne garantit plus que toute la suite est verte.
  Un test hors sélection cassé passe le hook et ne se voit qu'en CI ; un administrateur peut fusionner malgré un check
  rouge si la protection de `main` ne s'applique pas aux administrateurs.
- `--jq` n'est pas exécuté par les faux `gh` des tests : les filtres jq des workflows ne sont vérifiés qu'en réel.
- `scripts/lire_page.py` ne lit pas les pages derrière une connexion, et un 401/403 reste un échec.
- Les scénarios comparent le JSON à l'identique : un produit dont la sortie n'est pas déterministe échoue.

## Origine

Noyau extrait de `analyseur-statique-theme-shopify` (V2.11.1), sans modification de ce dépôt, qui reste la source.
Critères du Kit 1.0 : FA (contenu et paramétrage), FB (amorçage et audit, Kit 1.0b), FC (noyau figé), FD (tests du kit),
FE (recette sur un premier produit, à venir).
