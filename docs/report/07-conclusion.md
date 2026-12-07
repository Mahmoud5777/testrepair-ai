# 7. Conclusion et perspectives

Un test doit évoluer lorsque l’exigence approuvée rend son attente obsolète. Quand l’implémentation enfreint une exigence en vigueur, c’est le programme qu’il faut corriger. Si le contrat est incomplet, la décision doit attendre une clarification métier.

Sur le corpus de la bibliothèque, le prototype a traité correctement les dix cas déterminés. S12 montre pourquoi l’examen du contrat reste nécessaire lorsque le modèle propose une adaptation qui fait passer les tests. [Résultats et analyse](05-results.md)

## Contributions

La partie A a construit le système sous test et le pipeline d’exécution, avec la CLI, la collecte des preuves et les scénarios S01, S02, S03, S07, S08 et S11. La partie B a complété le corpus et développé les prompts, le client du modèle et l’évaluation. L’intégration A+B relie les deux parties par les contrats JSON et un point d’entrée commun. [Remise de la partie A](../../handoff/partie-a/README.md) · [Répartition et intégration](../git-workflow.md)

## Perspectives

Une campagne P1/P2 appariée et répétée permettrait de mesurer l’effet du prompt dans des conditions comparables. Un corpus de projets Python plus diversifié servirait à tester l’approche sur d’autres types de changements et de contrats métier.
