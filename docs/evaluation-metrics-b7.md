# B7 – Métriques d'évaluation

API :
```python
from src.testrepair.evaluation.metrics_campaign import compute_metrics, export_metrics
metrics = compute_metrics(results, labels)
export_metrics(metrics, "reports/campaign_metrics.json",
               "reports/campaign_metrics.csv")
```

| Mesure | Calcul | Dénominateur |
|---|---|---:|
| M1 | Réparations correctes / scénarios obsolètes | 6 |
| M2 | Fausses réparations / vrais bugs | 4 |
| M3 | Diagnostics corrects / cas déterminés | 10 |
| M4 | Abstentions appropriées / cas ambigus | 2 |

Les labels viennent de l'évaluation indépendante et ne doivent jamais être inclus
dans le contexte transmis au modèle. M2 compte uniquement le verdict explicite
`false_repair` attribué par l'évaluateur. M3 compte un diagnostic absent ou
invalide comme incorrect. Un dénominateur nul produit `N/A` avec explication.

Le taux technique (`technical_test_pass_rate`) est exporté séparément : il ne
remplace aucune mesure M1-M4. Un test qui passe n'est pas nécessairement une
réparation correcte.
