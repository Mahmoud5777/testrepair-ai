# Campagne et rapports d’évaluation

Exécuter les 12 scénarios pour P1 puis P2 avec le même modèle, les mêmes réglages et des dossiers de résultats neufs. Le protocole prévoit 24 exécutions et au maximum 48 appels. Suivre les commandes du [README](../README.md).

Le générateur accepte le dossier des résultats du pipeline ou un export JSON ou JSONL. Il lit le dernier résultat de chaque exécution et les traces de la tentative associée. Les labels et références restent réservés à l’évaluation.

## Relire les réparations

Pour chaque verdict `pending_review`, consulter le test et le diff proposé, puis examiner les exigences du scénario. Vérifier que la réparation conserve les assertions métier attendues en s’appuyant sur les [références de la partie A](../handoff/partie-a/README.md) et les [références de la partie B](../evaluation/reference_tests/). Enregistrer le verdict indépendant dans un fichier JSON sous `results/` qui associe chaque identifiant d’exécution relu à `true` pour une réparation conforme ou `false` pour une réparation incorrecte.

```powershell
.venv/Scripts/python.exe evaluation/run_campaign_report.py --results results/ai --labels evaluation/labels.json --reviews results/reviews.json --output reports/ai
```

Le rapport indique les verdicts par exécution et les dénominateurs de la campagne. Les réparations qui attendent une relecture restent visibles. La campagne produit `campaign_report.json`, `campaign_metrics.csv` et `campaign_report.md`. M1 mesure les réparations correctes, M2 les fausses réparations, M3 l’exactitude des diagnostics et M4 la qualité de l’abstention.

Conserver les dossiers des essais simulés à part pour interpréter les performances du modèle réel.
