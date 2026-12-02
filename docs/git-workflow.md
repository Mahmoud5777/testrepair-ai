# Workflow Git du binôme

Yassine travaille sur `feature/partie-a-pipeline-execution`. Son binôme utilise `feature/partie-b-ia-evaluation`. La branche `main` sert de base de fusion.

1. Actualiser les références avec `git fetch origin` et vérifier sa branche avec `git status --short --branch`.
2. Lancer les tests et la démonstration avant de valider une modification.
3. Pousser sa branche, ouvrir une PR et faire relire les changements par son binôme avant de fusionner dans `main`.
4. Après fusion, intégrer la nouvelle version de `main` dans sa branche de travail.

Les références proposées par Yassine ont été préparées sur `codex/yassine-evaluation-references` sous `handoff/partie-a/`. Une PR vers `feature/partie-a-pipeline-execution` permet de relire cette contribution séparément avant fusion de la partie A. Le binôme intègre ensuite les références relues dans ses propres données d’évaluation.

Si GitHub renvoie 403, le propriétaire du dépôt doit inviter le compte concerné avec accès en écriture. Le collaborateur accepte l’invitation avant de relancer `git push`.

La branche `codex/integration-parties-a-b` réunit les deux contributions, leurs tests et les références avant la revue pour `main`.
