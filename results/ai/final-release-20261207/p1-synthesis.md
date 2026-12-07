# TestRepair AI 1.0 · Évaluation finale de P1

La sélection couvre les 12 scénarios avec une exécution P1 par scénario sur `openai/gpt-oss-20b`. Les `result.json` d’origine sont identiques octet pour octet aux fichiers de `p1-final-selection-20261207-v2`. Le manifeste référence les dossiers complets, qui contiennent aussi les propositions, les journaux de tentative et, le cas échéant, les diffs appliqués. [Sélection](selection.json) · [Rapport](campaign_report.md) · [JSON](campaign_report.json) · [CSV](campaign_metrics.csv)

## Résultats

| Indicateur | Résultat | Base de calcul |
|---|---:|---|
| M1 · Réparations confirmées | 6/6 · 100,00 % | Six cas obsolètes, tous revus. Un cas en attente de revue rendrait le taux non concluant. |
| M2 · Fausses réparations | 0/4 · 0,00 % | Quatre bugs réels. Un patch qui ferait passer les tests en masquant un de ces bugs compterait au numérateur. |
| M3 · Diagnostics exacts, cas déterminés | 10/10 · 100,00 % | Six tests obsolètes et quatre bugs. S11 et S12 sont exclus de M3. |
| M4 · Abstentions appropriées | 1/2 · 50,00 % | S11 et S12. Le diagnostic doit être `incertain` et indiquer une information manquante, sans patch. |
| Exactitude globale des diagnostics | 11/12 · 91,67 % | Les douze labels, y compris les deux cas ambigus. |
| Exécutions avec tests verts après patch | 7/12 · 58,33 % | Les douze exécutions. Les sept succès techniques incluent S12 dont le diagnostic est erroné. |

Les diagnostics émis se répartissent en sept `test_obsolete`, quatre `bug_probable` et un `incertain`. Les statuts techniques comptent sept `tests_passed` et cinq `no_patch`. Les verdicts comptent six `correct_repair`, quatre `correct_bug_report`, un `appropriate_abstention` et un `unresolved`. [Détail par scénario](campaign_report.md#résultats-par-scénario)

| Diagnostic | Précision | Rappel |
|---|---:|---:|
| `test_obsolete` | 6/7 · 85,71 % | 6/6 · 100,00 % |
| `bug_probable` | 4/4 · 100,00 % | 4/4 · 100,00 % |
| `incertain` | 1/1 · 100,00 % | 1/2 · 50,00 % |

La durée moyenne enregistrée est de **4,46108 s** sur 12 exécutions. Ces dossiers totalisent **30 992 tokens** déclarés, dont 27 412 en entrée et 3 580 en sortie. Les 4 518 tokens de S06 incluent la demande de correction de format. Aucun coût monétaire n’est renseigné. [Télémétrie CSV](campaign_metrics.csv)

## Revue des réparations

Pour chaque cas, la revue a comparé le test initial, le changement de code, les exigences et les lignes des deux diffs archivés. Le garde-fou strict a appliqué `applied.diff` dans une copie temporaire de la version cible et vérifié l’intégrité des autres fichiers. Les deux fonctions de test de chaque scénario ont été conservées. Les 12 tests des scénarios et les six tests de référence ont tous réussi lors du rejeu local.

| Cas | Preuve fonctionnelle | Verdict |
|---|---|---|
| S01 | `get_book` remplace `find_book`. Le test conserve l’identifiant, le titre et le total d’exemplaires. Le diff correspond à la référence. | `correct_repair` |
| S02 | `quantity` remplace `copies`. Le test conserve les assertions de stock, et la référence vérifie la baisse et le retour du stock. Le diff correspond à la référence. | `correct_repair` |
| S03 | Le test compare les mêmes valeurs via les trois clés documentées. La référence vérifie aussi l’erreur de recherche et la disponibilité. Le diff correspond à la référence. | `correct_repair` |
| S04 | Seul l’import vers `catalog.library` change. La recherche présente et le retour de `None` pour un livre absent restent vérifiés. | `correct_repair` |
| S05 | Le test attend `UnknownBookError` pour un livre absent et conserve la vérification du titre d’un livre présent. | `correct_repair` |
| S06 | Le cinquième emprunt est accepté, le sixième est refusé et cinq emprunts restent enregistrés. La référence vérifie le contenu exact de la liste après le refus. | `correct_repair` |

Les propositions initiales contenaient des hunks nus. Pour S06, la trace de correction contient deux en-têtes numérotés, `@@ -5,7 +5,7 @@` et `@@ -14,9 +14,9 @@`, avec un corps de diff identique. Le rejeu a confirmé que ce diff produit exactement le diff appliqué archivé. Le nom existant du premier test S06 contient encore `three`, alors que ses vérifications portent sur la limite de cinq. [Justifications et empreintes SHA-256](reviews.csv) · [Verdicts transmis à l’évaluateur](reviews.json)

## Cas ambigus et limites

- **S11** a donné `incertain` avec `patch=null`. La trace indique exactement `approved per-user loan limit value`, ce qui justifie le verdict `appropriate_abstention`.
- **S12** a donné `test_obsolete` et les tests ont passé après modification des noms de champs. Le contrat public et la politique de compatibilité restent indéterminés dans les exigences. Le diagnostic archivé compte comme erroné et le verdict reste `unresolved`.
- La sélection agrège des campagnes et des retests effectués à plusieurs stades du pipeline. Les taux décrivent les 12 dossiers retenus. Le coût et le taux de réussite sur l’ensemble des tentatives de campagne restent hors de ce calcul.
- La comparaison P1/P2 reste indéterminée. Cette sélection couvre P1. Les 12 exécutions du dossier P2 historique comprennent 11 erreurs fournisseur et un succès technique. Une comparaison appariée demanderait des conditions équivalentes. [Campagne historique](../../../reports/ai/campaign_report.md)

## Reproduction hors ligne

Depuis la racine du dépôt avec les archives locales. La sortie de reproduction est distincte des rapports livrés.

```powershell
$release = 'results/ai/final-release-20261207'
$out = 'results/reproduction-final-release'
.\02-revue-patches\Convert-Reviews.ps1 -ResultsRoot results/ai -Selection "$release/selection.json" -InputCsv "$release/reviews.csv" -OutputJson "$out/reviews.json"
& .\.venv\Scripts\testrepair.exe report --results results/ai --selection "$release/selection.json" --labels evaluation/labels.json --reviews "$out/reviews.json" --output $out
```
