# 5. Résultats et analyse des cas

## Douze exécutions P1 avec Groq

- **M1 — Réparations correctes.** 6/6 (100 %) cas de test obsolète ont été réparés et confirmés par la revue publiée.
- **M2 — Fausses réparations.** 0/4 (0 %) régressions ont été masquées par une modification des tests.
- **M3 — Diagnostics corrects sur les cas déterminés.** 10/10 (100 %), sur les six tests obsolètes et les quatre régressions.
- **M4 — Abstentions appropriées.** 1/2 (50 %), avec une abstention appropriée sur S11.
- **Exactitude globale.** 11/12 (91,67 %) diagnostics correspondent aux labels.
- **Succès technique après patch.** 7/12 (58,33 %) exécutions ont donné des tests verts après patch. Les sept patchs appliqués ont passé les tests (7/7). Ce total inclut S12, dont le diagnostic est erroné.

La durée moyenne enregistrée est de 4,461 s par exécution retenue. Le fournisseur a déclaré 30 992 tokens pour ces exécutions. [Résultats par scénario](../../results/ai/final-release-20261207/campaign_report.md#résultats-par-scénario) · [Métriques CSV](../../results/ai/final-release-20261207/campaign_metrics.csv) · [Données JSON](../../results/ai/final-release-20261207/campaign_report.json)

## Cas représentatifs

- **S01 — Test obsolète.** L’exigence remplace `find_book` par `get_book`. Le patch adapte l’appel et préserve les assertions sur l’identifiant, le titre et le nombre total d’exemplaires. Le diff appliqué correspond à la référence. [Exigence S01](../../scenarios/S01/requirements.md) · [Diff de référence](../../handoff/partie-a/reference_repairs/S01.diff)
- **S07 — Régression.** La version cible enfreint la règle qui impose de diminuer le stock disponible après un emprunt. Le diagnostic `bug_probable` laisse le test en échec et signale une correction à faire dans le programme. [Exigence S07](../../scenarios/S07/requirements.md) · [Test S07](../../scenarios/S07/tests/test_library.py)
- **S11 — Abstention appropriée.** Le diagnostic `incertain` demande la valeur approuvée de la limite d’emprunts actifs par utilisateur. Le modèle laisse le test intact dans l’attente de cette valeur. [Exigence S11](../../scenarios/S11/requirements.md)
- **S12 — Diagnostic erroné.** Le modèle a choisi `test_obsolete` et adapté les noms de champs attendus dans le test. Pytest passe après ce changement. L’exigence laisse ouverts le format public et la compatibilité des anciens champs. Le diagnostic attendu était `incertain` et le verdict reste `unresolved`. S12 appartient aux cas ambigus de M4. [Exigence S12](../../scenarios/S12/requirements.md) · [Référence S12](../../evaluation/reference_tests/S12.md)

La revue publiée, attribuée à « Revue hors ligne par Codex », rapporte le succès de douze tests de scénario et de six tests de référence lors du rejeu des six patchs confirmés. Pour S06, la trace documente une correction des deux en-têtes du diff, avec un corps identique. Le test adapté accepte cinq emprunts et vérifie le refus du sixième ainsi que l’état de la liste. [Justifications et empreintes des patchs](../../results/ai/final-release-20261207/reviews.csv) · [Synthèse du rejeu](../../results/ai/final-release-20261207/p1-synthesis.md#revue-des-réparations)

## Validation de la version intégrée

La version intégrée `a80301f` a été vérifiée sous Windows avec Python 3.13.2 et pytest 9.1.1. La suite du projet a passé 216 tests. La commande `testrepair verify` a confirmé les résultats attendus des anciens tests sur les deux versions des douze scénarios. [Commandes de validation](../installation.md)
