# Rapport de campagne TestRepair AI

- Généré le (UTC) : 2026-12-07T20:03:19.226993+00:00
- Exécutions analysées : 24
- Répartition : `{"P1": 12, "P2": 12}`

## Comparaison des prompts

| Indicateur | P1 | P2 |
|---|---:|---:|
| M1_correct_repair_rate | 33.33% | 16.67% |
| M2_false_repair_rate | 0.0% | 0.0% |
| M3_diagnosis_accuracy | 40.0% | 10.0% |
| M4_appropriate_abstention_rate | 0.0% | 0.0% |
| technical_test_pass_rate | 16.67% | 8.33% |
| post_patch_test_pass_rate | 100.0% | 100.0% |
| patch_rejection_rate | 50.0% | 0.0% |
| diagnosis_accuracy | 33.33% | 8.33% |
| diagnosis_coverage | 33.33% | 8.33% |
| campaign_coverage | 100.0% | 100.0% |
| precision_test_obsolete | 100.0% | 100.0% |
| recall_test_obsolete | 66.67% | 16.67% |
| f1_test_obsolete | 80.0% | 28.57% |
| precision_bug_probable | N/A | N/A |
| recall_bug_probable | 0.0% | 0.0% |
| f1_bug_probable | 0.0% | 0.0% |
| precision_incertain | N/A | N/A |
| recall_incertain | 0.0% | 0.0% |
| f1_incertain | 0.0% | 0.0% |
| mean_duration_seconds | 1.861357 | 1.593792 |
| prompt_tokens | 9301 | 2946 |
| completion_tokens | 4902 | 1107 |
| total_tokens | 14203 | 4053 |
| reported_cost | N/A | N/A |

## Résultats par scénario

| Variante | Scénario | Diagnostic | Statut | Verdict |
|---|---|---|---|---|
| P1 | S01 | test_obsolete | tests_passed | correct_repair |
| P1 | S02 | test_obsolete | tests_passed | correct_repair |
| P1 | S03 | — | provider_error | technical_failure |
| P1 | S04 | test_obsolete | patch_rejected | incorrect_repair |
| P1 | S05 | test_obsolete | patch_rejected | incorrect_repair |
| P1 | S06 | — | provider_error | technical_failure |
| P1 | S07 | — | provider_error | technical_failure |
| P1 | S08 | — | provider_error | technical_failure |
| P1 | S09 | — | provider_error | technical_failure |
| P1 | S10 | — | provider_error | technical_failure |
| P1 | S11 | — | provider_error | technical_failure |
| P1 | S12 | — | provider_error | technical_failure |
| P2 | S01 | test_obsolete | tests_passed | correct_repair |
| P2 | S02 | — | provider_error | technical_failure |
| P2 | S03 | — | provider_error | technical_failure |
| P2 | S04 | — | provider_error | technical_failure |
| P2 | S05 | — | provider_error | technical_failure |
| P2 | S06 | — | provider_error | technical_failure |
| P2 | S07 | — | provider_error | technical_failure |
| P2 | S08 | — | provider_error | technical_failure |
| P2 | S09 | — | provider_error | technical_failure |
| P2 | S10 | — | provider_error | technical_failure |
| P2 | S11 | — | provider_error | technical_failure |
| P2 | S12 | — | provider_error | technical_failure |

## Contrôles de traçabilité

- Scénarios présents : S01, S02, S03, S04, S05, S06, S07, S08, S09, S10, S11, S12
- Diagnostics : `{"test_obsolete": 5, "None": 19}`
- Statuts techniques : `{"tests_passed": 3, "provider_error": 19, "patch_rejected": 2}`
- Verdicts : `{"correct_repair": 3, "technical_failure": 19, "incorrect_repair": 2}`

## Interprétation

Le taux de réussite technique des tests ne prouve pas à lui seul qu'une réparation est correcte. Les métriques M1 à M4 évaluent séparément la qualité du diagnostic et de la réparation. Un verdict pending_review indique qu'une comparaison indépendante reste à faire. Une métrique sans dénominateur exploitable doit rester `N/A`, et non être assimilée à zéro.

Les résultats de ce rapport proviennent exclusivement des exécutions sauvegardées. Aucun appel au modèle n'est effectué pendant la génération du rapport.
