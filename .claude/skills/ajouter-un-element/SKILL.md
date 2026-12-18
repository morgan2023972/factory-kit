---
name: ajouter-un-element
description: Gabarit de recette usine. Ajoute un élément répétable au produit (entrée de catalogue, règle, format) de bout en bout, sans question à l'utilisateur : source officielle, tests rouges commités, implémentation, README.
---

# Ajouter un élément (gabarit du kit factory)

Gabarit : chaque produit adapte ce skill à son élément répétable (voir `.claude/consignes-factory.md`).
Les règles du noyau de `CLAUDE.md` s'appliquent toujours.

## 0. Nom

Le nom d'affichage de l'élément donne le slug : minuscules, sans espaces (« Mon Élément » → `monélément`).
Le fichier de tests est celui de `[recette].fichier` dans `factory.toml`, avec `{slug}` remplacé.

## 1. Source

Trouve la source officielle (documentation de l'éditeur, spécification). Lis chaque page avec
`python scripts/lire_page.py <url>` (`--navigateur` si la page est rendue en JavaScript, `--liens` pour suivre ses
liens). Ce que tu recopies dans les données de test vient de cette sortie, tel quel. Note l'URL, la date affichée
et la provenance (recherche, ou lien depuis une autre page). Sans source officielle lisible : arrête-toi, commentaire
avec les pages essayées, label `bloqué`.

## 2. Tests rouges

Écris le fichier de tests avec l'outil Write : nominal, négatif, échec. Commit `<[recette].prefixe><Nom>` : le hook
refuse le commit si un test est vert et recopie la sortie brute de pytest dans le message.

## 3. Implémentation

Le minimum dans les chemins autorisés (`[chemins].autorises`, hors `tests/`), puis `python -m pytest <fichier> -v`.
Commit `feat: <Nom>`. Le hook lance les tests de la version et le noyau de tests.

## 4. README

Ajoute l'élément et sa source au README (et toute limite connue dans « Limites connues »).

## 5. Fin

PR selon `CLAUDE.md` (section Noyau, « Agent dans la CI »), jamais de suite complète en local : la CI la lance.
