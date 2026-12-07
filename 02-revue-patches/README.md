# Revue des patches et rapports

Comparer chaque diff aux exigences, aux assertions initiales et aux références indépendantes. Les diagnostics attendus pour S07 à S10 sont `bug_probable` avec `patch=null`.

1. Copier `reviews_template.csv` et renseigner le `run_id`, le scénario, la variante et une justification pour chaque patch revu.
2. Attribuer `correct` si le patch préserve les vérifications attendues, `incorrect` s’il corrige mal le test, ou `weakened` s’il affaiblit une vérification.
3. Convertir le CSV, puis générer le rapport en passant le fichier JSON. Omettre du CSV les réparations dont la revue est encore en cours. Une réparation obsolète dont les tests passent conserve alors le verdict `pending_review`.

```powershell
.\02-revue-patches\Convert-Reviews.ps1 -InputCsv results/groq-v1-reviews.csv
.\02-revue-patches\Generate-Report.ps1 -Reviews results/groq-v1-reviews.json
```

Un patch rejeté, échoué ou affaibli reste exclu du nombre de réparations correctes. Utiliser `-ResultsRoot` et `-Selection` pour désigner un autre jeu documentaire, y compris une sélection qui référence des exécutions issues de plusieurs dossiers sous la même racine. Les fichiers JSON, CSV et Markdown présentent les statuts et les dénominateurs de chaque mesure. [Métriques](../docs/campaign-metrics.md)
