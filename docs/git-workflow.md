# Workflow Git du binôme

Yassine travaille sur `feature/partie-a-pipeline-execution`. Son binôme utilise `feature/partie-b-ia-evaluation`. La branche `main` sert de base de fusion.

1. Actualiser les références avec `git fetch origin` et vérifier sa branche avec `git status --short --branch`.
2. Lancer les tests et la démonstration avant de valider une modification.
3. Pousser sa branche, ouvrir une PR et faire relire les changements par son binôme avant de fusionner dans `main`.
4. Après fusion, intégrer la nouvelle version de `main` dans sa branche de travail.

Les références proposées par Yassine sont sur `review/partie-a-evaluation-references` sous `handoff/partie-a/`. Une PR vers `feature/partie-a-pipeline-execution` permet de relire cette contribution avant fusion de la partie A. Le binôme intègre ensuite les références relues dans ses propres données d’évaluation.

Si GitHub renvoie 403, le propriétaire du dépôt doit inviter le compte concerné avec accès en écriture. Le collaborateur accepte l’invitation avant de relancer `git push`.

La branche `integration-parties-a-b` réunit les deux contributions, leurs tests et les références avant la revue pour `main`.

## Préparer une version

Utiliser `release/v1.0.0` pour la revue du candidat 1.0.0. `main` est la branche par défaut sur GitHub et la branche surveillée par le filtre de push du workflow CI. Les pull requests déclenchent aussi ce workflow. [CI](../.github/workflows/ci.yml)

`git push -u origin release/v1.0.0` publie la branche de livraison et établit le suivi `origin/release/v1.0.0`. Avant tout retrait de l’ancien nom distant, vérifier les PR et les liens qui le référencent. La publication du tag nécessite sa propre autorisation. [Renommages et vérification](MILESTONE_13_VALIDATION_REPORT.md)
