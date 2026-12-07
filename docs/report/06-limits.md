# 6. Limites et reproductibilité

## Portée de l’évaluation

Les résultats décrivent douze cas construits pour une seule bibliothèque Python. Deux seulement évaluent l’abstention, de sorte qu’une décision représente 50 points de pourcentage sur M4. Les exigences de ce corpus sont fournies à l’analyseur. La qualité du diagnostic dépend donc notamment de la précision des contrats métier disponibles.

La sélection P1 est rétrospective et agrège des essais effectués à plusieurs stades du pipeline. Les taux caractérisent les dossiers retenus. Le taux de succès sur l’ensemble des tentatives et la variabilité entre répétitions restent indéterminés. Dans l’historique P2, onze des douze exécutions se sont arrêtées sur une erreur fournisseur. La douzième a donné des tests verts après patch. Ces données laissent l’effet du prompt indéterminé. [Sélection P1](../../results/ai/final-release-20261207/selection.json) · [Résultats historiques P2](../../reports/ai/campaign_report.md)

Le garde-fou contrôle la structure des changements. L’équivalence métier dépend de la confrontation des patchs aux exigences et aux tests de référence. Le code des tests s’exécute avec les droits du processus, dans une copie temporaire. L’évaluation porte sur les scénarios préparés pour ce prototype. [Garde-fou](../patch-safety.md) · [Architecture](../architecture.md)

## Rejeu de la campagne et revue

Le dépôt contient la sélection, les rapports agrégés, les verdicts, les justifications de revue et les empreintes des six patchs confirmés. La régénération des métriques exige les douze `result.json` désignés par le manifeste. Le rejeu exact des réparations dépend aussi des journaux de tentative, des `proposal.diff` et `applied.diff` et des traces de correction de format pour S06. La procédure de régénération lit les traces sans appel au modèle. [Manifeste](../../results/ai/final-release-20261207/selection.json) · [Procédure de reproduction](../../results/ai/final-release-20261207/p1-synthesis.md#reproduction-hors-ligne)

La revue publiée est attribuée à Codex. Une relecture humaine indépendante des patchs, prévue par le plan de finalisation, reste à documenter. [Revue publiée](../../results/ai/final-release-20261207/reviews.csv) · [Plan de finalisation](../plan-final.md)
