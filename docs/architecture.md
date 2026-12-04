# Architecture de TestRepair AI

1. Le chargeur prépare les sources, les anciens tests et les exigences cibles. Git produit un diff des instantanés Python. Les anciens tests tournent dans une copie temporaire de la version cible.
2. Le collecteur pytest distingue les erreurs de collecte et les échecs de test. Le pipeline transmet ces données, le diff, les sources et les exigences à l’analyseur dans un `RepairContext`. Les références d’évaluation restent en dehors de ce contexte.
3. L’analyseur retourne un diagnostic et éventuellement une proposition de modification. Git vérifie son application aux fichiers de test autorisés. Le contrôleur préserve la structure des fonctions, les vérifications et la syntaxe, puis pytest relance toute la suite sur une copie neuve.
4. Le pipeline enregistre la décision technique et les preuves de chaque tentative. Une nouvelle tentative part des mêmes sources et anciens tests. Deux appels maximum sont possibles par scénario et par variante de prompt.

Le contrôle statique favorise les modifications localisées et peut rejeter une réécriture légitime. L’évaluation examine indépendamment les exigences et la qualité des vérifications conservées. Les copies temporaires servent à la reproductibilité. L’essai est prévu pour les scénarios et les propositions de code du projet pédagogique.

## Organisation du code

- `contracts/` contient les types du pipeline, les schémas JSON et leurs exemples. `src/testrepair/contracts/` contient les types de l’API historique du composant IA, avec leurs propres validations. Le service IA convertit les propositions au format du pipeline.
- `src/testrepair/evaluation/` contient l’implémentation du rapport, des verdicts et des métriques. `evaluation/` contient les labels, les références et les points d’entrée compatibles avec les premières versions.
- La sous-commande `testrepair report` lit les traces, applique les verdicts et exporte le rapport. Les prompts P1 et P2 sont embarqués dans le paquet Python sous `src/testrepair/ai/prompts/`.

## Scénario

`scenarios/Snn/` contient les instantanés Python `before/` et `after/`, les anciens tests sous `tests/`, les exigences cibles `requirements.md` et le `manifest.json`. Le manifeste déclare `scenario_id` et les fichiers modifiables `allowed_test_files`. Les fichiers de test existants nommés test_*.py ou case_*.py peuvent être déclarés comme cibles de patch. Les tests importent les modules depuis la racine de l’instantané.

Yassine maintient le système, ses six scénarios, le pipeline, la CLI et les traces. Le binôme fournit les prompts, le fournisseur de modèle et l’évaluation. [Interface commune](../contracts/README.md)
