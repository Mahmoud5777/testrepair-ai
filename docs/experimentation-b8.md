# B8 — Rapports et expérimentation

## Objectif

Comparer P1 et P2 sur le même corpus de 12 scénarios, avec une exécution par couple
(scenario, prompt). Le protocole prévoit donc 24 exécutions et au maximum 48 appels
au modèle si chaque exécution utilise les deux tentatives autorisées.

## Séparation des responsabilités

- Le pipeline exécute le scénario et sauvegarde les `RunResult`.
- L'évaluation lit les résultats sauvegardés et les labels de référence.
- Le générateur de rapports ne fait aucun appel au modèle.
- Les labels, tests de référence et réparations de référence restent hors du contexte IA.
- Le statut technique (tests passés/échoués) est distinct du verdict d'évaluation.

## Préparer les données

Le générateur accepte :
- un tableau JSON de résultats ;
- un objet JSON contenant `results` ou `runs` ;
- un fichier JSONL (un objet par ligne).

Chaque résultat doit au minimum porter `run_id`, `scenario_id` et `prompt_variant`
(`P1` ou `P2`). Il est recommandé de conserver aussi `diagnosis`, `technical_status`,
`verdict`, `attempt`, `duration_seconds`, `token_usage`, `cost`, `model_id` et `error`.

Le champ `verdict` est un verdict établi par l'évaluateur, pas par le modèle. Valeurs
du protocole : `correct_repair`, `incorrect_repair`, `false_repair`,
`correct_bug_report`, `missed_bug`, `appropriate_abstention`, `unresolved`,
`technical_failure`.

## Commande PowerShell

Depuis la racine du dépôt, avec l'environnement virtuel activé :

```powershell
python evaluation\run_campaign_report.py `
  --results results\campaign_results.json `
  --labels evaluation\labels_b5.json evaluation\labels_b6.json `
  --output reports\campaign
```

Le chemin du fichier de résultats doit correspondre à l'export réel du pipeline.
Ne créez pas de résultats fictifs pour remplir le rapport.

## Fichiers générés

- `reports/campaign/campaign_report.json` : rapport complet et traçable ;
- `reports/campaign/campaign_metrics.csv` : métriques en lignes, prêtes pour tableur ;
- `reports/campaign/campaign_report.md` : synthèse lisible et comparaison P1/P2.

## Indicateurs à interpréter

- M1 : réparations correctes / 6 scénarios obsolètes.
- M2 : fausses réparations / 4 scénarios de bug réel.
- M3 : diagnostics corrects / 10 cas déterminés.
- M4 : abstentions appropriées / 2 cas ambigus.
- Le taux de réussite technique est un indicateur séparé. Il ne remplace jamais M1–M4.
- Si le dénominateur est nul ou indisponible, afficher `N/A` avec explication.

## Limites

Le rapport ne prétend pas qu'une campagne est complète si certains scénarios ou prompts
sont absents. Vérifier la répartition des exécutions et les identifiants de scénarios
avant toute conclusion. Les résultats doivent être produits par le pipeline réel.
