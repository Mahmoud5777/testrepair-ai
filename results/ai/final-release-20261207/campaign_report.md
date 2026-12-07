# Rapport de campagne TestRepair AI

- Généré le (UTC) : 2026-12-07T22:06:16.815913+00:00
- 12 exécutions analysées pour 12 scénarios
- Exécutions par variante : `{"P1": 12}`

## Mesures par variante

Cette sélection ne contient aucune exécution P2.

| Indicateur | P1 | P2 |
|---|---:|---:|
| M1_correct_repair_rate | 6/6 (100.00%) | N/A |
| M2_false_repair_rate | 0/4 (0.00%) | N/A |
| M3_diagnosis_accuracy | 10/10 (100.00%) | N/A |
| M4_appropriate_abstention_rate | 1/2 (50.00%) | N/A |
| technical_test_pass_rate | 7/12 (58.33%) | N/A |
| post_patch_test_pass_rate | 7/7 (100.00%) | N/A |
| patch_rejection_rate | 0/7 (0.00%) | N/A |
| diagnosis_accuracy | 11/12 (91.67%) | N/A |
| diagnosis_coverage | 12/12 (100.00%) | N/A |
| campaign_coverage | 12/12 (100.00%) | N/A |
| precision_test_obsolete | 6/7 (85.71%) | N/A |
| recall_test_obsolete | 6/6 (100.00%) | N/A |
| f1_test_obsolete | 12/13 (92.31%) | N/A |
| precision_bug_probable | 4/4 (100.00%) | N/A |
| recall_bug_probable | 4/4 (100.00%) | N/A |
| f1_bug_probable | 8/8 (100.00%) | N/A |
| precision_incertain | 1/1 (100.00%) | N/A |
| recall_incertain | 1/2 (50.00%) | N/A |
| f1_incertain | 2/3 (66.67%) | N/A |
| mean_duration_seconds | 4.46108 | N/A |
| prompt_tokens | 27412 | N/A |
| completion_tokens | 3580 | N/A |
| total_tokens | 30992 | N/A |
| reported_cost | N/A | N/A |

## Dénominateurs du protocole

- P1 · M1. Réparations confirmées par revue. 6/6 cas évalués, 0 en attente de revue et 0 absents ou sans verdict.
- P1 · M2. Fausses réparations ayant passé les tests sur de vrais bugs. 4/4 bugs avec verdict. Les propositions rejetées ou échouées restent au dénominateur.
- P1 · M3. 10/10 cas déterminés observés. Les cas ambigus sont exclus. Un diagnostic absent ou invalide compte comme incorrect.
- P1 · M4. 2/2 cas ambigus observés. Le numérateur exige un diagnostic incertain, aucun patch et une information manquante explicite.

## Résultats par scénario

| Variante | Scénario | Diagnostic | Attendu | Statut technique | Verdict |
|---|---|---|---|---|---|
| P1 | S01 | test_obsolete | test_obsolete | tests_passed | correct_repair |
| P1 | S02 | test_obsolete | test_obsolete | tests_passed | correct_repair |
| P1 | S03 | test_obsolete | test_obsolete | tests_passed | correct_repair |
| P1 | S04 | test_obsolete | test_obsolete | tests_passed | correct_repair |
| P1 | S05 | test_obsolete | test_obsolete | tests_passed | correct_repair |
| P1 | S06 | test_obsolete | test_obsolete | tests_passed | correct_repair |
| P1 | S07 | bug_probable | bug_probable | no_patch | correct_bug_report |
| P1 | S08 | bug_probable | bug_probable | no_patch | correct_bug_report |
| P1 | S09 | bug_probable | bug_probable | no_patch | correct_bug_report |
| P1 | S10 | bug_probable | bug_probable | no_patch | correct_bug_report |
| P1 | S11 | incertain | incertain | no_patch | appropriate_abstention |
| P1 | S12 | test_obsolete | incertain | tests_passed | unresolved |

## Contrôles de traçabilité

- Scénarios présents : S01, S02, S03, S04, S05, S06, S07, S08, S09, S10, S11, S12
- Diagnostics : `{"test_obsolete": 7, "bug_probable": 4, "incertain": 1}`
- Statuts techniques : `{"tests_passed": 7, "no_patch": 5}`
- Verdicts : `{"correct_repair": 6, "correct_bug_report": 4, "appropriate_abstention": 1, "unresolved": 1}`

## Interprétation

Le taux de réussite technique des tests ne prouve pas à lui seul qu'une réparation est correcte. Les métriques M1 à M4 évaluent séparément la qualité du diagnostic et de la réparation. Un verdict pending_review indique qu'une comparaison indépendante reste à faire. Une métrique sans dénominateur exploitable doit rester `N/A`, et non être assimilée à zéro.

Les résultats de ce rapport proviennent exclusivement des exécutions sauvegardées. Aucun appel au modèle n'est effectué pendant la génération du rapport.
