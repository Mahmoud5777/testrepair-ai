# 3. Méthode IA

## Diagnostic et proposition

Le service reçoit un `RepairContext` contenant les exigences cibles, le diff Git, les sources Python modifiées, les anciens tests et le diagnostic de pytest. La réponse JSON contient le scénario, une catégorie, une justification et, le cas échéant, un patch. Les labels et les réparations de référence sont conservés dans le dossier d’évaluation.

Le prompt **P1** décrit la tâche, les catégories et le contrat JSON. **P2** ajoute des consignes sur la préservation des assertions, les changements autorisés et les informations manquantes. Les deux variantes utilisent la même interface, le même modèle et le même contrôleur de patchs. [Templates P1 et P2](../../src/testrepair/ai/prompts/)

Les catégories possibles sont `test_obsolete`, `bug_probable` et `incertain`. Seul le premier diagnostic permet de proposer un patch. Le contrôleur examine le format du diff, les chemins autorisés, la syntaxe et la structure des tests. Il applique les propositions admissibles dans une copie temporaire et relance pytest. Le résultat technique et le verdict de la revue restent deux données distinctes.

## Fournisseurs et traçabilité

Le fournisseur simulé sert à vérifier la chaîne d’exécution et à rejouer la démonstration hors ligne. La campagne réelle utilise l’interface Chat Completions d’Ollama avec Llama 3.1 8B en local. Pour chaque tentative, TestRepair AI conserve le contexte, le prompt, la réponse et les traces pytest. Le compte rendu de campagne indique le commit évalué, les paramètres et les empreintes du modèle et des prompts. [Usage et lecture des traces](../installation.md)
