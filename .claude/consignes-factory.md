# Consignes métier de l'usine (produit témoin `exemple`)

Couche adaptable : ce fichier est propre au produit. Le workflow `factory.yml` (noyau) demande à l'agent de le lire.

## Recette : ajouter un format

Une issue `factory` « Ajouter le format <Nom> (<extension>) » se traite avec le skill `ajouter-un-element` :

1. Source : la page officielle qui définit le format (spécification, documentation de l'éditeur). Lis-la avec
   `python scripts/lire_page.py <url>` ; sans source officielle lisible, commente l'issue et pose `bloqué`.
2. Tests rouges : `tests/produit/test_format_<nom>.py` (nom en minuscules, sans espaces), commit
   `tests: ajouter <Nom>` (le hook exige qu'aucun test ne soit vert et recopie la sortie dans le message).
3. Implémentation : une entrée dans `src/exemple/formats.py`, commit `feat: <Nom>` (`src/` et `README.md` seulement).
4. Corps de la PR : URL de la source et sa date affichée.

## Issue impossible

Format inventé, extension déjà reconnue, source introuvable : commentaire avec la raison et les pages essayées,
puis label `bloqué`, aucune PR.
