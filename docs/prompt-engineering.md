# B3 — Prompt Engineering P1/P2

## Objectif
Comparer deux variantes de prompt sur les mêmes contextes de réparation, sans exposer au modèle les labels, les tests de référence, les réparations de référence ou les verdicts d'évaluation.

## P1 — Prompt de base
P1 demande un diagnostic parmi `test_obsolete`, `bug_probable` et `incertain`, puis une justification et un patch éventuel. Il rappelle les restrictions essentielles : patch limité aux tests, aucune modification du code métier et abstention si les preuves sont insuffisantes.

## P2 — Prompt renforcé
P2 ajoute une démarche d'analyse structurée, des règles de sécurité plus explicites, une vérification de cohérence avec les exigences, la préservation des assertions métier et une auto-vérification avant réponse.

## Protocole de comparaison
- Utiliser exactement les mêmes scénarios et contextes pour P1 et P2.
- Ne modifier ni les données d'entrée ni les paramètres d'exécution entre variantes, sauf la variante de prompt.
- Garder les journaux séparés par `prompt_variant`.
- Évaluer la qualité du diagnostic et la correction réelle du patch indépendamment du simple succès de pytest.
- Ne jamais injecter `evaluation/labels.json`, `evaluation/reference_tests/` ou `evaluation/reference_repairs/` dans le contexte transmis au modèle.

## Contrat de sortie
Les deux variantes exigent le même JSON strict :
- `schema_version`
- `scenario_id`
- `diagnosis`
- `justification`
- `missing_information`
- `patch`

P1 et P2 doivent rester compatibles avec `parse_proposal()`.

## Limites
Un prompt plus strict ne garantit pas une réponse correcte. Les patches doivent être validés par le contrôle de chemins, l'application sur une copie isolée, puis l'exécution des tests et l'évaluation indépendante.
