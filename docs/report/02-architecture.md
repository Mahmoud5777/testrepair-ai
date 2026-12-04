# 2. Conception du prototype

L’architecture adopte une orchestration séquentielle avec un seul point d’appel au modèle. Ce choix maintient les mêmes étapes pour comparer deux variantes de prompt. Python et pytest fournissent le système sous test et des événements structurés. Git produit les différences unifiées et vérifie l’application des patchs.

Le contrat JSON versionné décrit le contexte envoyé et le résultat attendu. L’orchestrateur prépare des copies temporaires, limite les propositions aux anciens fichiers de test autorisés et journalise chaque tentative. Une suite qui passe après un patch constitue une observation technique. L’évaluation vérifie aussi que les assertions attendues restent pertinentes.

La démonstration technique couvre six scénarios. S01 à S03 représentent une évolution autorisée, S07 et S08 une régression, et S11 une exigence incomplète. La campagne avec le modèle réel devra fournir les résultats et les limites par variante. [Architecture et traces](../architecture.md)
