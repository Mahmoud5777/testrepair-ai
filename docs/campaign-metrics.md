# B7 – Métriques d'évaluation

API :
```python
from testrepair.evaluation.metrics_campaign import compute_metrics, export_metrics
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

Les labels viennent de l’évaluation indépendante et restent réservés à l’évaluateur.
M2 compte le verdict `false_repair` lorsqu’un patch sur un vrai bug fait passer les tests.
Les propositions rejetées ou échouées restent au dénominateur. Si des verdicts
manquent pour les bugs, M2 indique les cas renseignés et reste non concluante.

M3 compte un diagnostic absent ou invalide comme incorrect. M4 crédite un diagnostic
`incertain` sans patch qui identifie explicitement une information manquante.
Un dénominateur nul produit `N/A` avec explication.

Le taux technique (`technical_test_pass_rate`) est exporté séparément : il ne
remplace aucune mesure M1-M4. Un test qui passe n'est pas nécessairement une
réparation correcte.

Le rapport sélectionne au plus un résultat final par scénario et variante. Fournir
`--selection` pour choisir entre plusieurs répétitions et privilégier les dossiers
originaux qui contiennent les traces d’analyse. Le rapport calcule les verdicts à
partir du statut technique et de la revue. M1 exige `tests_passed` et une revue
positive. Si des propositions restent `pending_review` ou si des cas sont
absents, M1 conserve le dénominateur du protocole, expose les effectifs et laisse
la valeur et le pourcentage vides. Une réparation confirmée peut donc figurer
au numérateur avant que le taux soit publiable.

L’accuracy globale utilise tous les labels. La couverture indique le nombre d’exécutions présentes et celui de diagnostics exploitables. La précision, le rappel et le F1 sont calculés par classe. Les diagnostics manquants sont comptés dans les faux négatifs correspondant aux labels.

Le taux de rejet utilise les propositions finales comme dénominateur. Le taux de succès après patch utilise les exécutions où un patch a été appliqué. Le taux technique global utilise toutes les exécutions sélectionnées. La durée moyenne cumule les tentatives enregistrées d’une exécution. Les tokens et les coûts totalisent les valeurs déclarées, avec le nombre d’exécutions renseignées. Un tarif absent donne `N/A`.
