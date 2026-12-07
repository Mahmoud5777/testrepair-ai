# 3. Méthode IA

## Diagnostic et proposition

Le service reçoit un `RepairContext` contenant les exigences cibles, le diff Git, les sources Python modifiées, les anciens tests et le résultat de pytest. La réponse JSON contient l’identifiant du scénario, le diagnostic, la justification, les informations manquantes et le patch éventuel. Les labels et les réparations de référence sont réservés à l’évaluation. [Contrats JSON](../../contracts/README.md)

- `test_obsolete` autorise une proposition de patch lorsqu’une évolution documentée rend l’ancienne attente obsolète.
- `bug_probable` signale que l’implémentation semble enfreindre une exigence et laisse les tests intacts.
- `incertain` motive une abstention et nomme l’information manquante.

## Variantes du prompt

P1 énonce les règles de décision, le contrat JSON et les conditions de préservation des tests. P2 formule ces exigences sous la forme d’une procédure d’analyse explicite. Il demande d’identifier le comportement en échec, de le confronter aux exigences et de vérifier les assertions, les cas négatifs et les motifs d’abstention. Les deux variantes partagent la même interface et le même garde-fou. [Prompt P1](../../src/testrepair/ai/prompts/p1.txt) · [Prompt P2](../../src/testrepair/ai/prompts/p2.txt)

Le parseur vérifie le contrat de réponse. Le garde-fou vérifie ensuite la structure du diff, les chemins autorisés et les modifications apportées aux tests avant la réexécution. Un rejet de format P1 peut déclencher une demande de correction ciblée sur les en-têtes du diff. [Contrôles du patch](../patch-safety.md)

## Fournisseurs et traçabilité

Le fournisseur simulé produit des réponses déterministes pour tester la chaîne d’exécution. L’évaluation réelle présentée dans ce rapport utilise `openai/gpt-oss-20b` via l’API de Groq. Les dossiers d’exécution conservent le résultat final et les traces de tentative, dont le contexte, la réponse, les sorties pytest et les diffs lorsqu’un patch est proposé ou appliqué. [Procédure de campagne](../../01-campagne-ia/README.md) · [Sélection publiée](../../results/ai/final-release-20261207/selection.json)
