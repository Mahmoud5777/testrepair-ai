# Valider un correctif Java

La validation reprend une proposition approuvée et appliquée. `--trust-project` autorise l’exécution du build de confiance avec les permissions du compte. Les étapes utilisent des copies indépendantes et partagent le délai fourni. [Sécurité](SECURITY.md)

```powershell
testrepair validate $patchId --trust-project --timeout 240 --storage-dir $storage
$reports = Join-Path $env:TEMP "Rapports Java $analysisId"
testrepair report $analysisId --patch-id $patchId --output-dir $reports --storage-dir $storage
```

## Étapes

1. Les garde-fous de l’application ont vérifié la structure du fichier modifié avec Tree-sitter. La validation vérifie l’empreinte de la copie approuvée avant de l’utiliser.
2. Maven exécute `test-compile` ou Gradle `testClasses`. Une erreur de compilation arrête la validation des tests.
3. Le lanceur exécute le test ciblé par classe et méthode, avec son module si disponible. La présence et le statut du cas ciblé sont vérifiés dans le XML.
4. La suite complète est lancée dans une autre copie après un test ciblé ayant produit des résultats comparables. Maven inclut Failsafe si la référence le prévoyait. Gradle compile et exécute les suites d’intégration sélectionnées via la tâche `integrationTest`.
5. La comparaison repère les échecs résolus, persistants ou nouveaux, les tests précédemment réussis maintenant ignorés ou absents et les identifiants ambigus. L’intégrité de l’original est comparée en lecture seule avant et après la validation.

## Lire le verdict

Le rapport indique les commandes, les exécutions, les artefacts et les résultats de compilation, de test ciblé et de suite complète. Le champ `outcome` distingue notamment `validated`, `compilation_failed`, `regression_detected`, `test_failures` et `incomplete`. Le délai, l’interruption et les erreurs d’environnement restent visibles. Un résultat ciblé réussi ne suffit pas à une validation concluante.

Le résultat reste non concluant si l’exécution avant modification était filtrée, si les tests ou outils ne sont pas comparables, ou si l’intégrité de l’original est invérifiable. Les liens et fichiers partagés peuvent empêcher une empreinte complète de l’original. La validation n’écrit pas dans l’original via les opérations d’application. Les processus Java gardent leurs permissions système.

`history`, `show` et `report` relisent les données après redémarrage. Le bundle exporté comprend le rapport Markdown, le JSON détaillé, le diagnostic, la validation et le diff vérifié. [Résultats natifs](MILESTONE_9_10_VALIDATION_REPORT.md)
