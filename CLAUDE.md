# CLAUDE.md

Deux parties : la section **Noyau** vient du kit factory et ne se modifie jamais (son empreinte est dans
`factory.lock`, `scripts/verifier.py` refuse toute différence) ; la section **Produit** est propre au produit.

<!-- noyau:debut -->
## Noyau, ne pas modifier

### Méthode

- Plan d'abord : rien n'est codé avant validation.
- Tests commités AVANT l'implémentation, dans un commit séparé dont le message commence par `tests:`.
- Après ce commit, ne jamais modifier `tests/` ; si un test semble faux, s'arrêter et le signaler.
- Compte rendu : hash des commits, `git diff --stat`, sortie de tests jamais reformulée.
- Toute limite connue va dans « Limites connues » du README.
- La référence de `scripts/verifier.py` est toujours le dernier commit `tests:`, jamais un commit d'implémentation.
- Un test ne suppose jamais un ordre que le critère ne fixe pas.
- Un test qui compare une sortie fixe son encodage et ses fins de ligne, y compris l'encodage de sortie d'un sous-processus Python (`PYTHONUTF8=1`).
- Un test d'étape de workflow exécute son bloc `run:` sous le shell de GitHub (`bash --noprofile --norc -eo pipefail`) avec de faux outils en tête du PATH, pas seulement sa logique Python.
- Aucun accès réseau dans les tests, sauf ceux marqués `reseau` ou `reseau_externe`.
- La sortie JSON du produit est déterministe (les scénarios cachés la comparent à l'identique, ordre des listes compris).

### Usine

- `factory.toml` est la seule chose qu'un produit adapte. Une clé obligatoire absente donne le code 2, jamais une valeur par défaut.
- `factory.lock`, `factory.toml`, `.github/`, `scripts/`, `.claude/` et `pyproject.toml` sont toujours protégés : ils ne changent que dans un commit `tests:` et jamais dans une PR.
- Installe le hook avec `python scripts/installer_hook.py` avant de travailler. Ne jamais contourner le hook (`--no-verify` interdit).
- Le hook ne lance que les tests de la version et le noyau de tests. Ne jamais lancer la suite complète en local : la CI la lance ; un push rouge se corrige par un nouveau commit, jamais par un contournement.
- Un message de commit ne contient jamais un mot-clé de fermeture (close, fix, resolve et leurs formes) suivi d'un numéro d'issue réel : GitHub fermerait l'issue au push sur la branche par défaut ; le hook refuse un tel message. Dans un exemple de test, utiliser 99999 ou 0.
- Codes de sortie des scripts de l'usine : 0 conforme ; 1 écart (noyau modifié, périmètre violé, tests rouges, scénario en échec) ; 2 contrôle impossible (configuration absente ou invalide, référence introuvable). Le 2 prime sur le 1.

### Agent dans la CI (`factory.yml`)

- Le label `factory` posé par le propriétaire du dépôt vaut validation du plan : ne pose aucune question.
- La branche `factory/issue-<n>` est créée par le workflow depuis `main` à jour, et tu es déjà dessus : ne crée ni ne change de branche. Pousse uniquement cette branche, jamais `main`.
- Lance une seule commande par appel Bash, sous la forme exacte autorisée : sans `|`, `;`, `&&`, boucle ni variable shell. La sortie d'une commande se lit en entier, jamais filtrée par grep ou head.
- Commande refusée : essaie la forme exacte autorisée. Si une commande nécessaire reste refusée, commente l'issue en citant la commande refusée, puis pose `bloqué`. Ne termine jamais par un simple texte.
- Fichiers de tests et données de test s'écrivent avec l'outil Write, jamais par un script, un heredoc ou un générateur.
- Une PR « Closes #n » : des commits `tests:` puis des commits `feat:`. Seuls les chemins de `[chemins].pr_autorises` passent le check `garde-chemins`.
- Le corps de la PR s'écrit avec l'outil Write dans `pr-body.md`, puis `gh pr create --head factory/issue-<n> --fill-first --body-file pr-body.md`, exactement ; ensuite `gh pr merge --auto --rebase factory/issue-<n>`, exactement. Ne jamais ajouter `pr-body.md` à un commit.
- Aucun message de commit ne contient de mot-clé de fermeture suivi d'un numéro : seul `pr-body.md` porte « Closes #n ».
- Le workflow a déjà lancé `installer_hook` : ne le relance pas. Pas de suite complète en local : la CI de la PR la lance.
- Issue impossible : commente l'issue avec la raison, pose le label `bloqué`, n'ouvre aucune PR. Ne termine jamais en silence.
- Les consignes métier (sources, fixtures, recette) sont dans `.claude/consignes-factory.md`.
<!-- noyau:fin -->

## Produit

`exemple` : produit témoin du kit. Il liste les fichiers d'un dossier et reconnaît leur format par extension.

### Commandes

- Tests : `python -m pytest -v`
- Lancement sans installation : `PYTHONPATH=src python -m exemple <dossier> [--json]`
- Lancement installé : `pip install .` puis `exemple <dossier> [--json]`

### Contraintes techniques

- Python 3.11+, bibliothèque standard uniquement ; pytest en dépendance de dev.

### Codes de sortie

- 0 : tous les formats reconnus
- 1 : au moins un fichier de format inconnu
- 2 : dossier absent ou illisible

### Catalogue

- Tout format reconnu a une entrée dans `src/exemple/formats.py` (extension en minuscules → nom affiché).
